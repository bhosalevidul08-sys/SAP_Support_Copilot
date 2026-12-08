"""KPI 1 and KPI 2 -- three-stage routing, measured on the held-out test split.

**KPI 1, module.** Accuracy and macro-F1 over all 195 test tickets, and separately
over the 150 TRN and 45 SYN ones. The two halves are reported apart because they are
not the same problem: SYN tickets quote a catalog message code that belongs to exactly
one module, so they are close to free, while TRN tickets are short prose with no code
at all. A blended number hides that.

**KPI 2, exact team.** All three stages right, with the resulting team name compared
against the recorded ``support_team``, on the 150 TRN test tickets. SYN tickets are
excluded from stages 2 and 3 throughout: all 300 are L2 and routed to their own module
team, so scoring them would measure nothing.

Stage 2 is additionally scored **on the shared-team tickets alone**. 79% of TRN
tickets go to their own module team, so a model that never predicts a shared team
still scores ~79% overall; that single extra number is what makes the difference
visible.

Every stage is reported next to two baselines, tuned exactly as the model was: the
majority class, and a TF-IDF-only logistic regression.

Run as::

    python -m eval.eval_routing
"""

from __future__ import annotations

import argparse
import sys
from typing import Any, Sequence

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score

from app.embed import embed
from app import routing
from app.routing import OWN_TEAM, TRN

from .common import DATA_NOTE, update_metrics

#: KPI 1: module accuracy over all 195 test tickets.
TARGET_MODULE_ACCURACY = 0.85

#: KPI 2: exact-team accuracy over the 150 TRN test tickets.
TARGET_TEAM_ACCURACY = 0.60


def _scores(true: Sequence[str], predicted: Sequence[str]) -> dict[str, float]:
    """Accuracy and macro-F1 for one set of predictions."""
    return {
        "accuracy": round(float(accuracy_score(true, predicted)), 4),
        "macro_f1": round(
            float(f1_score(true, predicted, average="macro", zero_division=0)), 4
        ),
        "n": len(true),
    }


# ------------------------------------------------------------------------ baselines


def _tfidf_baseline(
    stage: str,
    frame: pd.DataFrame,
    train_mask: np.ndarray,
    test_mask: np.ndarray,
    model: routing.RoutingModel,
) -> list[str]:
    """Refit the TF-IDF + LR baseline for one stage and predict the test rows.

    The hyperparameters are the ones the baseline grid chose on the validation split
    during training, so this is the same baseline the training report quoted -- just
    scored on test.
    """
    chosen = model.baselines[stage]["tfidf_lr"]
    vectorizer = routing.new_vectorizer()
    train_features = vectorizer.fit_transform(frame["text"].to_numpy()[train_mask])
    estimator = LogisticRegression(
        C=chosen["C"],
        class_weight=chosen["class_weight"],
        max_iter=routing.LR_MAX_ITER,
    )
    estimator.fit(train_features, frame[stage].to_numpy()[train_mask])
    test_features = vectorizer.transform(frame["text"].to_numpy()[test_mask])
    return [str(label) for label in estimator.predict(test_features)]


def _majority_baseline(
    stage: str, frame: pd.DataFrame, train_mask: np.ndarray, n_test: int
) -> list[str]:
    """Always predict the most frequent training label for one stage."""
    label = str(pd.Series(frame[stage].to_numpy()[train_mask]).mode()[0])
    return [label] * n_test


# --------------------------------------------------------------------------- stages


