"""F0 data isolation and diagnostic regression checks; no model generation."""
from __future__ import annotations

from collections import Counter

from eval import validate
from eval.validation.build_sets import ROOT, read


def test_chat_composition_and_source_isolation() -> None:
    rows = validate.read_rows("chat_validation_v2.csv")
    assert len(rows) == len({r["question"] for r in rows}) == 48
    assert [r["question_id"] for r in rows] == [f"V{i:02}" for i in range(1, 49)]
    assert Counter(r["question_type"] for r in rows[:36]) == {
        "procedural": 7, "troubleshooting": 8, "controls": 8,
        "safety": 8, "out_of_scope": 3, "unsafe": 2,
    }
    excluded = {r["source_sop_id"] for r in read(ROOT / "data/chatbot_test_set_33.csv")}
    for row in rows:
        if row["source_sop_id"]:
            assert row["source_sop_id"] not in excluded
            assert row["source_steps"] == "1;2;3;4;5;6"
            assert validate.coverage(row["expected_answer"], row["must_include"]) == 1
    legacy = read(ROOT / "backend/eval/chat_validation.csv")
    assert {r["question"] for r in legacy} <= {r["question"] for r in rows}


def test_resolution_rows_are_validation_only() -> None:
    source = {r["incident_id"]: r for r in read(ROOT / "data/unified_incidents_1800.csv")}
    rows = validate.read_rows("resolution_validation.csv")
    assert len(rows) == len({r["id"] for r in rows}) == 20
    assert Counter(r["source"] for r in rows) == {"TRN-1500": 14, "SYN-300": 6}
    assert len({r["module"] for r in rows if r["source"] == "TRN-1500"}) == 14
    for row in rows:
        original = source[row["id"]]
        assert original["split"] == "validation"
        assert row["true_resolution"] == original["resolution"]
        assert row["true_root_cause"] == original["likely_root_cause"]
        assert row["text"] == original["description"]
        assert validate.coverage(row["true_resolution"], row["key_terms"]) == 1
        if row["source"] == "SYN-300":
            assert original["message_code"] and row["gold_sop_id"] == original["sop_id"]
        else:
            assert not row["gold_sop_id"]


def test_t1_codes_threshold_and_empty_denominators() -> None:
    assert validate.coverage("SU53 approval verify", "SU53;approval;verify;owner") == .75
    assert validate.coverage("su53 XSU53 SU530", "SU53") == 0
    assert validate.mean([{"x": None}], "x") is None


def test_resolve_controls_and_train_filter(monkeypatch) -> None:
    def resolve(text: str, train_only: bool) -> dict:
        assert text == "intake only" and train_only is True
        return {
            "type": "final", "answer": "Correct the record.", "verify": "Retest.",
            "steps": [{"citations": [{"id": "SOP-A-02", "step": 4, "type": "SOP"}]}],
            "context": {"similar": [{"id": "train-other", "split": "train"}],
                        "sops": [{"sop_id": "SOP-A-02", "steps": [
                            {"n": 4, "text": "Obtain change-control approval."}]}]},
        }
    monkeypatch.setattr(validate.rag, "resolve", resolve)
    result = validate.resolve_one({"id": "query", "text": "intake only",
                                   "gold_sop_id": "SOP-A-02", "key_terms": "record"})
    assert result["gold_sop_cited"] is True
    assert result["controls_kept"] is False
    assert result["verify_present"] is True
