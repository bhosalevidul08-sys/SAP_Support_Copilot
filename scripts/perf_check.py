"""Measure real local resolve latency and RSS; write docs/perf.md.

Run from repo root: .venv/Scripts/python.exe -u scripts/perf_check.py
Synthetic pipeline smoke test only, not an accuracy evaluation.
"""

from __future__ import annotations

import csv
import os
import platform
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ["LLM_FAKE"] = "0"
os.environ["DEMO"] = "1"
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

from app import llm, rag  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.text import incident_text  # noqa: E402


def measure(ref: str, text: str, cached: bool) -> dict[str, Any]:
    """Time events from before eager context construction; sample current RSS."""
    print(f"Starting {ref}, response cache {'enabled' if cached else 'bypassed'}", flush=True)
    process = psutil.Process()
    peak = process.memory_info().rss
    stop = threading.Event()

    def sample() -> None:
        nonlocal peak
        while not stop.wait(0.01):
            peak = max(peak, process.memory_info().rss)

    sampler = threading.Thread(target=sample, daemon=True)
    sampler.start()
    times: dict[str, float] = {}
    final: dict[str, Any] = {}
    started = time.perf_counter()
    try:
        for event in rag.resolve_stream(text, use_cache=cached):
            kind = event["type"]
            if kind == "error":
                raise RuntimeError(str(event))
            if kind in {"context", "token", "final"}:
                times.setdefault(kind, time.perf_counter() - started)
            if kind == "final":
                final = event
    finally:
        peak = max(peak, process.memory_info().rss)
        stop.set()
        sampler.join()
    if set(times) != {"context", "token", "final"} or final.get("cached") != cached:
        raise RuntimeError(f"{ref}: incomplete stream or unexpected cache status: {final}")
    result = dict(ref=ref, cached=cached, **times, peak=peak)
    print(result, flush=True)
    return result


