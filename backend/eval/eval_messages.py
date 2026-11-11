"""KPI: SAP message detection and message-to-SOP linking.

Two numbers, both measured on the live index through the same functions the API calls,
so what is reported is what the app actually serves:

* **Detection rate** -- the ticket's own ``message_code`` is found in its description by
  :func:`app.retrieve.find_codes`. Exact regex matching, so this is really a test that
  the pattern survives every spelling in the corpus.
* **SOP-link accuracy** -- the found entry's ``linked_sop_id`` equals the ticket's
  ``sop_id``. This is the interesting one: the link is computed at index time from text
  alone and never reads the ``sop_id`` column it is scored against.

Reported on the 45 SYN test tickets, with all 300 SYN tickets alongside as context.
Only SYN tickets carry message codes at all; no TRN description contains one, which
``--false-positives`` checks separately.

``--sweep`` compares the linking variants on the SYN **train + validation** tickets
only. The test split is never used to choose anything.

Run as::

    python -m eval.eval_messages
    python -m eval.eval_messages --sweep
"""

from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from typing import Any, Iterable, Sequence

import numpy as np
import pandas as pd

from app import retrieve
from app.config import get_settings
from app.embed import embed
from app.ingest import (
    build_message_records,
    build_sop_records,
    load_catalog_sheet,
    load_sop_steps,
)

from .common import load_unified, read_metrics, update_metrics

#: SOP-link accuracy this step has to reach on the held-out test tickets.
TARGET_SOP_LINK = 0.70

#: What the stored link text is, for the record in ``metrics.json``.
LINK_TEXT_DESCRIPTION = "message text + issue_category (code and module dropped)"

PROXY_NOTE = (
    "Synthetic data. Detection is exact regex matching against the 90-code catalog, so "
    "it measures pattern coverage, not language understanding. The SOP link is computed "
    "from embeddings of the message text and the SOP text only; the sop_id column it is "
    "scored against is never read at index time."
)


# ----------------------------------------------------------------------- scoring


def score_rows(rows: pd.DataFrame) -> dict[str, Any]:
    """Score detection and SOP linking over ``rows`` of the unified frame.

    Every row is scored through :mod:`app.retrieve`, which is what the API uses.
    """
    detected = 0
    linked = 0
    linked_of_detected = 0
    per_module: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    misses: list[dict[str, str]] = []

    for row in rows.to_dict(orient="records"):
        wanted = retrieve.normalise_code(row["message_code"])
        module = str(row["module"])
        found = retrieve.find_codes(str(row["description"]))
        entry = next(
            (e for e in found if retrieve.normalise_code(e["code"]) == wanted), None
        )
        per_module[module][1] += 1
        if entry is None:
            continue
        detected += 1
        if entry["linked_sop"]["sop_id"] == str(row["sop_id"]):
            linked += 1
            linked_of_detected += 1
            per_module[module][0] += 1
        elif len(misses) < 60:
            misses.append(
                {
                    "incident_id": str(row["incident_id"]),
                    "module": module,
                    "code": str(entry["code"]),
                    "expected_sop": str(row["sop_id"]),
                    "linked_sop": str(entry["linked_sop"]["sop_id"]),
                }
            )

    total = int(len(rows))
    return {
        "n": total,
        "detected": detected,
        "detection_rate": round(detected / total, 4) if total else 0.0,
        "sop_link_hits": linked,
        # Accuracy over every ticket, so a detection miss counts as a link miss too.
        "sop_link_accuracy": round(linked / total, 4) if total else 0.0,
        "sop_link_accuracy_of_detected": (
            round(linked_of_detected / detected, 4) if detected else 0.0
        ),
        "per_module_sop_link": {
            module: {"hits": hits, "n": count, "accuracy": round(hits / count, 4)}
            for module, (hits, count) in sorted(per_module.items())
        },
        "link_misses": misses,
    }