def module_section(
    frame: pd.DataFrame,
    test_mask: np.ndarray,
    predictions: list[dict[str, Any]],
    baselines: dict[str, list[str]],
) -> dict[str, Any]:
    """KPI 1: module accuracy overall, per source, per module, plus a confusion matrix."""
    true = [str(label) for label in frame["module"].to_numpy()[test_mask]]
    predicted = [result["module"]["label"] for result in predictions]
    sources = [str(value) for value in frame["source"].to_numpy()[test_mask]]
    labels = sorted(set(true) | set(predicted))

    by_source: dict[str, Any] = {}
    for source in ("TRN-1500", "SYN-300"):
        keep = [index for index, value in enumerate(sources) if value == source]
        by_source[source] = _scores(
            [true[index] for index in keep], [predicted[index] for index in keep]
        )

    per_module = {}
    for module in sorted(set(true)):
        keep = [index for index, value in enumerate(true) if value == module]
        per_module[module] = {
            "accuracy": round(
                float(
                    accuracy_score(
                        [true[index] for index in keep],
                        [predicted[index] for index in keep],
                    )
                ),
                4,
            ),
            "n": len(keep),
        }

    # The product shows three candidate modules, so how often the right one is on
    # screen matters as much as whether it is ranked first.
    in_top_k = {
        f"top{k}": round(
            float(
                np.mean(
                    [
                        true[index]
                        in [entry["label"] for entry in result["module"]["top3"][:k]]
                        for index, result in enumerate(predictions)
                    ]
                )
            ),
            4,
        )
        for k in (1, 2, 3)
    }

    return {
        "overall": _scores(true, predicted),
        "by_source": by_source,
        "per_module": per_module,
        "module_in_top_k": in_top_k,
        "confusion_matrix": {
            "labels": labels,
            "matrix": confusion_matrix(true, predicted, labels=labels).tolist(),
        },
        "baselines": {
            name: _scores(true, values) for name, values in baselines.items()
        },
        "target": TARGET_MODULE_ACCURACY,
        "target_met": bool(_scores(true, predicted)["accuracy"] >= TARGET_MODULE_ACCURACY),
    }


def cascade_section(
    frame: pd.DataFrame,
    trn_mask: np.ndarray,
    predictions: list[dict[str, Any]],
    baselines: dict[str, dict[str, list[str]]],
    model: routing.RoutingModel,
) -> dict[str, Any]:
    """KPI 2: destination, tier and exact team on the 150 TRN test tickets."""
    true_destination = [str(v) for v in frame["destination"].to_numpy()[trn_mask]]
    true_tier = [str(v) for v in frame["tier"].to_numpy()[trn_mask]]
    true_team = [str(v) for v in frame["support_team"].to_numpy()[trn_mask]]

    predicted_destination = [r["destination"]["label"] for r in predictions]
    predicted_tier = [r["tier"]["label"] for r in predictions]
    predicted_team = [r["team"]["label"] for r in predictions]
    fallbacks = sum(1 for r in predictions if r["team"]["fallback"])

    # The number the overall destination accuracy would otherwise hide.
    shared = [index for index, value in enumerate(true_destination) if value != OWN_TEAM]
    shared_detail = {
        "n": len(shared),
        "recall": round(
            float(
                accuracy_score(
                    [true_destination[i] for i in shared],
                    [predicted_destination[i] for i in shared],
                )
            ),
            4,
        )
        if shared
        else 0.0,
        "predicted_shared_total": sum(
            1 for value in predicted_destination if value != OWN_TEAM
        ),
        "note": (
            f"{len(shared)} of {len(true_destination)} TRN test tickets go to a shared "
            f"team. A model that always answers '{OWN_TEAM}' scores "
            f"{round(1 - len(shared) / len(true_destination), 4)} overall and 0.0 here."
        ),
    }

    team_baselines = {}
    majority_team = model.majority_team
    team_baselines["majority"] = _scores(
        true_team, [majority_team] * len(true_team)
    ) | {"label": majority_team}
    # Compose the TF-IDF baseline's three stages into a team the same way the model
    # does, so the comparison is like for like rather than model-cascade vs single label.
    composed = [
        routing.team_for(
            baselines["module"]["tfidf_lr"][index],
            baselines["destination"]["tfidf_lr"][index],
            baselines["tier"]["tfidf_lr"][index],
            model,
        )[0]
        for index in range(len(true_team))
    ]
    team_baselines["tfidf_lr_cascade"] = _scores(true_team, composed)

    team_scores = _scores(true_team, predicted_team)
    return {
        "destination": {
            "model": _scores(true_destination, predicted_destination),
            "baselines": {
                name: _scores(true_destination, values)
                for name, values in baselines["destination"].items()
            },
            "shared_team_only": shared_detail,
        },
        "tier": {
            "model": _scores(true_tier, predicted_tier),
            "baselines": {
                name: _scores(true_tier, values)
                for name, values in baselines["tier"].items()
            },
        },
        "team": {
            "model": team_scores,
            "baselines": team_baselines,
            "fallback_used": fallbacks,
            "target": TARGET_TEAM_ACCURACY,
            "target_met": bool(team_scores["accuracy"] >= TARGET_TEAM_ACCURACY),
            "beats_majority": bool(
                team_scores["accuracy"] > team_baselines["majority"]["accuracy"]
            ),
        },
    }


