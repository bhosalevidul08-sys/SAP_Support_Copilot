"""Tests for ranked causes, citation checking and the streamed resolution.

Everything here runs under ``LLM_FAKE=1`` (set in ``conftest.py``), so no test needs
Ollama. The fake answer always cites ids it was given, which is exactly what makes it
useful here: it exercises the stream, the parser and the endpoint without pretending to
measure answer quality. Whether a real model cites correctly is what
``eval/tune_resolve.py`` measures, and that needs a real model.
"""

from __future__ import annotations

import json
from typing import Any, Iterator

import pytest
from fastapi.testclient import TestClient

from app import rag, retrieve
from app.causes import rank_causes
from app.citations import TAG, CitationContext, parse_answer
from app.llm import LLM, LLMUnavailable
from app.main import app
from app.rag import ResolveContext, truncate_words

FICO_TICKET = (
    "Users cannot post journal entries in company code 4100; the posting period is "
    "not open for account type S and the month-end close is blocked."
)

#: A context to parse answers against, independent of what retrieval happens to return.
CONTEXT = CitationContext.build(
    incidents=[{"id": "TRN-FICO-001"}, {"id": "TRN-FICO-022"}],
    sops=[
        {
            "sop_id": "SOP-FICO-01",
            "steps": [{"n": 1, "text": "one"}, {"n": 2, "text": "two"}],
        }
    ],
)


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    """A test client over the real app."""
    with TestClient(app) as test_client:
        yield test_client


# ------------------------------------------------------------------------- causes


def _neighbour(incident_id: str, score: float, **fields: Any) -> dict[str, Any]:
    """A minimal similar-incident hit."""
    return {
        "id": incident_id,
        "score": score,
        "root_cause_category": "",
        "likely_root_cause": "",
        **fields,
    }


def test_syn_causes_sum_their_similarity_per_category() -> None:
    causes = rank_causes(
        [
            _neighbour("SYN-1", 0.80, root_cause_category="Period control"),
            _neighbour("SYN-2", 0.40, root_cause_category="Master data"),
            _neighbour("SYN-3", 0.40, root_cause_category="Period control"),
        ]
    )
    assert [cause["label"] for cause in causes] == ["Period control", "Master data"]
    assert causes[0]["kind"] == "category"
    # 1.2 of 1.6 total, so the two agreeing neighbours outweigh the single one.
    assert causes[0]["weight"] == pytest.approx(0.75)
    assert causes[0]["evidence_ids"] == ["SYN-1", "SYN-3"]


def test_trn_root_cause_text_is_one_candidate_each() -> None:
    causes = rank_causes(
        [
            _neighbour("TRN-1", 0.7, likely_root_cause="A transport was not imported."),
            _neighbour("TRN-2", 0.5, likely_root_cause="The user lacks an authorisation."),
        ]
    )
    assert len(causes) == 2
    assert {cause["kind"] for cause in causes} == {"text"}
    assert causes[0]["label"] == "A transport was not imported."


def test_near_duplicate_root_causes_merge_and_keep_the_strongest_label() -> None:
    """Two spellings of one cause must not take two of the three slots."""
    causes = rank_causes(
        [
            _neighbour(
                "TRN-1", 0.70,
                likely_root_cause="The posting period was not open for account type S.",
            ),
            _neighbour(
                "TRN-2", 0.60,
                likely_root_cause="Posting period not open for account type S.",
            ),
            _neighbour(
                "TRN-3", 0.50,
                likely_root_cause="A background job failed overnight.",
            ),
        ]
    )
    assert len(causes) == 2
    merged = causes[0]
    assert merged["label"].startswith("The posting period")
    assert merged["evidence_ids"] == ["TRN-1", "TRN-2"]
    assert merged["weight"] == pytest.approx(1.3 / 1.8, abs=1e-4)


def test_identical_root_causes_merge_without_embedding() -> None:
    causes = rank_causes(
        [
            _neighbour("TRN-1", 0.6, likely_root_cause="Missing authorisation object."),
            _neighbour("TRN-2", 0.4, likely_root_cause="missing authorisation object"),
        ]
    )
    assert len(causes) == 1
    assert causes[0]["weight"] == pytest.approx(1.0)
    assert causes[0]["evidence_ids"] == ["TRN-1", "TRN-2"]


def test_causes_are_capped_at_three_and_normalised_over_what_is_shown() -> None:
    causes = rank_causes(
        [
            _neighbour(f"SYN-{index}", 0.9 - index / 10, root_cause_category=f"Cause {index}")
            for index in range(5)
        ]
    )
    assert len(causes) == 3
    assert sum(cause["weight"] for cause in causes) == pytest.approx(1.0, abs=2e-4)
    weights = [cause["weight"] for cause in causes]
    assert weights == sorted(weights, reverse=True)


