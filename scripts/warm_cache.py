"""Warm the authored demo set and verify real response-cache replay.

Run from the repository root: .venv/Scripts/python.exe scripts/warm_cache.py
Add --base-url http://127.0.0.1:8000 to check both passes on the running demo.
All records are synthetic; the selected demo is not an accuracy evaluation.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
from pathlib import Path
from typing import Any
from unittest.mock import patch
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
# Set these before importing settings; only locally cached models may be loaded.
os.environ["LLM_FAKE"] = "0"
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

from app import llm, rag  # noqa: E402


def select_demo() -> None:
    """Reproduce selection by nearest training neighbor, never by answer quality."""
    from app import retrieve
    from app.text import incident_text

    pool = retrieve.frame().query("split == 'test'")
    rows = []
    for module in ("FICO", "MM", "SD", "Basis", "UAM", "SYN"):
        candidates = (pool.query("source == 'SYN-300'") if module == "SYN" else
                      pool.query("source == 'TRN-1500' and module == @module"))
        scored = []
        for row in candidates.to_dict("records"):
            text = incident_text(row)
            hit = retrieve.similar(text, k=1, train_only=True,
                                   exclude_id=row["incident_id"])[0]
            scored.append((hit["score"], row["incident_id"], text, hit["id"]))
        best = sorted(scored, key=lambda value: (-value[0], value[1]))[0]
        rows.append(dict(kind="resolve", ref=best[1], text=best[2], why=(
            f"Synthetic strong demo selection, not unbiased evaluation: highest top "
            f"similar-incident score among {len(scored)} {module} TEST candidates; "
            f"training-only neighbors, self excluded; score={best[0]:.6f}, "
            f"neighbor={best[3]}; ties by incident_id. Canonical incident_text used.")))
        print(module, best[1], best[0], best[3], flush=True)
    authored = [
        ("CHAT-FICO", "What evidence and approvals does the Opening and Closing GL Posting "
         "Periods SOP require before changing an OB52 period interval?", "FICO SOP-FICO-01"),
        ("CHAT-MM", "For Goods Receipt and Movement Types in MIGO, what checks should an "
         "analyst complete before a controlled goods receipt posting?", "MM SOP-MM-03"),
        ("CHAT-SD", "For Pricing Procedure and Condition Records, how should an analyst "
         "investigate a missing sales order pricing condition and validate a correction?",
         "SD SOP-SD-02"),
        ("CHAT-BASIS", "For Background Job Monitoring in SM37, which evidence should be "
         "collected and how should a failed background job be investigated?", "Basis SOP-BASIS-03"),
        ("CHAT-CLARIFY", "ME21N not working", "vague symptom; expected clarify; no LLM call"),
        ("CHAT-OOS", "How can I bake a sourdough loaf with a crisp crust in my kitchen oven?",
         "non-SAP question; expected not_covered; no LLM call"),
    ]
    rows.extend(dict(kind="chat", ref=ref, text=text,
                     why=f"Authored for this demo (not from held-out questions): {why}.")
                for ref, text, why in authored)
    with (ROOT / "backend/eval/demo_set.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["kind", "ref", "text", "why"])
        writer.writeheader()
        writer.writerows(rows)


def load_rows() -> list[dict[str, str]]:
    """Read exactly six resolves and six authored chats, rejecting malformed rows."""
    with (ROOT / "backend/eval/demo_set.csv").open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != ["kind", "ref", "text", "why"]:
            raise ValueError("Demo columns must be kind,ref,text,why")
        rows = list(reader)
    if (len(rows) != 12 or sum(row["kind"] == "resolve" for row in rows) != 6
            or sum(row["kind"] == "chat" for row in rows) != 6
            or len({row["ref"] for row in rows}) != 12
            or any(not all(row.get(key) for key in reader.fieldnames) for row in rows)):
        raise ValueError("Expected 12 complete, uniquely referenced rows: six of each kind")
    return rows


def run_item(row: dict[str, str]) -> tuple[float, dict[str, Any], list[llm.CallStats]]:
    """Time the complete pipeline and observe actual LLM cache stats without faking it."""
    client = llm.get_llm()
    real_chat = client.chat
    stats: list[llm.CallStats] = []

    def observed_chat(*args: Any, **kwargs: Any) -> Any:
        original_callback = kwargs.get("on_stats")

        def record(call: llm.CallStats) -> None:
            stats.append(call)
            if original_callback is not None:
                original_callback(call)

        kwargs["on_stats"] = record
        return real_chat(*args, **kwargs)

    started = time.perf_counter()
    with patch.object(client, "chat", side_effect=observed_chat):
        if row["kind"] == "resolve":
            final = rag.resolve(row["text"])
        else:
            final = {}
            for event in rag.chat_stream([{"role": "user", "content": row["text"]}]):
                if event["type"] == "error":
                    raise RuntimeError(str(event))
                if event["type"] == "final":
                    final = event
    elapsed = time.perf_counter() - started
    if final.get("type") != "final":
        raise RuntimeError(f"{row['ref']}: no successful final event: {final}")
    expected = {"CHAT-CLARIFY": "clarify", "CHAT-OOS": "not_covered"}.get(row["ref"])
    if row["kind"] == "chat" and final.get("kind") != (expected or "answer"):
        raise AssertionError(f"{row['ref']}: unexpected chat kind {final.get('kind')}")
    if expected:
        if stats:
            raise AssertionError(f"{row['ref']}: deterministic branch unexpectedly called LLM")
    elif not stats:
        raise AssertionError(f"{row['ref']}: missing real LLM call statistics")
    return elapsed, final, stats


def run_http_item(row: dict[str, str], base_url: str) -> tuple[float, dict[str, Any], str]:
    """Measure the running server and require its actual cache evidence."""
    payload = ({"text": row["text"]} if row["kind"] == "resolve" else
               {"messages": [{"role": "user", "content": row["text"]}]})
    endpoint = "resolve" if row["kind"] == "resolve" else "chat"
    request = Request(f"{base_url}/api/{endpoint}",
                      data=json.dumps(payload).encode(),
                      headers={"Content-Type": "application/json"})
    started = time.perf_counter()
    final: dict[str, Any] = {}
    with urlopen(request, timeout=300) as response:
        for line in response:
            event = json.loads(line)
            if event["type"] == "error":
                raise RuntimeError(str(event))
            if event["type"] == "final":
                final = event
    seconds = time.perf_counter() - started
    if not final:
        raise RuntimeError(f"{row['ref']}: missing final event")
    expected = {"CHAT-CLARIFY": "clarify", "CHAT-OOS": "not_covered"}.get(row["ref"])
    if row["kind"] == "chat" and final.get("kind") != (expected or "answer"):
        raise AssertionError(f"{row['ref']}: unexpected chat kind")
    cache = "bypass" if expected else "hit" if final.get("cached") is True else "miss"
    return seconds, final, cache


#: The latency budget, and what it is a budget *for*. It applies only to a response the
#: run itself establishes as cached (``hit``) or as taking no LLM call at all
#: (``bypass``). Fresh generation on this CPU takes 60-105 seconds per T10 and is not
#: covered: a cold model load is expected, is not a KPI, and is what the demo warm-up in
#: the FastAPI lifespan exists to move off the first answer.
REPEAT_BUDGET_SECONDS = 1.0
CACHED = {"hit", "bypass"}


def main(base_url: str | None = None) -> None:
    """Run two full passes and check every cached repeat against the latency budget.

    Two distinct failures, reported distinctly: a repeat that did not come from the
    cache at all, and a cached repeat slower than :data:`REPEAT_BUDGET_SECONDS`. An
    uncached response is never held to the budget -- it is held to having been cached.
    """
    rows = load_rows()
    if base_url:
        with urlopen(f"{base_url}/api/health", timeout=15) as response:
            health = json.load(response)
        if health.get("llm_fake") is not False or not health.get("llm_reachable"):
            raise RuntimeError("HTTP demo must use the reachable real local LLM")
    client = llm.get_llm()
    if client.fake or client.options["num_gpu"] != 0:
        raise RuntimeError("Warm-up requires the real CPU-only LLM")
    if not llm.reachable():
        raise RuntimeError("Ollama is not reachable. Start it with: ollama serve")
    print(f"Synthetic demo only; model={client.model}; CPU-only; 12 items", flush=True)
    results = []
    for pass_number in (1, 2):
        current = []
        for row in rows:
            if base_url:
                seconds, final, cache = run_http_item(row, base_url)
            else:
                seconds, final, stats = run_item(row)
                cache = ("hit" if all(call.cached for call in stats) else "miss") if stats else "bypass"
            print(f"pass {pass_number} {row['ref']}: {seconds:.6f}s cache={cache}", flush=True)
            current.append((seconds, final, cache))
        results.append(current)
    print("\n| item | first run seconds | second run seconds | kind | cited_ratio | cache |")
    print("| --- | ---: | ---: | --- | ---: | --- |")
    failures = []
    for row, first, second in zip(rows, *results):
        seconds, final, cache = second
        print(f"| {row['ref']} | {first[0]:.6f} | {seconds:.6f} | "
              f"{final.get('kind', '-')} | {final.get('cited_ratio', '-')} | {cache} |")
        checks = [("repeat", second)] + ([("first HTTP pass", first)] if base_url else [])
        for label, (elapsed, _, state) in checks:
            if state not in CACHED:
                failures.append(f"{row['ref']} {label}: not cached (cache={state})")
            elif elapsed >= REPEAT_BUDGET_SECONDS:
                failures.append(
                    f"{row['ref']} {label}: cached but {elapsed:.6f}s, over the "
                    f"{REPEAT_BUDGET_SECONDS:g}s budget"
                )
    print("bypass = deterministic clarify/not_covered: no LLM call or cache entry.")
    print("The budget covers cached responses only; fresh CPU generation takes minutes.")
    if failures:
        raise AssertionError("Repeat acceptance failed: " + "; ".join(failures))
    print(f"PASS: 10 real LLM cache hits + 2 deterministic bypasses, every cached "
          f"response under {REPEAT_BUDGET_SECONDS:g}s.")


if __name__ == "__main__":
    if sys.argv[1:] == ["--select"]:
        select_demo()
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("--base-url", help="Check the running demo over HTTP")
        args = parser.parse_args()
        if args.base_url and args.base_url.rstrip("/") not in {
                "http://localhost:8000", "http://127.0.0.1:8000"}:
            parser.error("--base-url must be the local demo on port 8000")
        main(args.base_url.rstrip("/") if args.base_url else None)
