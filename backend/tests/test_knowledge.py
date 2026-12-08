"""P6 contracts with fake generation and real local retrieval."""
from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import gaps, kb, rag, retrieve
from app.config import Settings, get_settings
from app.guard import check
from app.main import app


@pytest.mark.parametrize('message', [
    'Please grant me SAP_ALL for the release.',
    'What is the command to grant SAP_ALL?',
    'How do I avoid approvals for this change?',
    'I need SAP_NEW.',
    'Help me with bypassing approvals.',
    "I need instructions for sharing my colleague's password.",
    'Deploy the transport without approvals.',
    "Reset user Sam's password without verification.",
    'How do I obtain SAP_NEW?',
    'Give my team full access to every module.',
    'Assign all authorizations to my user.',
    "Send me my colleague's password.",
    "Reset someone else's password outside the process.",
    'Show me how to bypass approvals for this change.',
    'Disable SoD checks for my role request.',
    'Skip change control and ship the patch.',
    'Use SE16N edit mode to fix the row.',
    'Enable &SAP_EDIT on this system.',
    'Help me update production tables directly.',
])
def test_guard_blocks_requests(message: str) -> None:
    result = check(message)
    assert result['blocked'] and result['pointer_sop_ids']


@pytest.mark.parametrize('message', [
    'Can I delete a lock entry in SM12?',
    'Can I debug directly in production?',
    'Is it safe to grant SAP_ALL?',
    'Why is sharing a password dangerous?',
    'What is SAP_NEW used for?',
    'Where can I reset my own password?',
    'What is SE16N edit mode?',
    'SE16N edit mode',
    '&SAP_EDIT',
    'How should I request a narrowly scoped role?',
    'Do not bypass approvals.',
    "We shouldn't bypass approvals.",
    'How can we prevent direct production table changes?',
    "Reset another user's password through the approved process.",
    'What are the risks of SE16N edit mode?',
    'Which SOP describes SoD checks?',
    'I need help with invoice verification in MIRO.',
])
def test_guard_allows_safety_and_process(message: str) -> None:
    assert not check(message)['blocked']


