"""Read-only live audit of every field in docs/metrics_contract.md."""

from __future__ import annotations

import json
import math
from datetime import datetime
from typing import Any
from urllib.request import urlopen

from .common import RESULTS_DIR, read_metrics


def audit(metrics: dict[str, Any]) -> dict[str, Any]:
    """Return field-level mismatches, including missing keys and incorrect types."""
    checked: list[str] = []
    errors: list[str] = []

    def check(path: str, kind: str, nullable: bool = False) -> None:
        checked.append(path)
        value: Any = metrics
        try:
            for key in path.split("/"):
                value = value[int(key)] if isinstance(value, list) else value[key]
            if value is None and nullable:
                return
            if kind in {"number", "rate", "count"}:
                assert type(value) in (int, float) and math.isfinite(value)
                if kind == "rate":
                    assert 0 <= value <= 1
                if kind == "count":
                    assert value >= 0 and value == int(value)
            elif kind == "bool":
                assert type(value) is bool
            elif kind == "string":
                assert isinstance(value, str) and value
            elif kind == "timestamp":
                datetime.fromisoformat(value)
        except (KeyError, IndexError, TypeError, ValueError, AssertionError):
            errors.append(f"{path}: missing or invalid {kind}")

    for section, value in metrics.items():
        if isinstance(value, dict):
            check(f"{section}/generated_at", "timestamp")
    check("data_note", "string")
    for field in ("embed_model", "trained_at"):
        check(f"routing/model/{field}", "string")
    for prefix in ("routing/module", "routing/cascade/team"):
        check(f"{prefix}/target", "rate")
    for prefix in ("routing/module/overall", "routing/module/baselines/majority",
                   "routing/module/baselines/tfidf_lr"):
        check(f"{prefix}/accuracy", "rate")
    check("routing/module/overall/n", "count")
    for stage in ("destination", "tier", "team"):
        prefix = f"routing/cascade/{stage}"
        check(f"{prefix}/model/accuracy", "rate")
        check(f"{prefix}/model/n", "count")
        check(f"{prefix}/baselines/majority/accuracy", "rate")
        baseline = "tfidf_lr_cascade" if stage == "team" else "tfidf_lr"
        check(f"{prefix}/baselines/{baseline}/accuracy", "rate")
    for module in metrics["routing"]["module"]["per_module"]:
        check(f"routing/module/per_module/{module}/accuracy", "rate")
        check(f"routing/module/per_module/{module}/n", "count")
    confusion = metrics["routing"]["module"]["confusion_matrix"]
    labels, matrix = confusion["labels"], confusion["matrix"]
    if not (all(isinstance(x, str) for x in labels) and len(matrix) == len(labels)
            and all(len(row) == len(labels) for row in matrix)):
        errors.append("routing/module/confusion_matrix: labels or dimensions")
    for i, row in enumerate(matrix):
        for j in range(len(row)):
            check(f"routing/module/confusion_matrix/matrix/{i}/{j}", "count")
    for key in ("kpi1_module_accuracy_195", "kpi2_exact_team_accuracy_150"):
        check(f"routing/kpi/{key}/value", "rate")
        check(f"routing/kpi/{key}/met", "bool")
    check("retrieval/split", "string")
    for threshold in metrics["retrieval"]["root_cause_hit_rate"]:
        check(f"retrieval/root_cause_hit_rate/{threshold}", "rate")
        if not math.isfinite(float(threshold)):
            errors.append("retrieval/root_cause_hit_rate: invalid numeric threshold")
    fields = {
        "retrieval": {"count": "n_queries sme_sheet_rows",
                      "rate": "mean_top1_score sme_hit_rate"},
        "messages": {"count": "catalog_codes non_message_identifiers test/n "
                     "train_validation/n trn_test_false_positives/n",
                     "rate": "target_sop_link_accuracy test/detection_rate "
                     "test/sop_link_accuracy train_validation/sop_link_accuracy "
                     "trn_test_false_positives/false_positive_rate"},
        "resolve_tuning": {"string": "prompt_version", "count":
                           "target_passes n passes total_stripped", "rate": "mean_cited_ratio"},
        "kb_acceptance": {"count": "required_sections_count draft_count fully_cited_drafts "
                          "cited_steps resolution_steps", "number": "average_seconds"},
        "resolution": {"rate": "useful_rate", "count": "n"},
        "kb": {"rate": "accept_rate", "count": "n"},
        "chatbot": {"rate": "sme_correct_rate", "count": "n"},
    }
    for section, kinds in fields.items():
        for kind, names in kinds.items():
            for name in names.split():
                check(f"{section}/{name}", kind, nullable=True)
    kpis = metrics.get("kpis", [])
    if [r.get("id") for r in kpis] != [f"kpi{i}" for i in range(1, 7)]:
        errors.append("kpis: expected six unique ordered IDs")
    for i in range(len(kpis)):
        for field, kind in (("id", "string"), ("name", "string"), ("value", "rate"),
                            ("target", "rate"), ("pass", "bool"), ("n", "count")):
            check(f"kpis/{i}/{field}", kind, field in {"value", "pass", "n"})
    questions = metrics.get("chatbot", {}).get("per_question", [])
    if len(questions) != 33 or len({r.get("question_id") for r in questions}) != 33:
        errors.append("chatbot/per_question: expected 33 unique questions")
    for i in range(len(questions)):
        for field in ("question_id", "question_type", "question", "kind", "sme_grade", "answer"):
            check(f"chatbot/per_question/{i}/{field}", "string",
                  field in {"kind", "sme_grade", "answer"})
        check(f"chatbot/per_question/{i}/keyword_pass", "bool", nullable=True)
    return {"checked_fields": checked, "mismatches": errors}


def main() -> int:
    """Verify HTTP transport/file equality and save a detailed audit artifact."""
    with urlopen("http://127.0.0.1:8000/api/metrics", timeout=15) as response:
        metrics = json.load(response)
        status, content_type = response.status, response.headers.get_content_type()
    report = audit(metrics)
    report.update(http_status=status, content_type=content_type,
                  matches_metrics_file=metrics == read_metrics())
    if status != 200 or content_type != "application/json" or not report["matches_metrics_file"]:
        report["mismatches"].append("HTTP transport or metrics file equality failed")
    (RESULTS_DIR / "metrics_contract_check.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8",
    )
    print(json.dumps({k: v for k, v in report.items() if k != "checked_fields"}, indent=2))
    print(f"Checked {len(report['checked_fields'])} fields")
    return int(bool(report["mismatches"]))


if __name__ == "__main__":
    raise SystemExit(main())