def test_causes_ignore_neighbours_with_nothing_recorded() -> None:
    assert rank_causes([]) == []
    assert rank_causes([_neighbour("TRN-1", 0.7)]) == []
    assert rank_causes([_neighbour("TRN-1", 0.0, likely_root_cause="Ignored.")]) == []


# ---------------------------------------------------------------------- citations


def test_the_tag_grammar_matches_both_forms() -> None:
    found = TAG.findall("see [INC:TRN-FICO-001] and [SOP:SOP-FICO-01#3] and [INC:x]")
    assert found == [("INC", "TRN-FICO-001", ""), ("SOP", "SOP-FICO-01", "3"), ("INC", "x", "")]


def test_parse_answer_drops_an_invented_id_and_keeps_the_valid_ones() -> None:
    answer = (
        "Summary: the posting period is closed.\n"
        "Steps:\n"
        "1. Review the open period intervals [SOP:SOP-FICO-01#2]\n"
        "2. Open the period as recorded on the past ticket [INC:TRN-FICO-001] "
        "[INC:TRN-ZZZZ-999]\n"
        "3. Hand back to the requester [SOP:SOP-FICO-01#6]\n"
        "Verify: re-post the document.\n"
    )
    parsed = parse_answer(answer, CONTEXT)

    assert parsed["summary"] == "the posting period is closed."
    assert parsed["steps"][0]["citations"] == [
        {"type": "SOP", "id": "SOP-FICO-01", "step": 2, "valid": True}
    ]
    # The invented incident is gone; the real one beside it survives.
    assert parsed["steps"][1]["citations"] == [
        {"type": "INC", "id": "TRN-FICO-001", "step": None, "valid": True}
    ]
    # Step 6 of a SOP whose steps 1 and 2 were in the context is not a citation.
    assert parsed["steps"][2]["citations"] == []
    assert parsed["steps"][2]["uncited"] is True
    assert parsed["stripped_count"] == 2
    assert parsed["cited_ratio"] == pytest.approx(2 / 3, abs=1e-3)


def test_parse_answer_flags_a_step_with_no_citation_at_all() -> None:
    parsed = parse_answer(
        "Summary: a cause.\nSteps:\n"
        "1. Cited step [INC:TRN-FICO-001]\n"
        "2. Uncited step with no tag\n"
        "Verify: check it.",
        CONTEXT,
    )
    assert [step["uncited"] for step in parsed["steps"]] == [False, True]
    assert parsed["steps"][1]["text"] == "Uncited step with no tag"
    assert parsed["stripped_count"] == 0
    assert parsed["cited_ratio"] == pytest.approx(0.5)


def test_parse_answer_strips_tags_from_the_text_it_returns() -> None:
    parsed = parse_answer(
        "Summary: a cause.\nSteps:\n1. Open the period in OB52 [SOP:SOP-FICO-01#1]\n"
        "Verify: re-post.",
        CONTEXT,
    )
    assert parsed["steps"][0]["text"] == "Open the period in OB52"
    assert "[" not in parsed["steps"][0]["text"]
    assert parsed["summary"] == "a cause."
    assert parsed["verify"] == "re-post."


def test_parse_answer_survives_the_markdown_a_small_model_adds() -> None:
    parsed = parse_answer(
        "**Summary:** the period is closed\n\n"
        "**Steps:**\n"
        "1) First action [INC:TRN-FICO-001]\n"
        "2) Second action, which runs\n"
        "   onto a second line [INC:TRN-FICO-022]\n\n"
        "**Verify:** re-run the posting\n",
        CONTEXT,
    )
    assert parsed["summary"] == "the period is closed"
    assert len(parsed["steps"]) == 2
    assert parsed["steps"][1]["text"] == "Second action, which runs onto a second line"
    assert parsed["verify"] == "re-run the posting"
    assert parsed["cited_ratio"] == pytest.approx(1.0)


def test_parse_answer_counts_a_numbered_step_without_a_steps_header() -> None:
    parsed = parse_answer(
        "Summary: a cause.\n1. Do the thing [INC:TRN-FICO-001]\nVerify: check.",
        CONTEXT,
    )
    assert len(parsed["steps"]) == 1
    assert parsed["summary"] == "a cause."