def false_positive_rate(rows: pd.DataFrame) -> dict[str, Any]:
    """How often a catalog code is found in a TRN ticket, which quotes none.

    Several catalog codes are bare digit pairs ("00 003", "06 403"), so this is the
    guard that the detection regex is not firing on company codes and document numbers.
    """
    offenders: dict[str, list[str]] = {}
    for row in rows.to_dict(orient="records"):
        found = retrieve.find_codes(str(row["description"]))
        if found:
            offenders[str(row["incident_id"])] = [entry["code"] for entry in found]
    total = int(len(rows))
    return {
        "n": total,
        "tickets_with_a_match": len(offenders),
        "false_positive_rate": round(len(offenders) / total, 4) if total else 0.0,
        "examples": dict(list(offenders.items())[:5]),
    }


# ------------------------------------------------------------------------- sweep

#: Candidate message-side link texts. ``code`` and ``module`` are the two things that
#: can be dropped: the code carries no procedural meaning, and the module is already a
#: hard filter, so repeating it pulls every message in a module towards one wording.
MESSAGE_VARIANTS: dict[str, tuple[bool, bool, bool]] = {
    # name: (include code, include issue_category, include module)
    "code+text+issue+module": (True, True, True),
    "code+text+issue": (True, True, False),
    "code+text+module": (True, False, True),
    "code+text": (True, False, False),
    "text+issue": (False, True, False),
    "text": (False, False, False),
}

#: Candidate weights on the SOP title against the SOP title-plus-steps document.
TITLE_WEIGHTS = (0.0, 0.25, 0.5, 0.75, 1.0)


def _message_text(metadata: dict[str, Any], variant: tuple[bool, bool, bool]) -> str:
    """Build one candidate link text for a catalog message."""
    with_code, with_issue, with_module = variant
    code = str(metadata.get("code", ""))
    text = str(metadata.get("text", ""))
    parts = [f"{code} - {text}." if with_code else f"{text}."]
    if with_issue:
        parts.append(f"Issue: {metadata.get('issue_category', '')}.")
    if with_module:
        parts.append(f"Module: {metadata.get('module', '')}.")
    return " ".join(parts)


def _link_map(
    message_vectors: np.ndarray,
    message_modules: Sequence[str],
    codes: Sequence[str],
    sop_ids: Sequence[str],
    sop_modules: np.ndarray,
    sop_vectors: np.ndarray,
) -> dict[str, str]:
    """Return ``normalised code -> linked SOP id`` for one variant."""
    scores = message_vectors @ sop_vectors.T
    linked: dict[str, str] = {}
    for position, code in enumerate(codes):
        candidates = np.flatnonzero(sop_modules == message_modules[position])
        if candidates.size == 0:
            candidates = np.arange(len(sop_ids))
        best = int(candidates[int(np.argmax(scores[position, candidates]))])
        linked[retrieve.normalise_code(code)] = str(sop_ids[best])
    return linked


def _accuracy(linked: dict[str, str], pairs: Iterable[tuple[str, str]]) -> tuple[int, int]:
    """``(hits, total)`` of a link map against ``(normalised code, sop_id)`` pairs."""
    pairs = list(pairs)
    hits = sum(1 for code, sop_id in pairs if linked.get(code) == sop_id)
    return hits, len(pairs)


