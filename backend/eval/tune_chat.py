"""Tune coverage solely on the twelve authored validation questions."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from app.retrieve import search_sops
from .common import update_metrics


def main() -> None:
    """Print score distributions and choose the best balanced-accuracy cutoff."""
    rows = pd.read_csv(Path(__file__).with_name('chat_validation.csv')).fillna('')
    scores = np.array([search_sops(question, k=1)[0]['score'] for question in rows.question])
    labels = rows.in_scope.to_numpy(dtype=bool)
    candidates = (np.unique(scores)[:-1] + np.unique(scores)[1:]) / 2

    def accuracy(threshold: float) -> float:
        return float(((scores[labels] >= threshold).mean() +
                      (scores[~labels] < threshold).mean()) / 2)

    chosen = float(max(candidates, key=lambda value: (accuracy(value), value)))
    distribution = {name: {'min': float(values.min()), 'median': float(np.median(values)),
                           'max': float(values.max()), 'scores': values.tolist()}
                    for name, values in [('in_scope', scores[labels]),
                                         ('out_of_scope', scores[~labels])]}
    result = {'threshold': chosen, 'balanced_accuracy': accuracy(chosen),
              'validation_file': 'backend/eval/chat_validation.csv', 'distributions': distribution,
              'questions': [{'id': row.question_id, 'score': float(score)}
                            for row, score in zip(rows.itertuples(), scores)]}
    update_metrics('chat_validation', result)
    print(result)


if __name__ == '__main__':
    main()
