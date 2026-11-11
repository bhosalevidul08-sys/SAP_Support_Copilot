"""Refresh README KPIs from local synthetic smoke-test metrics."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def cell(value: Any) -> str:
    """Escape one Markdown cell, labeling missing measurements explicitly."""
    if value is None:
        return "awaiting SME grades"
    return str(value).replace("|", "\\|").replace("\n", " ").replace("\r", " ")


def render(metrics: dict[str, Any]) -> str:
    """Render published KPIs while suppressing ungraded SME proxy values."""
    lines = ["| KPI | value | target | pass | n | source |",
             "| --- | --- | --- | --- | --- | --- |"]
    sheets = metrics.get("grade_import", {}).get("sheets", {})
    for entry in metrics["kpis"]:
        item = dict(entry)
        section = {"kpi3": "retrieval", "kpi4": "resolution",
                   "kpi5": "kb", "kpi6": "chatbot"}.get(item["id"])
        if section and not sheets.get(section, {}).get("n_graded", 0):
            item.update(value=None, **{"pass": None}, n=0)
        values = [item["name"],
                  None if item["value"] is None else f'{item["value"]:.1%}',
                  None if item["target"] is None else f'{item["target"]:.1%}',
                  None if item["pass"] is None else ("yes" if item["pass"] else "no"),
                  item.get("n"), item.get("source")]
        lines.append("| " + " | ".join(cell(v) for v in values) + " |")
    decision = metrics["go_no_go"]
    verdict = {True: "GO", False: "NO-GO", None: "awaiting SME grades"}[decision["pass"]]
    lines.extend(["", f'Go/no-go: **{verdict}**; {cell(decision.get("met_count"))} of 6 met. '
                  f'Rule: {cell(decision["rule"])}.'])
    return "\n".join(lines)


def main() -> None:
    """Replace one marker block, retaining all surrounding README bytes."""
    root = Path(__file__).resolve().parents[1]
    metrics = json.loads((root / "backend/eval/results/metrics.json").read_text("utf-8"))
    path = root / "README.md"
    original = path.read_bytes()
    start, end = b"<!-- KPI:START -->", b"<!-- KPI:END -->"
    if original.count(start) != 1 or original.count(end) != 1:
        raise ValueError("README must contain exactly one KPI marker pair")
    before, remaining = original.split(start)
    if end not in remaining:
        raise ValueError("KPI:END must follow KPI:START")
    _, after = remaining.split(end)
    newline = b"\r\n" if b"\r\n" in original else b"\n"
    block = render(metrics).encode("utf-8").replace(b"\n", newline)
    path.write_bytes(before + start + newline + block + newline + end + after)
    print("Updated README.md from backend/eval/results/metrics.json")


if __name__ == "__main__":
    main()
