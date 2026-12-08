"""Deterministic recurring-problem analytics over all unified incidents, not an evaluation."""
from __future__ import annotations

import argparse
import json
import os
from collections import Counter
from dataclasses import dataclass
from tempfile import NamedTemporaryFile
from threading import Lock

import numpy as np
from sklearn.cluster import AgglomerativeClustering

from .config import PROBLEM_DISTANCE, PROBLEM_MIN_SIZE, PROBLEM_WEIGHTS, get_settings
from .embed import embed
from .gaps import cluster_labels
from .retrieve import frame
from .schemas import (
    ProblemCount, ProblemDetail, ProblemIncident, ProblemMatch, ProblemMatches,
    ProblemPage, ProblemPriority, ProblemSort, ProblemSop, ProblemTheme,
)
from .text import incident_text
from .vectorstore import SOPS, open_store

_build_lock = Lock()


@dataclass
class Candidate:
    detail: ProblemDetail
    member_ids: list[str]


def _counts(values: list[str], limit: int | None = None) -> list[ProblemCount]:
    pairs = sorted(Counter(values).items(), key=lambda item: (-item[1], item[0]))
    return [ProblemCount(label=label, count=count) for label, count in pairs[:limit]]


def _themes(members: list[ProblemIncident], categories: dict[str, str],
            vectors: dict[str, np.ndarray]) -> list[ProblemTheme]:
    groups: dict[str, list[str]] = {}
    for member in members:
        cause = member.root_cause
        if not cause:
            continue
        closest = max(groups, key=lambda key: float(vectors[cause] @ vectors[key]), default=None)
        key = closest if closest and vectors[cause] @ vectors[closest] >= .85 else cause
        groups.setdefault(key, []).append(member.id)
    return [
        ProblemTheme(text=cause, count=len(ids), example_ids=ids[:3],
                     categories=sorted({categories[i] for i in ids if categories.get(i)}))
        for cause, ids in sorted(groups.items(), key=lambda item: (-len(item[1]), item[0]))[:3]
    ]


def problem_record_md(problem: ProblemDetail) -> str:
    """Fill a human-review draft with candidate evidence and suggested actions."""
    modules = ', '.join(f'{item.label} ({item.count})' for item in problem.module_counts)
    evidence = '\n'.join(
        f'- [INC:{member.id}] {member.root_cause or "Root cause unavailable in the incident."}'
        for member in problem.members[:8]
    )
    themes = '\n'.join(f'- {theme.text} ({theme.count} incidents)' for theme in problem.themes)
    coverage = 'No close SOP found.' if problem.is_gap else 'Review the draft SOP for applicability.'
    return f"""# Problem record (draft): {problem.label}

## Problem statement
This candidate groups {problem.size} synthetic incidents across {modules}.

## Evidence
{evidence}

## Probable root-cause themes
{themes or 'No likely root causes were recorded.'}

## Effort (synthetic hours)
Total: {problem.total_hours:g} hours. Median: {problem.median_hours:g} hours.
These synthetic hours are illustrative.

## Existing SOP coverage
Nearest draft SOP: {problem.best_sop.sop_id} — {problem.best_sop.title}
(cosine similarity {problem.best_sop_similarity:.3f}). {coverage}

## Suggested next steps
1. Review the representative incidents and validate the probable themes.
2. Assign an owner through the most common routing destination: {problem.destinations[0].label}.
3. Decide whether to create or update an SOP or KB article. Suggested title: {problem.label}.
4. Define and document closure criteria.

## Status
Candidate, auto-detected, not yet reviewed.
"""


def _build() -> list[Candidate]:
    rows = frame().sort_values('incident_id').to_dict('records')
    causes = [' '.join(row['likely_root_cause'].split()) for row in rows]
    texts = [f'{cause}. {incident_text(row)}' for cause, row in zip(causes, rows)]
    vectors = embed(texts)
    labels = AgglomerativeClustering(
        n_clusters=None, distance_threshold=PROBLEM_DISTANCE, linkage='average', metric='cosine',
    ).fit_predict(vectors)
    groups = [np.flatnonzero(labels == key) for key, size in sorted(Counter(labels).items())
              if size >= PROBLEM_MIN_SIZE]
    names = cluster_labels([' '.join(texts[i] for i in group) for group in groups])
    sops = sorted(open_store(SOPS).all(), key=lambda sop: sop.id)
    sop_vectors = embed([sop.document for sop in sops])
    unique_causes = sorted(set(causes) - {''})
    cause_vectors = dict(zip(unique_causes, embed(unique_causes)))
    result: list[Candidate] = []
    for name, group in zip(names, groups):
        center = vectors[group].mean(axis=0)
        center /= max(float(np.linalg.norm(center)), 1e-9)
        ranked = sorted(group, key=lambda i: (-float(vectors[i] @ center), rows[i]['incident_id']))
        members = [ProblemIncident(id=rows[i]['incident_id'], module=rows[i]['module'],
                                   description=incident_text(rows[i]), root_cause=causes[i])
                   for i in ranked]
        module_counts = _counts([member.module for member in members])
        dominant = module_counts[0].label
        medoid = members[0].id
        similarities = sop_vectors @ center
        best = int(similarities.argmax())
        similarity = float(similarities[best])
        hours = np.asarray([rows[i]['turnaround_hours'] for i in group], dtype=float)
        hours = hours[np.isfinite(hours)]
        synthetic = [rows[i] for i in group if rows[i]['source'] == 'SYN-300']
        detail = ProblemDetail(
            id=f'PRB-{dominant}-{medoid}', label=name, size=len(group), dominant_module=dominant,
            dominant_module_share=module_counts[0].count / len(group), module_counts=module_counts,
            priority=0, components=ProblemPriority(size=0, effort=0, coverage_gap=0, module_spread=0),
            source_mix=_counts([rows[i]['source'].split('-')[0] for i in group]),
            destinations=_counts([rows[i]['destination'] for i in group], 3),
            teams=_counts([rows[i]['support_team'] for i in group], 3),
            themes=_themes(members, {row['incident_id']: row['root_cause_category']
                                     for row in synthetic}, cause_vectors),
            medoid_id=medoid, representatives=[member.id for member in members[:3]],
            total_hours=float(hours.sum()), median_hours=float(np.median(hours)) if hours.size else 0,
            best_sop=ProblemSop(sop_id=sops[best].id, title=sops[best].metadata['title']),
            best_sop_similarity=similarity, is_gap=similarity < get_settings().gap_threshold,
            member_sop_ids=sorted({row['sop_id'] for row in synthetic if row['sop_id']}),
            members=members[:50], draft_md='',
        )
        detail.draft_md = problem_record_md(detail)
        result.append(Candidate(detail, [member.id for member in members]))

    if result:
        columns = np.array([[p.detail.size, p.detail.total_hours, p.detail.best_sop_similarity,
                             1 - p.detail.dominant_module_share] for p in result])
        span = np.ptp(columns, axis=0)
        normalized = (columns - columns.min(axis=0)) / np.where(span > 0, span, 1)
        for candidate, (size, effort, coverage, spread) in zip(result, normalized):
            values = dict(size=size, effort=effort, coverage_gap=1 - coverage, module_spread=spread)
            candidate.detail.components = ProblemPriority(**values)
            candidate.detail.priority = float(sum(PROBLEM_WEIGHTS[k] * v for k, v in values.items()))
    return sorted(result, key=lambda p: (-p.detail.priority, p.detail.id))


