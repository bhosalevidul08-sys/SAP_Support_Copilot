"""Likely root causes, ranked from retrieved neighbours. Deterministic, no LLM.

The two halves of the corpus carry their root cause differently, so they are ranked
differently:

* **SYN tickets** have a ``root_cause_category`` -- a small controlled vocabulary. Those
  are summed: three neighbours agreeing on "Period control" is stronger evidence than
  one, and the sum says so.
* **TRN tickets** have only ``likely_root_cause`` free text, one sentence per ticket and
  no two spelled quite the same. Each sentence starts as its own candidate and
  near-duplicates are merged by embedding similarity, so "Posting period was not open
  for the account type" and "The posting period for account type S was closed" become
  one candidate with twice the weight rather than two thirds of the answer.

The weights are evidence shares over the items actually shown, not probabilities. They
exist so the UI can draw a bar; nothing downstream decides anything from them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

import numpy as np

from .embed import embed
from .text import clean_text

#: Cosine similarity at which two free-text root causes are treated as the same cause.
#: 0.85 on MiniLM is tight enough that two genuinely different causes in one module stay
#: apart, and loose enough to merge the same cause written two ways.
MERGE_THRESHOLD = 0.85

#: How many causes are ever shown. Three fits a sidebar and matches what the evidence
#: supports: with k=5 neighbours, a fourth cause is backed by one ticket.
TOP_K = 3

_TRAILING_PUNCTUATION = re.compile(r"[\s.;:]+$")


@dataclass(slots=True)
class _Candidate:
    """One cause under consideration, before the field is cut to :data:`TOP_K`."""

    label: str
    kind: str
    weight: float
    evidence_ids: list[str] = field(default_factory=list)

    def absorb(self, other: "_Candidate") -> None:
        """Fold ``other`` into this candidate, keeping this one's label."""
        self.weight += other.weight
        for incident_id in other.evidence_ids:
            if incident_id not in self.evidence_ids:
                self.evidence_ids.append(incident_id)


def _merge_key(text: str) -> str:
    """Normalise a root-cause sentence for exact-duplicate detection."""
    return _TRAILING_PUNCTUATION.sub("", " ".join(text.lower().split()))


def _score_of(neighbour: Mapping[str, Any]) -> float:
    """The similarity to weight a neighbour by, floored at zero.

    A neighbour with a non-positive score is no evidence at all, and letting a negative
    cosine subtract weight from a cause would be meaningless.
    """
    try:
        return max(0.0, float(neighbour.get("score") or 0.0))
    except (TypeError, ValueError):
        return 0.0


def _collect(
    neighbours: Sequence[Mapping[str, Any]],
) -> tuple[dict[str, _Candidate], list[_Candidate]]:
    """Split neighbours into summed category candidates and one candidate per text."""
    categories: dict[str, _Candidate] = {}
    texts: list[_Candidate] = []

    for neighbour in neighbours:
        weight = _score_of(neighbour)
        if weight <= 0.0:
            continue
        incident_id = str(neighbour.get("id", ""))
        category = clean_text(neighbour.get("root_cause_category"))
        if category:
            existing = categories.get(category)
            if existing is None:
                categories[category] = _Candidate(
                    label=category, kind="category", weight=weight, evidence_ids=[incident_id]
                )
            else:
                existing.absorb(
                    _Candidate(
                        label=category, kind="category", weight=weight,
                        evidence_ids=[incident_id],
                    )
                )
            continue
        text = clean_text(neighbour.get("likely_root_cause"))
        if text:
            texts.append(
                _Candidate(label=text, kind="text", weight=weight, evidence_ids=[incident_id])
            )

    return categories, texts


def _merge_near_duplicates(
    candidates: Sequence[_Candidate], threshold: float
) -> list[_Candidate]:
    """Merge free-text candidates whose embeddings are at least ``threshold`` apart.

    Heaviest candidate first, so the surviving label is the one backed by the closest
    neighbour. Exact duplicates are merged on normalised text first, which keeps the
    embedding model out of the common case entirely.
    """
    if not candidates:
        return []

    exact: dict[str, _Candidate] = {}
    for candidate in candidates:
        key = _merge_key(candidate.label)
        if key in exact:
            exact[key].absorb(candidate)
        else:
            exact[key] = candidate
    unique = sorted(exact.values(), key=lambda item: (-item.weight, item.label))
    if len(unique) < 2:
        return unique

    # Vectors from embed() are L2-normalised, so a dot product *is* the cosine.
    vectors = embed([candidate.label for candidate in unique])
    clusters: list[_Candidate] = []
    representatives: list[np.ndarray] = []
    for candidate, vector in zip(unique, vectors):
        for cluster, representative in zip(clusters, representatives):
            if float(np.dot(representative, vector)) >= threshold:
                cluster.absorb(candidate)
                break
        else:
            clusters.append(candidate)
            representatives.append(vector)
    return clusters


def rank_causes(
    neighbours: Sequence[Mapping[str, Any]],
    *,
    top_k: int = TOP_K,
    merge_threshold: float = MERGE_THRESHOLD,
) -> list[dict[str, Any]]:
    """Rank the likely root causes of a ticket from its retrieved neighbours.

    ``neighbours`` are hits as :func:`app.retrieve.similar` returns them. Returns up to
    ``top_k`` items, heaviest first::

        [{"label": str, "weight": float, "kind": "category" | "text",
          "evidence_ids": [incident_id, ...]}]

    ``weight`` is normalised over the items returned, so the shown weights sum to 1.0
    and dropping a fourth candidate does not leave the bar short. It is an evidence
    share, not a probability. Returns ``[]`` when no neighbour records a cause.
    """
    categories, texts = _collect(neighbours)
    pool = list(categories.values()) + _merge_near_duplicates(texts, merge_threshold)
    if not pool:
        return []

    pool.sort(key=lambda candidate: (-candidate.weight, candidate.label))
    shown = pool[: max(0, top_k)]
    total = sum(candidate.weight for candidate in shown)
    if total <= 0.0:
        return []
    return [
        {
            "label": candidate.label,
            "weight": round(candidate.weight / total, 4),
            "kind": candidate.kind,
            "evidence_ids": list(candidate.evidence_ids),
        }
        for candidate in shown
    ]