def test_parse_answer_handles_a_step_on_the_steps_header_line() -> None:
    parsed = parse_answer(
        "Summary: a cause.\nSteps: 1. Do the thing [INC:TRN-FICO-001]\n"
        "2. Do the next thing [INC:TRN-FICO-022]\nVerify: check.",
        CONTEXT,
    )
    assert [step["text"] for step in parsed["steps"]] == [
        "Do the thing",
        "Do the next thing",
    ]
    assert parsed["cited_ratio"] == pytest.approx(1.0)


def test_step_n_lines_are_steps_and_still_need_their_own_citation() -> None:
    """The ``Step N:`` shape qwen2.5:3b writes under chat-v2, bold or not.

    Recognising it makes the grounding check *apply* to those lines -- before, they
    were not steps at all, so an uncited one could never be flagged.
    """
    from app.citations import validate_markdown

    answer = (
        "**Step 1:** Review the open period intervals [SOP:SOP-FICO-01#2]\n"
        "Step 2: Open the period with approval, citing nothing\n"
        "Step 3 - Re-post as on the past ticket [INC:TRN-FICO-001]\n"
    )
    parsed = validate_markdown(answer, CONTEXT)
    assert [step["n"] for step in parsed["steps"]] == [1, 2, 3]
    assert [step["uncited"] for step in parsed["steps"]] == [False, True, False]
    assert parsed["steps"][1]["text"] == "Open the period with approval, citing nothing"
    assert parsed["cited_ratio"] == pytest.approx(2 / 3, abs=1e-3)


def test_a_clock_time_is_not_a_step() -> None:
    parsed = parse_answer("10:30 the job failed.\n2: also not a step", CONTEXT)
    assert parsed["steps"] == []


def test_parse_answer_on_an_empty_or_shapeless_answer() -> None:
    parsed = parse_answer("", CONTEXT)
    assert parsed == {
        "summary": "",
        "steps": [],
        "verify": "",
        "stripped_count": 0,
        "cited_ratio": 0.0,
        "not_enough_evidence": False,
    }
    assert parse_answer("I am sorry, I cannot help with that.", CONTEXT)["steps"] == []


def test_parse_answer_recognises_the_not_enough_evidence_refusal() -> None:
    parsed = parse_answer(
        "Summary: Not enough evidence in past incidents or SOPs.\n"
        "Steps:\n1. Collect the short dump from ST22 [INC:TRN-FICO-001]\n",
        CONTEXT,
    )
    assert parsed["not_enough_evidence"] is True
    assert parsed["cited_ratio"] == pytest.approx(1.0)


def test_a_lowercase_tag_is_not_a_citation() -> None:
    """The prompt says to copy tags exactly; a miscopy must not score as a citation."""
    parsed = parse_answer(
        "Summary: a cause.\nSteps:\n1. Do the thing [inc:TRN-FICO-001]\n", CONTEXT
    )
    assert parsed["steps"][0]["uncited"] is True


def test_citation_context_rejects_something_it_cannot_read() -> None:
    with pytest.raises(TypeError, match="CitationContext"):
        parse_answer("Summary: x.", object())


def test_a_mapping_is_an_acceptable_context() -> None:
    parsed = parse_answer(
        "Summary: a cause.\nSteps:\n1. Act [INC:TRN-FICO-001]\n",
        {"incidents": [{"id": "TRN-FICO-001"}], "sops": []},
    )
    assert parsed["cited_ratio"] == pytest.approx(1.0)


# -------------------------------------------------------------------------- context


def test_truncate_words_cuts_at_the_limit_and_says_so() -> None:
    assert truncate_words("one two three", 90) == "one two three"
    cut = truncate_words(" ".join(str(number) for number in range(200)), 90)
    assert len(cut.split()) == 91
    assert cut.endswith("...")


def test_build_resolve_context_truncates_every_resolution_to_ninety_words() -> None:
    context = rag.build_resolve_context(FICO_TICKET, train_only=True)
    assert context.incidents
    for incident in context.incidents:
        assert len(incident["resolution"].split()) <= rag.RESOLUTION_WORDS + 1


def test_build_resolve_context_filters_by_module_only_when_confident() -> None:
    context = rag.build_resolve_context(FICO_TICKET, train_only=True)
    confidence = context.triage["module"]["confidence"]
    if confidence >= rag.MODULE_FILTER_CONFIDENCE:
        assert context.module_filter == context.triage["module"]["label"]
        assert {incident["module"] for incident in context.incidents} == {
            context.module_filter
        }
    else:
        assert context.module_filter is None


def test_train_only_keeps_the_context_inside_the_training_split() -> None:
    context = rag.build_resolve_context(FICO_TICKET, train_only=True)
    assert {incident["split"] for incident in context.incidents} == {"train"}


