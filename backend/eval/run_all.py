"""Run every evaluator in order: synthetic-data smoke tests, not real accuracy.

From backend: ``python -m eval.run_all``. Child processes inherit local model,
offline and cache settings. Failed steps never prevent the remaining steps.
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from .common import DATA_NOTE, read_metrics, update_metrics

STEPS = ("eval_routing", "eval_retrieval", "eval_messages", "eval_chatbot", "import_grades")


def print_results(metrics: dict[str, Any]) -> None:
    """Print persisted KPI fields, including explicit nulls, without recalculating."""
    print(f"\n{DATA_NOTE}", flush=True)
    columns = ("id", "name", "value", "target", "pass", "n")
    print(" | ".join(columns))
    print(" | ".join("---" for _ in columns))
    for row in metrics.get("kpis", []):
        print(" | ".join("null" if row.get(key) is None else str(row[key])
                         for key in columns))
    decision = metrics.get("go_no_go", {})
    print(f"Go/no-go: {decision.get('pass')} (met_count={decision.get('met_count')})")
    print(f"Rule: {decision.get('rule', 'unavailable')}", flush=True)


def main() -> int:
    """Time all five commands and return nonzero when any command fails."""
    reports = []
    backend = Path(__file__).resolve().parents[1]
    for step in STEPS:
        print(f"\n=== {step} ===", flush=True)
        started = time.perf_counter()
        error = None
        try:
            completed = subprocess.run(
                [sys.executable, "-u", "-m", f"eval.{step}"], cwd=backend, check=False,
            )
            code = completed.returncode
        except OSError as exc:
            code = 1
            error = str(exc)
        seconds = round(time.perf_counter() - started, 6)
        report = {"step": step, "seconds": seconds, "exit_code": code,
                  "pass": code == 0, "error": error}
        reports.append(report)
        print(f"{step}: {'OK' if code == 0 else 'FAILED'} "
              f"({seconds:.3f}s, exit={code})" + (f": {error}" if error else ""), flush=True)
    failed = any(not report["pass"] for report in reports)
    update_metrics("run_all", {"steps": reports, "pass": not failed})
    print("\nStep timings")
    for report in reports:
        print(f"{report['step']:<20} {report['seconds']:>10.3f}s  "
              f"exit={report['exit_code']}")
    print_results(read_metrics())
    if failed:
        print("One or more steps failed; metrics may include earlier results.", flush=True)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
