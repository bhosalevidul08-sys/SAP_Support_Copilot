"""Recurring-problem analytics and local record API checks."""
from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import kb, problems
from app.config import PROBLEM_MIN_SIZE, PROBLEM_WEIGHTS, get_settings
from app.main import app


@pytest.fixture(scope='module')
def candidates() -> list[problems.Candidate]:
    """Rebuild twice against the same offline corpus."""
    first = problems.rebuild()
    assert first == problems.rebuild()
    return first


def test_candidates(candidates: list[problems.Candidate]) -> None:
    seen: set[str] = set()
    assert 15 <= len(candidates) <= 80
    for candidate in candidates:
        p = candidate.detail
        assert p.size == len(set(candidate.member_ids)) >= PROBLEM_MIN_SIZE
        assert not seen.intersection(candidate.member_ids)
        seen.update(candidate.member_ids)
        assert p.id == f'PRB-{p.dominant_module}-{p.medoid_id}'
        assert 0 <= p.priority <= 1
        assert p.priority == pytest.approx(sum(
            PROBLEM_WEIGHTS[key] * value for key, value in p.components.model_dump().items()
        ))
        citations = re.findall(r'\[INC:([^\]]+)\]', problems.problem_record_md(p))
        assert 1 <= len(citations) <= 8
        assert set(citations) <= set(candidate.member_ids)
        assert 'synthetic' in p.draft_md.lower()
    share = sum(c.detail.size * c.detail.dominant_module_share for c in candidates) / len(seen)
    assert share >= .85


def test_candidate_api(candidates: list[problems.Candidate]) -> None:
    best = candidates[0].detail
    unclustered = next(iter(set(problems.frame().incident_id) -
                            {i for c in candidates for i in c.member_ids}))
    with TestClient(app) as client:
        response = client.post('/api/problems/match', json={
            'incident_ids': [best.medoid_id, unclustered],
        }).json()
        assert response['best']['id'] == best.id
        assert response['matches'][best.medoid_id]['id'] == best.id
        assert response['matches'][unclustered] is None
        assert client.get(f'/api/problems/{best.id}').json()['draft_md'] == best.draft_md
        assert client.get('/api/problems/unknown').status_code == 404
        assert client.post('/api/problems/unknown/record').status_code == 404
        page = client.get('/api/problems', params={
            'module': best.dominant_module, 'min_size': best.size,
            'sort': 'size', 'page_size': 2,
        }).json()
        assert 1 <= len(page['items']) <= 2
        sizes = [item['size'] for item in page['items']]
        assert sizes == sorted(sizes, reverse=True) and min(sizes) >= best.size
        assert all(item['dominant_module'] == best.dominant_module for item in page['items'])
        exact = client.get('/api/problems', params={'q': best.id}).json()
        assert [item['id'] for item in exact['items']] == [best.id]
        assert client.get('/api/problems?page_size=101').status_code == 422


def test_record_api(candidates: list[problems.Candidate], tmp_path: Path,
                    monkeypatch: pytest.MonkeyPatch) -> None:
    settings = replace(get_settings(), data_dir=tmp_path)
    monkeypatch.setattr(kb, 'get_settings', lambda: settings)
    path = f'/api/problems/{candidates[0].detail.id}/record'
    with TestClient(app) as client:
        record = client.post(path).json()
        assert record['status'] == 'draft'
        assert client.post(path).json() == record
        record_path = f"/api/problems/records/{record['id']}"
        assert client.put(record_path, json={'content_md': '# Review'}).json()['title'] == 'Review'
        approved = client.post(record_path + '/approve').json()
        assert approved['status'] == 'approved' and approved['approved_at']
        assert client.get('/api/problems/records?status=approved').json() == [approved]
        edited = client.put(record_path, json={'content_md': '# Revised'}).json()
        assert edited['status'] == 'draft' and edited['approved_at'] is None
        assert client.put('/api/problems/records/999', json={'content_md': '# Unknown'}).status_code == 404
        assert client.post('/api/problems/records/999/approve').status_code == 404