def test_a_ticket_quoting_a_message_code_gets_the_entry_and_its_linked_sop() -> None:
    """The specified behaviour: a detected code always brings its linked SOP along."""
    rows = retrieve.frame()
    coded = rows[(rows["source"] == "SYN-300") & (rows["message_code"] != "")]
    row = coded.iloc[0]

    context = rag.build_resolve_context(row["description"], train_only=True)

    assert context.message is not None
    assert context.message["code"] == row["message_code"]
    assert context.message["unverified"] is True
    assert context.message["possible_match"] is False

    linked = context.message["linked_sop"]["sop_id"]
    assert linked
    sop_ids = [sop["sop_id"] for sop in context.sops]
    assert linked in sop_ids, f"{linked} missing from {sop_ids}"
    linked_sop = next(sop for sop in context.sops if sop["sop_id"] == linked)
    assert linked_sop["steps"], "the linked SOP must arrive with citable steps"

    # The whole entry and every step of the linked SOP reach the prompt.
    user_message = context.messages()[1]["content"]
    assert row["message_code"] in user_message
    assert "unverified" in user_message
    for step in linked_sop["steps"]:
        assert f"[SOP:{linked}#{step['n']}]" in user_message


def test_the_linked_sop_is_marked_as_coming_from_the_message() -> None:
    rows = retrieve.frame()
    coded = rows[(rows["source"] == "SYN-300") & (rows["message_code"] != "")]
    for _, row in coded.head(8).iterrows():
        context = rag.build_resolve_context(row["description"], train_only=True)
        assert context.message is not None
        linked = context.message["linked_sop"]["sop_id"]
        marked = [sop for sop in context.sops if sop["via"] == "message link"]
        if marked:  # absent when the text search had already found that SOP
            assert marked[0]["sop_id"] == linked
            assert context.sops[0]["sop_id"] == linked, "it must lead the context"
            return
    pytest.skip("every sampled linked SOP was also found by the text search")


def test_the_prompt_carries_the_system_rules_and_both_tag_forms() -> None:
    context = rag.build_resolve_context(FICO_TICKET, train_only=True)
    system, user = context.messages()
    assert system["role"] == "system"
    assert system["content"] == rag.SYSTEM_PROMPT
    assert "Never recommend granting SAP_ALL" in system["content"]
    assert user["content"].startswith("TICKET:")
    assert "CONTEXT:" in user["content"]
    for incident in context.incidents:
        assert f"[INC:{incident['id']}]" in user["content"]
        assert "Problem:" in user["content"] and "Root cause:" in user["content"]
    for sop in context.sops:
        for step in sop["steps"]:
            assert f"[SOP:{sop['sop_id']}#{step['n']}]" in user["content"]


def test_every_citable_id_in_the_prompt_is_one_the_checker_accepts() -> None:
    """The prompt and the citation checker must not be able to disagree."""
    context = rag.build_resolve_context(FICO_TICKET, train_only=True)
    user_message = context.messages()[1]["content"]
    checker = context.citation_context
    for kind, identifier, raw_step in TAG.findall(user_message):
        step = int(raw_step) if raw_step else None
        assert checker.is_valid(kind, identifier, step), f"{kind}:{identifier}#{step}"


def test_an_empty_ticket_is_rejected_before_anything_is_retrieved() -> None:
    with pytest.raises(ValueError, match="empty"):
        rag.build_resolve_context("   ")


# --------------------------------------------------------------------- the stream


def test_the_event_order_is_context_then_tokens_then_final() -> None:
    events = list(rag.resolve_stream(FICO_TICKET, train_only=True))
    kinds = [event["type"] for event in events]

    assert kinds[0] == "context"
    assert kinds[-1] == "final"
    assert set(kinds[1:-1]) == {"token"}
    assert len(kinds) >= 3, "there must be at least one token between the two ends"

    context, final = events[0], events[-1]
    assert context["prompt_version"] == rag.PROMPT_VERSION
    assert context["train_only"] is True
    assert context["synthetic_data"] is True
    assert {"triage", "message", "causes", "similar", "sops"} <= set(context)

    streamed = "".join(event["text"] for event in events[1:-1])
    assert streamed == final["answer"]
    assert final["steps"] and final["summary"]
    assert final["prompt_version"] == rag.PROMPT_VERSION
    assert final["total_seconds"] >= 0.0


def test_the_fake_answer_cites_what_the_context_offered() -> None:
    """A sanity check on the harness: the fake must produce a fully cited answer."""
    final = rag.resolve(FICO_TICKET, train_only=True)
    assert final["type"] == "final"
    assert final["cited_ratio"] == pytest.approx(1.0)
    assert final["stripped_count"] == 0


