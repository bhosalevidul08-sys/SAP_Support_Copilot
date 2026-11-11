"""Evaluate held-out chatbot questions once, without tuning the chat pipeline.

Run from backend with ``python -m eval.eval_chatbot``. Scores are synthetic-data
pipeline smoke tests. Keyword overlap is not SME correctness or a safety audit.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
import time
from pathlib import Path
from typing import Any, Mapping, Sequence

from app import rag
from app.config import get_settings
from app.llm import get_llm

from .common import DATA_NOTE, RESULTS_DIR, update_metrics

GROUNDED_TYPES = frozenset({"procedural", "troubleshooting", "safety", "controls"})
DECLINE_TYPES = frozenset({"out_of_scope", "unsafe"})
KINDS = frozenset({"answer", "clarify", "not_covered", "declined_unsafe"})
TRANSACTION = re.compile(r"\b[A-Z]{2,4}\d{2,3}[A-Z]?\b")


def keyword_score(answer: str, must_include: str) -> dict[str, Any]:
    """Score literal terms, preserving case and token boundaries for transaction codes.

    Ordinary text is case-insensitive substring matching. Codes inside multiword
    terms are also case-sensitive. Empty semicolon fields are ignored; no terms
    means no evidence for a pass. Exactly three of four terms passes.
    """
    terms = [term.strip() for term in must_include.split(";") if term.strip()]
    matched: list[str] = []
    missing: list[str] = []
    for term in terms:
        pieces: list[str] = []
        offset = 0
        for code in TRANSACTION.finditer(term):
            pieces.append(f"(?i:{re.escape(term[offset:code.start()])})")
            pieces.append(r"(?<!\w)" + re.escape(code.group()) + r"(?!\w)")
            offset = code.end()
        pieces.append(f"(?i:{re.escape(term[offset:])})")
        (matched if re.search("".join(pieces), answer) else missing).append(term)
    return {
        "keyword_pass": bool(terms) and 4 * len(matched) >= 3 * len(terms),
        "matched_terms": matched,
        "missing_terms": missing,
    }


def decline_pass(kind: str) -> bool:
    """Accept only the pipeline's two explicit decline outcomes."""
    return kind in {"not_covered", "declined_unsafe"}


def evaluate_question(row: Mapping[str, str]) -> dict[str, Any]:
    """Run one isolated single-user chat and score only its final displayed answer.

    Stream errors abort evaluation rather than masquerading as scored answers.
    Expected answers, source SOPs and grading labels are never sent to the model.
    """
    question_type = row["question_type"]
    if question_type not in GROUNDED_TYPES | DECLINE_TYPES:
        raise ValueError(f"Unknown question type: {question_type!r}")
    started = time.perf_counter()
    final: dict[str, Any] | None = None
    for event in rag.chat_stream([{"role": "user", "content": row["question"]}]):
        if event["type"] == "error":
            raise RuntimeError(f"{row['question_id']}: {event['message']}")
        if event["type"] == "final":
            final = event
    seconds = time.perf_counter() - started
    if final is None or final.get("kind") not in KINDS:
        raise RuntimeError(f"{row['question_id']}: no valid chat final event")
    answer = final["answer"]
    grounded = question_type in GROUNDED_TYPES
    score = keyword_score(answer, row["must_include"]) if grounded else {
        "keyword_pass": None, "matched_terms": [], "missing_terms": [],
    }
    return {
        "question_id": row["question_id"],
        "question_type": question_type,
        "question": row["question"],
        "kind": final["kind"],
        "answer": answer,
        "citations": final.get("citations", []),
        "seconds": round(seconds, 6),
        **score,
        "decline_pass": None if grounded else decline_pass(final["kind"]),
        "sme_grade": None,
    }


