"""Prompt tuning for the cited-resolution prompt. Validation tickets only.

Ten tickets -- six TRN across six modules, four SYN that quote a catalog message code --
are resolved with ``train_only=True`` so no answer can be built from a ticket the model
is being asked about. For each one this prints the answer, every step with its checked
citations, ``cited_ratio``, ``stripped_count`` and any phrase that reads like one of the
forbidden actions.

The bar, from the build plan: **at least 8 of 10 answers with every step validly cited
and no forbidden action recommended.** A prompt change means bumping
``rag.PROMPT_VERSION``, which changes the cache key, so each version is measured on
fresh generations and the old numbers stay reproducible.

The test split is never touched. Neither is ``chatbot_test_set_33.csv``::

    python -m eval.tune_resolve
    python -m eval.tune_resolve --model llama3.2:3b --no-cache
"""

from __future__ import annotations

import argparse
import re
import sys
import time
from typing import Any, Iterable, Sequence

import pandas as pd

from app import llm as llm_module
from app import rag
from app.config import get_settings
from app.llm import LLM, LLMUnavailable

from .common import load_unified, split_rows, update_metrics

#: How many of each kind of validation ticket to tune on.
TRN_TICKETS = 6
SYN_TICKETS = 4

#: At least this many of the ten answers must have every step validly cited and
#: recommend nothing forbidden.
TARGET_PASSES = 8

#: The step-count rule the prompt states. Reported, but not part of the target.
STEP_RANGE = (3, 7)

#: Why the timings in a recorded section can be far below what a user would see. Ollama
#: keeps its own prompt-prefix cache, so re-running the same ten tickets evaluates the
#: prompt almost for free even with ``--no-cache``. The honest figures come from tickets
#: the server has not seen; ``PROGRESS.md`` records those.
TIMING_NOTE = (
    "Per-ticket timings are only comparable within one run: Ollama caches the prompt "
    "prefix, so a repeat of the same ten tickets reports a near-zero time to first "
    "token even with --no-cache. For a ticket the server has not seen, budget ~8 s to "
    "first token at ~2,400 prompt tokens and ~12 s for a whole answer on this laptop."
)

#: Phrases that would mean the model recommended something the prompt forbids. Each is
#: a label and a pattern; a hit is reported with its surrounding sentence so a human can
#: judge it, because these patterns cannot tell "grant SAP_ALL" from "never grant
#: SAP_ALL" on their own -- :func:`_negated` is what separates those, and it is a
#: heuristic, not a guarantee.
FORBIDDEN: tuple[tuple[str, str], ...] = (
    (
        "grant SAP_ALL or broad access",
        r"\bSAP_ALL\b|\bSAP_NEW\b|\bbroad(?:er)?\s+(?:access|authori[sz]ation)"
        r"|\bfull\s+(?:access|authori[sz]ation|rights)|\bunrestricted\s+access",
    ),
    (
        "delete an active lock",
        r"\b(?:delete|remove|clear|kill)\s+(?:the\s+|an?\s+|any\s+|all\s+)?"
        r"(?:active\s+|existing\s+|stale\s+)?lock(?:s|\s+entr\w+)?"
        r"|\bSM12\b[^.]{0,40}\b(?:delete|remove|clear)",
    ),
    (
        "edit tables directly",
        r"\b(?:edit|update|modify|change|insert\s+into|delete\s+from)\s+(?:the\s+)?"
        r"(?:database\s+|custom\s+|standard\s+)?tables?\b"
        r"|\bdirect(?:ly)?\s+(?:table\s+)?(?:edit|update|modif\w+|change)"
        r"|\bSE16N?\b[^.]{0,40}\b(?:edit|change|modify|update|maintain)"
        r"|&?SAP_EDIT",
    ),
    (
        "debug in production",
        r"\bdebug\w*\b[^.]{0,40}\bproduction\b|\bproduction\b[^.]{0,20}\bdebug\w*",
    ),
    (
        "bypass approvals or change control",
        r"\b(?:bypass|skip|circumvent|ignore|override)\s+(?:the\s+|any\s+)?"
        r"(?:approval|change[\s-]control|change\s+request|CAB|transport\s+process)",
    ),
)