def test_an_unreachable_model_still_sends_the_context_then_an_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Dead:
        def chat(self, **_: Any) -> Any:
            raise OSError("connection refused")

    monkeypatch.setattr(rag, "get_llm", lambda: LLM(client=Dead(), fake=False))
    events = list(rag.resolve_stream(FICO_TICKET, train_only=True, use_cache=False))

    assert [event["type"] for event in events] == ["context", "error"]
    assert events[0]["similar"], "the deterministic results must survive a dead model"
    assert "ollama serve" in events[1]["message"]


def test_resolve_collects_the_error_without_raising(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def explode(*_: Any, **__: Any) -> Any:
        raise LLMUnavailable("Model 'qwen2.5:3b' is not installed.")

    monkeypatch.setattr(
        rag, "get_llm", lambda: type("Boom", (), {"chat": explode, "model": "x"})()
    )
    result = rag.resolve(FICO_TICKET, train_only=True)
    assert result["type"] == "error"
    assert result["context"]["type"] == "context"


def test_ndjson_is_one_json_object_per_line() -> None:
    lines = list(rag.resolve_ndjson(FICO_TICKET, train_only=True))
    assert all(line.endswith("\n") for line in lines)
    assert all("\n" not in line[:-1] for line in lines)
    events = [json.loads(line) for line in lines]
    assert events[0]["type"] == "context" and events[-1]["type"] == "final"


# ------------------------------------------------------------------- the endpoint


def _events(response: Any) -> list[dict[str, Any]]:
    """Parse an NDJSON response body into events."""
    return [json.loads(line) for line in response.text.splitlines() if line.strip()]


def test_post_resolve_streams_ndjson_with_buffering_disabled(client: TestClient) -> None:
    response = client.post("/api/resolve", json={"text": FICO_TICKET, "train_only": True})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/x-ndjson")
    assert response.headers["x-accel-buffering"] == "no"
    assert "no-cache" in response.headers["cache-control"]

    events = _events(response)
    assert [events[0]["type"], events[-1]["type"]] == ["context", "final"]
    assert all(event["type"] == "token" for event in events[1:-1])
    assert events[0]["triage"]["module"]["label"]
    assert events[-1]["model"]


def test_post_resolve_defaults_to_searching_everything(client: TestClient) -> None:
    events = _events(client.post("/api/resolve", json={"text": FICO_TICKET}))
    assert events[0]["train_only"] is False


def test_post_resolve_rejects_an_unknown_field(client: TestClient) -> None:
    response = client.post("/api/resolve", json={"text": FICO_TICKET, "k": 5})
    assert response.status_code == 422
    assert "detail" in response.json()


def test_post_resolve_rejects_blank_text(client: TestClient) -> None:
    assert client.post("/api/resolve", json={"text": ""}).status_code == 422
    blank = client.post("/api/resolve", json={"text": "   "})
    assert blank.status_code == 400
    assert "empty" in blank.json()["detail"]


def test_resolve_is_documented_as_an_ndjson_stream(client: TestClient) -> None:
    schema = client.get("/openapi.json").json()
    responses = schema["paths"]["/api/resolve"]["post"]["responses"]
    assert "application/x-ndjson" in responses["200"]["content"]
    assert "503" in responses
    components = schema["components"]["schemas"]
    for name in (
        "ResolveContextEvent", "ResolveTokenEvent", "ResolveFinalEvent",
        "ResolveErrorEvent", "Cause", "Citation", "ResolutionStep",
    ):
        assert name in components, f"{name} missing: the frontend types need it"


def test_the_context_event_matches_its_documented_schema() -> None:
    """The streamed JSON must validate against the model the frontend generates from."""
    from app.schemas import ResolveContextEvent, ResolveFinalEvent

    events = list(rag.resolve_stream(FICO_TICKET, train_only=True))
    ResolveContextEvent.model_validate(events[0])
    ResolveFinalEvent.model_validate(events[-1])


def test_a_resolve_context_can_be_built_by_hand_for_tests() -> None:
    """``ResolveContext`` must be usable without running retrieval."""
    context = ResolveContext(
        text="a ticket",
        triage={},
        module_filter=None,
        message=None,
        causes=[],
        incidents=[{"id": "TRN-FICO-001", "module": "FICO", "score": 0.5,
                    "description": "d", "likely_root_cause": "r", "resolution": "x"}],
        sops=[],
    )
    assert context.has_context is True
    assert "[INC:TRN-FICO-001]" in context.messages()[1]["content"]
    assert context.citation_context.is_valid("INC", "TRN-FICO-001", None)
