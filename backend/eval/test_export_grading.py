"""Exporter acceptance tests, kept inside the T2-authorized eval directory."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pandas as pd
import pytest

from eval import common, export_grading as exporter


def authored_frame() -> pd.DataFrame:
    """Make a small, wholly authored corpus with fifteen modules and split labels."""
    return pd.DataFrame([
        {"incident_id": f"{source}-{module}-{index}-{split}", "source": source,
         "module": f"M{module:02}", "split": split, "description": "Authored problem",
         "short_description": "", "likely_root_cause": "Authored cause",
         "resolution": "Authored resolution"}
        for source in ("TRN-1500", "SYN-300") for module in range(15)
        for index in range(3) for split in ("train", "test")
    ])


def test_selection_is_repeatable_test_only_and_diverse() -> None:
    chosen = exporter.select_resolutions(authored_frame())
    pd.testing.assert_frame_equal(chosen, exporter.select_resolutions(authored_frame()))
    assert len(chosen) == chosen["incident_id"].nunique() == 40
    assert set(chosen["split"]) == {"test"}
    assert chosen.query("source == 'TRN-1500'").groupby("module").size().tolist() == [2] * 15
    assert chosen.query("source == 'SYN-300'")["module"].nunique() == 10


def test_protects_grades_notes_and_graded_new_copies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(common, "GRADING_DIR", tmp_path)
    blank = pd.DataFrame([{"id": "AUTH", "grade": "", "notes": ""}])
    original = tmp_path / "probe.csv"
    original.write_text("id,grade,notes\nAUTH,NA,\n", encoding="utf-8")
    first = tmp_path / "probe_new.csv"
    first.write_text("id,grade,notes\nAUTH,,Human note\n", encoding="utf-8")
    before = {path: path.read_bytes() for path in (original, first)}
    path, diverted = common.write_grading_sheet(blank, "probe.csv", ("grade", "notes"))
    assert diverted and path.name == "probe_new_2.csv"
    assert all(path.read_bytes() == data for path, data in before.items())
    # A wholly ungraded replacement can be refreshed without touching human work.
    assert common.write_grading_sheet(blank, "probe.csv", ("grade", "notes"))[0] == path


def test_unreadable_sheet_is_preserved(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(common, "GRADING_DIR", tmp_path)
    target = tmp_path / "bad.csv"
    target.write_bytes(b"\xffunreadable human file")
    path, diverted = common.write_grading_sheet(pd.DataFrame([{"grade": ""}]),
                                                "bad.csv", ("grade",))
    assert diverted and path.name == "bad_new.csv"
    assert target.read_bytes() == b"\xffunreadable human file"


def test_resolutions_use_training_evidence_and_keep_citation_ids(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(exporter, "get_llm", lambda: SimpleNamespace(fake=False))

    def resolve(text: str, *, train_only: bool, use_cache: bool) -> dict[str, Any]:
        assert text == "Authored problem" and train_only and use_cache
        return {"type": "final", "context": {"similar": [{"id": "OTHER", "split": "train"}]},
                "summary": "Authored summary", "steps": [{"text": "Check approval.",
                    "citations": [{"type": "SOP", "id": "SOP-AUTH-01", "step": 2},
                                  {"type": "INC", "id": "OTHER", "step": None}]}],
                "cited_ratio": 1.0, "stripped_count": 0, "cached": True, "total_seconds": 0.1}

    monkeypatch.setattr(exporter.rag, "resolve", resolve)
    frame = exporter.resolution_sheet(authored_frame().query("split == 'test'").head(1))
    assert frame.iloc[0]["model_steps"] == (
        "1. Check approval. [SOP:SOP-AUTH-01#2] [INC:OTHER]"
    )
    assert frame.iloc[0]["grade_1_5"] == frame.iloc[0]["notes"] == ""


def test_export_rejects_fake_resolutions(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(exporter, "get_llm", lambda: SimpleNamespace(fake=True))
    with pytest.raises(RuntimeError, match="LLM_FAKE=0"):
        exporter.resolution_sheet(authored_frame().head(1))


def test_existing_retrieval_is_retained_byte_for_byte(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(common, "GRADING_DIR", tmp_path)
    path = tmp_path / "retrieval_50.csv"
    path.write_text("incident_id,sme_hit,notes\nAUTH,Y,Human note\n", encoding="utf-8")
    before = path.read_bytes()
    assert exporter.ensure_retrieval(pd.DataFrame()) == path
    assert path.read_bytes() == before


def test_chatbot_join_keeps_source_answers_and_blank_grades(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "source.csv"
    references = pd.DataFrame([{"question_id": f"AUTH-{i}", "question_type": "controls",
                                "question": "Authored question", "expected_answer": "Reference"}
                               for i in range(33)])
    references.to_csv(source, index=False)
    answers = references.drop(columns="expected_answer").assign(
        answer="Model text", kind="answer", keyword_pass="False")
    answers.to_csv(tmp_path / "chatbot_heldout_v2_answers.csv", index=False)
    monkeypatch.setattr(common, "RESULTS_DIR", tmp_path)
    from eval import eval_chatbot
    monkeypatch.setattr(eval_chatbot, "get_settings", lambda: SimpleNamespace(
        chatbot_test_csv=tmp_path / "unused.csv", chatbot_heldout_csv=source))
    sheet = exporter.chatbot_sheet()
    assert len(sheet) == 33
    assert set(sheet["expected_answer"]) == {"Reference"}
    assert set(sheet["model_answer"]) == {"Model text"}
    assert set(sheet["sme_grade"]) == set(sheet["notes"]) == {""}
    answers.loc[0, "question"] = "Stale question"
    answers.to_csv(tmp_path / "chatbot_heldout_v2_answers.csv", index=False)
    with pytest.raises(ValueError, match="differs"):
        exporter.chatbot_sheet()


def test_kb_sheet_keeps_a_row_for_a_draft_the_safety_scan_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Twenty incidents in, twenty rows out: a rejected draft is an outcome to judge."""
    import sqlite3

    frame = authored_frame()
    ids = list(frame["incident_id"][:20])
    db_path = tmp_path / "app.db"
    with sqlite3.connect(db_path) as db:
        db.execute("CREATE TABLE kb_articles (id INTEGER PRIMARY KEY, incident_id TEXT, "
                   "content_md TEXT, prompt_version TEXT)")
        db.execute("INSERT INTO kb_articles (incident_id, content_md, prompt_version) "
                   "VALUES (?, 'old draft', 'kb-v1')", (ids[0],))
        for incident_id in ids[1:]:
            db.execute("INSERT INTO kb_articles (incident_id, content_md, prompt_version) "
                       "VALUES (?, 'current draft', 'kb-v3')", (incident_id,))
    monkeypatch.setattr(exporter, "get_settings", lambda: SimpleNamespace(db_path=db_path))
    monkeypatch.setattr(common, "read_metrics", lambda: {"kb_batch": {
        "selected_ids": ids, "prompt_version": "kb-v3", "safety_rejected": [ids[0]]}})
    sheet = exporter.kb_sheet(frame, "kb-v3")
    assert list(sheet["incident_id"]) == ids
    rejected = sheet.iloc[0]
    assert rejected["draft_markdown"] == "" and "safety scan" in rejected["draft_status"]
    assert set(sheet["draft_markdown"][1:]) == {"current draft"}
    # A draft missing for any other reason is an error, not a silent gap.
    monkeypatch.setattr(common, "read_metrics", lambda: {"kb_batch": {
        "selected_ids": ids, "prompt_version": "kb-v3", "safety_rejected": []}})
    with pytest.raises(ValueError, match="missing"):
        exporter.kb_sheet(frame, "kb-v3")