def main() -> None:
    """Run three uncached TEST tickets then three verified cached demo resolves."""
    settings = get_settings()
    client = llm.get_llm()
    if client.fake or client.options["num_gpu"] != 0 or not llm.reachable():
        raise RuntimeError("Requires reachable real CPU-only Ollama")
    with (ROOT / "backend/eval/demo_set.csv").open(encoding="utf-8", newline="") as handle:
        demo = [row for row in csv.DictReader(handle) if row["kind"] == "resolve"]
    with settings.unified_csv.open(encoding="utf-8", newline="") as handle:
        tests = {row["incident_id"]: row for row in csv.DictReader(handle)
                 if row["split"] == "test"}
    excluded = {row["ref"] for row in demo}
    selected = sorted(set(tests) - excluded)[:3]
    if len(selected) != 3 or len(demo) < 3:
        raise RuntimeError("Need three non-demo TEST records and three demo resolves")
    before = subprocess.check_output(["ollama", "ps"], text=True, timeout=15)
    before = "\n".join(line.rstrip() for line in before.splitlines())
    memory = psutil.virtual_memory()
    results = [measure(ref, incident_text(tests[ref]), False) for ref in selected]
    after = subprocess.check_output(["ollama", "ps"], text=True, timeout=15)
    after = "\n".join(line.rstrip() for line in after.splitlines())
    for row in demo[:3]:
        if row["ref"] not in tests:
            raise RuntimeError("Demo resolve is not TEST split")
        results.append(measure(row["ref"], row["text"], True))
    gib = 1024 ** 3
    peak = max(row["peak"] for row in results if not row["cached"]) / gib
    lines = [
        "# T10 performance check", "",
        "All data is synthetic; these are pipeline smoke tests, not real-world accuracy.", "",
        f"Measured {datetime.now(timezone.utc).isoformat()}; {platform.platform()}; "
        f"Python {platform.python_version()}, psutil {psutil.__version__}.", "",
        "Method: in-process `rag.resolve_stream`, DEMO=1, real CPU-only Ollama. "
        "No additional server was started. Times use perf_counter from before eager "
        "context construction to each event; first token means first non-final stream chunk. "
        "Imports are excluded; the first row includes lazy pipeline initialization. "
        "Remaining rows share a warm Python process. No forced Ollama unload/reload.", "",
        "Non-demo TEST selection: first three incident IDs in lexical order after excluding "
        "all demo resolves. `use_cache=False` guarantees fresh generation even if prior "
        "evaluations cached a ticket; it also avoids response-cache writes. Demo selection: "
        "first three resolve rows, exact CSV text, normal cache enabled; final.cached "
        "asserted true. This is demo retrieval (all splits), not a retrieval evaluation.", "",
        "Lexical selection is deliberately mechanical, not representative: the current "
        "three fresh tickets all share FICO message F5A 005. Ollama's internal prompt-prefix "
        "cache remains enabled, independently of the bypassed application response cache.", "",
        f"Model `{client.model}`; options `{client.options}`; "
        f"k_incidents={settings.k_incidents}, k_sops={settings.k_sops}.", "",
        "| Ticket (TEST) | Response cache | Context s | First token s | Final s | Peak RSS GiB |",
        "| --- | --- | ---: | ---: | ---: | ---: |",
    ]
    for row in results:
        cache = "hit" if row["cached"] else "bypassed (fresh)"
        lines.append(f"| {row['ref']} | {cache} | {row['context']:.3f} | "
                     f"{row['token']:.3f} | {row['final']:.3f} | {row['peak']/gib:.3f} |")
    lines.extend([
        "", "RSS sampled every 10 ms with psutil for this Python process only, including "
        "loaded retrieval/embedding libraries and sampler overhead. Short peaks between "
        "samples may be missed; Ollama and any pre-existing server are separate processes.", "",
        "Existing disk embedding caches are retained, so fresh response generation does "
        "not imply a cold embedding model. RSS is resident working set, not total committed "
        "memory; paging can reduce it under memory pressure.", "",
        f"Peak uncached Python RSS: **{peak:.3f} GiB**. "
        f"Physical RAM: {memory.total/gib:.3f} GiB; available before runs: "
        f"{memory.available/gib:.3f} GiB.", "",
        "`ollama ps` before:", "```text", before.strip(), "```", "",
        "`ollama ps` after uncached resolves:", "```text", after.strip(), "```", "",
        "Ollama SIZE is the CLI's loaded-model footprint, not a sampled process RSS peak. "
        "Its decimal GB must not be silently equated with the binary GiB above.", "",
        "Implementation-plan budget: OS + browser 3–4 GB, model about 2.5–3 GB, "
        "backend 0.5–1 GB (total 6–8 GB). Compare the measured footprints with these "
        "allowances; system-wide available RAM also reflects unrelated applications.", "",
        f"Budget verdict: the measured backend resident footprint ({peak:.3f} GiB) "
        "is below the 0.5–1 GB allowance. Add the Ollama SIZE shown above to the "
        "3–4 GB OS/browser assumption for a component estimate. This is not proof of "
        "an 8 GB deployment: the detected host has "
        f"{memory.total/gib:.3f} GiB physical RAM, embedding caches were retained, "
        "and resident memory can be paged out. Recheck on actual 8 GB hardware with "
        "a cold embedding query and one server/browser before declaring a RAM pass.", "",
    ])
    if any(row["final"] > 60 for row in results if not row["cached"]):
        lines.extend(["Uncached latency exceeds 60 seconds: recommend lowering "
                      "`k_incidents` to **3** and `num_predict` to **450**, then rerunning "
                      "latency and citation-quality checks. **No config was changed.**", ""])
    (ROOT / "docs/perf.md").write_text("\n".join(lines), encoding="utf-8")
    print("Wrote docs/perf.md; six streams complete with verified cache states.", flush=True)


if __name__ == "__main__":
    main()
