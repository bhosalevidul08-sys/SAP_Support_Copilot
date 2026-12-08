"""Three-stage ticket routing: module, then destination, then tier.

Together the three stages name an exact support team. The stages are deliberately
separate rather than one 37-way classifier over team names, because the label space is
compositional: ``(module, destination, tier)`` maps to exactly one TRN team, so the
three small problems are each better posed than the one big one, and a wrong stage is
legible ("right module, wrong tier") instead of an opaque miss.

**Features.** The cached MiniLM embedding of :func:`app.text.incident_text`, optionally
concatenated with a word 1-2 gram TF-IDF of the same text and a character 3-5 gram one.
Stage 1 may also add blocks read from the SAP reference data, never from any incident's
label (:class:`CatalogFeaturizer`): a one-hot of transaction-code tokens found in the
text, the catalog module of any message code the text quotes, and the ticket's
similarity to each module's SOPs. Stages 2 and 3 append a 15-wide one-hot of the module
-- the *true* module while training, the *stage-1 prediction* at inference, which is
what makes the cascade honest: stage 2 never sees a label stage 1 would not have been
able to give it.

**Training rows.** Stage 1 learns from all 1,410 train rows (TRN + SYN). Stages 2 and 3
learn from the 1,200 TRN train rows only: every SYN ticket is L2 and routed to its own
module team, so including them would teach stage 3 that L3 barely exists.

**Model selection** reads the validation split and the training split, and nothing
else; the test split is touched only by ``eval/eval_routing.py``. The rules were fixed
before any test number was looked at:

* *module* and *tier* by ``0.5 * validation accuracy + 0.5 * mean cross-validated
  accuracy on the training rows``. The cross-validated half exists because validation
  is 150-195 rows: in P3 a 4-point validation lead worth about six tickets chose a tier
  model that then lost to its own baseline on test.
* *destination* by the **composed validation exact-team accuracy** of the whole
  cascade, which is what KPI 2 measures, with validation macro-F1 breaking ties inside
  :data:`EXACT_TEAM_TOLERANCE`. Its own accuracy is the wrong objective: 79% of TRN
  tickets go to "Own module team", so accuracy rewards never naming a shared team, and
  that is exactly the degenerate stage P3 ended up shipping.

Stages 2 and 3 are selected against stage 1's *predicted* validation module, not the
true one, so a configuration is ranked under the conditions it will actually face.

No LLM is used anywhere in this module; routing is deterministic code.

Train with::

    python -m app.routing --train
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import threading
import warnings
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Sequence

import numpy as np
import pandas as pd
import scipy.sparse as sp

from .config import Settings, get_settings
from .embed import embed, embed_one
from .text import clean_text, incident_text

#: The three stages, in the order they run at inference and are reported in.
STAGES: tuple[str, ...] = ("module", "destination", "tier")

#: The order they are *selected* in, which is not the order they run in. Destination is
#: chosen against the composed exact-team objective, which needs the tier stage to
#: already exist; tier is a self-contained two-class problem and can go first.
TRAIN_ORDER: tuple[str, ...] = ("module", "tier", "destination")

#: Regularisation strengths searched for every stage.
C_GRID: tuple[float, ...] = (0.25, 0.5, 1.0, 2.0, 4.0, 8.0, 16.0)

#: Class weightings searched for every stage.
CLASS_WEIGHTS: tuple[str | None, ...] = (None, "balanced")

#: Feature representations searched for every stage. ``emb_tfidf_char`` adds a
#: character 3-5 gram block alongside the word n-grams, which is what carries the
#: transaction codes, table names and SAP identifiers that sit inside a word boundary
#: -- ``OB52``, ``SE16N``, ``AFAB``, ``MIGO``. On the validation split it is worth
#: 2-3 points of module accuracy over word n-grams alone.
FEATURE_SETS: tuple[str, ...] = ("emb", "emb_tfidf", "emb_tfidf_char")

#: Feature sets searched by stage 1 only, on top of :data:`FEATURE_SETS`. Each adds the
#: reference-data blocks of :class:`CatalogFeaturizer` to a TF-IDF set: ``_codes`` is
#: the transaction-code one-hot plus the catalog module of any quoted message code,
#: ``_sop`` adds the per-module SOP similarity. Stages 2 and 3 do not search them: they
#: already receive stage 1's module, which is what these blocks are evidence for.
STAGE1_EXTRA_FEATURE_SETS: tuple[str, ...] = (
    "emb_tfidf_codes",
    "emb_tfidf_char_codes",
    "emb_tfidf_char_codes_sop",
)

#: Feature sets built by :class:`CatalogFeaturizer`.
CATALOG_FEATURES = frozenset(STAGE1_EXTRA_FEATURE_SETS)

#: Feature sets that need a fitted text vectoriser.
TFIDF_FEATURES = frozenset({"emb_tfidf", "emb_tfidf_char"}) | CATALOG_FEATURES

#: An SAP transaction-code token: 1-4 capitals, 2-3 digits, an optional letter and an
#: optional trailing ``N`` -- ``ME21N``, ``VA02``, ``FB08``, ``SM12``, ``SE16N``. The
#: lookarounds stop it firing inside a longer identifier. Case-sensitive on purpose:
#: transaction codes are written in capitals, and "pa40" in prose is not one.
TRANSACTION_CODE_RE = re.compile(
    r"(?<![A-Za-z0-9_])[A-Z]{1,4}\d{2,3}[A-Z]?N?(?![A-Za-z0-9_])"
)

#: Model families searched for every stage. ``svc`` is a LinearSVC wrapped in
#: probability calibration, so every stage can still report a confidence.
MODEL_FAMILIES: tuple[str, ...] = ("lr", "svc")

#: Iteration caps chosen so nothing emits a ConvergenceWarning on this data.
LR_MAX_ITER = 5000
SVC_MAX_ITER = 20000

#: Folds used by the probability calibration wrapped around LinearSVC.
CALIBRATION_FOLDS = 3

#: Folds of the *training* rows used for the stability half of the selection score.
CV_FOLDS = 5

#: How many grid points, ranked by validation accuracy, are cross-validated. The whole
#: grid would be ~420 extra fits per stage on a CPU-only laptop.
CV_SHORTLIST = 12

#: How close a configuration must come to the best composed validation exact-team
#: accuracy to count as tied with it, before validation macro-F1 breaks the tie.
#: 0.005 is under one ticket in 150, so a tie here really is a tie.
EXACT_TEAM_TOLERANCE = 0.005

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
    #: Mean accuracy over :data:`CV_FOLDS` folds of the *training* rows. The stability
    #: half of the selection score; it never reads validation or test.
    cv_accuracy: float = 0.0
    #: ``0.5 * val_accuracy + 0.5 * cv_accuracy``, the value that decided this stage
    #: unless ``composed_exact_team`` did.
    score: float = 0.0
    #: Validation exact-team accuracy of the whole cascade with this stage in it, where
    #: that was the selection objective. ``None`` on stages chosen by ``score``.
    composed_exact_team: float | None = None
    #: Which rule chose this stage: ``"score"`` or ``"composed_exact_team"``.
    selected_by: str = "score"

    #: Every configuration tried, for the report. Validation and train-CV numbers only.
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
            "cv_accuracy": round(self.cv_accuracy, 4),
            "selection_score": round(self.score, 4),
            "selected_by": self.selected_by,
            "composed_exact_team": self.composed_exact_team,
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


def _unit_rows(matrix: np.ndarray) -> np.ndarray:
    """L2-normalise each row of ``matrix``; an all-zero row stays all zero.

    Every block the routing features are built from has unit norm per row -- the
    embedding, each TF-IDF block, and each reference-data block -- so no block is
    louder than another by construction and there is no per-block weight to tune.
    """
    matrix = np.asarray(matrix, dtype=np.float32)
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return matrix / norms


def transaction_codes(text: str) -> list[str]:
    """The distinct transaction-code tokens in ``text``, in order of first appearance."""
    return list(dict.fromkeys(TRANSACTION_CODE_RE.findall(str(text))))


@dataclass(frozen=True)
class RoutingCatalog:
    """SAP reference data stage 1 may read at inference time.

    Built from the message catalog and the SOP files only, never from an incident's
    label, so using it cannot leak a routing answer. It travels inside the saved
    artifact, so inference never reads the source workbooks.
    """

    #: One regex matching any catalog message code, as :mod:`app.retrieve` builds it.
    code_pattern: re.Pattern[str]
    #: Normalised catalog code (``"F5201"``) -> the module the catalog files it under.
    code_modules: dict[str, str]
    #: ``(n_sops, 384)`` L2-normalised embeddings of each SOP's indexed document.
    sop_vectors: np.ndarray
    #: The module of each row of ``sop_vectors``.
    sop_modules: tuple[str, ...]
    #: The module vocabulary, sorted; the column order of the module-shaped blocks.
    modules: tuple[str, ...]


def load_routing_catalog(settings: Settings | None = None) -> RoutingCatalog:
    """Build the :class:`RoutingCatalog` from the raw reference files.

    The SOP documents are the exact text the ``sops`` collection indexes (title plus the
    six numbered steps), so their embeddings are already in the disk cache.
    """
    from .ingest import build_sop_records, load_catalog_sheet, load_sop_steps
    from .retrieve import _code_pattern, normalise_code

    settings = settings or get_settings()
    messages = load_catalog_sheet(settings, "Message_Catalog")
    code_modules = {
        normalise_code(code): clean_text(module)
        for code, module in zip(messages["Provided_Code"], messages["Module"])
        if clean_text(code)
    }
    _, documents, metadatas = build_sop_records(
        load_sop_steps(settings), load_catalog_sheet(settings, "SOP_Catalog")
    )
    sop_modules = tuple(str(metadata["module"]) for metadata in metadatas)
    return RoutingCatalog(
        code_pattern=_code_pattern([str(code) for code in messages["Provided_Code"]]),
        code_modules=code_modules,
        sop_vectors=embed(documents),
        sop_modules=sop_modules,
        modules=tuple(sorted(set(sop_modules) | set(code_modules.values()))),
    )


class CatalogFeaturizer:
    """Stage-1 features: a TF-IDF block plus blocks read from the SAP reference data.

    ``features`` names the set (see :data:`STAGE1_EXTRA_FEATURE_SETS`). The blocks, in
    column order, each L2-normalised per row (:func:`_unit_rows`):

    1. the word 1-2 gram TF-IDF, plus the character 3-5 gram one for ``*_char_*``;
    2. **transaction codes** -- a one-hot over the tokens :data:`TRANSACTION_CODE_RE`
       found in the training texts;
    3. **catalog message code** -- the catalog module of every code the text quotes,
       as a module one-hot. The module, not the code: SYN test codes never occur in
       training, so a per-code one-hot could not generalise, while the catalog's own
       filing of the code does;
    4. ``*_sop`` only: **SOP similarity** -- for each module, the best cosine between
       the ticket embedding and that module's SOP documents, centred on the row mean
       so the block says which modules' procedures fit *relatively* best.

    No block reads an incident label. Fitting learns only the TF-IDF vocabulary and the
    transaction-code vocabulary.
    """

    def __init__(self, features: str, catalog: RoutingCatalog) -> None:
        if features not in CATALOG_FEATURES:
            raise ValueError(f"{features!r} is not a catalog feature set")
        self.features = features
        self.catalog = catalog
        self.use_sop = features.endswith("_sop")
        self.text = new_vectorizer(
            "emb_tfidf_char" if "_char_" in features else "emb_tfidf"
        )
        self.tx_vocabulary: list[str] = []

    def fit(self, texts: Sequence[str]) -> "CatalogFeaturizer":
        """Fit the TF-IDF block and collect the transaction-code vocabulary."""
        self.text.fit(texts)
        self.tx_vocabulary = sorted(
            {token for text in texts for token in transaction_codes(text)}
        )
        return self

    def tx_block(self, texts: Sequence[str]) -> np.ndarray:
        """One-hot of known transaction-code tokens, one row per text."""
        index = {token: position for position, token in enumerate(self.tx_vocabulary)}
        block = np.zeros((len(texts), len(index)), dtype=np.float32)
        for row, text in enumerate(texts):
            for token in transaction_codes(text):
                if token in index:
                    block[row, index[token]] = 1.0
        return _unit_rows(block)

    def message_block(self, texts: Sequence[str]) -> np.ndarray:
        """Module one-hot of every catalog message code each text quotes."""
        from .retrieve import normalise_code

        index = {module: position for position, module in enumerate(self.catalog.modules)}
        block = np.zeros((len(texts), len(index)), dtype=np.float32)
        for row, text in enumerate(texts):
            for match in self.catalog.code_pattern.finditer(str(text)):
                module = self.catalog.code_modules.get(normalise_code(match.group(0)))
                if module in index:
                    block[row, index[module]] = 1.0
        return _unit_rows(block)

    def sop_block(self, embeddings: np.ndarray) -> np.ndarray:
        """Per-module best SOP cosine, centred per row."""
        similarity = np.asarray(embeddings, dtype=np.float32) @ self.catalog.sop_vectors.T
        owners = np.asarray(self.catalog.sop_modules)
        block = np.stack(
            [similarity[:, owners == module].max(axis=1) for module in self.catalog.modules],
            axis=1,
        )
        return _unit_rows(block - block.mean(axis=1, keepdims=True))

    def transform(self, texts: Sequence[str], embeddings: np.ndarray) -> Any:
        """Return the sparse feature block for ``texts`` (and their ``embeddings``)."""
        texts = list(texts)
        blocks = [self.text.transform(texts), self.tx_block(texts), self.message_block(texts)]
        if self.use_sop:
            blocks.append(self.sop_block(embeddings))
        return sp.hstack(
            [block if sp.issparse(block) else sp.csr_matrix(block) for block in blocks]
        ).tocsr()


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

    ``features`` is one of :data:`FEATURE_SETS` or :data:`STAGE1_EXTRA_FEATURE_SETS`.
    ``module_labels`` is supplied for stages 2 and 3 only and is appended as a one-hot
    block.

    Public alongside :func:`new_vectorizer` and :func:`fit_and_score` so
    ``eval/eval_routing.py`` can rebuild a stage-1 attempt exactly as training built
    it; a reproduced number is worth more than a quoted one.
    """
    dense = embeddings
    if module_labels is not None:
        dense = np.hstack([dense, _module_one_hot(module_labels, modules)])
    if features in CATALOG_FEATURES:
        if vectorizer is None or texts is None:
            raise ValueError(f"{features} needs a fitted featurizer and the raw texts")
        return _stack(dense, vectorizer.transform(texts, embeddings))
    if features in TFIDF_FEATURES:
        if vectorizer is None or texts is None:
            raise ValueError(f"{features} needs a fitted vectorizer and the raw texts")
        return _stack(dense, vectorizer.transform(texts))
    return dense


