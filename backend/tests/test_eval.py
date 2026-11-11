"""The evaluation plumbing: metrics merging, stratified sampling, grade protection.

These matter because the dashboard and README read ``metrics.json`` and nothing else,
and because an SME's hand-filled grading sheet must survive a rerun.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from eval import common
from eval.common import DATA_NOTE


@pytest.fixture
def isolated_results(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point the metrics and grading paths at a temporary directory."""
    results = tmp_path / "results"
    grading = tmp_path / "grading"
    results.mkdir()
    grading.mkdir()
    monkeypatch.setattr(common, "RESULTS_DIR", results)
    monkeypatch.setattr(common, "GRADING_DIR", grading)
    monkeypatch.setattr(common, "METRICS_PATH", results / "metrics.json")
    return tmp_path


def test_update_metrics_replaces_one_section_and_keeps_the_others(
    isolated_results: Path,
) -> None:
    common.update_metrics("routing", {"accuracy": 0.8})
    common.update_metrics("retrieval", {"mean_top1_score": 0.63})
    merged = common.update_metrics("routing", {"accuracy": 0.9})

    assert merged["routing"]["accuracy"] == 0.9
    assert merged["retrieval"]["mean_top1_score"] == 0.63, "another section was clobbered"
    assert "accuracy" not in merged["retrieval"]
    on_disk = json.loads(common.METRICS_PATH.read_text(encoding="utf-8"))
    assert on_disk == merged


def test_update_metrics_stamps_time_and_the_synthetic_data_note(
    isolated_results: Path,
) -> None:
    merged = common.update_metrics("retrieval", {"sme_hit_rate": None})
    assert merged["data_note"] == DATA_NOTE
    assert merged["retrieval"]["generated_at"].endswith("+00:00")
    assert merged["retrieval"]["sme_hit_rate"] is None


def test_update_metrics_leaves_no_temporary_files(isolated_results: Path) -> None:
    common.update_metrics("retrieval", {"x": 1})
    leftovers = list(common.RESULTS_DIR.glob("*.tmp*"))
    assert leftovers == []


def test_split_helpers(unified: pd.DataFrame) -> None:
    assert len(common.train_rows(unified)) == 1410
    assert len(common.test_rows(unified, source="TRN-1500")) == 150
    assert len(common.test_rows(unified, source="SYN-300")) == 45
    assert set(common.test_rows(unified)["split"]) == {"test"}
    with pytest.raises(ValueError, match="unknown split"):
        common.split_rows(unified, "holdout")


def test_stratified_sample_spreads_across_modules(unified: pd.DataFrame) -> None:
    rows = common.test_rows(unified, source="TRN-1500")
    sample = common.stratified_sample(rows, 50, by="module")
    assert len(sample) == 50
    counts = sample["module"].value_counts()
    assert len(counts) == 15, "every module must be represented"
    assert counts.max() - counts.min() <= 1, "the spread must be as even as the data allows"
    # Deterministic for a given seed, so a rerun does not reshuffle the SME's sheet.
    assert list(sample["incident_id"]) == list(
        common.stratified_sample(rows, 50, by="module")["incident_id"]
    )


def test_stratified_sample_handles_n_larger_than_the_frame(unified: pd.DataFrame) -> None:
    rows = common.test_rows(unified, source="SYN-300")
    assert len(common.stratified_sample(rows, 10_000)) == len(rows)


def test_grading_sheet_is_not_overwritten_once_graded(isolated_results: Path) -> None:
    sheet = pd.DataFrame(
        {"incident_id": ["A", "B"], "sme_hit": ["", ""], "notes": ["", ""]}
    )
    path, diverted = common.write_grading_sheet(sheet, "probe.csv", ("sme_hit", "notes"))
    assert path.name == "probe.csv"
    assert diverted is False

    # An ungraded sheet may be replaced in place ...
    path, diverted = common.write_grading_sheet(sheet, "probe.csv", ("sme_hit", "notes"))
    assert path.name == "probe.csv"
    assert diverted is False

    # ... but once an SME has filled anything in, the rerun must step aside.
    graded = sheet.copy()
    graded.loc[0, "sme_hit"] = "Y"
    graded.to_csv(path, index=False, encoding="utf-8-sig")

    path, diverted = common.write_grading_sheet(sheet, "probe.csv", ("sme_hit", "notes"))
    assert diverted is True
    assert path.name == "probe_new.csv"
    preserved = pd.read_csv(common.GRADING_DIR / "probe.csv", encoding="utf-8-sig")
    assert preserved.loc[0, "sme_hit"] == "Y"


def test_a_plain_message_eval_keeps_the_sweep_that_sweep_mode_recorded(
    isolated_results: Path,
) -> None:
    """``eval.run_all`` must not delete the linking sweep it does not recompute.

    ``update_metrics`` replaces a whole section, so a plain run building a section
    without ``sweep`` would silently drop the provenance of ``link_title_weight``.
    """
    from eval import eval_messages

    common.update_metrics("messages", {"test": {"n": 45}, "sweep": [{"accuracy": 0.8353}]})
    eval_messages.run(with_sweep=False)

    messages = common.read_metrics()["messages"]
    assert messages["sweep"] == [{"accuracy": 0.8353}], "the sweep was clobbered"
    assert messages["test"]["n"] == 45, "the section was not rescored"


def test_retrieval_metrics_section_is_present_and_honest() -> None:
    """The committed metrics file must carry the synthetic-data caveat."""
    metrics = common.read_metrics()
    assert metrics["data_note"] == DATA_NOTE
    retrieval = metrics["retrieval"]
    assert retrieval["n_queries"] == 150
    assert retrieval["train_only"] is True
    graded = metrics.get("grade_import", {}).get("sheets", {}).get("retrieval", {})
    if graded.get("n_graded", 0):
        assert 0 <= retrieval["sme_hit_rate"] <= 1
        assert retrieval["sme_sheet_rows"] == graded["n_graded"]
    else:
        assert retrieval["sme_hit_rate"] is None, "ungraded results must stay unknown"
    assert set(retrieval["root_cause_hit_rate"]) == {"0.5", "0.6", "0.7"}