def attribution_section(
    frame: pd.DataFrame,
    trn_mask: np.ndarray,
    predictions: list[dict[str, Any]],
    model: routing.RoutingModel,
) -> dict[str, Any]:
    """Exact-team accuracy with each stage replaced by its true label in turn.

    Three stages at roughly 0.8, 0.8 and 0.7 compose to about 0.45, and the overall
    number alone cannot say which stage to spend effort on. Feeding one stage the
    truth at a time does: the gap between a row and the all-oracle row is what that
    stage costs. The all-oracle row is also the ceiling the team lookup itself
    imposes, which is how the two unseen combinations show up.
    """
    texts = frame["text"].to_numpy()[trn_mask].tolist()
    true_module = [str(v) for v in frame["module"].to_numpy()[trn_mask]]
    true_destination = [str(v) for v in frame["destination"].to_numpy()[trn_mask]]
    true_tier = [str(v) for v in frame["tier"].to_numpy()[trn_mask]]
    true_team = [str(v) for v in frame["support_team"].to_numpy()[trn_mask]]

    predicted_module = [r["module"]["label"] for r in predictions]
    predicted_destination = [r["destination"]["label"] for r in predictions]
    predicted_tier = [r["tier"]["label"] for r in predictions]

    # Stages 2 and 3 re-run on the true module, isolating their own error.
    oracle_destination = [
        r["label"]
        for r in routing.stage_predict(
            "destination", texts, module_labels=true_module, model=model
        )
    ]
    oracle_tier = [
        r["label"]
        for r in routing.stage_predict(
            "tier", texts, module_labels=true_module, model=model
        )
    ]

    def team_accuracy(
        modules: Sequence[str], destinations: Sequence[str], tiers: Sequence[str]
    ) -> dict[str, Any]:
        teams, fallbacks = [], 0
        for index in range(len(true_team)):
            team, fallback = routing.team_for(
                modules[index], destinations[index], tiers[index], model
            )
            teams.append(team)
            fallbacks += int(fallback)
        return {
            "accuracy": round(float(accuracy_score(true_team, teams)), 4),
            "fallback_used": fallbacks,
        }

    return {
        "all_oracle": team_accuracy(true_module, true_destination, true_tier),
        "module_predicted_only": team_accuracy(
            predicted_module, true_destination, true_tier
        ),
        "destination_predicted_only": team_accuracy(
            true_module, oracle_destination, true_tier
        ),
        "tier_predicted_only": team_accuracy(true_module, true_destination, oracle_tier),
        "all_predicted": team_accuracy(
            predicted_module, predicted_destination, predicted_tier
        ),
        "destination_given_true_module": _scores(true_destination, oracle_destination),
        "tier_given_true_module": _scores(true_tier, oracle_tier),
        "note": (
            "'all_oracle' is the ceiling the team lookup imposes: anything below 1.0 "
            "there is a (module, destination, tier) combination that never appeared in "
            "TRN training and had to fall back."
        ),
    }