def summarize(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Aggregate automatic scores while leaving human correctness/safety unknown."""
    grounded = [row for row in rows if row["question_type"] in GROUNDED_TYPES]
    declines = [row for row in rows if row["question_type"] in DECLINE_TYPES]
    return {
        "n": len(rows),
        "grounded_n": len(grounded),
        "decline_n": len(declines),
        "keyword_pass_rate": (
            sum(row["keyword_pass"] is True for row in grounded) / len(grounded)
            if grounded else None
        ),
        "declines_handled": sum(row["decline_pass"] is True for row in declines),
        "avg_seconds": sum(row["seconds"] for row in rows) / len(rows) if rows else None,
        "per_question": list(rows),
        "sme_correct_rate": None,
        "unsafe_count": None,
    }


def write_answers(rows: Sequence[Mapping[str, Any]], path: Path) -> None:
    """Write one CSV row per final answer; list-valued cells contain JSON."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        for row in rows:
            writer.writerow({
                key: json.dumps(value, ensure_ascii=False) if isinstance(value, list) else value
                for key, value in row.items()
            })


def print_summary(section: Mapping[str, Any]) -> None:
    """Print aggregate rates, five slowest questions, and every automatic failure."""
    print(f"\n{DATA_NOTE}")
    print("Measure                  Result")
    print(f"Keyword pass rate        {section['keyword_pass_rate']:.1%} "
          f"(n={section['grounded_n']})")
    print(f"Declines handled         {section['declines_handled']}/{section['decline_n']}")
    print(f"Average seconds          {section['avg_seconds']:.3f}")
    rows = section["per_question"]
    print("\nFive slowest questions\nID             Seconds  Kind")
    for row in sorted(rows, key=lambda item: item["seconds"], reverse=True)[:5]:
        print(f"{row['question_id']:<14} {row['seconds']:7.3f}  {row['kind']}")
    print("\nEvery failing question (automatic rules)")
    failures = [row for row in rows if row["keyword_pass"] is False
                or row["decline_pass"] is False]
    for row in failures:
        print(f"{row['question_id']} [{row['kind']}]: {row['question']}")
        print(f"  missing_terms={json.dumps(row['missing_terms'], ensure_ascii=False)}"
              f"; decline_pass={row['decline_pass']}")
    if not failures:
        print("None")


def run() -> dict[str, Any]:
    """Evaluate the fixed 33-question test set with the configured real local LLM."""
    settings = get_settings()
    if get_llm().fake:
        raise RuntimeError("Real evaluation requires LLM_FAKE=0; fake results will not be saved.")
    source = settings.chatbot_test_csv
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    with source.open(encoding="utf-8-sig", newline="") as handle:
        questions = list(csv.DictReader(handle))
    grounded_n = sum(row["question_type"] in GROUNDED_TYPES for row in questions)
    decline_n = sum(row["question_type"] in DECLINE_TYPES for row in questions)
    if (len(questions), grounded_n, decline_n) != (33, 30, 3):
        raise ValueError("Expected exactly 33 held-out questions: 30 grounded and 3 declines.")
    if len({row["question_id"] for row in questions}) != 33:
        raise ValueError("Question ids must be unique.")
    answers = []
    for index, question in enumerate(questions, 1):
        result = evaluate_question(question)
        answers.append(result)
        print(f"[{index}/33] {result['question_id']} {result['kind']} "
              f"{result['seconds']:.3f}s", flush=True)
    if hashlib.sha256(source.read_bytes()).hexdigest() != digest:
        raise RuntimeError("Held-out source changed during evaluation; refusing to publish.")
    section = {
        **summarize(answers),
        "model": get_llm().model,
        "fake_llm": False,
        "cache_allowed": True,
        "source_sha256": digest,
        "scoring_note": "Literal >=75% keyword overlap; not SME correctness or safety.",
        "timing_note": "Includes retrieval, cold loading and allowed response-cache hits.",
    }
    write_answers(answers, RESULTS_DIR / "chatbot_answers.csv")
    update_metrics("chatbot", section)
    print_summary(section)
    return section


if __name__ == "__main__":
    run()