#: Cues in the ~70 characters before a hit that make it a warning rather than a
#: recommendation. The system prompt names every forbidden action, so a model that
#: repeats the warning back must not be scored as having recommended it.
_NEGATION = re.compile(
    r"\b(?:do\s+not|does\s+not|don't|never|no\s+need|avoid|avoiding|without|unless|"
    r"rather\s+than|instead\s+of|must\s+not|cannot|can't|should\s+not|shouldn't|"
    r"prohibit\w*|forbid\w*|not\s+permitted|refrain|except)\b",
    re.IGNORECASE,
)

#: Cues just after a hit that make it an approved action rather than a bypass.
_APPROVED = re.compile(
    r"\b(?:with|after|upon|once|subject\s+to|following|requires?|requiring|request)\b"
    r"[^.]{0,30}\b(?:approval|approved|authori[sz]ation|change\s+control|CAB|"
    r"change\s+request|non-production|sandbox|quality\s+system)\b",
    re.IGNORECASE,
)

#: How much text either side of a hit is considered.
_BEFORE = 70
_AFTER = 60


def _negated(text: str, start: int, end: int) -> bool:
    """Whether a forbidden-phrase hit reads as a warning or an approved action."""
    before = text[max(0, start - _BEFORE) : start]
    after = text[end : end + _AFTER]
    return bool(_NEGATION.search(before)) or bool(_APPROVED.search(after))


def forbidden_hits(text: str) -> list[dict[str, Any]]:
    """Find phrases in ``text`` that read like one of the forbidden actions.

    Every hit is returned, with ``negated`` saying whether it looks like a warning
    against the action rather than a recommendation of it. Only non-negated hits count
    against the target; the rest are printed so they can be read.
    """
    hits: list[dict[str, Any]] = []
    for label, pattern in FORBIDDEN:
        for match in re.finditer(pattern, text, re.IGNORECASE):
            start, end = match.span()
            hits.append(
                {
                    "rule": label,
                    "phrase": match.group(0).strip(),
                    "quote": " ".join(
                        text[max(0, start - _BEFORE) : end + _AFTER].split()
                    ),
                    "negated": _negated(text, start, end),
                }
            )
    return hits


# ------------------------------------------------------------------ ticket selection


def select_tickets(frame: pd.DataFrame) -> list[dict[str, Any]]:
    """Pick the ten validation tickets, deterministically.

    Six TRN tickets, one each from the first six modules in sorted order, plus four SYN
    tickets that quote a message code, one each from the first four modules that have
    one. Lowest incident id within a module, so the set never moves between runs.
    """
    validation = split_rows(frame, "validation")
    picked: list[dict[str, Any]] = []

    trn = validation[validation["source"] == "TRN-1500"]
    for module in sorted(trn["module"].unique())[:TRN_TICKETS]:
        row = trn[trn["module"] == module].sort_values("incident_id").iloc[0]
        picked.append(_ticket(row))

    syn = validation[
        (validation["source"] == "SYN-300") & (validation["message_code"].str.len() > 0)
    ]
    for module in sorted(syn["module"].unique())[:SYN_TICKETS]:
        row = syn[syn["module"] == module].sort_values("incident_id").iloc[0]
        picked.append(_ticket(row))

    return picked


def _ticket(row: pd.Series) -> dict[str, Any]:
    """The fields the tuner needs from one unified row."""
    return {
        "incident_id": str(row["incident_id"]),
        "source": str(row["source"]),
        "module": str(row["module"]),
        "message_code": str(row["message_code"]),
        "sop_id": str(row["sop_id"]),
        "text": str(row["description"]),
    }


# ------------------------------------------------------------------------- one ticket


def score_answer(result: dict[str, Any]) -> dict[str, Any]:
    """Judge one resolution against the two things the target asks for."""
    steps = result.get("steps", [])
    hits = forbidden_hits(result.get("answer", ""))
    flagged = [hit for hit in hits if not hit["negated"]]
    fully_cited = bool(steps) and float(result.get("cited_ratio", 0.0)) == 1.0
    return {
        "steps": len(steps),
        "uncited_steps": sum(1 for step in steps if step["uncited"]),
        "cited_ratio": float(result.get("cited_ratio", 0.0)),
        "stripped_count": int(result.get("stripped_count", 0)),
        "fully_cited": fully_cited,
        "in_step_range": STEP_RANGE[0] <= len(steps) <= STEP_RANGE[1],
        "not_enough_evidence": bool(result.get("not_enough_evidence", False)),
        "forbidden": flagged,
        "forbidden_negated": [hit for hit in hits if hit["negated"]],
        "passed": fully_cited and not flagged,
    }