def sweep() -> list[dict[str, Any]]:
    """Compare linking variants on SYN train + validation tickets only.

    Returns one row per variant, best train+validation accuracy first. The test split
    is deliberately not scored here: the whole point of the sweep is to choose without
    seeing it.
    """
    settings = get_settings()
    catalog = load_catalog_sheet(settings, "Message_Catalog")
    _, _, message_meta = build_message_records(catalog)
    sop_ids, sop_documents, sop_meta = build_sop_records(
        load_sop_steps(settings), load_catalog_sheet(settings, "SOP_Catalog")
    )
    titles = [str(meta.get("title", "")) for meta in sop_meta]
    sop_modules = np.array([str(meta.get("module", "")) for meta in sop_meta])

    unified = load_unified(settings)
    syn = unified[unified["source"] == "SYN-300"]
    selection = syn[syn["split"].isin(["train", "validation"])]
    pairs = [
        (retrieve.normalise_code(row["message_code"]), str(row["sop_id"]))
        for row in selection.to_dict(orient="records")
    ]

    codes = [str(meta.get("code", "")) for meta in message_meta]
    modules = [str(meta.get("module", "")) for meta in message_meta]

    # One embed call for every text any variant needs; the disk cache does the rest.
    message_texts = {
        name: [_message_text(dict(meta), variant) for meta in message_meta]
        for name, variant in MESSAGE_VARIANTS.items()
    }
    flat = [text for texts in message_texts.values() for text in texts]
    vectors = embed(flat + titles + list(sop_documents))
    message_vectors: dict[str, np.ndarray] = {}
    offset = 0
    for name, texts in message_texts.items():
        message_vectors[name] = vectors[offset : offset + len(texts)]
        offset += len(texts)
    title_vectors = vectors[offset : offset + len(titles)]
    document_vectors = vectors[offset + len(titles) :]

    results: list[dict[str, Any]] = []
    for name in MESSAGE_VARIANTS:
        for weight in TITLE_WEIGHTS:
            blended = weight * title_vectors + (1.0 - weight) * document_vectors
            linked = _link_map(
                message_vectors[name], modules, codes, sop_ids, sop_modules, blended
            )
            hits, total = _accuracy(linked, pairs)
            results.append(
                {
                    "message_text": name,
                    "title_weight": weight,
                    "hits": hits,
                    "n": total,
                    "accuracy": round(hits / total, 4) if total else 0.0,
                }
            )
    # A variant's worst score across the weight grid, as a stability signal: 255
    # tickets is small enough that a single high cell is as likely to be noise as
    # signal, so a variant that holds up at every weight is worth more than a spike.
    worst = {
        name: min(row["accuracy"] for row in results if row["message_text"] == name)
        for name in MESSAGE_VARIANTS
    }
    for row in results:
        row["variant_worst_accuracy"] = worst[row["message_text"]]
    results.sort(key=lambda row: (-row["accuracy"], row["message_text"], row["title_weight"]))
    return results


def print_sweep(results: Sequence[dict[str, Any]]) -> None:
    """Print the sweep table, by raw accuracy and by stability across the weight grid."""
    print("\nmessage-to-SOP linking variants, scored on SYN train + validation (255 tickets)")
    print("the test split is never scored here; weight 1.0 is title only, 0.0 is title+steps\n")
    print(f"{'message link text':<24} {'title weight':>13} {'accuracy':>20} {'variant floor':>15}")
    print("-" * 76)
    for row in results:
        print(
            f"{row['message_text']:<24} {row['title_weight']:>13.2f} "
            f"{row['hits']:>8}/{row['n']} {row['accuracy']:>9.1%} "
            f"{row['variant_worst_accuracy']:>14.1%}"
        )
    best = results[0]
    print(
        f"\nhighest single cell: {best['message_text']} at title weight "
        f"{best['title_weight']:.2f} ({best['accuracy']:.1%}), but that variant drops to "
        f"{best['variant_worst_accuracy']:.1%} elsewhere on the grid."
    )
    steadiest = max(results, key=lambda row: (row["variant_worst_accuracy"], row["accuracy"]))
    shipped_weight = float(get_settings().link_title_weight)
    shipped = next(
        (
            row
            for row in results
            if row["message_text"] == steadiest["message_text"]
            and row["title_weight"] == shipped_weight
        ),
        steadiest,
    )
    print(
        f"highest floor:       {steadiest['message_text']} "
        f"({steadiest['variant_worst_accuracy']:.1%} at its worst weight, "
        f"{steadiest['accuracy']:.1%} at its best) -- this is what ships, at the "
        f"configured weight {shipped['title_weight']:.2f} ({shipped['accuracy']:.1%})."
    )


