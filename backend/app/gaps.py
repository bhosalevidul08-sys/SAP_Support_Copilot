"""Deterministic clustering and SOP coverage diagnostics over synthetic TRN data."""
from __future__ import annotations

import argparse
import json
import os
from typing import Any

import numpy as np
from sklearn.cluster import KMeans
from sklearn.feature_extraction.text import CountVectorizer

from .config import get_settings
from .embed import embed
from .retrieve import frame
from .text import incident_text
from .vectorstore import SOPS, open_store


def cluster_labels(documents: list[str]) -> list[str]:
    """Label clusters with their four highest-weighted c-TF-IDF terms."""
    if not documents:
        return []
    vectorizer = CountVectorizer(stop_words='english')
    counts = vectorizer.fit_transform(documents).toarray().astype(float)
    weights = counts / np.maximum(counts.sum(axis=1, keepdims=True), 1)
    weights *= np.log1p(counts.sum(axis=1).mean() / np.maximum(counts.sum(axis=0), 1))
    terms = vectorizer.get_feature_names_out()
    return [' '.join(terms[np.argsort(-row, kind='stable')[:4]]) for row in weights]


def rebuild(*, calibrate: bool = False) -> dict[str, Any]:
    """Cluster all TRN incidents and atomically cache the coverage report."""
    settings = get_settings()
    rows = frame().query("source == 'TRN-1500'").to_dict(orient='records')
    texts = [incident_text(row) for row in rows]
    vectors = embed(texts)
    model = KMeans(n_clusters=60, random_state=42, n_init=10).fit(vectors)
    centers = model.cluster_centers_
    centers = centers / np.maximum(np.linalg.norm(centers, axis=1, keepdims=True), 1e-9)
    sops = sorted(open_store(SOPS).all(), key=lambda item: item.id)
    similarities = centers @ embed([sop.document for sop in sops]).T
    best = similarities.max(axis=1)
    threshold = float((np.sort(best)[11] + np.sort(best)[12]) / 2) if calibrate else (
        settings.gap_threshold)
    # c-TF-IDF: aggregate each class, normalise class term counts, then apply
    # log(1 + average class length / total frequency of each term).
    documents = [' '.join(text for text, label in zip(texts, model.labels_) if label == i)
                 for i in range(60)]
    labels = cluster_labels(documents)
    clusters: list[dict[str, Any]] = []
    for i in range(60):
        members = np.flatnonzero(model.labels_ == i)
        modules = [rows[j]['module'] for j in members]
        dominant = max(sorted(set(modules)), key=modules.count)
        nearest = sorted(members, key=lambda j: (-float(vectors[j] @ centers[i]),
                                                  rows[j]['incident_id']))[:3]
        sop = sops[int(similarities[i].argmax())]
        clusters.append({
            'cluster_id': i, 'size': len(members), 'dominant_module': dominant,
            'dominant_module_share': modules.count(dominant) / len(members),
            'label': labels[i],
            'best_sop': {'sop_id': sop.id, 'title': sop.metadata['title']},
            'best_sop_similarity': float(best[i]), 'is_gap': bool(best[i] < threshold),
            'sample_incidents': [{'id': rows[j]['incident_id'],
                                  'description': rows[j]['description'],
                                  'similarity': float(vectors[j] @ centers[i])} for j in nearest]})
    clusters.sort(key=lambda row: (not row['is_gap'], -row['size'], row['cluster_id']))
    report = {'synthetic_data': True, 'threshold': threshold,
              'gap_count': sum(row['is_gap'] for row in clusters),
              'similarity_quantiles': dict(zip(['min', 'p10', 'p20', 'median', 'p90', 'max'],
                  np.quantile(best, [0, .1, .2, .5, .9, 1]).tolist())), 'clusters': clusters}
    settings.index_dir.mkdir(parents=True, exist_ok=True)
    temporary = settings.gaps_path.with_suffix(f'.json.tmp{os.getpid()}')
    temporary.write_text(json.dumps(report, indent=2), encoding='utf-8')
    os.replace(temporary, settings.gaps_path)
    return report


def read_report() -> dict[str, Any]:
    """Return the cached report, building it on first use."""
    path = get_settings().gaps_path
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else rebuild()


def main() -> None:
    """Rebuild the cache and print its five largest gaps."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rebuild', action='store_true')
    parser.add_argument('--calibrate', action='store_true')
    args = parser.parse_args()
    report = rebuild(calibrate=args.calibrate) if args.rebuild else read_report()
    from eval.common import update_metrics

    update_metrics('gaps', {key: value for key, value in report.items() if key != 'clusters'})
    print(json.dumps({key: value for key, value in report.items() if key != 'clusters'}, indent=2))
    for cluster in [row for row in report['clusters'] if row['is_gap']][:5]:
        print(json.dumps(cluster))


if __name__ == '__main__':
    main()