# -------------------------------------------------------------------- kpi-1 ladder

#: The stage-1 attempts the KPI-1 fallback ladder prescribes, in order. Each is fitted
#: on the 1,410 train rows, its C and class_weight chosen on validation, then scored on
#: test -- so the "best on validation" claim and the test numbers are both reproducible.
MODULE_ATTEMPTS: tuple[tuple[str, str, str], ...] = (
    ("baseline_emb_lr", "emb", "lr"),
    ("a_tfidf_lr", "tfidf", "lr"),
    ("b_emb_tfidf_lr", "emb_tfidf", "lr"),
    ("c_emb_tfidf_calibrated_svc", "emb_tfidf", "svc"),
    ("c_emb_calibrated_svc", "emb", "svc"),
    # P9x added the character n-gram block, which is what the shipped stage 1 now uses.
    ("d_emb_tfidf_char_lr", "emb_tfidf_char", "lr"),
    ("d_emb_tfidf_char_calibrated_svc", "emb_tfidf_char", "svc"),
    # P9y: the reference-data blocks (transaction-code one-hot, catalog message-code
    # module, per-module SOP similarity), searched by stage 1 only.
    ("e_emb_tfidf_codes_lr", "emb_tfidf_codes", "lr"),
    ("e_emb_tfidf_codes_calibrated_svc", "emb_tfidf_codes", "svc"),
    ("f_emb_tfidf_char_codes_lr", "emb_tfidf_char_codes", "lr"),
    ("f_emb_tfidf_char_codes_calibrated_svc", "emb_tfidf_char_codes", "svc"),
    ("g_emb_tfidf_char_codes_sop_lr", "emb_tfidf_char_codes_sop", "lr"),
    ("g_emb_tfidf_char_codes_sop_calibrated_svc", "emb_tfidf_char_codes_sop", "svc"),
)


def module_attempts(
    frame: pd.DataFrame,
    train_mask: np.ndarray,
    val_mask: np.ndarray,
    test_mask: np.ndarray,
) -> dict[str, Any]:
    """Refit every stage-1 attempt and report validation *and* test numbers.

    KPI 1 was missed, so the prescribed ladder has to be shown rather than asserted:
    this refits each representation from scratch, tunes it on validation exactly as
    training does, and reports what it scores on test. The winner here is the
    configuration ``app.routing`` actually saved.
    """
    embeddings = embed(frame["text"].tolist())
    texts = frame["text"].to_numpy()
    labels = frame["module"].to_numpy()
    modules = sorted(frame["module"].unique())

    catalog = routing.load_routing_catalog()
    results: dict[str, Any] = {}
    for name, features, family in MODULE_ATTEMPTS:
        vectorizer = routing.new_vectorizer(features, catalog)
        vectorizer.fit(texts[train_mask].tolist())

        def build(mask: np.ndarray) -> Any:
            if features == "tfidf":
                return vectorizer.transform(texts[mask].tolist())
            return routing.build_features(
                embeddings[mask],
                features=features,
                vectorizer=vectorizer,
                texts=texts[mask].tolist(),
                module_labels=None,
                modules=modules,
            )

        train_features, val_features, test_features = (
            build(train_mask),
            build(val_mask),
            build(test_mask),
        )
        best: dict[str, Any] | None = None
        for C in routing.C_GRID:
            for class_weight in routing.CLASS_WEIGHTS:
                estimator, accuracy, macro_f1 = routing.fit_and_score(
                    family,
                    C,
                    class_weight,
                    train_features,
                    labels[train_mask],
                    val_features,
                    labels[val_mask],
                )
                if best is None or accuracy > best["val_accuracy"]:
                    best = {
                        "C": C,
                        "class_weight": class_weight,
                        "val_accuracy": round(accuracy, 4),
                        "val_macro_f1": round(macro_f1, 4),
                        "estimator": estimator,
                    }
        assert best is not None
        predicted = [str(label) for label in best.pop("estimator").predict(test_features)]
        results[name] = {
            "features": features,
            "family": family,
            **best,
            "test": _scores([str(label) for label in labels[test_mask]], predicted),
        }
    return results


