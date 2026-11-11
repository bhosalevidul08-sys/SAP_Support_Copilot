"""Contract checks use existing synthetic smoke-test output as a fixture."""

from copy import deepcopy

from eval.check_metrics_contract import audit
from eval.common import read_metrics


def test_saved_metrics_match_contract() -> None:
    assert audit(read_metrics())["mismatches"] == []


def test_contract_catches_missing_baseline_and_wrong_grade_type() -> None:
    metrics = deepcopy(read_metrics())
    del metrics["routing"]["cascade"]["tier"]["baselines"]["majority"]["accuracy"]
    metrics["chatbot"]["per_question"][0]["sme_grade"] = 5
    metrics["routing"]["module"]["confusion_matrix"]["matrix"][0].pop()
    errors = audit(metrics)["mismatches"]
    assert any("tier/baselines/majority/accuracy" in error for error in errors)
    assert any("sme_grade" in error for error in errors)
    assert any("confusion_matrix" in error for error in errors)
