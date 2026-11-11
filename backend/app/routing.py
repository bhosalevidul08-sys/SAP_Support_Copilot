"""Three-stage ticket routing: module, then destination, then tier.

Together the three stages name an exact support team. The stages are deliberately
separate rather than one 37-way classifier over team names, because the label space is
compositional: ``(module, destination, tier)`` maps to exactly one TRN team, so the
three small problems are each better posed than the one big one, and a wrong stage is
legible ("right module, wrong tier") instead of an opaque miss.

**Features.** The cached MiniLM embedding of :func:`app.text.incident_text`, optionally
concatenated with a word 1-2 gram TF-IDF of the same text. Stages 2 and 3 append a
15-wide one-hot of the module -- the *true* module while training, the *stage-1
prediction* at inference, which is what makes the cascade honest: stage 2 never sees a
label stage 1 would not have been able to give it.

**Training rows.** Stage 1 learns from all 1,410 train rows (TRN + SYN). Stages 2 and 3
learn from the 1,200 TRN train rows only: every SYN ticket is L2 and routed to its own
module team, so including them would teach stage 3 that L3 barely exists.

**Model selection** happens on the validation split and nowhere else. The test split is
touched only by ``eval/eval_routing.py``.

No LLM is used anywhere in this module; routing is deterministic code.

Train with::

    python -m app.routing --train
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
import warnings
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Sequence

import numpy as np
import pandas as pd
import scipy.sparse as sp

from .config import Settings, get_settings
from .embed import embed, embed_one
from .text import clean_text, incident_text

#: The three stages, in the order they run.
STAGES: tuple[str, ...] = ("module", "destination", "tier")

#: Regularisation strengths searched for every stage.
C_GRID: tuple[float, ...] = (0.25, 0.5, 1.0, 2.0, 4.0, 8.0)

#: Class weightings searched for every stage.
CLASS_WEIGHTS: tuple[str | None, ...] = (None, "balanced")

#: Feature representations searched for every stage.
FEATURE_SETS: tuple[str, ...] = ("emb", "emb_tfidf")

#: Model families searched for every stage. ``svc`` is a LinearSVC wrapped in
#: probability calibration, so every stage can still report a confidence.
MODEL_FAMILIES: tuple[str, ...] = ("lr", "svc")

#: Iteration caps chosen so nothing emits a ConvergenceWarning on this data.
LR_MAX_ITER = 5000
SVC_MAX_ITER = 20000

#: Folds used by the probability calibration wrapped around LinearSVC.
CALIBRATION_FOLDS = 3

#: Rows the stage-2/3 models are trained on. SYN tickets are all L2.
TRN = "TRN-1500"

#: The destination value meaning "no shared team involved".
OWN_TEAM = "Own module team"

#: How many ranked alternatives :func:`predict` returns per stage.
TOP_K = 3

_artifact: "RoutingModel | None" = None
_artifact_lock = threading.Lock()


# --------------------------------------------------------------------------- errors


class RoutingNotTrained(RuntimeError):
    """Raised when the routing model is asked for before it has been trained."""


# ------------------------------------------------------------------------ artifact


@dataclass(slots=True)
class StageChoice:
    """The winning configuration for one stage, plus how it was chosen."""

    stage: str
    features: str
    family: str
    C: float
    class_weight: str | None
    val_accuracy: float
    val_macro_f1: float
    n_train: int
    labels: list[str]
    #: Every configuration tried, for the report. Validation numbers only.
    grid: list[dict[str, Any]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        """A JSON-serialisable summary, without the fitted estimator."""
        return {
            "stage": self.stage,
            "features": self.features,
            "family": self.family,
            "C": self.C,
            "class_weight": self.class_weight,
            "val_accuracy": round(self.val_accuracy, 4),
            "val_macro_f1": round(self.val_macro_f1, 4),
            "n_train": self.n_train,
            "n_labels": len(self.labels),
        }


@dataclass(slots=True)
class RoutingModel:
    """Everything needed to route a ticket, as saved to ``routing.joblib``."""

    models: dict[str, Any]
    vectorizers: dict[str, Any]
    choices: dict[str, StageChoice]
    modules: list[str]
    team_lookup: dict[tuple[str, str, str], str]
    team_fallback: dict[tuple[str, str], str]
    majority_team: str
    sklearn_version: str
    embed_model: str
    trained_at: str
    baselines: dict[str, Any]

    def hyperparameters(self) -> dict[str, Any]:
        """The chosen configuration of each stage."""
        return {stage: choice.as_dict() for stage, choice in self.choices.items()}


# ------------------------------------------------------------------------ features


def _module_one_hot(labels: Sequence[str], modules: Sequence[str]) -> np.ndarray:
    """One-hot encode module ``labels`` against the fixed ``modules`` vocabulary.

    An unknown label yields an all-zero row rather than an error: at inference the
    stage-1 prediction is always in the vocabulary, but a caller passing something
    else should degrade rather than crash.
    """
    index = {module: position for position, module in enumerate(modules)}
    matrix = np.zeros((len(labels), len(modules)), dtype=np.float32)
    for row, label in enumerate(labels):
        position = index.get(str(label))
        if position is not None:
            matrix[row, position] = 1.0
    return matrix


def _stack(dense: np.ndarray, sparse: Any | None) -> Any:
    """Concatenate a dense block with an optional sparse one, column-wise."""
    if sparse is None:
        return dense
    return sp.hstack([sp.csr_matrix(dense), sparse]).tocsr()


def build_features(
    embeddings: np.ndarray,
    *,
    features: str,
    vectorizer: Any | None,
    texts: Sequence[str] | None,
    module_labels: Sequence[str] | None,
    modules: Sequence[str],
) -> Any:
    """Assemble the feature matrix for one stage.

    ``features`` is ``"emb"`` or ``"emb_tfidf"``. ``module_labels`` is supplied for
    stages 2 and 3 only and is appended as a one-hot block.

    Public alongside :func:`new_vectorizer` and :func:`fit_and_score` so
    ``eval/eval_routing.py`` can rebuild a stage-1 attempt exactly as training built
    it; a reproduced number is worth more than a quoted one.
    """
    dense = embeddings
    if module_labels is not None:
        dense = np.hstack([dense, _module_one_hot(module_labels, modules)])
    if features == "emb_tfidf":
        if vectorizer is None or texts is None:
            raise ValueError("emb_tfidf needs a fitted vectorizer and the raw texts")
        return _stack(dense, vectorizer.transform(texts))
    return dense


def new_vectorizer() -> Any:
    """A word 1-2 gram, sublinear-TF TF-IDF vectoriser.

    Public because ``eval/eval_routing.py`` rebuilds the TF-IDF baseline and must use
    exactly this configuration for the comparison to mean anything.
    """
    from sklearn.feature_extraction.text import TfidfVectorizer

    # min_df=2 drops the long tail of terms seen once; with 1,200-1,400 short tickets
    # it roughly halves the vocabulary without costing validation accuracy.
    return TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=2)


# -------------------------------------------------------------------------- models


def _make_estimator(family: str, C: float, class_weight: str | None) -> Any:
    """Build an unfitted estimator for one grid point."""
    from sklearn.calibration import CalibratedClassifierCV
    from sklearn.linear_model import LogisticRegression
    from sklearn.svm import LinearSVC

    if family == "lr":
        return LogisticRegression(C=C, class_weight=class_weight, max_iter=LR_MAX_ITER)
    if family == "svc":
        # LinearSVC has no predict_proba; the cascade needs a confidence and a top-3,
        # so it is wrapped in probability calibration.
        return CalibratedClassifierCV(
            LinearSVC(C=C, class_weight=class_weight, max_iter=SVC_MAX_ITER),
            cv=CALIBRATION_FOLDS,
        )
    raise ValueError(f"unknown model family {family!r}")


def _scores(model: Any, features: Any) -> tuple[np.ndarray, np.ndarray]:
    """Return ``(classes, probabilities)`` for ``features``."""
    return np.asarray(model.classes_), np.asarray(model.predict_proba(features))


# ------------------------------------------------------------------------ training


def fit_and_score(
    family: str,
    C: float,
    class_weight: str | None,
    train_features: Any,
    train_labels: np.ndarray,
    val_features: Any,
    val_labels: np.ndarray,
) -> tuple[Any, float, float]:
    """Fit one grid point and return ``(fitted_model, accuracy, macro_f1)``.

    Scored on whatever is passed as the validation set.
    """
    from sklearn.metrics import accuracy_score, f1_score

    model = _make_estimator(family, C, class_weight)
    model.fit(train_features, train_labels)
    predicted = model.predict(val_features)
    return (
        model,
        float(accuracy_score(val_labels, predicted)),
        float(f1_score(val_labels, predicted, average="macro", zero_division=0)),
    )


def _select_stage(
    stage: str,
    *,
    train_texts: Sequence[str],
    train_embeddings: np.ndarray,
    train_labels: np.ndarray,
    train_modules: Sequence[str] | None,
    val_texts: Sequence[str],
    val_embeddings: np.ndarray,
    val_labels: np.ndarray,
    val_modules: Sequence[str] | None,
    modules: Sequence[str],
) -> tuple[Any, Any, StageChoice]:
    """Search the grid for one stage and return its winner.

    The winner is the configuration with the highest **validation accuracy**; macro-F1
    is recorded for every point but does not decide. Ties keep the first configuration
    seen, which is the most regularised one.
    """
    vectorizer = new_vectorizer()
    vectorizer.fit(train_texts)

    cache: dict[str, tuple[Any, Any]] = {}
    for feature_set in FEATURE_SETS:
        cache[feature_set] = (
            build_features(
                train_embeddings,
                features=feature_set,
                vectorizer=vectorizer,
                texts=train_texts,
                module_labels=train_modules,
                modules=modules,
            ),
            build_features(
                val_embeddings,
                features=feature_set,
                vectorizer=vectorizer,
                texts=val_texts,
                module_labels=val_modules,
                modules=modules,
            ),
        )

    best: tuple[Any, StageChoice] | None = None
    grid: list[dict[str, Any]] = []
    for feature_set in FEATURE_SETS:
        train_features, val_features = cache[feature_set]
        for family in MODEL_FAMILIES:
            for C in C_GRID:
                for class_weight in CLASS_WEIGHTS:
                    model, accuracy, macro_f1 = fit_and_score(
                        family,
                        C,
                        class_weight,
                        train_features,
                        train_labels,
                        val_features,
                        val_labels,
                    )
                    grid.append(
                        {
                            "features": feature_set,
                            "family": family,
                            "C": C,
                            "class_weight": class_weight,
                            "val_accuracy": round(accuracy, 4),
                            "val_macro_f1": round(macro_f1, 4),
                        }
                    )
                    if best is None or accuracy > best[1].val_accuracy:
                        best = (
                            model,
                            StageChoice(
                                stage=stage,
                                features=feature_set,
                                family=family,
                                C=C,
                                class_weight=class_weight,
                                val_accuracy=accuracy,
                                val_macro_f1=macro_f1,
                                n_train=len(train_labels),
                                labels=sorted({str(label) for label in train_labels}),
                            ),
                        )

    if best is None:  # pragma: no cover - the grid is never empty
        raise RuntimeError("no configuration was evaluated")
    model, choice = best
    choice.grid = grid
    return model, vectorizer, choice


def _baselines(
    *,
    train_texts: Sequence[str],
    train_labels: np.ndarray,
    val_texts: Sequence[str],
    val_labels: np.ndarray,
) -> dict[str, Any]:
    """Majority-class and TF-IDF-only baselines for one stage, tuned the same way.

    These exist to answer "is the model doing anything?" -- on a stage whose majority
    class holds 79% of the rows, an accuracy figure on its own cannot.
    """
    from sklearn.metrics import accuracy_score, f1_score

    majority = str(pd.Series(train_labels).mode()[0])
    majority_predictions = [majority] * len(val_labels)

    vectorizer = new_vectorizer()
    train_features = vectorizer.fit_transform(train_texts)
    val_features = vectorizer.transform(val_texts)

    best: dict[str, Any] | None = None
    for C in C_GRID:
        for class_weight in CLASS_WEIGHTS:
            _, accuracy, macro_f1 = fit_and_score(
                "lr",
                C,
                class_weight,
                train_features,
                train_labels,
                val_features,
                val_labels,
            )
            if best is None or accuracy > best["val_accuracy"]:
                best = {
                    "C": C,
                    "class_weight": class_weight,
                    "val_accuracy": round(accuracy, 4),
                    "val_macro_f1": round(macro_f1, 4),
                }

    if best is None:  # pragma: no cover - the grid is never empty
        raise RuntimeError("no baseline was evaluated")
    return {
        "majority": {
            "label": majority,
            "val_accuracy": round(
                float(accuracy_score(val_labels, majority_predictions)), 4
            ),
            "val_macro_f1": round(
                float(
                    f1_score(
                        val_labels,
                        majority_predictions,
                        average="macro",
                        zero_division=0,
                    )
                ),
                4,
            ),
        },
        "tfidf_lr": best,
    }


def _team_tables(
    rows: pd.DataFrame,
) -> tuple[dict[tuple[str, str, str], str], dict[tuple[str, str], str], str]:
    """Build the ``(module, destination, tier) -> team`` lookup and its fallback.

    ``rows`` must be the TRN *training* rows: the lookup is part of the model and may
    not be built from validation or test data. Each key maps to exactly one team in
    this data; ``mode()`` is belt and braces rather than a real tie-break.
    """
    lookup = {
        (str(module), str(destination), str(tier)): str(group["support_team"].mode()[0])
        for (module, destination, tier), group in rows.groupby(
            ["module", "destination", "tier"]
        )
    }
    fallback = {
        (str(module), str(tier)): str(group["support_team"].mode()[0])
        for (module, tier), group in rows.groupby(["module", "tier"])
    }
    majority = str(rows["support_team"].mode()[0])
    return lookup, fallback, majority


def load_frame(settings: Settings | None = None) -> pd.DataFrame:
    """Load the unified incidents with a ``text`` column added, blanks as ``""``."""
    settings = settings or get_settings()
    frame = pd.read_csv(settings.unified_csv, encoding="utf-8-sig")
    for column in frame.columns:
        if column not in ("turnaround_hours", "is_synthetic"):
            frame[column] = frame[column].fillna("").astype(str)
    frame["text"] = [incident_text(row) for row in frame.to_dict(orient="records")]
    return frame


def train(settings: Settings | None = None, *, verbose: bool = True) -> RoutingModel:
    """Train all three stages, save ``routing.joblib`` and return the model.

    Selection uses the validation split only. The test split is never read here.
    """
    import sklearn
    from joblib import dump

    settings = settings or get_settings()
    frame = load_frame(settings)
    modules = sorted(frame["module"].unique())

    # One batched embed call for all 1,800 rows; every stage indexes into it.
    if verbose:
        print(f"embedding {len(frame)} incidents ...")
    vectors = embed(frame["text"].tolist())

    is_train = (frame["split"] == "train").to_numpy()
    is_val = (frame["split"] == "validation").to_numpy()
    is_trn = (frame["source"] == TRN).to_numpy()

    masks = {
        "module": (is_train, is_val),
        "destination": (is_train & is_trn, is_val & is_trn),
        "tier": (is_train & is_trn, is_val & is_trn),
    }

    models: dict[str, Any] = {}
    vectorizers: dict[str, Any] = {}
    choices: dict[str, StageChoice] = {}
    baselines: dict[str, Any] = {}
    points = len(FEATURE_SETS) * len(MODEL_FAMILIES) * len(C_GRID) * len(CLASS_WEIGHTS)

    for stage in STAGES:
        train_mask, val_mask = masks[stage]
        # Stages 2 and 3 are conditioned on the module; stage 1 predicts it.
        conditioned = stage != "module"
        train_modules = frame["module"].to_numpy()[train_mask] if conditioned else None
        val_modules = frame["module"].to_numpy()[val_mask] if conditioned else None

        if verbose:
            print(
                f"stage {stage}: {int(train_mask.sum())} train / "
                f"{int(val_mask.sum())} validation rows, {points} configurations ..."
            )

        train_texts = frame["text"].to_numpy()[train_mask].tolist()
        val_texts = frame["text"].to_numpy()[val_mask].tolist()
        train_labels = frame[stage].to_numpy()[train_mask]
        val_labels = frame[stage].to_numpy()[val_mask]

        model, vectorizer, choice = _select_stage(
            stage,
            train_texts=train_texts,
            train_embeddings=vectors[train_mask],
            train_labels=train_labels,
            train_modules=train_modules,
            val_texts=val_texts,
            val_embeddings=vectors[val_mask],
            val_labels=val_labels,
            val_modules=val_modules,
            modules=modules,
        )
        models[stage] = model
        vectorizers[stage] = vectorizer
        choices[stage] = choice
        baselines[stage] = _baselines(
            train_texts=train_texts,
            train_labels=train_labels,
            val_texts=val_texts,
            val_labels=val_labels,
        )
        if verbose:
            print(
                f"  -> {choice.features}/{choice.family} C={choice.C:g} "
                f"class_weight={choice.class_weight} "
                f"val_acc={choice.val_accuracy:.4f} val_macro_f1={choice.val_macro_f1:.4f}"
            )

    lookup, fallback, majority_team = _team_tables(frame[is_train & is_trn])

    routing_model = RoutingModel(
        models=models,
        vectorizers=vectorizers,
        choices=choices,
        modules=modules,
        team_lookup=lookup,
        team_fallback=fallback,
        majority_team=majority_team,
        sklearn_version=sklearn.__version__,
        embed_model=settings.embed_model,
        trained_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        baselines=baselines,
    )

    settings.models_dir.mkdir(parents=True, exist_ok=True)
    dump(routing_model, settings.routing_model_path, compress=3)
    if verbose:
        size = settings.routing_model_path.stat().st_size / 1024
        print(
            f"saved {settings.routing_model_path.name} ({size:.0f} KB), "
            f"{len(lookup)} team combinations, {len(fallback)} fallback keys"
        )

    global _artifact
    with _artifact_lock:
        _artifact = routing_model
    return routing_model


# ----------------------------------------------------------------------- inference


def load(settings: Settings | None = None) -> RoutingModel:
    """Return the trained routing model, loading it from disk on first use."""
    global _artifact
    if _artifact is None:
        with _artifact_lock:
            if _artifact is None:
                from joblib import load as joblib_load

                settings = settings or get_settings()
                path = settings.routing_model_path
                if not path.exists():
                    raise RoutingNotTrained(
                        f"No routing model at {path}. Train it with "
                        "'python -m app.routing --train'."
                    )
                _artifact = joblib_load(path)
    return _artifact


def is_trained(settings: Settings | None = None) -> bool:
    """Whether a routing model is loaded or present on disk."""
    if _artifact is not None:
        return True
    settings = settings or get_settings()
    return settings.routing_model_path.exists()


def reset() -> None:
    """Drop the cached model. Used by tests; not used by the app."""
    global _artifact
    with _artifact_lock:
        _artifact = None


def team_for(
    module: str, destination: str, tier: str, model: RoutingModel | None = None
) -> tuple[str, bool]:
    """Resolve a ``(module, destination, tier)`` triple to a team name.

    Returns ``(team, fallback_used)``. An unseen combination falls back to the most
    frequent team for ``(module, tier)``; if even that is unknown the overall majority
    team is returned. ``fallback_used`` is what the UI must surface -- a fallback team
    is a guess, not a lookup.
    """
    model = model or load()
    key = (str(module), str(destination), str(tier))
    team = model.team_lookup.get(key)
    if team is not None:
        return team, False
    team = model.team_fallback.get((str(module), str(tier)))
    if team is not None:
        return team, True
    return model.majority_team, True


def _rank(classes: np.ndarray, row: np.ndarray, top_k: int = TOP_K) -> dict[str, Any]:
    """Shape one probability row into a label, a confidence and a ranked top-k."""
    order = np.argsort(-row)[: min(top_k, len(classes))]
    return {
        "label": str(classes[order[0]]),
        "confidence": round(float(row[order[0]]), 4),
        "top3": [
            {"label": str(classes[position]), "p": round(float(row[position]), 4)}
            for position in order
        ],
    }


def _compose(
    module: dict[str, Any],
    destination: dict[str, Any],
    tier: dict[str, Any],
    model: RoutingModel,
) -> dict[str, Any]:
    """Assemble the final routing answer from the three stage results."""
    team, fallback = team_for(
        module["label"], destination["label"], tier["label"], model
    )
    confidence = module["confidence"] * destination["confidence"] * tier["confidence"]
    return {
        "module": module,
        "destination": destination,
        "tier": tier,
        "team": {
            "label": team,
            "confidence": round(float(confidence), 4),
            "fallback": fallback,
        },
    }


def stage_predict(
    stage: str,
    texts: Sequence[str],
    *,
    module_labels: Sequence[str] | None = None,
    model: RoutingModel | None = None,
) -> list[dict[str, Any]]:
    """Run one stage over many texts and return a ranked result per text.

    ``module_labels`` supplies the one-hot block for ``destination`` and ``tier``; it
    is required for those stages and rejected for ``module``. Exposed so evaluation
    can feed a stage the *true* module and measure that stage on its own, separating
    a stage's own error from error inherited from the stage before it.
    """
    if stage not in STAGES:
        raise ValueError(f"unknown stage {stage!r}; expected one of {', '.join(STAGES)}")
    if stage == "module" and module_labels is not None:
        raise ValueError("stage 'module' predicts the module; it takes no module_labels")
    if stage != "module" and module_labels is None:
        raise ValueError(f"stage {stage!r} needs module_labels")

    model = model or load()
    cleaned = [clean_text(text) for text in texts]
    if not cleaned:
        return []
    if module_labels is not None and len(module_labels) != len(cleaned):
        raise ValueError("module_labels must be the same length as texts")

    choice = model.choices[stage]
    features = build_features(
        embed(cleaned),
        features=choice.features,
        vectorizer=model.vectorizers[stage],
        texts=cleaned,
        module_labels=list(module_labels) if module_labels is not None else None,
        modules=model.modules,
    )
    classes, probabilities = _scores(model.models[stage], features)
    return [_rank(classes, row) for row in probabilities]


def predict_batch(
    texts: Sequence[str], model: RoutingModel | None = None
) -> list[dict[str, Any]]:
    """Route many tickets, embedding them in one batch.

    Equivalent to :func:`predict` per text, but it pays the embedding and vectorising
    cost once. ``eval/eval_routing.py`` uses this.
    """
    model = model or load()
    cleaned = [clean_text(text) for text in texts]
    if not cleaned:
        return []
    if any(not text for text in cleaned):
        raise ValueError("one or more texts are empty after cleaning; nothing to route")

    vectors = embed(cleaned)

    stage1 = model.choices["module"]
    module_features = build_features(
        vectors,
        features=stage1.features,
        vectorizer=model.vectorizers["module"],
        texts=cleaned,
        module_labels=None,
        modules=model.modules,
    )
    classes, probabilities = _scores(model.models["module"], module_features)
    modules = [_rank(classes, row) for row in probabilities]

    # Stages 2 and 3 are conditioned on stage 1's answer, never on a true label.
    predicted = [module["label"] for module in modules]
    staged: dict[str, list[dict[str, Any]]] = {}
    for stage in ("destination", "tier"):
        choice = model.choices[stage]
        features = build_features(
            vectors,
            features=choice.features,
            vectorizer=model.vectorizers[stage],
            texts=cleaned,
            module_labels=predicted,
            modules=model.modules,
        )
        stage_classes, stage_probabilities = _scores(model.models[stage], features)
        staged[stage] = [_rank(stage_classes, row) for row in stage_probabilities]

    return [
        _compose(modules[index], staged["destination"][index], staged["tier"][index], model)
        for index in range(len(cleaned))
    ]


def predict(text: str, model: RoutingModel | None = None) -> dict[str, Any]:
    """Route one free-text ticket through all three stages.

    Returns ``module``, ``destination`` and ``tier`` -- each with a label, a confidence
    and up to three ranked alternatives -- plus the ``team`` the three together name.
    The team confidence is the product of the three stage confidences, so it is a
    lower bound on being right about all three at once and is always the smallest
    number on the screen.
    """
    model = model or load()
    cleaned = clean_text(text)
    if not cleaned:
        raise ValueError("text is empty after cleaning; nothing to route")

    vector = embed_one(cleaned).reshape(1, -1)
    texts = [cleaned]

    stage1 = model.choices["module"]
    module_features = build_features(
        vector,
        features=stage1.features,
        vectorizer=model.vectorizers["module"],
        texts=texts,
        module_labels=None,
        modules=model.modules,
    )
    classes, probabilities = _scores(model.models["module"], module_features)
    module = _rank(classes, probabilities[0])

    predicted = [module["label"]]
    staged: dict[str, dict[str, Any]] = {}
    for stage in ("destination", "tier"):
        choice = model.choices[stage]
        features = build_features(
            vector,
            features=choice.features,
            vectorizer=model.vectorizers[stage],
            texts=texts,
            module_labels=predicted,
            modules=model.modules,
        )
        stage_classes, stage_probabilities = _scores(model.models[stage], features)
        staged[stage] = _rank(stage_classes, stage_probabilities[0])

    return _compose(module, staged["destination"], staged["tier"], model)


# ----------------------------------------------------------------------------- cli


def _print_selection(model: RoutingModel) -> None:
    """Print the stage-vs-baseline table. Validation numbers only."""
    print()
    print(
        "stage        model                              val_acc  val_mF1  |  "
        "majority  tfidf_lr"
    )
    print(
        "-----------  ---------------------------------  -------  -------  |  "
        "--------  --------"
    )
    for stage in STAGES:
        choice = model.choices[stage]
        baseline = model.baselines[stage]
        label = (
            f"{choice.features}/{choice.family} C={choice.C:g} cw={choice.class_weight}"
        )
        print(
            f"{stage:<11}  {label:<33}  {choice.val_accuracy:.4f}   "
            f"{choice.val_macro_f1:.4f}   |  "
            f"{baseline['majority']['val_accuracy']:.4f}    "
            f"{baseline['tfidf_lr']['val_accuracy']:.4f}"
        )
    print()
    print(
        "Selection is on the validation split only. Test numbers come from "
        "'python -m eval.eval_routing'."
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Train or inspect the routing model.")
    parser.add_argument("--train", action="store_true", help="train and save the model")
    parser.add_argument(
        "--show", action="store_true", help="print the saved model's choices"
    )
    parser.add_argument("--text", help="route one ticket description and print the result")
    parser.add_argument("--quiet", action="store_true", help="suppress progress output")
    args = parser.parse_args(argv)

    if not (args.train or args.show or args.text):
        parser.error("nothing to do: pass --train, --show or --text")

    if args.train:
        # A ConvergenceWarning would mean max_iter is too low and the reported numbers
        # came from an unconverged fit, so it is promoted to an error rather than
        # printed and ignored.
        from sklearn.exceptions import ConvergenceWarning

        with warnings.catch_warnings():
            warnings.simplefilter("error", ConvergenceWarning)
            model = train(verbose=not args.quiet)
        _print_selection(model)

    if args.show:
        model = load()
        print(
            json.dumps(
                {
                    "trained_at": model.trained_at,
                    "sklearn_version": model.sklearn_version,
                    "embed_model": model.embed_model,
                    "stages": model.hyperparameters(),
                    "baselines": model.baselines,
                    "team_combinations": len(model.team_lookup),
                },
                indent=2,
            )
        )

    if args.text:
        print(json.dumps(predict(args.text), indent=2))

    return 0


if __name__ == "__main__":
    # Re-import under the package name before doing anything. Run as
    # ``python -m app.routing`` this file executes as ``__main__``, so the dataclasses
    # defined above would be pickled as ``__main__.RoutingModel`` and the artifact
    # would only load in a process that happened to be running this same script.
    # Importing the module properly and calling *its* main binds them to
    # ``app.routing``, which is what every other process can resolve.
    from app.routing import main as package_main

    sys.exit(package_main())