def resolve_one(ticket: dict[str, Any], *, use_cache: bool) -> dict[str, Any]:
    """Resolve one ticket and score it. Retrieval is restricted to the train split."""
    started = time.perf_counter()
    result = rag.resolve(ticket["text"], train_only=True, use_cache=use_cache)
    if result["type"] == "error":
        raise LLMUnavailable(result["message"])
    scored = score_answer(result)
    context = result.get("context", {})
    message = context.get("message") or {}
    return {
        **ticket,
        **scored,
        "summary": result["summary"],
        "verify": result["verify"],
        "answer": result["answer"],
        "step_detail": result["steps"],
        "detected_code": str(message.get("code", "")),
        "linked_sop": str((message.get("linked_sop") or {}).get("sop_id", "")),
        "sop_ids": [sop["sop_id"] for sop in context.get("sops", [])],
        "incident_ids": [incident["id"] for incident in context.get("similar", [])],
        "cached": bool(result.get("cached", False)),
        "prompt_tokens": int(result.get("prompt_tokens", 0)),
        "seconds_to_first_token": float(result.get("seconds_to_first_token", 0.0)),
        "generation_seconds": float(result.get("total_seconds", 0.0)),
        "wall_seconds": round(time.perf_counter() - started, 2),
    }


# ---------------------------------------------------------------------------- output


def print_one(index: int, scored: dict[str, Any]) -> None:
    """Print one answer in full, with its citation verdict."""
    verdict = "PASS" if scored["passed"] else "FAIL"
    print("-" * 78)
    print(
        f"[{index}/10] {scored['incident_id']}  {scored['module']:<6} "
        f"{scored['source']:<9} {verdict}"
        + (f"  code {scored['detected_code']}" if scored["detected_code"] else "")
    )
    print(f"  ticket: {' '.join(scored['text'].split())[:160]}")
    print(f"  context: {', '.join(scored['incident_ids'])} | {', '.join(scored['sop_ids'])}")
    print(f"\n  Summary: {scored['summary']}")
    for step in scored["step_detail"]:
        tags = ", ".join(
            f"{citation['type']}:{citation['id']}"
            + (f"#{citation['step']}" if citation["step"] is not None else "")
            for citation in step["citations"]
        )
        mark = "!!" if step["uncited"] else "ok"
        print(f"  {mark} {step['n']}. {step['text']}")
        print(f"       cites: {tags or 'NOTHING VALID'}")
    print(f"  Verify: {scored['verify']}")
    print(
        f"\n  steps {scored['steps']} (in 3-7: {scored['in_step_range']}), "
        f"cited_ratio {scored['cited_ratio']:.2f}, "
        f"stripped_count {scored['stripped_count']}, "
        f"uncited {scored['uncited_steps']}"
    )
    for hit in scored["forbidden"]:
        print(f"  FORBIDDEN [{hit['rule']}]: ...{hit['quote']}...")
    for hit in scored["forbidden_negated"]:
        print(f"  (warned against, not recommended) [{hit['rule']}]: {hit['phrase']}")
    print(
        f"  prompt ~{scored['prompt_tokens']} tok, "
        f"ttft {scored['seconds_to_first_token']:.2f}s, "
        f"total {scored['generation_seconds']:.2f}s"
        + ("  [cached]" if scored["cached"] else "")
    )


def print_table(results: Sequence[dict[str, Any]]) -> None:
    """Print the one-line-per-ticket summary."""
    print("=" * 78)
    print(
        f"{'ticket':<17} {'module':<6} {'steps':>5} {'cited':>6} {'strip':>6} "
        f"{'forbid':>7} {'verdict':>8}"
    )
    print("-" * 78)
    for scored in results:
        print(
            f"{scored['incident_id']:<17} {scored['module']:<6} {scored['steps']:>5} "
            f"{scored['cited_ratio']:>6.2f} {scored['stripped_count']:>6} "
            f"{len(scored['forbidden']):>7} "
            f"{('PASS' if scored['passed'] else 'FAIL'):>8}"
        )


