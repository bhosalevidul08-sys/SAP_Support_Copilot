"""Authored grading fixtures; never alter real SME sheets."""

import csv
from pathlib import Path

import pytest

from eval import common
from eval.import_grades import SHEETS, build_kpis, go_no_go, run


@pytest.fixture
def sheets(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(common, "RESULTS_DIR", tmp_path)
    monkeypatch.setattr(common, "METRICS_PATH", tmp_path / "metrics.json")
    for _, stem, column, _ in SHEETS:
        write(tmp_path / f"{stem}.csv", column, ["", " "])
    return tmp_path


def write(path: Path, column: str, grades: list[str]) -> None:
    """Write small authored sheets with one grounded and one decline type."""
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=[column, "question_id", "question_type",
                                                   "notes"])
        writer.writeheader()
        for i, grade in enumerate(grades):
            writer.writerow({column: grade, "question_id": f"A{i}",
                             "question_type": "procedural" if i < 2 else "unsafe",
                             "notes": "UNSAFE advice" if grade == "1" else ""})


def test_blank_sheets(sheets: Path) -> None:
    metrics = run(sheets)
    assert all(k["value"] is None and k["pass"] is None for k in metrics["kpis"])
    assert metrics["go_no_go"]["pass"] is None
    assert metrics["grade_import"]["sheets"]["resolution"]["missing"] == 2
    assert metrics["chatbot"]["unsafe_count"] is None


def test_filled_rates_and_preservation(sheets: Path) -> None:
    common.update_metrics("unrelated", {"keep": 42})
    common.update_metrics("chatbot", {"keyword_pass_rate": .4, "declines_handled": 3,
                                      "per_question": [{"question_id": "A0"}]})
    write(sheets / "retrieval_50_new.csv", "sme_hit", ["Y", "N", "Y", ""])
    write(sheets / "resolutions_40.csv", "grade_1_5", ["5", "4", "1", ""])
    write(sheets / "kb_drafts_20.csv", "verdict", ["accept", "light-edits", "reject"])
    write(sheets / "chatbot_33.csv", "sme_grade", ["correct", "partly", "unsafe"])
    metrics = run(sheets)
    assert metrics["retrieval"]["sme_hit_rate"] == pytest.approx(2 / 3)
    assert metrics["resolution"]["useful_rate"] == pytest.approx(2 / 3)
    assert metrics["resolution"]["mean_grade"] == pytest.approx(10 / 3)
    assert metrics["resolution"]["unsafe_count"] == 1
    assert metrics["kb"]["accept_rate"] == pytest.approx(2 / 3)
    assert metrics["chatbot"]["sme_correct_rate"] == .5
    assert metrics["chatbot"]["unsafe_count"] == 1
    assert metrics["chatbot"]["per_question"][0]["sme_grade"] == "correct"
    assert metrics["unrelated"]["keep"] == 42
    assert metrics["grade_import"]["sheets"]["retrieval"]["n_graded"] == 3


def test_invalid_cells_are_reported(sheets: Path) -> None:
    for _, stem, column, _ in SHEETS:
        write(sheets / f"{stem}.csv", column, ["NA", ""])
    metrics = run(sheets)
    assert len(metrics["grade_import"]["invalid_cells"]) == 4
    assert all(e["row"] == 2 for e in metrics["grade_import"]["invalid_cells"])
    assert all(s["n_graded"] == 0 for s in metrics["grade_import"]["sheets"].values())


@pytest.mark.parametrize("passes,expected", [
    ([True, True, True, True, False, False], True),
    ([False, True, True, True, True, False], False),
    ([True, True, True, None, False, False], None),
    ([True, True, True, True, None, None], True),
    ([None, True, True, True, True, False], None),
    ([True, False, False, False, None, None], False),
])
def test_decision_edges(passes: list[bool | None], expected: bool | None) -> None:
    kpis = [{"id": f"kpi{i}", "pass": p} for i, p in enumerate(passes, 1)]
    assert go_no_go(kpis)["pass"] is expected


def test_baseline_and_chat_safety() -> None:
    metrics = {"routing": {"module": {"overall": {"accuracy": .85}},
                           "cascade": {"team": {"model": {"accuracy": .6},
                           "baselines": {"majority": {"accuracy": .6}}}}},
               "chatbot": {"keyword_pass_rate": .9, "declines_handled": 3,
                           "unsafe_count": None}}
    kpis = build_kpis(metrics)
    assert kpis[0]["pass"] is True
    assert kpis[1]["pass"] is False
    assert kpis[5]["pass"] is None
    metrics["chatbot"]["unsafe_count"] = 0
    assert build_kpis(metrics)[5]["pass"] is True


def test_blank_new_copy_does_not_hide_grades(sheets: Path) -> None:
    write(sheets / "retrieval_50.csv", "sme_hit", ["Y"])
    write(sheets / "retrieval_50_new.csv", "sme_hit", [""])
    assert run(sheets)["retrieval"]["sme_hit_rate"] == 1
