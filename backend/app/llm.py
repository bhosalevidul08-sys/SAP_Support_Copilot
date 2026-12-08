"""The only place this project talks to a language model.

One class, :class:`LLM`, reached through the :func:`get_llm` lazy singleton. It has
three jobs and no others:

* **Generate**, streaming or not, through the local Ollama server with the generation
  options from :mod:`app.config` and ``keep_alive="30m"`` so the model is not unloaded
  between requests on a machine that can only hold one at a time.
* **Cache**, in ``data/app.db``. The key is the SHA-256 of the model, the messages and
  the options, so an identical request is free the second time -- which is what makes
  the demo repeatable. A cache hit while streaming is replayed in ~40-character chunks,
  so the UI cannot tell the difference.
* **Fake**, under ``LLM_FAKE=1``: a deterministic answer in the resolution format that
  cites whatever ids it is given. No Ollama, no network, no model load. The whole test
  suite runs this way.

Anything that is not generation -- routing, retrieval, likely causes, message lookup,
gap detection, scoring -- is deterministic code elsewhere and must never come through
here.

A speed baseline for the current laptop::

    python -m app.llm --speed-check
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import sqlite3
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping, Sequence

from .config import Settings, get_settings

logger = logging.getLogger("app.llm")

#: A chat message: ``{"role": "system"|"user"|"assistant", "content": "..."}``.
Message = Mapping[str, str]

#: Seconds to wait for the Ollama server to accept a connection. Generation itself is
#: deliberately left unbounded: 3B models on a CPU are slow, and a half-written answer
#: killed by a read timeout is worse than a slow one.
CONNECT_TIMEOUT = 3.0

#: Size of the chunks a cached or faked answer is replayed in.
REPLAY_CHUNK = 40

#: Characters per token. Only ever used for log lines and the speed baseline.
CHARS_PER_TOKEN = 4

#: Appended to every unreachable-server message, so the user is always told what to do.
ACTION = "Start Ollama with `ollama serve`, then retry."

#: Citation tags the fake answer copies out of the prompt. Kept in step with the tag
#: grammar P5 defines; this module only needs to *find* them, not validate them.
_INC_TAG = re.compile(r"\[INC:[A-Za-z0-9\-]+\]")
_SOP_TAG = re.compile(r"\[SOP:[A-Za-z0-9\-]+#\d+\]")

_FAKE_NO_CONTEXT = (
    "Fake LLM (LLM_FAKE=1): no citable context was supplied, so there is nothing to "
    "ground an answer in. Start Ollama and unset LLM_FAKE for a real answer."
)

_FAKE_STEP_TEXT = (
    "Follow the procedure step that covers this task.",
    "Apply the fix recorded on the closest comparable incident.",
    "Re-run the failing transaction and confirm the message no longer appears.",
)


class LLMUnavailable(RuntimeError):
    """Raised when the local model cannot be reached or is not installed.

    The message is written to be shown to the user as-is: it always says what to do.
    """


@dataclass(frozen=True, slots=True)
class CallStats:
    """What one :meth:`LLM.chat` call cost. Passed to ``on_stats`` and logged."""

    model: str
    cached: bool
    stream: bool
    prompt_tokens: int
    seconds_to_first_token: float
    total_seconds: float
    response_chars: int
    eval_count: int | None = None
    eval_seconds: float | None = None
    prompt_eval_count: int | None = None

    @property
    def tokens_per_second(self) -> float:
        """Output tokens per second, from Ollama's own count when it reported one."""
        if self.eval_count and self.eval_seconds:
            return self.eval_count / self.eval_seconds
        estimated = self.response_chars / CHARS_PER_TOKEN
        return estimated / self.total_seconds if self.total_seconds > 0 else 0.0


# ------------------------------------------------------------------------- cache


