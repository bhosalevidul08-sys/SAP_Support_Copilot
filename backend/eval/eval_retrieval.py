"""KPI 3 -- similar-incident retrieval, measured two ways.

**The automatic proxy.** For each of the 150 TRN test tickets, retrieve 5 neighbours
from the *training* split only, then compare the query's recorded root cause with each
neighbour's recorded root cause by cosine similarity of their embeddings. A query
counts as a hit if any neighbour clears the threshold. Three thresholds are reported
because the right one is a judgement call, and quoting a single number would hide how
sensitive the result is.

This is a proxy, not a ground truth: it measures whether retrieved tickets *talk about*
the same kind of cause, using the same embedding model that did the retrieving. Two
tickets can share a root cause and word it differently, and vice versa.

**The SME sheet.** The real measure is a human one, so the script also writes 50
stratified test tickets with their neighbours to ``grading/retrieval_50.csv`` for an SME
to mark. ``sme_hit_rate`` stays ``null`` in the metrics file until P9 imports the grades.

Run as::

    python -m eval.eval_retrieval
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from typing import Any

import numpy as np
import pandas as pd

from app.embed import embed
from app.retrieve import similar
from app.text import incident_text

from .common import (
    DATA_NOTE,
    load_unified,
    stratified_sample,
    test_rows,
    update_metrics,
    write_grading_sheet,
)

#: Neighbours retrieved per query.
K = 5

#: Root-cause cosine thresholds the hit rate is reported at.
THRESHOLDS = (0.5, 0.6, 0.7)

#: Rows in the SME grading sheet.
SME_ROWS = 50

#: Columns an SME fills in. Their presence is what stops a rerun overwriting the sheet.
GRADE_COLUMNS = ("sme_hit", "notes")

#: Scoring uses TRN only: SYN tickets are all L2 with their own 15 team names.
SOURCE = "TRN-1500"


def run_queries(frame: pd.DataFrame) -> list[dict[str, Any]]:
    """Retrieve neighbours for every TRN test ticket, under the leakage guard."""
    queries = test_rows(frame, source=SOURCE)
    results: list[dict[str, Any]] = []
    for row in queries.to_dict(orient="records"):
        incident_id = str(row["incident_id"])
        neighbours = similar(
            incident_text(row), k=K, train_only=True, exclude_id=incident_id
        )
        results.append(
            {
                "incident_id": incident_id,
                "module": str(row["module"]),
                "description": incident_text(row),
                "likely_root_cause": str(row["likely_root_cause"]),
                "neighbours": neighbours,
            }
        )
    return results


def score_root_causes(results: list[dict[str, Any]]) -> np.ndarray:
    """Return a ``(n_queries, K)`` matrix of root-cause cosine similarities.

    Missing neighbours (a query that returned fewer than ``K``) score ``-1`` so they
    can never count as a hit at any threshold.
    """
    texts: list[str] = []
    for result in results:
        texts.append(result["likely_root_cause"])
        texts.extend(neighbour["likely_root_cause"] for neighbour in result["neighbours"])
    # One batched, cached embed call for everything, query causes and neighbour causes
    # alike; duplicates are resolved by the cache rather than re-encoded.
    vectors = embed(texts)

    matrix = np.full((len(results), K), -1.0, dtype=np.float32)
    cursor = 0
    for index, result in enumerate(results):
        query_vector = vectors[cursor]
        cursor += 1
        for position in range(len(result["neighbours"])):
            matrix[index, position] = float(query_vector @ vectors[cursor])
            cursor += 1
    return matrix


def summarise(results: list[dict[str, Any]], causes: np.ndarray) -> dict[str, Any]:
    """Compute the proxy hit rates and the two sanity metrics."""
    best_per_query = causes.max(axis=1)
    hit_rates = {
        f"{threshold:.1f}": round(float((best_per_query >= threshold).mean()), 4)
        for threshold in THRESHOLDS
    }

    top1_scores = [
        result["neighbours"][0]["score"] for result in results if result["neighbours"]
    ]
    same_module = [
        result["neighbours"][0]["module"] == result["module"]
        for result in results
        if result["neighbours"]
    ]
    # Top-1 alone understates things badly here: modules overlap in subject matter, so
    # an MM goods-movement ticket legitimately retrieves a WM or PP one first. Whether
    # the module appears anywhere in the 5 is the more honest signal.
    any_same_module = [
        any(neighbour["module"] == result["module"] for neighbour in result["neighbours"])
        for result in results
        if result["neighbours"]
    ]
    top1_sources = Counter(
        result["neighbours"][0]["source"] for result in results if result["neighbours"]
    )
    returned_k = [len(result["neighbours"]) for result in results]

    return {
        "n_queries": len(results),
        "source": SOURCE,
        "split": "test",
        "k": K,
        "train_only": True,
        "root_cause_hit_rate": hit_rates,
        "mean_best_root_cause_similarity": round(float(best_per_query.mean()), 4),
        "mean_top1_score": round(float(np.mean(top1_scores)), 4) if top1_scores else 0.0,
        "top1_same_module_rate": round(float(np.mean(same_module)), 4) if same_module else 0.0,
        "any_same_module_rate": (
            round(float(np.mean(any_same_module)), 4) if any_same_module else 0.0
        ),
        "top1_source_mix": dict(top1_sources),
        "min_neighbours_returned": int(min(returned_k)) if returned_k else 0,
        "proxy_note": (
            "Root-cause agreement is scored by embedding cosine with the same model that "
            "performed the retrieval, so it measures topical overlap, not correctness. "
            "sme_hit_rate is the real KPI 3 number."
        ),
    }


def build_sme_sheet(results: list[dict[str, Any]], frame: pd.DataFrame) -> pd.DataFrame:
    """Build the 50-row grading sheet, spread evenly across modules."""
    index = {result["incident_id"]: result for result in results}
    queries = test_rows(frame, source=SOURCE)
    chosen = stratified_sample(queries, SME_ROWS, by="module")

    rows: list[dict[str, Any]] = []
    for row in chosen.to_dict(orient="records"):
        incident_id = str(row["incident_id"])
        result = index[incident_id]
        record: dict[str, Any] = {
            "incident_id": incident_id,
            "module": result["module"],
            "description": result["description"],
            "true_root_cause": result["likely_root_cause"],
        }
        for position in range(K):
            slot = position + 1
            neighbour = (
                result["neighbours"][position]
                if position < len(result["neighbours"])
                else None
            )
            record[f"n{slot}_id"] = neighbour["id"] if neighbour else ""
            record[f"n{slot}_score"] = (
                round(float(neighbour["score"]), 4) if neighbour else ""
            )
            record[f"n{slot}_root_cause"] = neighbour["likely_root_cause"] if neighbour else ""
        # Left blank on purpose: this is what the SME fills in.
        record["sme_hit"] = ""
        record["notes"] = ""
        rows.append(record)

    return pd.DataFrame(rows)


def print_report(summary: dict[str, Any], causes: np.ndarray, sheet_path: str) -> None:
    """Print the proxy table."""
    print("KPI 3 - similar-incident retrieval (automatic proxy)")
    print(f"  {DATA_NOTE}")
    print()
    print(
        f"  {summary['n_queries']} {summary['source']} test tickets, k={summary['k']}, "
        f"neighbours restricted to split=train, query ticket excluded"
    )
    print()
    print("  root-cause threshold   hit rate   queries hit")
    print("  --------------------   --------   -----------")
    best = causes.max(axis=1)
    for threshold in THRESHOLDS:
        rate = summary["root_cause_hit_rate"][f"{threshold:.1f}"]
        print(
            f"  cosine >= {threshold:.1f}          "
            f"{rate * 100:6.1f}%      {int((best >= threshold).sum()):3d}/{len(best)}"
        )
    print()
    print(f"  mean best root-cause similarity   {summary['mean_best_root_cause_similarity']:.4f}")
    print(f"  mean top-1 retrieval score        {summary['mean_top1_score']:.4f}")
    print(f"  top-1 neighbour in same module    {summary['top1_same_module_rate'] * 100:.1f}%")
    print(f"  module present anywhere in top 5  {summary['any_same_module_rate'] * 100:.1f}%")
    print(f"  top-1 source mix                  {summary['top1_source_mix']}")
    print()
    print(f"  SME sheet: {sheet_path}")
    print("  sme_hit_rate stays null in metrics.json until P9 imports the grades.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate similar-incident retrieval.")
    parser.add_argument(
        "--no-sheet", action="store_true", help="skip writing the SME grading sheet"
    )
    args = parser.parse_args(argv)

    frame = load_unified()
    results = run_queries(frame)
    causes = score_root_causes(results)
    summary = summarise(results, causes)

    sheet_label = "not written"
    if not args.no_sheet:
        sheet = build_sme_sheet(results, frame)
        path, diverted = write_grading_sheet(sheet, "retrieval_50.csv", GRADE_COLUMNS)
        sheet_label = str(path.relative_to(path.parents[2]))
        if diverted:
            sheet_label += "  (existing sheet already graded; wrote a _new copy)"
        summary["sme_sheet"] = path.name
        summary["sme_sheet_rows"] = int(len(sheet))

    summary["sme_hit_rate"] = None
    update_metrics("retrieval", summary)
    print_report(summary, causes, sheet_label)
    return 0


if __name__ == "__main__":
    sys.exit(main())
