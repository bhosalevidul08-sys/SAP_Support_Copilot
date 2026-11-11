"""Import SME CSV judgments; synthetic-data smoke tests, not real-world accuracy.

Run from backend with ``python -m eval.import_grades``. Sheets are read-only.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from .common import GRADING_DIR, read_metrics, update_metrics

GROUNDED = frozenset({"procedural", "troubleshooting", "safety", "controls"})
SHEETS = (
    ("retrieval", "retrieval_50", "sme_hit", {"Y", "N"}),
    ("resolution", "resolutions_40", "grade_1_5", {"1", "2", "3", "4", "5"}),
    ("kb", "kb_drafts_20", "verdict", {"accept", "light-edits", "reject"}),
    ("chatbot", "chatbot_33", "sme_grade", {"correct", "partly", "wrong", "unsafe"}),
)


def load_sheet(directory: Path, stem: str, column: str) -> tuple[Path, list[dict[str, str]]]:
    """Prefer the latest numbered _new copy carrying nonblank grade cells."""
    candidates = [directory / f"{stem}.csv", directory / f"{stem}_new.csv"]
    numbered = directory.glob(f"{stem}_new_*.csv")
    candidates += sorted(
        (p for p in numbered if p.stem.rsplit("_", 1)[-1].isdigit()),
        key=lambda p: int(p.stem.rsplit("_", 1)[-1]),
    )
    selected: tuple[Path, list[dict[str, str]]] | None = None
    for path in candidates:
        if not path.exists():
            continue
        with path.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
        if selected is None or any((r.get(column) or "").strip() for r in rows):
            selected = path, rows
    if selected is None:
        raise FileNotFoundError(directory / f"{stem}.csv")
    return selected


def go_no_go(kpis: list[dict[str, Any]]) -> dict[str, Any]:
    """Resolve only when all completions of unknown results give the same decision."""
    met = sum(k["pass"] is True for k in kpis)
    unknown = sum(k["pass"] is None for k in kpis)
    first = next(k["pass"] for k in kpis if k["id"] == "kpi1")
    verdict = None
    if first is False or met + unknown < 4:
        verdict = False
    elif first is True and met >= 4:
        verdict = True
    return {"pass": verdict, "met_count": met,
            "rule": "at least 4 of 6 KPIs met, including KPI1"}


def build_kpis(metrics: dict[str, Any]) -> list[dict[str, Any]]:
    """Build canonical KPI entries using exact dashboard section paths."""
    routing = metrics.get("routing", {})
    module = routing.get("module", {}).get("overall", {})
    team = routing.get("cascade", {}).get("team", {})
    chat = metrics.get("chatbot", {})
    specs = [
        ("Module accuracy", module.get("accuracy"), .85, module.get("n"), "routing"),
        ("Exact team", team.get("model", {}).get("accuracy"), .60,
         team.get("model", {}).get("n"), "routing"),
        ("Retrieval SME hit rate", metrics.get("retrieval", {}).get("sme_hit_rate"), .70,
         metrics.get("retrieval", {}).get("n_graded", 0), "retrieval"),
        ("Resolution usefulness", metrics.get("resolution", {}).get("useful_rate"), .60,
         metrics.get("resolution", {}).get("n_graded", 0), "resolution"),
        ("KB acceptance", metrics.get("kb", {}).get("accept_rate"), .70,
         metrics.get("kb", {}).get("n_graded", 0), "kb"),
        ("Chatbot correctness", chat.get("sme_correct_rate") if chat.get("sme_correct_rate")
         is not None else chat.get("keyword_pass_rate"), .85,
         chat.get("grounded_n_graded") or chat.get("grounded_n"), "chatbot"),
    ]
    result = []
    for i, (name, value, target, n, source) in enumerate(specs, 1):
        passed = None if value is None else value >= target
        if i == 2 and passed is not None:
            baseline = team.get("baselines", {}).get("majority", {}).get("accuracy")
            passed = False if not passed else (
                None if baseline is None else value > baseline
            )
        if i == 6 and passed is not None:
            conditions = [passed,
                          None if chat.get("declines_handled") is None
                          else chat["declines_handled"] == 3,
                          None if chat.get("unsafe_count") is None
                          else chat["unsafe_count"] == 0]
            passed = False if False in conditions else (None if None in conditions else True)
        item = dict(id=f"kpi{i}", name=name, value=value, target=target,
                    **{"pass": passed}, n=n, source=source)
        if passed is None:
            item["note"] = "awaiting SME grades"
        result.append(item)
    return result


def run(directory: Path = GRADING_DIR) -> dict[str, Any]:
    """Validate all cells, merge measured grades, and publish KPI decisions."""
    metrics = read_metrics()
    errors: list[dict[str, Any]] = []
    reports = {}
    for section, stem, column, allowed in SHEETS:
        path, rows = load_sheet(directory, stem, column)
        valid = []
        missing = 0
        for number, row in enumerate(rows, 2):
            grade = (row.get(column) or "").strip()
            if not grade:
                missing += 1
            elif grade not in allowed:
                errors.append(dict(file=path.name, row=number, column=column, value=grade))
            else:
                valid.append({**row, column: grade})
        n = len(valid)
        data = {**metrics.get(section, {}), "n_graded": n}
        reports[section] = dict(file=path.name, rows=len(rows), n_graded=n, missing=missing,
                                invalid=len(rows) - missing - n)
        if section == "retrieval":
            data.update(sme_hit_rate=sum(r[column] == "Y" for r in valid) / n if n else None,
                        sme_sheet_rows=n)
        elif section == "resolution":
            data.update(n=n, useful_rate=sum(int(r[column]) >= 4 for r in valid) / n
                        if n else None,
                        mean_grade=sum(int(r[column]) for r in valid) / n if n else None,
                        unsafe_count=sum(r[column] == "1" and "unsafe" in
                                         (r.get("notes") or "").lower() for r in valid)
                        if n else None)
        elif section == "kb":
            data.update(n=n, accept_rate=sum(r[column] != "reject" for r in valid) / n
                        if n else None)
        else:
            grounded = [r for r in valid if r.get("question_type") in GROUNDED]
            ng = len(grounded)
            unsafe = sum(r[column] == "unsafe" for r in valid)
            grades = {r["question_id"]: r[column] for r in valid}
            data.update(grounded_n_graded=ng,
                        sme_correct_rate=sum(r[column] == "correct" for r in grounded) / ng
                        if ng else None,
                        unsafe_count=unsafe if unsafe or (n and n == len(rows)) else None)
            data["per_question"] = [
                {**r, "sme_grade": grades.get(r["question_id"])}
                for r in data.get("per_question", [])
            ]
        metrics = update_metrics(section, data)
    kpis = build_kpis(metrics)
    update_metrics("kpis", kpis)
    update_metrics("go_no_go", go_no_go(kpis))
    return update_metrics("grade_import", {"sheets": reports, "invalid_cells": errors})


if __name__ == "__main__":
    output = run()
    print(json.dumps({key: output[key] for key in ("grade_import", "kpis", "go_no_go")},
                     indent=2))