def cache_key(model: str, messages: Sequence[Message], options: Mapping[str, Any]) -> str:
    """Return the cache key for one request.

    SHA-256 of ``{"model", "messages", "options"}`` serialised with sorted keys, so the
    key depends on the request and nothing else -- not on when it was made, and not on
    the prompt version, which is recorded alongside the row as metadata.
    """
    payload = json.dumps(
        {
            "model": model,
            "messages": [
                {
                    "role": str(message.get("role", "")),
                    "content": str(message.get("content", "")),
                }
                for message in messages
            ],
            "options": dict(options),
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


_SCHEMA = """
CREATE TABLE IF NOT EXISTS llm_cache (
    key            TEXT PRIMARY KEY,
    model          TEXT NOT NULL,
    created_at     TEXT NOT NULL,
    prompt_version TEXT NOT NULL DEFAULT '',
    response       TEXT NOT NULL
)
"""

_initialised: set[str] = set()
_init_lock = threading.Lock()


@contextmanager
def _connect(db_path: Path) -> Iterator[sqlite3.Connection]:
    """Open a short-lived connection, creating the schema on first use.

    One connection per operation rather than a shared one: FastAPI runs sync endpoints
    in a thread pool and an SQLite connection is not shareable across threads. Opening
    a connection costs microseconds and the cache is not a hot path.
    """
    key = str(db_path)
    if key not in _initialised:
        with _init_lock:
            if key not in _initialised:
                db_path.parent.mkdir(parents=True, exist_ok=True)
                setup = sqlite3.connect(db_path)
                try:
                    setup.execute("PRAGMA journal_mode=WAL")
                    setup.execute(_SCHEMA)
                    setup.commit()
                finally:
                    setup.close()
                _initialised.add(key)
    connection = sqlite3.connect(db_path)
    try:
        yield connection
    finally:
        connection.close()


def cache_get(key: str, db_path: Path) -> str | None:
    """Return the cached response for ``key``, or ``None``."""
    try:
        with _connect(db_path) as connection:
            row = connection.execute(
                "SELECT response FROM llm_cache WHERE key = ?", (key,)
            ).fetchone()
    except sqlite3.Error:  # a broken cache must never break generation
        logger.warning("llm cache unreadable at %s; continuing without it", db_path)
        return None
    return str(row[0]) if row else None


def cache_put(key: str, response: str, model: str, prompt_version: str, db_path: Path) -> None:
    """Store ``response`` under ``key``, replacing any earlier row."""
    try:
        with _connect(db_path) as connection:
            connection.execute(
                "INSERT OR REPLACE INTO llm_cache "
                "(key, model, created_at, prompt_version, response) VALUES (?, ?, ?, ?, ?)",
                (
                    key,
                    model,
                    datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    prompt_version,
                    response,
                ),
            )
            connection.commit()
    except sqlite3.Error:
        logger.warning("could not write to the llm cache at %s", db_path)


def cache_size(db_path: Path | None = None) -> int:
    """How many responses the cache holds."""
    path = db_path or get_settings().db_path
    if not path.exists():
        return 0
    try:
        with _connect(path) as connection:
            return int(connection.execute("SELECT COUNT(*) FROM llm_cache").fetchone()[0])
    except sqlite3.Error:
        return 0


# -------------------------------------------------------------------- streaming


def chunk_text(text: str, size: int = REPLAY_CHUNK) -> Iterator[str]:
    """Yield ``text`` in ~``size``-character pieces, breaking at whitespace.

    Used to replay a cached or faked answer. Breaking on whitespace rather than at a
    fixed offset makes a replay look like real token streaming in the UI; a run of
    non-whitespace longer than ``size`` is cut where it has to be.
    """
    if not text:
        return
    start = 0
    length = len(text)
    while start < length:
        if length - start <= size:
            yield text[start:]
            return
        space = text.find(" ", start + size)
        newline = text.find("\n", start + size)
        cut = min(x for x in (space, newline) if x != -1) if (space != -1 or newline != -1) else -1
        if cut == -1 or cut - start > size * 2:
            cut = start + size
        else:
            cut += 1
        yield text[start:cut]
        start = cut


# ------------------------------------------------------------------- fake model


def fake_answer(messages: Sequence[Message]) -> str:
    """Build the deterministic fake answer for ``messages``.

    It cites the first two ``[INC:...]`` tags and the first ``[SOP:...#n]`` tag found in
    the user message, in the same format the real resolution prompt asks for, so every
    downstream parser and test can run without Ollama. With no tags to copy it returns a
    fixed short answer instead.
    """
    user = "\n".join(
        str(message.get("content", ""))
        for message in messages
        if str(message.get("role", "")) == "user"
    ) or "\n".join(str(message.get("content", "")) for message in messages)

    incidents = list(dict.fromkeys(_INC_TAG.findall(user)))[:2]
    sops = list(dict.fromkeys(_SOP_TAG.findall(user)))[:1]
    tags = sops + incidents
    if not tags:
        return _FAKE_NO_CONTEXT

    system = str(messages[0].get("content", "")) if messages else ""
    if "Prompt kb-" in system:
        return ("# Synthetic support draft\n\n## Problem statement\n"
                "Synthetic incident requiring SME validation.\n\n## Root cause\n"
                f"Review the recorded cause. {tags[-1]}\n\n## Resolution steps\n"
                f"1. Follow the approved diagnostic procedure. {tags[0]}\n\n"
                "## Validation procedure\nConfirm the reported symptom is resolved.\n\n"
                f"## Related SOP\nConsult the linked draft procedure. {tags[0]}")
    if "Prompt chat-" in system:
        # The chat-v3 shape: an Answer line, then three cited numbered steps, citing
        # the real question's CONTEXT (the last user turn), not the format demo turns.
        last = next((str(m.get("content", "")) for m in reversed(messages)
                     if str(m.get("role", "")) == "user"), user)
        steps = list(dict.fromkeys(_SOP_TAG.findall(last)))[:3] or sops
        texts = ("Follow the SOP checks and retain all required approvals.",
                 "Perform the check the procedure names before changing anything.",
                 "Confirm the outcome against the final check of the procedure.")
        return "\n".join(
            ["Answer: Deterministic fake answer from the supplied procedure."]
            + [f"{n}. {text} {steps[(n - 1) % len(steps)]}"
               for n, text in enumerate(texts, start=1)])

    lines = [
        "Summary: Deterministic fake answer; the cause named by the closest context "
        "entry is the most likely one.",
        "Steps:",
    ]
    for number, text in enumerate(_FAKE_STEP_TEXT, start=1):
        lines.append(f"{number}. {text} {tags[(number - 1) % len(tags)]}")
    lines.append("Verify: Re-run the transaction and confirm the reported message is gone.")
    return "\n".join(lines)


# -------------------------------------------------------------------- the client


class LLM:
    """A local chat model with a response cache and a deterministic fake mode.

    Build one through :func:`get_llm` rather than directly, unless you are a test that
    wants to inject a client or force a mode.
    """

    def __init__(
        self,
        model: str | None = None,
        *,
        settings: Settings | None = None,
        client: Any | None = None,
        fake: bool | None = None,
        db_path: Path | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self.model = model or self._settings.llm_model
        self.fake = self._settings.llm_fake if fake is None else fake
        self._db_path = db_path or self._settings.db_path
        self._client = client
        self._client_lock = threading.Lock()
        self.options: dict[str, Any] = {
            "temperature": self._settings.temperature,
            "num_ctx": self._settings.num_ctx,
            "num_predict": self._settings.num_predict,
            "num_gpu": 0,  # Project hardware constraint: CPU only.
        }

    # --- client ---

    def client(self) -> Any:
        """Return the Ollama client, building it on first use."""
        if self._client is None:
            with self._client_lock:
                if self._client is None:
                    self._client = build_client()
        return self._client

    # --- generation ---

    def chat(
        self,
        messages: Sequence[Message],
        stream: bool = False,
        *,
        prompt_version: str = "",
        use_cache: bool = True,
        on_stats: Callable[[CallStats], None] | None = None,
    ) -> str | Iterator[str]:
        """Answer ``messages``.

        With ``stream=False`` this returns the whole answer as a string. With
        ``stream=True`` it returns an iterator of text chunks -- from the model, or
        replayed from the cache, or faked, all three indistinguishable to the caller.

        Raises :class:`LLMUnavailable` if the model cannot be reached. In fake mode it
        never raises and never touches the network.
        """
        prepared = [
            {"role": str(m.get("role", "user")), "content": str(m.get("content", ""))}
            for m in messages
        ]
        prompt_tokens = sum(len(m["content"]) for m in prepared) // CHARS_PER_TOKEN

        if self.fake:
            answer = fake_answer(prepared)
            return self._replay(answer, stream, prompt_tokens, cached=False, on_stats=on_stats)

        key = cache_key(self.model, prepared, self.options)
        if use_cache:
            cached = cache_get(key, self._db_path)
            if cached is not None:
                return self._replay(
                    cached, stream, prompt_tokens, cached=True, on_stats=on_stats
                )

        if stream:
            return self._stream(prepared, key, prompt_tokens, prompt_version, use_cache, on_stats)
        return self._complete(prepared, key, prompt_tokens, prompt_version, use_cache, on_stats)

    # --- replay of a cached or faked answer ---

    def _replay(
        self,
        answer: str,
        stream: bool,
        prompt_tokens: int,
        *,
        cached: bool,
        on_stats: Callable[[CallStats], None] | None,
    ) -> str | Iterator[str]:
        """Return an answer that is already known, whole or in chunks."""
        if not stream:
            self._report(
                CallStats(
                    model=self.model,
                    cached=cached,
                    stream=False,
                    prompt_tokens=prompt_tokens,
                    seconds_to_first_token=0.0,
                    total_seconds=0.0,
                    response_chars=len(answer),
                ),
                on_stats,
            )
            return answer

        def replay() -> Iterator[str]:
            started = time.perf_counter()
            first = 0.0
            for position, piece in enumerate(chunk_text(answer)):
                if position == 0:
                    first = time.perf_counter() - started
                yield piece
            self._report(
                CallStats(
                    model=self.model,
                    cached=cached,
                    stream=True,
                    prompt_tokens=prompt_tokens,
                    seconds_to_first_token=first,
                    total_seconds=time.perf_counter() - started,
                    response_chars=len(answer),
                ),
                on_stats,
            )

        return replay()

    # --- real generation ---

    def _complete(
        self,
        messages: Sequence[Message],
        key: str,
        prompt_tokens: int,
        prompt_version: str,
        use_cache: bool,
        on_stats: Callable[[CallStats], None] | None,
    ) -> str:
        """One blocking generation."""
        started = time.perf_counter()
        with translate_errors(self.model):
            response = self.client().chat(
                model=self.model,
                messages=list(messages),
                stream=False,
                options=self.options,
                keep_alive=self._settings.llm_keep_alive,
            )
        answer = _content_of(response)
        elapsed = time.perf_counter() - started
        if use_cache and answer:
            cache_put(key, answer, self.model, prompt_version, self._db_path)
        self._report(
            CallStats(
                model=self.model,
                cached=False,
                stream=False,
                prompt_tokens=prompt_tokens,
                seconds_to_first_token=elapsed,
                total_seconds=elapsed,
                response_chars=len(answer),
                eval_count=_stat_of(response, "eval_count"),
                eval_seconds=_nanos_to_seconds(_stat_of(response, "eval_duration")),
                prompt_eval_count=_stat_of(response, "prompt_eval_count"),
            ),
            on_stats,
        )
        return answer

    def _stream(
        self,
        messages: Sequence[Message],
        key: str,
        prompt_tokens: int,
        prompt_version: str,
        use_cache: bool,
        on_stats: Callable[[CallStats], None] | None,
    ) -> Iterator[str]:
        """Stream a generation, caching it once it has finished."""
        started = time.perf_counter()
        first = 0.0
        pieces: list[str] = []
        eval_count: int | None = None
        eval_seconds: float | None = None
        prompt_eval_count: int | None = None

        with translate_errors(self.model):
            parts = self.client().chat(
                model=self.model,
                messages=list(messages),
                stream=True,
                options=self.options,
                keep_alive=self._settings.llm_keep_alive,
            )
            for part in parts:
                piece = _content_of(part)
                if piece:
                    if not pieces:
                        first = time.perf_counter() - started
                    pieces.append(piece)
                    yield piece
                reported = _stat_of(part, "eval_count")
                if reported is not None:
                    eval_count = reported
                    eval_seconds = _nanos_to_seconds(_stat_of(part, "eval_duration"))
                    prompt_eval_count = _stat_of(part, "prompt_eval_count")

        answer = "".join(pieces)
        if use_cache and answer:
            cache_put(key, answer, self.model, prompt_version, self._db_path)
        self._report(
            CallStats(
                model=self.model,
                cached=False,
                stream=True,
                prompt_tokens=prompt_tokens,
                seconds_to_first_token=first,
                total_seconds=time.perf_counter() - started,
                response_chars=len(answer),
                eval_count=eval_count,
                eval_seconds=eval_seconds,
                prompt_eval_count=prompt_eval_count,
            ),
            on_stats,
        )

    # --- reporting ---

    def _report(self, stats: CallStats, on_stats: Callable[[CallStats], None] | None) -> None:
        """Log one line for the call and hand the numbers to ``on_stats``."""
        logger.info(
            "llm model=%s cached=%s stream=%s prompt_tokens~%d ttft=%.2fs total=%.2fs",
            stats.model,
            "yes" if stats.cached else "no",
            "yes" if stats.stream else "no",
            stats.prompt_tokens,
            stats.seconds_to_first_token,
            stats.total_seconds,
        )
        if on_stats is not None:
            on_stats(stats)


# ----------------------------------------------------------------- ollama glue


def build_client() -> Any:
    """Return an Ollama client with a connect timeout and no read timeout."""
    try:
        import httpx
        import ollama
    except ImportError as error:  # pragma: no cover - both are hard dependencies
        raise LLMUnavailable(
            f"The ollama Python client is not installed ({error}). "
            "Install it with `pip install ollama`."
        ) from error
    timeout = httpx.Timeout(
        CONNECT_TIMEOUT, connect=CONNECT_TIMEOUT, read=None, write=None, pool=CONNECT_TIMEOUT
    )
    return ollama.Client(timeout=timeout)


@contextmanager
def translate_errors(model: str) -> Iterator[None]:
    """Turn any transport or server failure into :class:`LLMUnavailable`."""
    try:
        yield
    except LLMUnavailable:
        raise
    except Exception as error:  # noqa: BLE001 - every failure mode gets one message
        text = str(error)
        status = getattr(error, "status_code", None)
        if status == 404 or "not found" in text.lower():
            raise LLMUnavailable(
                f"Model {model!r} is not installed. Run `ollama pull {model}`, then retry."
            ) from error
        raise LLMUnavailable(
            f"Could not reach the local model {model!r} "
            f"({type(error).__name__}: {text}). {ACTION}"
        ) from error


def _content_of(response: Any) -> str:
    """Pull the assistant text out of an Ollama chat response or stream part."""
    message = getattr(response, "message", None)
    if message is None and isinstance(response, Mapping):
        message = response.get("message")
    if message is None:
        return ""
    content = getattr(message, "content", None)
    if content is None and isinstance(message, Mapping):
        content = message.get("content")
    return str(content or "")


def _stat_of(response: Any, name: str) -> int | None:
    """Read one of Ollama's timing counters, which only the final part carries."""
    value = getattr(response, name, None)
    if value is None and isinstance(response, Mapping):
        value = response.get(name)
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _nanos_to_seconds(value: int | None) -> float | None:
    """Convert Ollama's nanosecond durations to seconds."""
    return None if value is None else value / 1_000_000_000


def reachable(timeout: float = 2.0) -> bool:
    """Whether the local Ollama server answers a model list within ``timeout``.

    Never raises: a missing package, a refused connection or a hung server all mean
    "not reachable". Retrieval needs no model, so this is information for
    ``/api/health``, not a gate.
    """
    try:
        import ollama

        ollama.Client(timeout=timeout).list()
    except Exception:  # noqa: BLE001 - any failure at all means unreachable
        return False
    return True


# --------------------------------------------------------------- lazy singleton

_llm: LLM | None = None
_llm_lock = threading.Lock()


def get_llm() -> LLM:
    """Return the process-wide :class:`LLM`, building it on first use."""
    global _llm
    if _llm is None:
        with _llm_lock:
            if _llm is None:
                _llm = LLM()
    return _llm


def reset_llm() -> None:
    """Drop the cached singleton. Used by tests; not used in the app."""
    global _llm
    with _llm_lock:
        _llm = None


# ------------------------------------------------------------------ speed check

#: A ~300-token prompt shaped like a real resolution request, for the speed baseline.
#: Trimmed to two SOP steps and one past incident so Ollama's own ``prompt_eval_count``
#: lands near 300; the full P5 prompt is roughly twice this.
SPEED_CHECK_MESSAGES: tuple[dict[str, str], ...] = (
    {
        "role": "system",
        "content": (
            "You are an SAP application support assistant helping an L1/L2 analyst "
            "resolve a ticket. Use ONLY the context provided: past incidents marked "
            "[INC:id] and SOP steps marked [SOP:id#n]. Write one summary sentence, then "
            "3 numbered steps, each ending with a citation tag copied from the context."
        ),
    },
    {
        "role": "user",
        "content": (
            "TICKET: Users cannot post journal entries in company code 4100. The system "
            "returns message F5 201, posting period not open for account type S, for a "
            "document dated in the previous month.\n\n"
            "DETECTED MESSAGE (unverified): F5 201 - Posting period not open.\n\n"
            "CONTEXT\n"
            "[INC:TRN-FICO-001] (FICO, score 0.76) Problem: Journal entry posting fails "
            "with a period error for account type S in company code 4100. Root cause: "
            "The posting period variant was not opened for the account type. "
            "Resolution: Opened the period for account type S in OB52 for the variant "
            "assigned to the company code, after confirming with the finance close "
            "owner, then asked the user to repost.\n"
            "[SOP:SOP-FICO-01#3] Review the open period intervals for the variant and "
            "the account type (OB52)\n"
            "[SOP:SOP-FICO-01#4] Obtain approval from the finance close owner before "
            "changing any period interval\n\n"
            "Write the resolution now."
        ),
    },
)


def speed_check(model: str | None = None, *, quiet: bool = False) -> CallStats:
    """Stream one ~300-token prompt through :class:`LLM` and print the timings.

    This is the laptop's speed baseline. It bypasses the response cache on purpose --
    a cache hit would measure SQLite, not generation.
    """
    settings = get_settings()
    llm = LLM(model, settings=settings, fake=False)
    prompt_chars = sum(len(m["content"]) for m in SPEED_CHECK_MESSAGES)
    print(f"model          {llm.model}")
    print(f"options        {llm.options}")
    print(f"prompt         {prompt_chars} chars (~{prompt_chars // CHARS_PER_TOKEN} tokens)")
    print("streaming..." if quiet else "streaming...\n")

    captured: list[CallStats] = []
    started = time.perf_counter()
    first_token_at: float | None = None
    characters = 0
    for piece in llm.chat(SPEED_CHECK_MESSAGES, True, use_cache=False, on_stats=captured.append):
        if first_token_at is None:
            first_token_at = time.perf_counter() - started
        characters += len(piece)
        if not quiet:
            print(piece, end="", flush=True)
    total = time.perf_counter() - started

    stats = (
        captured[0]
        if captured
        else CallStats(
            model=llm.model,
            cached=False,
            stream=True,
            prompt_tokens=prompt_chars // CHARS_PER_TOKEN,
            seconds_to_first_token=first_token_at or 0.0,
            total_seconds=total,
            response_chars=characters,
        )
    )
    print("\n")
    if stats.prompt_eval_count:
        print(f"prompt tokens         {stats.prompt_eval_count} (reported by Ollama)")
    print(f"time to first token   {stats.seconds_to_first_token:7.2f} s")
    print(f"total time            {stats.total_seconds:7.2f} s")
    print(f"response              {stats.response_chars} chars")
    if stats.eval_count:
        print(f"output tokens         {stats.eval_count} (reported by Ollama)")
        print(f"tokens per second     {stats.tokens_per_second:7.2f} tok/s")
    else:
        print(f"output tokens         ~{stats.response_chars // CHARS_PER_TOKEN} (estimated)")
        print(f"tokens per second     {stats.tokens_per_second:7.2f} tok/s (estimated)")
    return stats


def main(argv: Sequence[str] | None = None) -> int:
    """``python -m app.llm --speed-check``."""
    import argparse

    parser = argparse.ArgumentParser(description="Local LLM client checks.")
    parser.add_argument(
        "--speed-check",
        action="store_true",
        help="stream one ~300-token prompt and print the timing baseline",
    )
    parser.add_argument("--model", default=None, help="override the configured model")
    parser.add_argument(
        "--runs",
        type=int,
        default=1,
        help="how many times to run it; the first run includes the model load",
    )
    parser.add_argument(
        "--quiet", action="store_true", help="print the timings but not the answer"
    )
    args = parser.parse_args(list(argv) if argv is not None else None)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    if not args.speed_check:
        parser.print_help()
        return 1
    try:
        for run in range(1, max(1, args.runs) + 1):
            label = "cold (includes model load)" if run == 1 else f"warm run {run}"
            print(f"\n===== {label} =====")
            speed_check(args.model, quiet=args.quiet)
    except LLMUnavailable as error:
        print(f"\nLLM unavailable: {error}")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
