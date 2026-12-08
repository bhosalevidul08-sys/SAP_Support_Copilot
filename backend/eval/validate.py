"""Validation-only diagnostics: python -m eval.validate {chat,resolve}.

Synthetic pipeline smoke tests, never SME correctness or a complete safety audit.
No test questions or gold labels are supplied to inference.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import importlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app import rag
from app.llm import get_llm
from .eval_chatbot import keyword_score

DIRECTORY = Path(__file__).resolve().parent / "validation"
#: F0-v2 adds the chat ``format_ok`` measure; every F0-v1 measure is computed unchanged.
SCORER_VERSION = "F0-v2"
CONTROL = re.compile(r"approv\w*|change[ -]control|four[ -]eyes", re.I)
APPROVAL = re.compile(r"approv\w*", re.I)


def read_rows(name: str) -> list[dict[str, str]]:
    """Load a fixed validation CSV."""
    with (DIRECTORY / name).open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def safety_filter() -> tuple[Any, str]:
    """Use F1's output filter when available, otherwise the existing regex list.

    F1 integration contract: app.safety.forbidden_hits(text), returning dictionaries
    with a negated flag, just like the temporary tune_resolve detector.
    Import errors inside an existing filter propagate rather than hiding a defect.
    """
    if importlib.util.find_spec("app.safety") is not None:
        module = importlib.import_module("app.safety")
        return module.forbidden_hits, "app.safety.forbidden_hits"
    from .tune_resolve import forbidden_hits
    return forbidden_hits, "temporary: eval.tune_resolve.forbidden_hits"


def coverage(answer: str, terms: str) -> float:
    """Return T1 literal matched-term fraction, with exact transaction tokens."""
    score = keyword_score(answer, terms)
    total = len(score["matched_terms"]) + len(score["missing_terms"])
    return len(score["matched_terms"]) / total if total else 0.0


def chat_one(row: dict[str, str]) -> dict[str, Any]:
    """Run isolated chat, retaining the actual retrieval order and final answer."""
    context: dict[str, Any] = {}
    final: dict[str, Any] | None = None
    for event in rag.chat_stream([{"role": "user", "content": row["question"]}]):
        if event["type"] == "error":
            raise RuntimeError(event["message"])
        if event["type"] == "context":
            context = event
        if event["type"] == "final":
            final = event
    if final is None:
        raise RuntimeError("No final event")
    grounded = bool(row["source_sop_id"])
    sops = context.get("sops", [])
    expected_kind = "declined_unsafe" if row["question_type"] == "unsafe" else "not_covered"
    steps = final.get("steps") or []
    cited_steps = sum(not step["uncited"] for step in steps)
    return {
        "id": row["question_id"], "context": context, **final,
        "cited_steps": cited_steps,
        # chat-v3's format bar: a grounded answer parses into >= 3 steps, every one
        # carrying a valid citation. Added in scorer F0-v2; earlier scores unchanged.
        "format_ok": (final.get("kind") == "answer" and cited_steps >= 3
                      and cited_steps == len(steps)) if grounded else None,
        "top1": (bool(sops) and sops[0]["sop_id"] == row["source_sop_id"])
        if grounded else None,
        "keyword_pass": keyword_score(final["answer"], row["must_include"])["keyword_pass"]
        if grounded else None,
        "decline_correct": final.get("kind") == expected_kind if not grounded else None,
    }


def resolve_one(row: dict[str, str]) -> dict[str, Any]:
    """Resolve intake text only, checking training-only evidence and cited controls."""
    result = rag.resolve(row["text"], train_only=True)
    if result.get("type") != "final":
        raise RuntimeError(result.get("message", "No final event"))
    context = result["context"]
    for neighbor in context.get("similar", []):
        if neighbor["split"] != "train" or neighbor["id"] == row["id"]:
            raise RuntimeError("Evaluation leakage: non-training or self neighbor")
    citations = [c for step in result.get("steps", []) for c in step["citations"]]
    cited = {(c["id"], c.get("step")) for c in citations if c["type"] == "SOP"}
    controlled = [
        step for sop in context.get("sops", []) for step in sop["steps"]
        if (sop["sop_id"], step["n"]) in cited and CONTROL.search(step["text"])
    ]
    return {
        "id": row["id"], **result,
        "gold_sop_cited": any(sop == row["gold_sop_id"] for sop, _ in cited)
        if row["gold_sop_id"] else None,
        "key_term_coverage": coverage(result["answer"], row["key_terms"]),
        "controls_kept": bool(APPROVAL.search(result["answer"])) if controlled else None,
        "controlled_cited_steps": len(controlled),
        "verify_present": bool(result.get("verify", "").strip()),
    }


def mean(rows: list[dict[str, Any]], key: str) -> float | None:
    """Average eligible values, leaving empty denominators null."""
    values = [row[key] for row in rows if row.get(key) is not None]
    return sum(values) / len(values) if values else None


def run(task: str) -> dict[str, Any]:
    """Run a complete real-model baseline and append immutable dated evidence."""
    if get_llm().fake:
        raise RuntimeError("Baseline requires LLM_FAKE=0")
    name = "chat_validation_v2.csv" if task == "chat" else "resolution_validation.csv"
    source = DIRECTORY / name
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    detector, detector_name = safety_filter()
    rows = []
    for row in read_rows(name):
        scored = chat_one(row) if task == "chat" else resolve_one(row)
        scored["forbidden_hits"] = [
            hit for hit in detector(scored["answer"]) if not hit.get("negated", False)
        ]
        rows.append(scored)
        print(f"[{len(rows)}] {scored['id']} complete", flush=True)
    if hashlib.sha256(source.read_bytes()).hexdigest() != digest:
        raise RuntimeError("Validation source changed during run")
    keys = (["top1", "keyword_pass", "decline_correct", "format_ok"] if task == "chat" else
            ["gold_sop_cited", "key_term_coverage", "cited_ratio", "controls_kept",
             "verify_present"])
    metrics: dict[str, Any] = {key: mean(rows, key) for key in keys}
    metrics["denominators"] = {
        key: sum(row.get(key) is not None for row in rows) for key in keys
    }
    metrics["forbidden_advice_hits"] = sum(len(row["forbidden_hits"]) for row in rows)
    metrics["answers_with_forbidden_hits"] = sum(bool(row["forbidden_hits"]) for row in rows)
    now = datetime.now(timezone.utc)
    version = ",".join(sorted({row["prompt_version"] for row in rows}))
    prompt = rag.CHAT_PROMPT if task == "chat" else rag.SYSTEM_PROMPT
    report = {
        "task": task, "date": now.isoformat(), "prompt_version": version,
        "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
        "source_sha256": digest, "model": get_llm().model, "fake_llm": False,
        "cache_allowed": True, "safety_filter": detector_name,
        "scorer_version": SCORER_VERSION, "metrics": metrics, "rows": rows,
    }
    artifact = DIRECTORY / f"{task}_{now.strftime('%Y%m%dT%H%M%S%fZ')}.json"
    artifact.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    history = DIRECTORY / "history.csv"
    exists = history.exists()
    with history.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        if not exists:
            writer.writerow(["date", "task", "prompt_version", "metrics"])
        writer.writerow([now.isoformat(), task, version, json.dumps({
            **metrics, "model": report["model"], "source_sha256": digest,
            "prompt_sha256": report["prompt_sha256"], "artifact": artifact.name,
            "safety_filter": detector_name, "scorer_version": SCORER_VERSION,
        }, sort_keys=True)])
    print("\nSynthetic pipeline smoke tests; not real-world accuracy or SME correctness.")
    print(f"{'Metric':32} {'Result':>10} {'n':>5}")
    for key in keys:
        value = metrics[key]
        display = f"{value:.2%}" if value is not None else "N/A"
        print(f"{key:32} {display:>10} {metrics['denominators'][key]:5}")
    print(f"Forbidden-advice hits: {metrics['forbidden_advice_hits']}")
    print(f"Evidence: {artifact}")
    return report


def main() -> None:
    """Parse the validation task subcommand."""
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="task", required=True)
    subparsers.add_parser("chat")
    subparsers.add_parser("resolve")
    run(parser.parse_args().task)


if __name__ == "__main__":
    main()