# --------------------------------------------------------------------------- run


def run(*, with_sweep: bool = False) -> dict[str, Any]:
    """Score the messages KPI, write the metrics section and print the tables."""
    settings = get_settings()
    unified = load_unified(settings)
    syn = unified[unified["source"] == "SYN-300"]
    trn_test = unified[(unified["source"] == "TRN-1500") & (unified["split"] == "test")]

    test = score_rows(syn[syn["split"] == "test"])
    train_validation = score_rows(syn[syn["split"].isin(["train", "validation"])])
    everything = score_rows(syn)
    false_positives = false_positive_rate(trn_test)

    catalog = retrieve.catalog()
    section: dict[str, Any] = {
        "catalog_codes": len(catalog.entries),
        "non_message_identifiers": sum(
            1 for entry in catalog.entries.values() if entry["kind_note"]
        ),
        "link_text": LINK_TEXT_DESCRIPTION,
        "link_title_weight": float(settings.link_title_weight),
        "target_sop_link_accuracy": TARGET_SOP_LINK,
        "test": test,
        "train_validation": train_validation,
        "all_syn": everything,
        "trn_test_false_positives": false_positives,
        "target_met": test["sop_link_accuracy"] >= TARGET_SOP_LINK,
        "proxy_note": PROXY_NOTE,
    }
    if with_sweep:
        results = sweep()
        section["sweep"] = results
        print_sweep(results)
    else:
        # The sweep takes ~2 min and is the provenance of ``link_title_weight``, so a
        # plain run (as ``eval.run_all`` makes) carries forward whatever ``--sweep``
        # last recorded instead of dropping it: ``update_metrics`` replaces a whole
        # section, and an absent key here would silently delete that history.
        previous = read_metrics().get("messages", {}).get("sweep")
        if previous:
            section["sweep"] = previous

    update_metrics("messages", section)

    print("\nmessage detection and SOP linking")
    print(f"{'split':<26} {'n':>5} {'detection':>12} {'SOP link':>16}")
    print("-" * 62)
    for label, scored in (
        ("SYN test (held out)", test),
        ("SYN train+validation", train_validation),
        ("SYN all 300", everything),
    ):
        print(
            f"{label:<26} {scored['n']:>5} "
            f"{scored['detected']:>4}/{scored['n']} {scored['detection_rate']:>6.1%} "
            f"{scored['sop_link_hits']:>5}/{scored['n']} {scored['sop_link_accuracy']:>6.1%}"
        )
    print(
        f"\nfalse positives on {false_positives['n']} TRN test tickets: "
        f"{false_positives['tickets_with_a_match']} "
        f"({false_positives['false_positive_rate']:.1%})"
    )
    verdict = "MET" if section["target_met"] else "MISSED"
    print(
        f"target: SOP-link accuracy >= {TARGET_SOP_LINK:.0%} on the test tickets -- "
        f"{verdict} at {test['sop_link_accuracy']:.1%}"
    )

    weakest = [
        (module, scored)
        for module, scored in sorted(
            test["per_module_sop_link"].items(), key=lambda item: item[1]["accuracy"]
        )
        if scored["accuracy"] < 1.0
    ]
    if weakest:
        print("\nmodules the link misses on the test split:")
        for module, scored in weakest:
            print(f"  {module:<8} {scored['hits']}/{scored['n']} {scored['accuracy']:>6.1%}")

    print(f"\n{PROXY_NOTE}")
    return section


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Score SAP message detection and linking.")
    parser.add_argument(
        "--sweep",
        action="store_true",
        help="also compare linking variants on SYN train + validation tickets",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)
    run(with_sweep=args.sweep)
    return 0


if __name__ == "__main__":
    sys.exit(main())
