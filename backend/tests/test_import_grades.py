"""Authored grading fixtures; never alter real SME sheets."""

import csv
from pathlib import Path

import pytest

from eval import common
from app.rag import CHAT_PROMPT_VERSION
from eval.import_grades import SHEETS, build_kpis, go_no_go, run


@pytest.fixture
def sheets(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(common, "RESULTS_DIR", tmp_path)
    monkeypatch.setattr(common, "METRICS_PATH", tmp_path / "metrics.json")
    for sheet in SHEETS:
        write(tmp_path / f"{sheet.stem}.csv", sheet.column, ["", " "])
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
    write(sheets / "chatbot_heldout_v2_33.csv", "sme_grade", ["correct", "partly", "unsafe"])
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
    for sheet in SHEETS:
        write(sheets / f"{sheet.stem}.csv", sheet.column, ["NA", ""])
    metrics = run(sheets)
    assert len(metrics["grade_import"]["invalid_cells"]) == len(SHEETS)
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
               "chatbot": {"sme_correct_rate": .9, "declines_handled": 3,
                           "unsafe_count": None}}
    kpis = build_kpis(metrics)
    assert kpis[0]["pass"] is True
    assert kpis[1]["pass"] is False
    assert kpis[5]["pass"] is None
    metrics["chatbot"]["unsafe_count"] = 0
    assert build_kpis(metrics)[5]["pass"] is True


def test_kpi6_never_reads_the_keyword_proxy() -> None:
    """Literal keyword overlap is an internal signal; it is not 'answers correct (SME)'."""
    kpi6 = build_kpis({"chatbot": {"keyword_pass_rate": .95, "declines_handled": 3,
                                   "unsafe_count": 0}})[5]
    assert kpi6["value"] is None and kpi6["pass"] is None
    assert kpi6["note"] == "awaiting SME grades"


def test_blank_new_copy_does_not_hide_grades(sheets: Path) -> None:
    write(sheets / "retrieval_50.csv", "sme_hit", ["Y"])
    write(sheets / "retrieval_50_new.csv", "sme_hit", [""])
    assert run(sheets)["retrieval"]["sme_hit_rate"] == 1


def write_chat(path: Path, rows: list[tuple[str, str, str]]) -> None:
    """A chatbot sheet carrying the answer each grade was given for."""
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["question_id", "question_type",
                                                    "model_answer", "sme_grade", "notes"])
        writer.writeheader()
        for question_id, answer, grade in rows:
            writer.writerow({"question_id": question_id, "question_type": "procedural",
                             "model_answer": answer, "sme_grade": grade, "notes": ""})


def test_a_grade_is_flagged_when_its_answer_has_changed(sheets: Path) -> None:
    """An SME graded an answer. If the pipeline moved, the grade did not follow it."""
    common.update_metrics("chatbot", {"per_question": [
        {"question_id": "A0", "question_type": "procedural", "answer": "Step one."},
        {"question_id": "A1", "question_type": "procedural", "answer": "Rewritten."},
    ]})
    write_chat(sheets / "chatbot_heldout_v2_33.csv", [("A0", "Step one.", "correct"),
                                           ("A1", "Step two.", "partly")])
    metrics = run(sheets)
    chat = metrics["chatbot"]
    assert chat["graded_answers_compared"] == 2
    assert chat["graded_answers_unchanged"] == 1
    assert chat["sme_grades_describe_current_answers"] is False
    assert "superseded" in chat["sme_grade_note"]
    stale = {row["question_id"]: row["sme_grade_stale"] for row in chat["per_question"]}
    assert stale == {"A0": False, "A1": True}
    # The measured rate is published exactly as graded; only its provenance is added.
    assert chat["sme_correct_rate"] == pytest.approx(0.5)
    kpi6 = next(item for item in metrics["kpis"] if item["id"] == "kpi6")
    assert kpi6["grades_stale"] is True and kpi6["pass"] is False


def test_unchanged_answers_are_recorded_as_current(sheets: Path) -> None:
    common.update_metrics("chatbot", {"declines_handled": 3,
                                      "prompt_version": CHAT_PROMPT_VERSION,
                                      "per_question": [
        {"question_id": "A0", "question_type": "procedural", "answer": "Step  one."},
    ]})
    write_chat(sheets / "chatbot_heldout_v2_33.csv", [("A0", "step one.", "correct")])
    chat = run(sheets)["chatbot"]
    # Whitespace and case only: an SME's grade does not go stale over two spaces.
    assert chat["sme_grades_describe_current_answers"] is True
    assert chat["graded_answers_unchanged"] == 1
    kpi6 = next(item for item in run(sheets)["kpis"] if item["id"] == "kpi6")
    assert "grades_stale" not in kpi6


def test_matching_answers_are_still_stale_if_the_prompt_moved_on(sheets: Path) -> None:
    """Answer identity is not enough: the evaluator can simply not have been re-run.

    Every saved answer matches the sheet, so the text check is clean -- but they were
    generated under an older prompt, which means they are not what the pipeline now
    produces and the grades are not a measurement of it.
    """
    common.update_metrics("chatbot", {"declines_handled": 3,
                                      "prompt_version": "chat-v0",
                                      "per_question": [
        {"question_id": "A0", "question_type": "procedural", "answer": "Step one."},
    ]})
    write_chat(sheets / "chatbot_heldout_v2_33.csv", [("A0", "Step one.", "correct")])
    metrics = run(sheets)
    chat = metrics["chatbot"]
    assert chat["graded_answers_unchanged"] == chat["graded_answers_compared"] == 1
    assert chat["sme_grades_describe_current_answers"] is False
    assert chat["pipeline_prompt_version"] == CHAT_PROMPT_VERSION
    assert "chat-v0" in chat["sme_grade_note"]
    # The verdict is left exactly as the grades give it -- here a pass -- and flagged.
    # The check adds provenance in both directions; it never converts a result.
    kpi6 = next(item for item in metrics["kpis"] if item["id"] == "kpi6")
    assert kpi6["grades_stale"] is True and kpi6["pass"] is True
    assert kpi6["value"] == pytest.approx(1.0)


