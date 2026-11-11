"""Tests for the LLM client: fake mode, the SQLite cache, streaming and failures.

No test here needs Ollama. The fake mode covers generation, and the cache and error
paths run against a stub client, so the suite is the same on a machine with no model
installed.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterator

import pytest

from app.llm import (
    LLM,
    CallStats,
    LLMUnavailable,
    cache_get,
    cache_key,
    cache_put,
    cache_size,
    chunk_text,
    fake_answer,
    get_llm,
)

CONTEXT = (
    "TICKET: posting fails in company code 4100.\n\n"
    "CONTEXT\n"
    "[INC:TRN-FICO-001] (FICO, score 0.76) Problem: period error. Resolution: opened "
    "the period in OB52.\n"
    "[INC:TRN-FICO-022] (FICO, score 0.61) Problem: asset period error.\n"
    "[SOP:SOP-FICO-01#3] Review the open period intervals (OB52)\n"
    "[SOP:SOP-FICO-01#4] Obtain approval from the finance close owner\n"
)

MESSAGES = (
    {"role": "system", "content": "You are an SAP application support assistant."},
    {"role": "user", "content": CONTEXT},
)


class StubClient:
    """An Ollama stand-in that counts calls and can be told to fail."""

    def __init__(self, answer: str = "Stub answer.", error: Exception | None = None) -> None:
        self.answer = answer
        self.error = error
        self.calls = 0

    def chat(self, **kwargs: Any) -> Any:
        self.calls += 1
        if self.error is not None:
            raise self.error
        if kwargs.get("stream"):
            return self._stream()
        return {
            "message": {"content": self.answer},
            "eval_count": 7,
            "eval_duration": 1_000_000_000,
        }

    def _stream(self) -> Iterator[dict[str, Any]]:
        for word in self.answer.split(" "):
            yield {"message": {"content": word + " "}}
        yield {"message": {"content": ""}, "eval_count": 7, "eval_duration": 1_000_000_000}


def _llm(tmp_path: Path, client: StubClient) -> LLM:
    """A real-mode LLM wired to ``client`` and a throwaway database."""
    return LLM("test-model", client=client, fake=False, db_path=tmp_path / "app.db")


# ------------------------------------------------------------------------ fake mode


def test_the_app_runs_in_fake_mode_under_pytest() -> None:
    assert get_llm().fake is True, "conftest must force LLM_FAKE=1"


def test_fake_answer_cites_the_ids_it_was_given() -> None:
    """The fake must look like a real resolution so P5's parser can be tested on it."""
    answer = fake_answer(MESSAGES)
    assert "[INC:" in answer and "[SOP:" in answer
    assert "[SOP:SOP-FICO-01#3]" in answer
    assert "[INC:TRN-FICO-001]" in answer
    assert "[INC:TRN-FICO-022]" in answer
    assert answer.startswith("Summary:")
    assert "\nSteps:\n" in answer
    assert "\nVerify:" in answer


def test_fake_answer_cites_at_most_two_incidents_and_one_sop() -> None:
    messages = [
        {
            "role": "user",
            "content": "[INC:A-1] [INC:A-2] [INC:A-3] [SOP:S-1#1] [SOP:S-2#2]",
        }
    ]
    answer = fake_answer(messages)
    assert "[INC:A-3]" not in answer
    assert "[SOP:S-2#2]" not in answer


def test_fake_answer_is_a_fixed_short_reply_without_context() -> None:
    answer = fake_answer([{"role": "user", "content": "what is going on?"}])
    assert "[INC:" not in answer and "[SOP:" not in answer
    assert "LLM_FAKE=1" in answer
    assert len(answer) < 400


def test_fake_mode_is_deterministic_and_streams_the_same_text() -> None:
    llm = LLM(fake=True)
    whole = llm.chat(MESSAGES)
    assert isinstance(whole, str)
    streamed = "".join(llm.chat(MESSAGES, True))
    assert streamed == whole == llm.chat(MESSAGES)