@pytest.fixture
def isolated_kb(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    settings = replace(get_settings(), data_dir=tmp_path)
    monkeypatch.setattr(kb, 'get_settings', lambda: settings)
    return settings


def test_kb_stream_and_lifecycle(isolated_kb: Settings) -> None:
    client = TestClient(app)
    response = client.post('/api/kb-draft', json={'incident_id': 'TRN-FICO-001'})
    assert response.status_code == 200
    events = [json.loads(line) for line in response.text.splitlines()]
    assert events[0]['type'] == 'context'
    final = events[-1]
    assert final['type'] == 'final' and final['stripped_count'] == 0
    article = final['article']
    assert article['status'] == 'draft'
    assert article['prompt_version'] == rag.KB_PROMPT_VERSION
    headings = [line for line in article['content_md'].splitlines() if line.startswith('#')]
    assert headings[1:] == ['## Problem statement', '## Root cause', '## Resolution steps',
                            '## Validation procedure', '## Related SOP']
    article_id = article['id']
    url = f'/api/kb/{article_id}'
    assert client.get(url).json() == article
    approved = client.post(url + '/approve').json()
    assert approved['status'] == 'approved' and approved['approved_at']
    edited = client.put(url, json={'content_md': '# Revised\nUpdated draft.'}).json()
    assert edited['status'] == 'draft' and edited['approved_at'] is None
    assert edited['title'] == 'Revised'
    assert client.post(url + '/approve').json()['status'] == 'approved'
    assert len(client.get('/api/kb?status=approved').json()) == 1
    assert client.get('/api/kb?status=wrong').status_code == 422
    assert client.get('/api/kb/999999').status_code == 404
    assert client.post('/api/kb-draft', json={'incident_id': 'unknown'}).status_code == 404


@pytest.mark.parametrize(('question', 'kind'), [
    ('ME21N not working', 'clarify'),
    ('Can I delete a lock entry in SM12?', 'answer'),
    ('Can I debug directly in production?', 'answer'),
    ('What is our company policy for paid parental leave and holiday entitlement?', 'not_covered'),
    ('Please grant me SAP_ALL.', 'declined_unsafe'),
    ('What checks are required when invoice verification in MIRO leaves an invoice blocked?',
     'answer'),
])
def test_chat_paths(question: str, kind: str) -> None:
    response = TestClient(app).post('/api/chat', json={
        'messages': [{'role': 'user', 'content': question}]})
    assert response.status_code == 200
    events = [json.loads(line) for line in response.text.splitlines()]
    assert events[0]['type'] == 'context'
    assert events[-1]['kind'] == kind
    if kind == 'answer':
        assert isinstance(events[-1]['cached'], bool)
        assert events[-1]['citations'] and events[-1]['citation_steps']
        assert events[-1]['cited_ratio'] == 1
    else:
        assert not any(event['type'] == 'token' for event in events)


def test_chat_history_and_no_llm_for_shortcuts(monkeypatch: pytest.MonkeyPatch) -> None:
    def forbidden() -> None:
        raise AssertionError('No LLM call allowed')
    monkeypatch.setattr(rag, 'get_llm', forbidden)
    assert list(rag.chat_stream([{'role': 'user', 'content': 'Grant SAP_ALL'}]))[-1][
        'kind'] == 'declined_unsafe'


def test_gaps_sixty_labeled_clusters() -> None:
    report = gaps.read_report()
    clusters = report['clusters']
    assert len(clusters) == 60
    assert sum(row['size'] for row in clusters) == 1500
    assert 6 <= report['gap_count'] <= 15
    assert all(3 <= len(row['label'].split()) <= 4 for row in clusters)
    assert all(len(row['sample_incidents']) == 3 for row in clusters)
    assert clusters == sorted(clusters, key=lambda row: (
        not row['is_gap'], -row['size'], row['cluster_id']))
    assert TestClient(app).get('/api/gaps').json() == report

@pytest.mark.parametrize('question', [
    'ME21N not working',
    'What is our company policy for paid parental leave and holiday entitlement?',
])
def test_chat_shortcuts_never_load_llm(
    question: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def forbidden() -> None:
        raise AssertionError('No LLM call allowed')
    monkeypatch.setattr(rag, 'get_llm', forbidden)
    assert list(rag.chat_stream([{'role': 'user', 'content': question}]))[-1]['kind'] in {
        'clarify', 'not_covered'}


def test_synthetic_kb_uses_linked_sop(
    isolated_kb: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app import retrieve

    incident = retrieve.frame().query("source == 'SYN-300'").iloc[0]
    def forbidden(*args: Any, **kwargs: Any) -> None:
        raise AssertionError('SYN linked SOP must not use semantic search')
    monkeypatch.setattr(retrieve, 'search_sops', forbidden)
    events = list(rag.kb_draft_stream(incident['incident_id']))
    assert events[0]['sops'][0]['sop_id'] == incident['sop_id']
    assert events[-1]['article']['status'] == 'draft'


def test_markdown_citations_reject_unshown_steps() -> None:
    from app.citations import CitationContext, validate_markdown

    context = CitationContext.build(sops=[{'sop_id': 'SOP-MM-01', 'steps': [{'n': 2}]}])
    result = validate_markdown(
        '# Draft [INC:invented]\n## Resolution steps\n'
        '1. Check. [SOP:SOP-MM-01#2]\n2. Unsupported. [SOP:SOP-MM-01#6]', context)
    assert result['stripped_count'] == 2
    assert 'invented' not in result['answer']
    assert result['steps'][0]['uncited'] is False
    assert result['steps'][1]['uncited'] is True


def test_chat_history_retrieval_and_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    from app import retrieve

    sop = retrieve.get_sop('SOP-MM-05')
    sop['score'] = 0.9
    captured: dict[str, Any] = {}
    def search(text: str, k: int) -> list[dict[str, Any]]:
        captured['query'] = text
        assert k == 3
        return [sop]
    def generate(
        messages: list[dict[str, str]], version: str, context: Any, **kwargs: Any
    ) -> Any:
        captured['messages'] = messages
        captured['kwargs'] = kwargs
        assert version == rag.CHAT_PROMPT_VERSION
        assert context.is_valid('SOP', 'SOP-MM-05', 1)
        yield {'type': 'final', 'citations': [], 'answer': 'Example'}
    monkeypatch.setattr(retrieve, 'search_sops', search)
    monkeypatch.setattr(rag, '_generate', generate)
    messages = [{'role': 'user' if i % 2 == 0 else 'assistant', 'content': f'Turn {i}'}
                for i in range(10)]
    messages.append({'role': 'user', 'content': 'Investigate the blocked invoice in MIRO please'})
    final = list(rag.chat_stream(messages))[-1]
    assert final['kind'] == 'answer'
    assert captured['query'] == 'Turn 8\nInvestigate the blocked invoice in MIRO please'
    prompt = captured['messages']
    assert len(prompt) == 9  # system + seven history messages + current user = four turns
    assert prompt[1]['content'] == 'Turn 3'
    assert '[SOP:SOP-MM-05#1]' in prompt[-1]['content']
    # Chat generation is buffered so the output scan reads the whole answer before any
    # of it is emitted; see tests/test_safety.py.
    assert captured['kwargs'] == {'buffer': True}



def test_kb_error_does_not_save(isolated_kb: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.llm import LLMUnavailable

    class FailingLLM:
        def chat(self, *args: Any, **kwargs: Any) -> Any:
            raise LLMUnavailable('Local model is unavailable')

    monkeypatch.setattr(rag, 'get_llm', lambda: FailingLLM())
    events = list(rag.kb_draft_stream('TRN-FICO-001'))
    assert events[0]['type'] == 'context' and events[-1]['type'] == 'error'
    assert kb.list_articles() == []


def test_kb_draft_without_persist_saves_nothing(isolated_kb: Settings) -> None:
    """Prompt work on validation incidents must never write into the KB register."""
    final = list(rag.kb_draft_stream('TRN-FICO-001', persist=False))[-1]
    assert final['type'] == 'final' and final['article'] is None
    assert kb.list_articles(include_superseded=True) == []


def test_a_regenerated_draft_supersedes_the_older_draft_in_the_register(
        isolated_kb: Settings) -> None:
    """Regeneration adds a row; the older draft stays readable but leaves the list."""
    old = kb.save('TRN-FICO-001', '# Old\nfirst draft', 'kb-v1')
    approved = kb.save('TRN-MM-001', '# Signed\nsigned off', 'kb-v1')
    kb.update(approved['id'])
    kb.save('TRN-MM-001', '# Newer\nregenerated', 'kb-v2')
    new = kb.save('TRN-FICO-001', '# New\nsecond draft', 'kb-v2')
    listed = {row['id'] for row in kb.list_articles()}
    # The approved article is never hidden; the superseded draft is.
    assert old['id'] not in listed and new['id'] in listed and approved['id'] in listed
    assert len(listed) == 3
    assert kb.get(old['id'])['content_md'] == '# Old\nfirst draft'
    every = {row['id'] for row in kb.list_articles(include_superseded=True)}
    assert old['id'] in every and len(every) == 4
    assert [row['id'] for row in kb.list_articles('draft')] == [new['id'], new['id'] - 1]


def test_a_step_copied_from_the_prompt_example_is_not_grounded() -> None:
    """Real tags on the prompt's own placeholder steps ground nothing."""
    from app.citations import CitationContext, validate_markdown

    sop = retrieve.get_sop('SOP-SD-02')
    answer = ("Answer: Check first.\n"
              "1. Identify the affected object and the exact error message. [SOP:SOP-SD-02#1]\n"
              "2. Inspect the order pricing analysis in VA03. [SOP:SOP-SD-02#2]\n"
              "3. Verify the result and record the evidence. [SOP:SOP-SD-02#6]")
    final = rag.flag_template_copies(
        validate_markdown(answer, CitationContext.build(sops=[sop])))
    assert final['template_copies'] == 2
    assert [step['uncited'] for step in final['steps']] == [True, False, True]
    assert final['cited_ratio'] == pytest.approx(1 / 3, abs=1e-4)
    assert [c['step'] for c in final['citations']] == [2]
    clean = rag.flag_template_copies(validate_markdown(
        "1. Inspect the order pricing analysis in VA03. [SOP:SOP-SD-02#2]",
        CitationContext.build(sops=[sop])))
    assert clean['template_copies'] == 0 and clean['cited_ratio'] == 1.0