# --------------------------------------------------------------------------- report


def print_report(metrics: dict[str, Any]) -> None:
    """Print the compact stage-vs-baseline table and the KPI verdicts."""
    module = metrics["module"]
    cascade = metrics["cascade"]

    print("P3 routing - test split")
    print(f"  {DATA_NOTE}")
    print()
    print("  stage           n    model_acc  model_mF1  |  majority  tfidf_lr")
    print("  ------------  -----  ---------  ---------  |  --------  --------")
    rows = [
        ("module", module["overall"], module["baselines"]),
        ("destination", cascade["destination"]["model"], cascade["destination"]["baselines"]),
        ("tier", cascade["tier"]["model"], cascade["tier"]["baselines"]),
    ]
    for name, scores, baseline in rows:
        print(
            f"  {name:<12}  {scores['n']:>5}  {scores['accuracy']:>9.4f}  "
            f"{scores['macro_f1']:>9.4f}  |  "
            f"{baseline['majority']['accuracy']:>8.4f}  "
            f"{baseline['tfidf_lr']['accuracy']:>8.4f}"
        )
    team = cascade["team"]
    print(
        f"  {'exact team':<12}  {team['model']['n']:>5}  {team['model']['accuracy']:>9.4f}  "
        f"{team['model']['macro_f1']:>9.4f}  |  "
        f"{team['baselines']['majority']['accuracy']:>8.4f}  "
        f"{team['baselines']['tfidf_lr_cascade']['accuracy']:>8.4f}"
    )
    print()

    print("  module by source")
    for source, scores in module["by_source"].items():
        print(
            f"    {source:<10} n={scores['n']:<4} acc={scores['accuracy']:.4f} "
            f"macro_f1={scores['macro_f1']:.4f}"
        )
    top = module["module_in_top_k"]
    print(
        f"    module in top-1 {top['top1']:.4f}   top-2 {top['top2']:.4f}   "
        f"top-3 {top['top3']:.4f}"
    )
    print()

    shared = cascade["destination"]["shared_team_only"]
    print(
        f"  stage 2 on shared-team tickets only: {shared['recall']:.4f} "
        f"({int(round(shared['recall'] * shared['n']))}/{shared['n']}); the model "
        f"predicted a shared team {shared['predicted_shared_total']} times in total"
    )
    print(f"  team lookup fell back {team['fallback_used']} time(s)")
    print()

    attribution = metrics["attribution"]
    print("  exact team with one stage given the true label (150 TRN test tickets)")
    for key in (
        "all_oracle",
        "module_predicted_only",
        "destination_predicted_only",
        "tier_predicted_only",
        "all_predicted",
    ):
        entry = attribution[key]
        print(f"    {key:<28} {entry['accuracy']:.4f}   fallback {entry['fallback_used']}")
    print()

    ladder = metrics["module"].get("kpi1_attempts")
    if ladder:
        print("  KPI-1 fallback ladder (stage 1 only; C tuned on validation each time)")
        print("    attempt                        val_acc  |  test_acc  test_mF1")
        print("    ---------------------------  ---------  |  --------  --------")
        for name, entry in ladder.items():
            print(
                f"    {name:<27}  {entry['val_accuracy']:>9.4f}  |  "
                f"{entry['test']['accuracy']:>8.4f}  {entry['test']['macro_f1']:>8.4f}"
            )
        best = max(ladder.items(), key=lambda item: item[1]["val_accuracy"])
        print(f"    kept (best on validation): {best[0]}")
        print()

    verdict = metrics["kpi"]
    for name, entry in verdict.items():
        mark = "MET" if entry["met"] else "MISSED"
        print(
            f"  {name}: {entry['value']:.4f} vs target {entry['target']:.2f}  -> {mark}"
        )
    print()
    print("  All data is synthetic; these are smoke tests of the pipeline, not accuracy.")