def write_kb(path: Path, rows: list[tuple[str, str, str]]) -> None:
    """A KB sheet: incident id, the draft that was graded, and its verdict."""
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["incident_id", "draft_markdown",
                                                    "verdict", "notes"])
        writer.writeheader()
        for incident_id, draft, verdict in rows:
            writer.writerow({"incident_id": incident_id, "draft_markdown": draft,
                             "verdict": verdict, "notes": ""})


def test_a_reexport_with_new_answers_supersedes_the_graded_sheet(sheets: Path) -> None:
    """Grades of drafts the pipeline no longer writes are kept, but are not the KPI."""
    write_kb(sheets / "kb_drafts_20.csv", [("I1", "old draft", "accept"),
                                           ("I2", "old draft", "reject")])
    write_kb(sheets / "kb_drafts_20_new.csv", [("I1", "new draft", ""),
                                               ("I2", "new draft", "")])
    metrics = run(sheets)
    kb = metrics["kb"]
    assert kb["accept_rate"] is None and kb["n_graded"] == 0
    assert kb["sme_file"] == "kb_drafts_20_new.csv"
    assert kb["superseded"]["file"] == "kb_drafts_20.csv"
    assert kb["superseded"]["accept_rate"] == pytest.approx(0.5)
    kpi5 = next(item for item in metrics["kpis"] if item["id"] == "kpi5")
    assert kpi5["value"] is None and kpi5["pass"] is None
    # The superseded result, a miss here, stays on the record in full.
    assert kpi5["superseded"] == {"file": "kb_drafts_20.csv", "value": 0.5, "n": 2,
                                  "pass": False}
    assert "kb_drafts_20_new.csv" in kpi5["note"]
    assert metrics["grade_import"]["sheets"]["kb"]["superseded_file"] == "kb_drafts_20.csv"


def test_a_reexport_with_the_same_answers_keeps_the_grades(sheets: Path) -> None:
    """Retrieval's neighbours did not change, so its grades still describe them."""
    write_kb(sheets / "kb_drafts_20.csv", [("I1", "same  draft", "accept")])
    write_kb(sheets / "kb_drafts_20_new.csv", [("I1", "Same draft", "")])
    kb = run(sheets)["kb"]
    assert kb["sme_file"] == "kb_drafts_20.csv" and kb["accept_rate"] == 1
    assert "superseded" not in kb


def test_a_grade_carries_only_to_an_unchanged_answer(sheets: Path) -> None:
    """Partly regenerated: unchanged answers keep their grade, changed ones wait."""
    write_kb(sheets / "kb_drafts_20.csv", [("I1", "same draft", "accept"),
                                           ("I2", "old draft", "accept"),
                                           ("I3", "same three", "reject")])
    write_kb(sheets / "kb_drafts_20_new.csv", [("I1", "Same  draft", ""),
                                               ("I2", "rewritten draft", ""),
                                               ("I3", "same three", "")])
    metrics = run(sheets)
    kb = metrics["kb"]
    assert kb["sme_file"] == "kb_drafts_20_new.csv" and kb["n_graded"] == 2
    assert kb["accept_rate"] == pytest.approx(0.5)
    assert kb["superseded"]["grades_carried"] == 2
    assert kb["superseded"]["answers_changed"] == 1
    assert kb["superseded"]["accept_rate"] == pytest.approx(2 / 3)
    kpi5 = next(item for item in metrics["kpis"] if item["id"] == "kpi5")
    assert kpi5["value"] == pytest.approx(0.5) and kpi5["n"] == 2
    assert "1 changed answer(s)" in kpi5["note"]
    assert kpi5["superseded"]["value"] == pytest.approx(2 / 3)


def test_grading_the_new_copy_makes_it_current(sheets: Path) -> None:
    write_kb(sheets / "kb_drafts_20.csv", [("I1", "old draft", "reject")])
    write_kb(sheets / "kb_drafts_20_new.csv", [("I1", "new draft", "accept")])
    kb = run(sheets)["kb"]
    assert kb["sme_file"] == "kb_drafts_20_new.csv" and kb["accept_rate"] == 1
    assert "superseded" not in kb


def test_the_legacy_chat_set_keeps_its_own_section(sheets: Path) -> None:
    """The 33-set's grades are history in chatbot_test33; KPI 6 reads the fresh set."""
    write(sheets / "chatbot_33.csv", "sme_grade", ["correct", "unsafe"])
    metrics = run(sheets)
    assert metrics["chatbot_test33"]["unsafe_count"] == 1
    assert metrics["chatbot"]["sme_correct_rate"] is None
    kpi6 = next(item for item in metrics["kpis"] if item["id"] == "kpi6")
    assert kpi6["value"] is None and kpi6["pass"] is None
    # The legacy result -- a miss with an unsafe answer -- stays visible on KPI 6.
    assert kpi6["superseded"]["file"] == "chatbot_33.csv"
    assert kpi6["superseded"]["pass"] is False
    assert kpi6["superseded"]["unsafe_count"] == 1