def test_fake_mode_never_builds_a_client(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fake mode must not touch the network, even to construct a client."""

    def _boom() -> None:
        raise AssertionError("fake mode must not build an Ollama client")

    monkeypatch.setattr("app.llm.build_client", _boom)
    assert isinstance(LLM(fake=True).chat(MESSAGES), str)


# -------------------------------------------------------------------------- chunking


@pytest.mark.parametrize("size", [1, 7, 40, 500])
def test_chunk_text_reassembles_exactly(size: int) -> None:
    text = fake_answer(MESSAGES)
    assert "".join(chunk_text(text, size)) == text


def test_chunk_text_breaks_near_the_requested_size() -> None:
    chunks = list(chunk_text("word " * 60, 40))
    assert len(chunks) > 1
    assert all(len(chunk) <= 80 for chunk in chunks)


def test_chunk_text_handles_a_single_long_run() -> None:
    chunks = list(chunk_text("x" * 100, 40))
    assert "".join(chunks) == "x" * 100
    assert max(len(chunk) for chunk in chunks) == 40


def test_chunk_text_of_empty_text_yields_nothing() -> None:
    assert list(chunk_text("")) == []


# ----------------------------------------------------------------------------- cache


def test_cache_key_depends_on_the_request_and_nothing_else() -> None:
    options = {"temperature": 0.2, "num_ctx": 4096}
    first = cache_key("qwen2.5:3b", MESSAGES, options)
    assert first == cache_key("qwen2.5:3b", MESSAGES, dict(reversed(list(options.items()))))
    assert first != cache_key("llama3.2:3b", MESSAGES, options)
    assert first != cache_key("qwen2.5:3b", MESSAGES, {**options, "temperature": 0.9})
    assert first != cache_key(
        "qwen2.5:3b", [{"role": "user", "content": "other"}], options
    )
    assert len(first) == 64


def test_a_cache_hit_returns_identical_text_without_calling_ollama(tmp_path: Path) -> None:
    client = StubClient("Summary: cached. Steps:\n1. Do the thing. [INC:TRN-FICO-001]")
    llm = _llm(tmp_path, client)

    first = llm.chat(MESSAGES)
    assert client.calls == 1
    assert first == client.answer

    second = llm.chat(MESSAGES)
    assert second == first
    assert client.calls == 1, "the second call must be served from the cache"

    # A fresh instance over the same database is still a hit: the cache is on disk.
    assert _llm(tmp_path, StubClient("different")).chat(MESSAGES) == first


def test_a_streamed_cache_hit_replays_the_text_in_chunks(tmp_path: Path) -> None:
    client = StubClient("one two three four five six seven eight nine ten eleven twelve")
    llm = _llm(tmp_path, client)
    generated = "".join(llm.chat(MESSAGES, True))
    assert generated.strip() == client.answer
    assert client.calls == 1

    chunks = list(llm.chat(MESSAGES, True))
    assert client.calls == 1, "the replay must not reach the client"
    assert "".join(chunks) == generated
    assert len(chunks) > 1, "a cached answer must still arrive in pieces"


def test_use_cache_false_bypasses_the_cache_in_both_directions(tmp_path: Path) -> None:
    client = StubClient("fresh every time")
    llm = _llm(tmp_path, client)
    llm.chat(MESSAGES, use_cache=False)
    llm.chat(MESSAGES, use_cache=False)
    assert client.calls == 2
    assert cache_size(tmp_path / "app.db") == 0


def test_the_cache_records_the_model_and_prompt_version(tmp_path: Path) -> None:
    db_path = tmp_path / "app.db"
    key = cache_key("test-model", MESSAGES, {})
    cache_put(key, "stored", "test-model", "resolve-v1", db_path)
    assert cache_get(key, db_path) == "stored"
    assert cache_size(db_path) == 1

    import sqlite3

    with sqlite3.connect(db_path) as connection:
        row = connection.execute(
            "SELECT model, prompt_version, created_at FROM llm_cache WHERE key = ?", (key,)
        ).fetchone()
    assert row[0] == "test-model"
    assert row[1] == "resolve-v1"
    assert row[2].startswith("20")


def test_cache_size_of_a_missing_database_is_zero(tmp_path: Path) -> None:
    assert cache_size(tmp_path / "nothing-here.db") == 0


def test_a_missing_cache_entry_reads_back_as_none(tmp_path: Path) -> None:
    assert cache_get("no-such-key", tmp_path / "app.db") is None


# ------------------------------------------------------------------------- streaming


def test_a_streamed_generation_is_cached_once_it_finishes(tmp_path: Path) -> None:
    client = StubClient("alpha beta gamma")
    llm = _llm(tmp_path, client)
    assert "".join(llm.chat(MESSAGES, True)) == "alpha beta gamma "
    assert cache_size(tmp_path / "app.db") == 1


def test_stats_report_timings_and_the_cache_state(tmp_path: Path) -> None:
    captured: list[CallStats] = []
    llm = _llm(tmp_path, StubClient("some answer"))

    llm.chat(MESSAGES, on_stats=captured.append)
    assert captured[0].cached is False
    assert captured[0].stream is False
    assert captured[0].prompt_tokens > 0
    assert captured[0].eval_count == 7

    llm.chat(MESSAGES, on_stats=captured.append)
    assert captured[1].cached is True
    assert captured[1].total_seconds >= 0.0


def test_tokens_per_second_uses_ollamas_count_when_it_has_one() -> None:
    stats = CallStats(
        model="m",
        cached=False,
        stream=True,
        prompt_tokens=100,
        seconds_to_first_token=1.0,
        total_seconds=4.0,
        response_chars=400,
        eval_count=50,
        eval_seconds=5.0,
    )
    assert stats.tokens_per_second == pytest.approx(10.0)
    estimated = CallStats(
        model="m",
        cached=False,
        stream=True,
        prompt_tokens=100,
        seconds_to_first_token=1.0,
        total_seconds=4.0,
        response_chars=400,
    )
    assert estimated.tokens_per_second == pytest.approx(25.0)


# ---------------------------------------------------------------------------- errors


def test_an_unreachable_server_raises_llm_unavailable_with_an_action(tmp_path: Path) -> None:
    llm = _llm(tmp_path, StubClient(error=ConnectionRefusedError("connection refused")))
    with pytest.raises(LLMUnavailable) as caught:
        llm.chat(MESSAGES)
    assert "ollama serve" in str(caught.value)


def test_a_missing_model_says_to_pull_it(tmp_path: Path) -> None:
    llm = _llm(tmp_path, StubClient(error=RuntimeError('model "test-model" not found')))
    with pytest.raises(LLMUnavailable) as caught:
        llm.chat(MESSAGES)
    assert "ollama pull test-model" in str(caught.value)


def test_a_streaming_failure_also_raises_llm_unavailable(tmp_path: Path) -> None:
    llm = _llm(tmp_path, StubClient(error=OSError("socket closed")))
    with pytest.raises(LLMUnavailable):
        list(llm.chat(MESSAGES, True))


def test_nothing_is_cached_when_generation_fails(tmp_path: Path) -> None:
    llm = _llm(tmp_path, StubClient(error=ConnectionRefusedError("refused")))
    with pytest.raises(LLMUnavailable):
        llm.chat(MESSAGES)
    assert cache_size(tmp_path / "app.db") == 0


def test_reachable_is_false_when_the_client_cannot_be_built(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app import llm as llm_module

    def _boom(*_: object, **__: object) -> None:
        raise RuntimeError("connection refused")

    monkeypatch.setattr("ollama.Client", _boom)
    assert llm_module.reachable(timeout=0.1) is False


# ----------------------------------------------------------------------- the options


def test_generation_options_come_from_config() -> None:
    from app.config import get_settings

    settings = get_settings()
    options = LLM(fake=True).options
    assert options == {
        "temperature": settings.temperature,
        "num_ctx": settings.num_ctx,
        "num_predict": settings.num_predict,
        "num_gpu": 0,
    }
    assert options["num_ctx"] == 4096, "the 8 GB laptop budget is 4096 tokens"


def test_keep_alive_is_passed_to_ollama(tmp_path: Path) -> None:
    """The model must stay resident: reloading a 3B model costs seconds."""
    seen: dict[str, Any] = {}

    class Recorder(StubClient):
        def chat(self, **kwargs: Any) -> Any:
            seen.update(kwargs)
            return super().chat(**kwargs)

    _llm(tmp_path, Recorder()).chat(MESSAGES)
    assert seen["keep_alive"] == "30m"
    assert seen["model"] == "test-model"
    assert seen["options"]["num_ctx"] == 4096