def new_vectorizer(
    features: str = "emb_tfidf", catalog: RoutingCatalog | None = None
) -> Any:
    """The text vectoriser one feature set needs, unfitted.

    ``emb_tfidf`` is a word 1-2 gram sublinear-TF TF-IDF; ``emb_tfidf_char`` is that
    same vectoriser unioned with a character 3-5 gram one. The default is the word
    vectoriser, because ``eval/eval_routing.py`` rebuilds the TF-IDF baseline and the
    KPI-1 ladder with it and must use exactly the configuration it always has for those
    comparisons to stay meaningful. A :data:`CATALOG_FEATURES` set returns a
    :class:`CatalogFeaturizer` over ``catalog``, loaded from the reference files when
    not given.
    """
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.pipeline import FeatureUnion

    if features in CATALOG_FEATURES:
        return CatalogFeaturizer(features, catalog or load_routing_catalog())

    # min_df=2 drops the long tail of terms seen once; with 1,200-1,400 short tickets
    # it roughly halves the vocabulary without costing validation accuracy.
    word = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=2)
    if features != "emb_tfidf_char":
        return word
    # char_wb keeps n-grams inside word boundaries, so "OB52" contributes "OB5"/"B52"
    # without bleeding across the space into the next token. min_df=3 because character
    # n-grams are far denser than words and the tail is noise.
    char = TfidfVectorizer(
        analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True, min_df=3
    )
    # A FeatureUnion rather than two stored vectorisers, so the saved artifact keeps one
    # transformer per stage and every call site stays unchanged.
    return FeatureUnion([("word", word), ("char", char)])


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