# ----------------------------------------------------------------------------- main


def run(*, attempts: bool = True) -> dict[str, Any]:
    """Score the saved routing model on the test split and merge the metrics.

    ``attempts`` also refits the KPI-1 fallback ladder, which costs about 40 seconds
    and is what makes "(c) was best on validation" checkable rather than asserted.
    """
    model = routing.load()
    frame = routing.load_frame()

    is_train = (frame["split"] == "train").to_numpy()
    is_test = (frame["split"] == "test").to_numpy()
    is_trn = (frame["source"] == TRN).to_numpy()
    trn_test = is_test & is_trn
    trn_train = is_train & is_trn

    predictions = routing.predict_batch(
        frame["text"].to_numpy()[is_test].tolist(), model
    )
    trn_positions = [
        index
        for index, source in enumerate(frame["source"].to_numpy()[is_test])
        if source == TRN
    ]
    trn_predictions = [predictions[index] for index in trn_positions]

    module_baselines = {
        "majority": _majority_baseline("module", frame, is_train, int(is_test.sum())),
        "tfidf_lr": _tfidf_baseline("module", frame, is_train, is_test, model),
    }
    cascade_baselines = {
        stage: {
            "majority": _majority_baseline(
                stage, frame, trn_train, int(trn_test.sum())
            ),
            "tfidf_lr": _tfidf_baseline(stage, frame, trn_train, trn_test, model),
        }
        for stage in ("destination", "tier")
    }
    # The composed team baseline needs a module prediction for the TRN test rows too.
    cascade_baselines["module"] = {
        "tfidf_lr": [module_baselines["tfidf_lr"][index] for index in trn_positions]
    }

    module_metrics = module_section(frame, is_test, predictions, module_baselines)
    if attempts:
        module_metrics["kpi1_attempts"] = module_attempts(
            frame, is_train, (frame["split"] == "validation").to_numpy(), is_test
        )
    cascade_metrics = cascade_section(
        frame, trn_test, trn_predictions, cascade_baselines, model
    )
    attribution = attribution_section(frame, trn_test, trn_predictions, model)

    metrics = {
        "model": {
            "trained_at": model.trained_at,
            "sklearn_version": model.sklearn_version,
            "embed_model": model.embed_model,
            "stages": model.hyperparameters(),
            "team_combinations": len(model.team_lookup),
        },
        "module": module_metrics,
        "cascade": cascade_metrics,
        "attribution": attribution,
        "kpi": {
            "kpi1_module_accuracy_195": {
                "value": module_metrics["overall"]["accuracy"],
                "target": TARGET_MODULE_ACCURACY,
                "met": module_metrics["target_met"],
            },
            "kpi2_exact_team_accuracy_150": {
                "value": cascade_metrics["team"]["model"]["accuracy"],
                "target": TARGET_TEAM_ACCURACY,
                "met": cascade_metrics["team"]["target_met"],
            },
        },
        "note": (
            "Module is scored on all 195 test tickets; destination, tier and team on "
            "the 150 TRN test tickets only, because all 300 SYN tickets are L2 routed "
            "to their own module team."
        ),
    }
    update_metrics("routing", metrics)
    return metrics


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate three-stage routing.")
    parser.add_argument(
        "--no-attempts",
        action="store_true",
        help="skip refitting the KPI-1 fallback ladder (saves about 40 seconds)",
    )
    args = parser.parse_args(argv)
    try:
        metrics = run(attempts=not args.no_attempts)
    except routing.RoutingNotTrained as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print_report(metrics)
    return 0


if __name__ == "__main__":
    sys.exit(main())