def rebuild() -> list[Candidate]:
    """Build and atomically publish the candidate index."""
    with _build_lock:
        return _publish()


def _publish() -> list[Candidate]:
    result = _build()
    path = get_settings().index_dir / 'problems.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = [{'detail': p.detail.model_dump(), 'member_ids': p.member_ids} for p in result]
    with NamedTemporaryFile(dir=path.parent, delete=False, mode='w', encoding='utf-8') as file:
        temporary = file.name
        json.dump(payload, file, ensure_ascii=False, indent=2)
    try:
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return result


def read_candidates() -> list[Candidate]:
    """Read the index, building it lazily if missing."""
    path = get_settings().index_dir / 'problems.json'
    try:
        payload = json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        with _build_lock:
            if not path.exists():
                return _publish()
            payload = json.loads(path.read_text(encoding='utf-8'))
    return [Candidate(ProblemDetail.model_validate(row['detail']), row['member_ids'])
            for row in payload]


def get_problem(problem_id: str) -> ProblemDetail | None:
    """Find one candidate by stable id."""
    return next((p.detail for p in read_candidates() if p.detail.id == problem_id), None)


def list_problems(module: str, min_size: int, q: str, sort: ProblemSort,
                  page: int, page_size: int) -> ProblemPage:
    """Filter, order and page the candidate summaries."""
    all_items = [p.detail for p in read_candidates()]
    query = q.strip().casefold()
    matches = [p for p in all_items
               if (not module or p.dominant_module.casefold() == module.casefold())
               and p.size >= min_size
               and query in f'{p.label} {p.id} {p.best_sop.title}'.casefold()]
    if sort != 'priority':
        matches.sort(key=lambda p: ({
            'size': -p.size, 'effort': -p.total_hours, 'coverage': p.best_sop_similarity,
        }[sort], -p.priority, p.id))
    start = (page - 1) * page_size
    return ProblemPage(items=matches[start:start + page_size], total=len(matches),
                       page=page, page_size=page_size,
                       modules=sorted({p.dominant_module for p in all_items}),
                       candidate_count=len(all_items), largest_size=max(
                           (p.size for p in all_items), default=PROBLEM_MIN_SIZE))


def match(incident_ids: list[str]) -> ProblemMatches:
    """Match distinct incidents and select the most represented candidate."""
    wanted = dict.fromkeys(incident_ids)
    hits: dict[str, ProblemMatch | None] = dict.fromkeys(wanted)
    best = None
    best_count = 0
    for candidate in read_candidates():
        ids = wanted.keys() & candidate.member_ids
        if ids:
            p = candidate.detail
            summary = ProblemMatch(id=p.id, label=p.label, size=p.size,
                                   priority=p.priority, dominant_module=p.dominant_module)
            hits.update(dict.fromkeys(ids, summary))
            if len(ids) > best_count:
                best, best_count = summary, len(ids)
    return ProblemMatches(matches=hits, best=best)


def main() -> None:
    """Print a deterministic summary of the synthetic candidate index."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rebuild', action='store_true')
    args = parser.parse_args()
    candidates = rebuild() if args.rebuild else read_candidates()
    sizes = Counter(c.detail.size for c in candidates)
    covered = sum(size * count for size, count in sizes.items())
    print(json.dumps({
        'synthetic_data': True, 'distance_threshold': PROBLEM_DISTANCE,
        'candidates': len(candidates), 'size_distribution': dict(sorted(sizes.items())),
        'covered_incidents': covered, 'covered_share': covered / len(frame()),
        'top_5': [c.detail.model_dump(include={'id', 'label', 'size', 'priority', 'components'})
                  for c in candidates[:5]],
    }, indent=2))


if __name__ == '__main__':
    main()