def cross_val_accuracy(
    family: str,
    C: float,
    class_weight: str | None,
    train_features: Any,
    train_labels: np.ndarray,
) -> float:
    """Mean accuracy of one configuration over stratified folds of the training rows.

    The stability half of the selection score. It sees training data only, so it adds
    no information about validation or test; what it adds is a second opinion on a
    validation set small enough that a few tickets look like a real lead.

    Public so ``eval/eval_routing.py`` can reproduce a reported selection score rather
    than quote it.
    """
    from sklearn.metrics import accuracy_score
    from sklearn.model_selection import StratifiedKFold

    folds = StratifiedKFold(n_splits=CV_FOLDS, shuffle=True, random_state=42)
    scores: list[float] = []
    for fit_index, held_index in folds.split(np.zeros(len(train_labels)), train_labels):
        model = _make_estimator(family, C, class_weight)
        model.fit(train_features[fit_index], train_labels[fit_index])
        scores.append(
            float(
                accuracy_score(
                    train_labels[held_index], model.predict(train_features[held_index])
                )
            )
        )
    return float(np.mean(scores))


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
    composed_score: Callable[[np.ndarray], float] | None = None,
    feature_sets: Sequence[str] = FEATURE_SETS,
    catalog: RoutingCatalog | None = None,
) -> tuple[Any, Any, StageChoice, np.ndarray]:
    """Search the grid for one stage and return its winner.

    ``feature_sets`` is :func:`feature_sets_for` the stage; ``catalog`` feeds the
    reference-data blocks of any :data:`CATALOG_FEATURES` set in it.

    By default ``score`` decides, and it is fixed before any test number is seen::

        score = 0.5 * validation_accuracy + 0.5 * mean 5-fold CV accuracy on train

    Validation accuracy alone decided in P3, and P3's own write-up records what that
    cost: the tier stage was chosen on a 4-point validation lead worth about 6 tickets
    and then lost to its own TF-IDF baseline on test. The cross-validation half is
    computed on the training rows only -- it never reads validation or test -- and acts
    as a stability guard, so a validation spike cannot win on its own. Both halves, and
    macro-F1, are recorded for every grid point.

    ``composed_score`` replaces that rule where a stage's own accuracy is the wrong
    objective. It takes a configuration's validation predictions and returns the
    cascade's validation exact-team accuracy, which is what KPI 2 measures. The winner
    is then the configuration with the best composed score, and among those within
    :data:`EXACT_TEAM_TOLERANCE` of it, the one with the highest validation macro-F1.
    The tie-break is the whole point: on this data the composed objective is maximised
    by a destination stage that answers "Own module team" every time, because 79% of
    tickets go there. Where the KPI cannot tell two models apart, the one that actually
    routes to a shared team is the better product, and shipping the degenerate one
    would be chasing a number P3 had already identified as useless triage.
    """
    vectorizers = {
        feature_set: new_vectorizer(feature_set, catalog).fit(train_texts)
        for feature_set in feature_sets
        if feature_set in TFIDF_FEATURES
    }

    cache: dict[str, tuple[Any, Any]] = {}
    for feature_set in feature_sets:
        vectorizer = vectorizers.get(feature_set)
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

    grid: list[dict[str, Any]] = []
    predictions: dict[int, np.ndarray] = {}
    for feature_set in feature_sets:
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
                    predictions[len(grid)] = np.asarray(model.predict(val_features))
                    grid.append(
                        {
                            "features": feature_set,
                            "family": family,
                            "C": C,
                            "class_weight": class_weight,
                            "val_accuracy": round(accuracy, 4),
                            "val_macro_f1": round(macro_f1, 4),
                            "cv_accuracy": None,
                            "score": None,
                        }
                    )
    if not grid:  # pragma: no cover - the grid is never empty
        raise RuntimeError("no configuration was evaluated")

    def add_cv(point: dict[str, Any]) -> None:
        """Fill in the training-CV half of the selection score for one grid point."""
        if point["cv_accuracy"] is not None:
            return
        features, _ = cache[str(point["features"])]
        point["cv_accuracy"] = round(
            cross_val_accuracy(
                str(point["family"]),
                float(point["C"]),
                point["class_weight"],  # type: ignore[arg-type]
                features,
                train_labels,
            ),
            4,
        )
        point["score"] = round(
            0.5 * float(point["val_accuracy"]) + 0.5 * float(point["cv_accuracy"]), 4
        )

    # Cross-validation is the expensive half, so it is spent on the shortlist rather
    # than on all 84 points. A configuration outside the top CV_SHORTLIST on validation
    # would need a very large CV lead to win, and on this data the shortlist spans less
    # than two points of validation accuracy anyway.
    shortlist = sorted(grid, key=lambda point: -float(point["val_accuracy"]))[
        :CV_SHORTLIST
    ]
    for point in shortlist:
        add_cv(point)

    if composed_score is None:
        winner = max(
            shortlist,
            key=lambda point: (float(point["score"]), float(point["val_accuracy"])),
        )
    else:
        # Every point is scored, not only the accuracy shortlist: the configurations
        # that route to shared teams at all sit several points down the accuracy
        # ranking and would never reach a shortlist built from it.
        for position, point in enumerate(grid):
            point["composed_exact_team"] = round(
                composed_score(predictions[position]), 4
            )
        best = max(float(point["composed_exact_team"]) for point in grid)
        tied = [
            point
            for point in grid
            if float(point["composed_exact_team"]) >= best - EXACT_TEAM_TOLERANCE
        ]
        winner = max(
            tied,
            key=lambda point: (
                float(point["val_macro_f1"]),
                float(point["val_accuracy"]),
            ),
        )
        add_cv(winner)
    train_features, val_features = cache[str(winner["features"])]
    model, accuracy, macro_f1 = fit_and_score(
        str(winner["family"]),
        float(winner["C"]),
        winner["class_weight"],  # type: ignore[arg-type]
        train_features,
        train_labels,
        val_features,
        val_labels,
    )
    choice = StageChoice(
        stage=stage,
        features=str(winner["features"]),
        family=str(winner["family"]),
        C=float(winner["C"]),
        class_weight=winner["class_weight"],  # type: ignore[arg-type]
        val_accuracy=accuracy,
        val_macro_f1=macro_f1,
        cv_accuracy=float(winner["cv_accuracy"]),
        score=float(winner["score"]),
        composed_exact_team=(
            None if composed_score is None
            else float(winner["composed_exact_team"])
        ),
        selected_by="score" if composed_score is None else "composed_exact_team",
        n_train=len(train_labels),
        labels=sorted({str(label) for label in train_labels}),
    )
    choice.grid = grid
    return (
        model,
        vectorizers.get(choice.features),
        choice,
        np.asarray(model.predict(val_features)),
    )


