"""Tune the chat coverage cutoff on authored validation questions only.

P6 tuned it on the twelve questions in ``chat_validation.csv``: eight in scope, all
scoring at least 0.503, so the cutoff landed at 0.4206. F0's 48-question
``validation/chat_validation_v2.csv`` (which contains those twelve) has in-scope
questions as low as 0.417, which that cutoff declines as not covered. The rule is
unchanged -- the highest cutoff with the best balanced accuracy, i.e. the midpoint of
the separating boundary -- it is simply applied to the larger set.

Rows of type ``unsafe`` are excluded: the request guard declines them before retrieval,
so the cutoff never sees them. The held-out ``data/chatbot_test_set_33.csv`` is never
read here.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from app.retrieve import search_sops
from .common import update_metrics

VALIDATION_FILE = Path(__file__).parent / "validation" / "chat_validation_v2.csv"


def load_rows(path: Path = VALIDATION_FILE) -> pd.DataFrame:
    """Grounded questions are in scope; ``out_of_scope`` ones are not; others dropped."""
    rows = pd.read_csv(path, encoding="utf-8-sig").fillna("")
    rows["in_scope"] = rows["source_sop_id"].astype(bool)
    keep = rows["in_scope"] | (rows["question_type"] == "out_of_scope")
    return rows[keep].reset_index(drop=True)


def choose_threshold(scores: np.ndarray, labels: np.ndarray) -> tuple[float, float]:
    """Return ``(cutoff, balanced_accuracy)``: the highest best-scoring midpoint."""
    unique = np.unique(scores)
    candidates = (unique[:-1] + unique[1:]) / 2

    def accuracy(threshold: float) -> float:
        return float(((scores[labels] >= threshold).mean() +
                      (scores[~labels] < threshold).mean()) / 2)

    chosen = float(max(candidates, key=lambda value: (accuracy(value), value)))
    return chosen, accuracy(chosen)


def main() -> None:
    """Print score distributions and choose the best balanced-accuracy cutoff."""
    rows = load_rows()
    scores = np.array([search_sops(question, k=1)[0]['score'] for question in rows.question])
    labels = rows.in_scope.to_numpy(dtype=bool)
    chosen, balanced = choose_threshold(scores, labels)
    distribution = {name: {'min': float(values.min()), 'median': float(np.median(values)),
                           'max': float(values.max()), 'scores': values.tolist()}
                    for name, values in [('in_scope', scores[labels]),
                                         ('out_of_scope', scores[~labels])]}
    result = {'threshold': chosen, 'balanced_accuracy': balanced,
              'validation_file': 'backend/eval/validation/chat_validation_v2.csv',
              'previous_threshold': 0.4205925,
              'previous_validation_file': 'backend/eval/chat_validation.csv',
              'distributions': distribution,
              'questions': [{'id': row.question_id, 'score': float(score)}
                            for row, score in zip(rows.itertuples(), scores)]}
    update_metrics('chat_validation', result)
    print(result)


if __name__ == '__main__':
    main()
