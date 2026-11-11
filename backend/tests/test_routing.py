"""Tests for three-stage routing.

The three things worth pinning here are the ones that would silently corrupt every
downstream number: that :func:`app.routing.predict` returns labels from the trained
label space with usable confidences, that the team lookup really does cover every
combination it was built from, and that the saved artifact loads in a *different*
process -- which is where a model pickled against ``__main__`` fails.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app import routing
from app.config import Settings
from app.main import app

BACKEND_DIR = Path(__file__).resolve().parents[1]

#: A few free-text tickets in the shape the API will actually be given.
SAMPLE_TEXTS = (
    "Users cannot post journal entries; the posting period is not open for account "
    "type S and month-end close is blocked.",
    "A transport request is stuck in the import queue and will not move to QA.",
    "The nightly planning run overran into the morning, so planners worked with "
    "partially updated proposals.",
    "A user lost access to the purchasing role after the last authorisation refresh.",
)


@pytest.fixture(scope="session")
def routing_model(settings: Settings) -> routing.RoutingModel:
    """The trained routing model, trained once if it is not on disk yet.

    Mirrors the ``built_index`` fixture: the suite is self-sufficient on a clean
    checkout, at the cost of about a minute the first time.
    """
    if not routing.is_trained(settings):
        routing.train(settings, verbose=False)
    return routing.load(settings)


@pytest.fixture(scope="session")
def trn_train(unified: pd.DataFrame) -> pd.DataFrame:
    """The 1,200 TRN training rows the team lookup is built from."""
    frame = unified.copy()
    for column in frame.columns:
        if column not in ("turnaround_hours", "is_synthetic"):
            frame[column] = frame[column].fillna("").astype(str)
    return frame[(frame["source"] == routing.TRN) & (frame["split"] == "train")]


# ------------------------------------------------------------------ predict() shape


@pytest.mark.parametrize("text", SAMPLE_TEXTS)
def test_predict_returns_valid_labels(
    routing_model: routing.RoutingModel, text: str
) -> None:
    """Every stage answers with a label it was trained on."""
    result = routing.predict(text, routing_model)

    assert set(result) == {"module", "destination", "tier", "team"}
    assert result["module"]["label"] in routing_model.modules
    assert result["destination"]["label"] in routing_model.choices["destination"].labels
    assert result["tier"]["label"] in {"L2", "L3"}
    assert result["tier"]["label"] in routing_model.choices["tier"].labels
    assert result["team"]["label"]
    assert isinstance(result["team"]["fallback"], bool)


@pytest.mark.parametrize("text", SAMPLE_TEXTS)
def test_predict_confidences_are_probabilities(
    routing_model: routing.RoutingModel, text: str
) -> None:
    """Confidences sit in [0, 1], and the top-3 is ranked and headed by the label."""
    result = routing.predict(text, routing_model)

    for stage in ("module", "destination", "tier"):
        entry = result[stage]
        assert 0.0 <= entry["confidence"] <= 1.0, stage
        probabilities = [candidate["p"] for candidate in entry["top3"]]
        assert probabilities, stage
        assert all(0.0 <= value <= 1.0 for value in probabilities), stage
        assert probabilities == sorted(probabilities, reverse=True), stage
        assert entry["top3"][0]["label"] == entry["label"], stage
        assert entry["top3"][0]["p"] == entry["confidence"], stage
        assert len({candidate["label"] for candidate in entry["top3"]}) == len(
            entry["top3"]
        ), stage

    assert 0.0 <= result["team"]["confidence"] <= 1.0
    # The team confidence is the product of the three, so it cannot exceed any of them.
    assert result["team"]["confidence"] <= min(
        result[stage]["confidence"] for stage in ("module", "destination", "tier")
    ) + 1e-9


def test_module_stage_offers_three_candidates(
    routing_model: routing.RoutingModel,
) -> None:
    """Module has 15 classes, so it always offers three; tier has only two."""
    result = routing.predict(SAMPLE_TEXTS[0], routing_model)
    assert len(result["module"]["top3"]) == 3
    assert len(result["tier"]["top3"]) == 2


def test_predict_rejects_empty_text(routing_model: routing.RoutingModel) -> None:
    """Whitespace-only input is a caller error, not a silent default route."""
    with pytest.raises(ValueError, match="empty after cleaning"):
        routing.predict("   \n  ", routing_model)


def test_predict_batch_matches_predict(routing_model: routing.RoutingModel) -> None:
    """The batched path is the same function, just cheaper."""
    batched = routing.predict_batch(list(SAMPLE_TEXTS), routing_model)
    assert len(batched) == len(SAMPLE_TEXTS)
    for text, batch_result in zip(SAMPLE_TEXTS, batched):
        assert batch_result == routing.predict(text, routing_model)


def test_predict_batch_empty_is_empty(routing_model: routing.RoutingModel) -> None:
    """No texts, no results, no model call."""
    assert routing.predict_batch([], routing_model) == []


def test_stage_predict_requires_module_labels(
    routing_model: routing.RoutingModel,
) -> None:
    """Stages 2 and 3 are conditioned on a module and refuse to run without one."""
    with pytest.raises(ValueError, match="needs module_labels"):
        routing.stage_predict("tier", ["a transport is stuck"], model=routing_model)
    with pytest.raises(ValueError, match="takes no module_labels"):
        routing.stage_predict(
            "module", ["a transport is stuck"], module_labels=["Basis"], model=routing_model
        )
    with pytest.raises(ValueError, match="unknown stage"):
        routing.stage_predict("team", ["a transport is stuck"], model=routing_model)


# --------------------------------------------------------------------- team lookup


def test_team_lookup_covers_every_training_combination(
    routing_model: routing.RoutingModel, trn_train: pd.DataFrame
) -> None:
    """Every (module, destination, tier) in TRN train resolves without a fallback."""
    combinations = trn_train.groupby(["module", "destination", "tier"])[
        "support_team"
    ].agg(["nunique", "first"])
    assert not combinations.empty

    for (module, destination, tier), row in combinations.iterrows():
        # The data fact this whole design rests on: the triple names one team.
        assert row["nunique"] == 1, (module, destination, tier)
        team, fallback = routing.team_for(module, destination, tier, routing_model)
        assert team == row["first"], (module, destination, tier)
        assert fallback is False, (module, destination, tier)

    assert len(routing_model.team_lookup) == len(combinations)


def test_team_lookup_falls_back_and_says_so(
    routing_model: routing.RoutingModel,
) -> None:
    """An unseen combination returns the (module, tier) team and flags itself."""
    # FICO never routes to the ABAP development team in the training rows.
    team, fallback = routing.team_for(
        "FICO", "SAP ABAP Development", "L2", routing_model
    )
    assert fallback is True
    assert team == routing_model.team_fallback[("FICO", "L2")]

    # Nothing known at all still answers, still flagged.
    team, fallback = routing.team_for("NOT_A_MODULE", "Nowhere", "L9", routing_model)
    assert fallback is True
    assert team == routing_model.majority_team


def test_team_lookup_is_built_from_training_rows_only(
    routing_model: routing.RoutingModel, unified: pd.DataFrame
) -> None:
    """No validation or test row may contribute a team to the lookup.

    Two TRN test combinations are absent from training; if either appeared in the
    lookup, the model would have been built with knowledge of the test split.
    """
    frame = unified.copy()
    for column in frame.columns:
        if column not in ("turnaround_hours", "is_synthetic"):
            frame[column] = frame[column].fillna("").astype(str)
    trn = frame[frame["source"] == routing.TRN]
    train_keys = {
        tuple(key)
        for key in trn[trn["split"] == "train"][
            ["module", "destination", "tier"]
        ].to_numpy()
    }
    held_out_keys = {
        tuple(key)
        for key in trn[trn["split"] != "train"][
            ["module", "destination", "tier"]
        ].to_numpy()
    }
    leaked = (held_out_keys - train_keys) & set(routing_model.team_lookup)
    assert not leaked, f"team lookup contains held-out-only combinations: {leaked}"


# -------------------------------------------------------------------- the artifact


def test_artifact_records_its_provenance(
    routing_model: routing.RoutingModel, settings: Settings
) -> None:
    """The saved model says what produced it."""
    import sklearn

    assert routing_model.sklearn_version == sklearn.__version__
    assert routing_model.embed_model == settings.embed_model
    assert routing_model.trained_at.endswith("+00:00")
    assert set(routing_model.choices) == set(routing.STAGES)
    assert set(routing_model.models) == set(routing.STAGES)
    for stage, choice in routing_model.choices.items():
        assert choice.stage == stage
        assert choice.C in routing.C_GRID
        assert choice.class_weight in routing.CLASS_WEIGHTS
        assert choice.features in routing.FEATURE_SETS
        assert choice.family in routing.MODEL_FAMILIES
        # Every grid point is recorded, so the report can show what lost.
        assert len(choice.grid) == (
            len(routing.FEATURE_SETS)
            * len(routing.MODEL_FAMILIES)
            * len(routing.C_GRID)
            * len(routing.CLASS_WEIGHTS)
        )


@pytest.mark.slow
def test_saved_model_loads_in_a_fresh_process(
    routing_model: routing.RoutingModel, settings: Settings
) -> None:
    """The artifact must load in a process that never ran the training script.

    This is the test that catches a model pickled against ``__main__``: it loads
    perfectly in the process that trained it and nowhere else.
    """
    script = (
        "import json;"
        "from app.routing import load, predict;"
        "m = load();"
        "r = predict('A transport request is stuck in the import queue.', m);"
        "print(json.dumps({"
        "'module': r['module']['label'],"
        "'team': r['team']['label'],"
        "'confidence': r['team']['confidence'],"
        "'cls': type(m).__module__,"
        "'combos': len(m.team_lookup)}))"
    )
    completed = subprocess.run(
        [sys.executable, "-c", script],
        cwd=BACKEND_DIR,
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert completed.returncode == 0, completed.stderr
    payload = json.loads(completed.stdout.strip().splitlines()[-1])
    assert payload["cls"] == "app.routing"
    assert payload["module"] in routing_model.modules
    assert payload["team"]
    assert 0.0 <= payload["confidence"] <= 1.0
    assert payload["combos"] == len(routing_model.team_lookup)


def test_untrained_model_raises_a_helpful_error(tmp_path: Path) -> None:
    """Asking for a model that was never trained says how to train it."""
    missing = Settings(data_dir=tmp_path)
    object.__setattr__(missing, "models_dir", tmp_path / "models")
    routing.reset()
    try:
        with pytest.raises(routing.RoutingNotTrained, match="app.routing --train"):
            routing.load(missing)
    finally:
        routing.reset()


# ----------------------------------------------------------------------- the api


def test_health_reports_routing_loaded(routing_model: routing.RoutingModel) -> None:
    """``/api/health`` says whether triage will work."""
    with TestClient(app) as client:
        payload = client.get("/api/health").json()
    assert payload["routing_loaded"] is True


def test_triage_endpoint_returns_all_four_parts(
    routing_model: routing.RoutingModel,
) -> None:
    """``POST /api/triage`` serves the predict() output through the schema."""
    with TestClient(app) as client:
        response = client.post("/api/triage", json={"text": SAMPLE_TEXTS[0]})
    assert response.status_code == 200
    payload = response.json()
    assert set(payload) == {"module", "destination", "tier", "team"}
    assert payload["module"]["label"] in routing_model.modules
    assert payload["team"]["fallback"] in (True, False)
    for stage in ("module", "destination", "tier"):
        assert 0.0 <= payload[stage]["confidence"] <= 1.0
        assert payload[stage]["top3"][0]["label"] == payload[stage]["label"]


def test_triage_rejects_bad_requests(routing_model: routing.RoutingModel) -> None:
    """An unknown field is a 422; empty text is a 400 with a readable reason."""
    with TestClient(app) as client:
        assert client.post("/api/triage", json={"text": "x", "k": 3}).status_code == 422
        assert client.post("/api/triage", json={}).status_code == 422
        blank = client.post("/api/triage", json={"text": "    "})
    assert blank.status_code == 400
    assert "empty" in blank.json()["detail"]