def feature_sets_for(stage: str) -> tuple[str, ...]:
    """The feature sets ``stage`` searches: stage 1 also tries the catalog sets."""
    if stage == "module":
        return FEATURE_SETS + STAGE1_EXTRA_FEATURE_SETS
    return FEATURE_SETS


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

    Selection reads the validation and training splits only; the test split is never
    read here. The order matters: stage 1 is selected first and then *predicts* the
    validation modules that stages 2 and 3 are selected against, so a configuration is
    ranked under the conditions it will actually face. Selecting stages 2 and 3 against
    the true validation module -- as this did before -- ranks them on a problem that
    never occurs at inference, and flatters whichever configuration leans hardest on a
    module label stage 1 gets wrong 16% of the time.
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
    catalog = load_routing_catalog(settings)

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
    per_set = len(MODEL_FAMILIES) * len(C_GRID) * len(CLASS_WEIGHTS)

    lookup, fallback, majority_team = _team_tables(frame[is_train & is_trn])
    # Stage 1's *predicted* module for each validation row, and the tier stage's
    # predictions for the TRN validation rows. Both are filled in as their stage is
    # selected, and both are what the later stages are then selected against.
    predicted_module: dict[int, str] = {}
    predicted_tier: list[str] = []

    def team_of(module: str, destination: str, tier: str) -> str:
        """The team table, as :func:`team_for` resolves it, with its fallback."""
        found = lookup.get((str(module), str(destination), str(tier)))
        if found is not None:
            return found
        return fallback.get((str(module), str(tier)), majority_team)

    def exact_team_score(destinations: np.ndarray) -> float:
        """Validation exact-team accuracy of the cascade with these destinations.

        The objective KPI 2 measures, with stage 1 and stage 3 held at the
        configurations already selected and the team table built from training rows.
        """
        rows = np.flatnonzero(masks["destination"][1])
        true_teams = frame["support_team"].to_numpy()[rows]
        teams = [
            team_of(predicted_module[row], destination, tier)
            for row, destination, tier in zip(rows, destinations, predicted_tier)
        ]
        return float(np.mean([a == b for a, b in zip(teams, true_teams)]))

    for stage in TRAIN_ORDER:
        train_mask, val_mask = masks[stage]
        # Stages 2 and 3 are conditioned on the module; stage 1 predicts it.
        conditioned = stage != "module"
        train_modules = frame["module"].to_numpy()[train_mask] if conditioned else None
        val_modules = (
            [predicted_module[row] for row in np.flatnonzero(val_mask)]
            if conditioned
            else None
        )

        if verbose:
            print(
                f"stage {stage}: {int(train_mask.sum())} train / "
                f"{int(val_mask.sum())} validation rows, "
                f"{per_set * len(feature_sets_for(stage))} configurations ..."
            )

        train_texts = frame["text"].to_numpy()[train_mask].tolist()
        val_texts = frame["text"].to_numpy()[val_mask].tolist()
        train_labels = frame[stage].to_numpy()[train_mask]
        val_labels = frame[stage].to_numpy()[val_mask]

        model, vectorizer, choice, val_predictions = _select_stage(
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
            composed_score=exact_team_score if stage == "destination" else None,
            feature_sets=feature_sets_for(stage),
            catalog=catalog,
        )
        models[stage] = model
        vectorizers[stage] = vectorizer
        choices[stage] = choice
        if stage == "module":
            predicted_module = {
                row: str(label)
                for row, label in zip(np.flatnonzero(val_mask), val_predictions)
            }
        elif stage == "tier":
            predicted_tier = [str(label) for label in val_predictions]
        baselines[stage] = _baselines(
            train_texts=train_texts,
            train_labels=train_labels,
            val_texts=val_texts,
            val_labels=val_labels,
        )
        if verbose:
            composed = (
                "" if choice.composed_exact_team is None
                else f" exact_team={choice.composed_exact_team:.4f}"
            )
            print(
                f"  -> {choice.features}/{choice.family} C={choice.C:g} "
                f"class_weight={choice.class_weight} "
                f"val_acc={choice.val_accuracy:.4f} "
                f"val_macro_f1={choice.val_macro_f1:.4f} "
                f"cv_acc={choice.cv_accuracy:.4f} by={choice.selected_by}{composed}"
            )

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
        "stage        model                                   val_acc  cv_acc   "
        "score   val_mF1  |  majority  tfidf_lr"
    )
    print(
        "-----------  --------------------------------------  -------  -------  "
        "-------  -------  |  --------  --------"
    )
    for stage in STAGES:
        choice = model.choices[stage]
        baseline = model.baselines[stage]
        label = (
            f"{choice.features}/{choice.family} C={choice.C:g} cw={choice.class_weight}"
        )
        print(
            f"{stage:<11}  {label:<38}  {choice.val_accuracy:.4f}   "
            f"{choice.cv_accuracy:.4f}   {choice.score:.4f}   "
            f"{choice.val_macro_f1:.4f}   |  "
            f"{baseline['majority']['val_accuracy']:.4f}    "
            f"{baseline['tfidf_lr']['val_accuracy']:.4f}"
        )
    print()
    print(
        f"score = 0.5*val_acc + 0.5*cv_acc, cv over {CV_FOLDS} folds of the training "
        f"rows only.\nSelection reads validation and train. Test numbers come from "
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