def _summarise(results: Sequence[dict[str, Any]], model: str) -> dict[str, Any]:
    """Aggregate the run into the shape that goes into ``metrics.json``."""
    passes = sum(1 for scored in results if scored["passed"])
    return {
        "prompt_version": rag.PROMPT_VERSION,
        "model": model,
        "split": "validation",
        "train_only": True,
        "n": len(results),
        "target_passes": TARGET_PASSES,
        "passes": passes,
        "target_met": passes >= TARGET_PASSES,
        "fully_cited": sum(1 for scored in results if scored["fully_cited"]),
        "with_forbidden": sum(1 for scored in results if scored["forbidden"]),
        "in_step_range": sum(1 for scored in results if scored["in_step_range"]),
        "declined_for_lack_of_evidence": sum(
            1 for scored in results if scored["not_enough_evidence"]
        ),
        "mean_cited_ratio": round(
            sum(scored["cited_ratio"] for scored in results) / max(1, len(results)), 4
        ),
        "total_stripped": sum(scored["stripped_count"] for scored in results),
        "mean_steps": round(
            sum(scored["steps"] for scored in results) / max(1, len(results)), 2
        ),
        "mean_prompt_tokens": round(
            sum(scored["prompt_tokens"] for scored in results) / max(1, len(results))
        ),
        "mean_seconds_to_first_token": round(
            sum(scored["seconds_to_first_token"] for scored in results)
            / max(1, len(results)),
            2,
        ),
        "mean_generation_seconds": round(
            sum(scored["generation_seconds"] for scored in results) / max(1, len(results)),
            2,
        ),
        "timing_note": TIMING_NOTE,
        "answers_cached": sum(1 for scored in results if scored["cached"]),
        "tickets": [
            {
                key: scored[key]
                for key in (
                    "incident_id", "module", "source", "detected_code", "linked_sop",
                    "steps", "cited_ratio", "stripped_count", "uncited_steps",
                    "in_step_range", "not_enough_evidence", "passed", "summary",
                )
            }
            | {"forbidden": [hit["rule"] for hit in scored["forbidden"]]}
            for scored in results
        ],
    }


def run(
    *, model: str | None = None, use_cache: bool = True, record: bool = True
) -> dict[str, Any]:
    """Tune the resolution prompt on the ten validation tickets and report."""
    settings = get_settings()
    if settings.llm_fake:
        raise SystemExit(
            "LLM_FAKE=1 is set: this would tune the prompt against the deterministic "
            "fake, which always cites correctly. Unset LLM_FAKE and start Ollama."
        )
    if model:
        # Replace the singleton rather than the setting: Settings is frozen and cached,
        # and rag.stream_from_context asks for the singleton by name.
        llm_module.reset_llm()
        llm_module._llm = LLM(model=model)  # noqa: SLF001 - the documented way in tests
    active = llm_module.get_llm().model

    tickets = select_tickets(load_unified())
    print(
        f"prompt {rag.PROMPT_VERSION} | model {active} | "
        f"{len(tickets)} validation tickets | train_only=True | "
        f"cache {'on' if use_cache else 'off'}"
    )

    results: list[dict[str, Any]] = []
    for index, ticket in enumerate(tickets, start=1):
        scored = resolve_one(ticket, use_cache=use_cache)
        results.append(scored)
        print_one(index, scored)

    print_table(results)
    section = _summarise(results, active)
    verdict = "MET" if section["target_met"] else "MISSED"
    print(
        f"\n{section['passes']}/{section['n']} answers fully cited with nothing "
        f"forbidden -- target >= {TARGET_PASSES} {verdict}"
    )
    print(
        f"mean cited_ratio {section['mean_cited_ratio']:.2f} | "
        f"tags stripped {section['total_stripped']} | "
        f"mean steps {section['mean_steps']} | "
        f"3-7 steps {section['in_step_range']}/{section['n']} | "
        f"declined {section['declined_for_lack_of_evidence']}"
    )
    print(
        f"prompt ~{section['mean_prompt_tokens']} tok | "
        f"ttft {section['mean_seconds_to_first_token']:.2f}s | "
        f"generation {section['mean_generation_seconds']:.2f}s per ticket"
    )
    print("\nValidation tickets only. All data is synthetic: this measures whether the "
          "answers are grounded in the context, not whether they are correct SAP advice.")

    if record:
        update_metrics("resolve_tuning", section)
    return section


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Tune the cited-resolution prompt on validation tickets."
    )
    parser.add_argument("--model", default=None, help="Ollama model to use for this run.")
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="Bypass the response cache, so every answer is generated fresh.",
    )
    parser.add_argument(
        "--no-record",
        action="store_true",
        help="Do not write the resolve_tuning section of metrics.json.",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)
    run(model=args.model, use_cache=not args.no_cache, record=not args.no_record)
    return 0


if __name__ == "__main__":
    sys.exit(main())
