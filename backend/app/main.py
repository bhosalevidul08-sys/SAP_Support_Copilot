"""The FastAPI application.

Nothing heavy is loaded *on the startup path*. The embedding model, the vector store and
the incident frame are all lazy singletons, so the server starts in well under a second
and pays for the model only on the first request that actually needs it. That matters on
an 8 GB laptop and it keeps ``/api/health`` answerable even if a model is missing.

In demo mode a background thread then fills those singletons in and sends one tiny
generation, so the first answer an audience sees is not the one that pays the ~8 s model
load. It is never awaited and every step of it is allowed to fail; see
:func:`warm_up_blocking` and ``Settings.warm_up``.

Every endpoint here is deterministic -- no LLM is called anywhere in this module.
"""

from __future__ import annotations

import asyncio
import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any, AsyncIterator, Literal

from fastapi import FastAPI, HTTPException, Query, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse

from . import embed, gaps, kb, llm, problem_records, problems, rag, retrieve, routing
from .config import get_settings
from .schemas import (
    ChatRequest,
    ErrorResponse,
    Facets,
    GapsReport,
    Health,
    HealthCounts,
    IncidentDetail,
    IncidentPage,
    IncidentSort,
    KBArticle,
    KBDraftRequest,
    KBEditRequest,
    MessageDetectRequest,
    MessageDetectResponse,
    MessageEntry,
    ProblemDetail,
    ProblemMatches,
    ProblemMatchRequest,
    ProblemPage,
    ProblemRecord,
    ProblemRecordEdit,
    ProblemRecordStatus,
    ProblemSort,
    ResolveEvent,
    ResolveRequest,
    SimilarIncident,
    SimilarRequest,
    SopDetail,
    SopListItem,
    TriageRequest,
    TriageResponse,
)

logger = logging.getLogger("app")

#: The dev server Vite runs on; the only origin allowed to call this API.
DEV_ORIGIN = "http://localhost:5173"

#: Seconds to wait for the local Ollama server before calling it unreachable.
OLLAMA_PROBE_TIMEOUT = 2.0

#: Expected collection sizes. Anything else makes health "degraded".
EXPECTED_COUNTS = {"incidents": 1800, "sops": 90, "messages": 90}

DESCRIPTION = """
Retrieval and triage support for SAP SolMan-style incidents.

**All data is synthetic.** Every score this API returns is a smoke test of the
pipeline, not a measure of real-world accuracy. Nothing is written back to SolMan or
SAP; the service only reads local files.
"""

#: Shared 404 documentation for the OpenAPI document.
_NOT_FOUND = {status.HTTP_404_NOT_FOUND: {"model": ErrorResponse, "description": "Unknown id"}}

#: Shared 503 documentation for the endpoints that need a trained routing model.
_NO_ROUTING = {
    status.HTTP_503_SERVICE_UNAVAILABLE: {
        "model": ErrorResponse, "description": "Routing model not trained"
    }
}

#: Headers that stop anything between here and the browser from buffering the stream.
#: Without them a reverse proxy can hold the whole answer back and deliver it at once,
#: which turns a 10-second stream into a 10-second blank screen.
STREAM_HEADERS = {
    "Cache-Control": "no-cache, no-store, no-transform",
    "X-Accel-Buffering": "no",
    "Connection": "keep-alive",
}


class NdjsonStream(StreamingResponse):
    """A newline-delimited JSON stream. Declares the media type for the OpenAPI doc."""

    media_type = "application/x-ndjson"


#: The warm-up generation. Short enough that the answer costs almost nothing; the point
#: is the ~8 s model load it pays on the server's own time instead of the demo's.
WARM_UP_PROMPT = "Reply with only OK."


def warm_up_blocking() -> dict[str, float]:
    """Load every lazy singleton and make the model resident. Never raises.

    Four things make a first answer slow on this laptop and only one of them is the
    LLM: the 1,800-row incident frame, the MiniLM encoder, the routing artifact, and
    Ollama loading a 3B model from disk. Each is timed separately and each failure is
    logged and stepped over -- a warm-up that could break startup would be a worse
    trade than a cold first answer.

    The generation goes through the ordinary client, so it carries the configured
    ``keep_alive`` and the model stays resident for exactly as long as a real request
    would have kept it. It bypasses the response cache on purpose: a cache hit would
    answer without ever reaching Ollama, which is the one thing this has to do.
    """
    timings: dict[str, float] = {}
    for name, action in (
        ("incidents", lambda: retrieve.frame()),
        # embed.get_model() directly, not a dummy encode: every text this could encode
        # is SHA-1 cached on disk, so a cache hit would skip constructing the encoder
        # and leave the single most expensive load to the first real request. Measured:
        # the warm-up's routing step returned in 0.287 s and MiniLM was still cold.
        ("embed_model", lambda: embed.get_model()),
        ("routing", lambda: routing.predict("warm up the routing cascade")),
        (
            "llm",
            lambda: llm.get_llm().chat(
                [{"role": "user", "content": WARM_UP_PROMPT}], use_cache=False
            ),
        ),
    ):
        started = time.perf_counter()
        try:
            action()
        except Exception as error:  # noqa: BLE001 - warm-up must never break startup
            logger.warning("warm-up step %s skipped: %s", name, error)
            continue
        timings[name] = round(time.perf_counter() - started, 3)
    logger.info("warm-up finished: %s", timings)
    return timings


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Start up, optionally warming the models in the background, and shut down.

    The warm-up runs in a worker thread and is never awaited, so startup still
    completes in well under a second and ``/api/health`` answers immediately -- the
    lazy singletons are simply being filled in by someone other than the first user.
    It is on in demo mode only; see ``Settings.warm_up``.
    """
    settings = get_settings()
    if settings.demo and not (settings.repo_root / "frontend/dist/index.html").is_file():
        logger.warning("DEMO frontend/dist is missing or incomplete; run `npm run build` in frontend/.")
    logger.info(
        "SAP Support Copilot API starting (llm_fake=%s, warm_up=%s, data_dir=%s)",
        settings.llm_fake,
        settings.warm_up,
        settings.data_dir,
    )
    warming = (
        asyncio.create_task(asyncio.to_thread(warm_up_blocking))
        if settings.warm_up
        else None
    )
    try:
        yield
    finally:
        if warming is not None and not warming.done():
            warming.cancel()


app = FastAPI(
    title="SAP Support Copilot API",
    description=DESCRIPTION,
    version="0.2.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[DEV_ORIGIN],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


# ----------------------------------------------------------------- error shape


@app.exception_handler(RequestValidationError)
async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
    """Flatten FastAPI's list-shaped 422 body into the same ``{detail: str}`` shape."""
    problems = []
    for error in exc.errors():
        location = ".".join(str(part) for part in error.get("loc", ()) if part != "body")
        problems.append(f"{location}: {error.get('msg', 'invalid value')}".lstrip(": "))
    # The literal 422 rather than a Starlette constant: the name for this status was
    # renamed between versions, and nothing here is pinned.
    return JSONResponse(
        status_code=422, content={"detail": "; ".join(problems) or "Invalid request."}
    )


@app.exception_handler(ValueError)
async def _value_error(_: Request, exc: ValueError) -> JSONResponse:
    """A rejected filter or argument is a client error, not a crash."""
    return JSONResponse(
        status_code=status.HTTP_400_BAD_REQUEST, content={"detail": str(exc)}
    )


# ---------------------------------------------------------------------- health


def llm_reachable(timeout: float = OLLAMA_PROBE_TIMEOUT) -> bool:
    """Whether the local Ollama server answers a model list within ``timeout``.

    Thin wrapper over :func:`app.llm.reachable` so the probe lives next to the client
    that uses it. Never raises: retrieval needs no LLM, so this is information rather
    than a gate.
    """
    return llm.reachable(timeout)


@app.get(
    "/api/health",
    response_model=Health,
    summary="Service status and the configuration behind every answer",
    tags=["meta"],
)
def health() -> Health:
    """Report collection counts, the configured models and whether Ollama is up."""
    counts = retrieve.collection_counts()
    return Health(
        status="ok" if counts == EXPECTED_COUNTS else "degraded",
        llm_model=get_settings().llm_model,
        llm_reachable=llm_reachable(),
        llm_fake=get_settings().llm_fake,
        counts=HealthCounts(**counts),
        embed_model=get_settings().embed_model,
        routing_loaded=routing.is_trained(),
        synthetic_data=True,
    )


# ----------------------------------------------------------------------- triage


@app.post(
    "/api/triage",
    response_model=TriageResponse,
    responses=_NO_ROUTING,
    summary="Route a ticket to a support team",
    tags=["triage"],
)
def post_triage(request: TriageRequest) -> dict[str, Any]:
    """Predict module, destination and tier, and name the team they imply.

    Deterministic: a classifier cascade, no LLM. Each stage returns its ranked
    alternatives, because on this data the right module is in the top three far more
    often than it is ranked first -- so the UI should offer the three, not assert one.
    """
    try:
        return routing.predict(request.text)
    except routing.RoutingNotTrained as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(error)
        ) from error


# ---------------------------------------------------------------------- resolution


@app.post(
    "/api/resolve",
    response_class=NdjsonStream,
    responses={
        status.HTTP_200_OK: {
            "model": ResolveEvent,
            "description": "One JSON event per line: 'context', then 'token' events, "
            "then 'final' -- or 'error' after the context event if the local model "
            "cannot be reached.",
        },
        **_NO_ROUTING,
    },
    summary="Stream resolution steps, every step citing an incident or a SOP step",
    tags=["resolution"],
)
def post_resolve(request: ResolveRequest) -> NdjsonStream:
    """Resolve a ticket as a stream of newline-delimited JSON events.

    The deterministic work -- routing, message lookup, retrieval, ranked causes -- is
    all done before the response opens and arrives in the first event, so it is on
    screen before the model has written a word, and it still arrives if the model is
    down. Then one ``token`` event per chunk, then a ``final`` event holding the parsed
    answer with every citation checked against the context that was actually in the
    prompt.
    """
    try:
        lines = rag.resolve_ndjson(request.text, train_only=request.train_only)
    except routing.RoutingNotTrained as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(error)
        ) from error
    return NdjsonStream(lines, headers=STREAM_HEADERS)


# -------------------------------------------------------------------- retrieval


@app.post(
    "/api/similar",
    response_model=list[SimilarIncident],
    summary="Find incidents similar to a ticket description",
    tags=["retrieval"],
)
def post_similar(request: SimilarRequest) -> list[dict[str, Any]]:
    """Return the ``k`` most similar incidents, best score first.

    Searches all 1,800 incidents. Evaluation code calls the underlying
    ``retrieve.similar`` with ``train_only=True`` instead, which this endpoint
    deliberately does not expose: the demo is allowed to search everything.
    """
    return retrieve.similar(text=request.text, k=request.k, module=request.module)


@app.get(
    "/api/incidents",
    response_model=IncidentPage,
    summary="Browse and filter the incident corpus",
    tags=["retrieval"],
)
def get_incidents(
    q: Annotated[
        str | None,
        Query(description="Case-insensitive substring over id, description and resolution."),
    ] = None,
    module: Annotated[str | None, Query(description="Exact module, e.g. 'FICO'.")] = None,
    support_team: Annotated[str | None, Query(description="Exact support-team name.")] = None,
    source: Annotated[
        str | None, Query(description="Exact source file: 'TRN-1500' or 'SYN-300'.")
    ] = None,
    split: Annotated[
        str | None, Query(description="Exact split: 'train', 'validation' or 'test'.")
    ] = None,
    page: Annotated[int, Query(ge=1, description="1-based page number.")] = 1,
    page_size: Annotated[
        int, Query(ge=1, le=100, description="Items per page, at most 100.")
    ] = 25,
    sort: Annotated[
        IncidentSort | None,
        Query(
            description="Column to sort by, named as the response spells it. Omit to "
            "serve corpus order."
        ),
    ] = None,
    order: Annotated[
        Literal["asc", "desc"], Query(description="Sort direction. Ignored without 'sort'.")
    ] = "asc",
) -> dict[str, Any]:
    """Return one page of incidents, served from an in-memory frame.

    The sort is stable, so rows that tie on the sorted column keep their corpus order
    and a column with 15 distinct values still pages deterministically.
    """
    filters = {
        "module": module,
        "support_team": support_team,
        "source": source,
        "split": split,
    }
    return retrieve.list_incidents(
        filters={key: value for key, value in filters.items() if value},
        q=q,
        page=page,
        page_size=page_size,
        sort=sort,
        descending=order == "desc",
    )


@app.get(
    "/api/facets",
    response_model=Facets,
    summary="Distinct values of every filterable incident column",
    tags=["retrieval"],
)
def get_facets() -> dict[str, list[str]]:
    """Return the filter options, read from the corpus rather than hard-coded."""
    return retrieve.facet_values()


@app.get(
    "/api/incidents/{incident_id}",
    response_model=IncidentDetail,
    responses=_NOT_FOUND,
    summary="One incident in full",
    tags=["retrieval"],
)
def get_incident(incident_id: str) -> dict[str, Any]:
    """Return every recorded field for one incident."""
    incident = retrieve.get_incident(incident_id)
    if incident is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No incident with id {incident_id!r}. Ids look like 'TRN-FICO-001' "
            "or 'SYN-SOL-01-001'.",
        )
    return incident


@app.post(
    "/api/message/detect",
    response_model=MessageDetectResponse,
    summary="Find SAP message codes in free text",
    tags=["messages"],
)
def post_message_detect(request: MessageDetectRequest) -> dict[str, Any]:
    """Scan ``text`` for any of the 90 catalog codes.

    Exact matches first, in the order they appear. Only if there are none does this
    fall back to the closest catalog entry by text similarity, returned as a flagged
    ``possible_match`` so the UI can show it as a suggestion rather than a lookup.
    """
    return retrieve.detect_messages(request.text)


@app.get(
    "/api/message/{code}",
    response_model=MessageEntry,
    responses=_NOT_FOUND,
    summary="Explain one SAP message code",
    tags=["messages"],
)
def get_message(code: str) -> dict[str, Any]:
    """Return one catalog entry, in any spelling of its code.

    ``F5 201``, ``F5201`` and ``f5%20201`` all resolve to the same entry. Every entry
    is unverified -- the codes were constructed for this demo.
    """
    entry = retrieve.message_entry(code)
    if entry is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No catalog message with code {code!r}. The catalog holds 90 codes; "
            "they look like 'F5 201', 'TIME_OUT' or 'SU53'.",
        )
    return entry


@app.get(
    "/api/sops",
    response_model=list[SopListItem],
    summary="The whole SOP catalog: 90 ids with module and title",
    tags=["retrieval"],
)
def get_sops() -> list[dict[str, Any]]:
    """Return every SOP id, module and title, ordered by id. All content is draft."""
    return retrieve.list_sops()


@app.get(
    "/api/sops/{sop_id}",
    response_model=SopDetail,
    responses=_NOT_FOUND,
    summary="One standard operating procedure with its steps",
    tags=["retrieval"],
)
def get_sop(sop_id: str) -> dict[str, Any]:
    """Return one SOP, its six steps and its catalog status fields."""
    sop = retrieve.get_sop(sop_id)
    if sop is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No SOP with id {sop_id!r}. Ids look like 'SOP-FICO-01'.",
        )
    return sop


# Local knowledge workflows. LLM calls remain in rag.py.


@app.post('/api/kb-draft', response_class=NdjsonStream, tags=['knowledge'])
def post_kb_draft(request: KBDraftRequest) -> StreamingResponse:
    """Stream and save a draft for an existing incident."""
    try:
        events = rag.kb_draft_stream(request.incident_id)
    except KeyError as error:
        raise HTTPException(404, 'Unknown incident id') from error
    return NdjsonStream(rag.to_ndjson(events), headers=STREAM_HEADERS)


@app.get('/api/kb', response_model=list[KBArticle], tags=['knowledge'])
def list_kb(status: Literal['draft', 'approved'] | None = None) -> list[dict[str, Any]]:
    """List local articles."""
    return kb.list_articles(status)


def _article_or_404(article: dict[str, Any] | None) -> dict[str, Any]:
    if article is None:
        raise HTTPException(404, 'Unknown article id')
    return article


@app.get('/api/kb/{article_id}', response_model=KBArticle,
         responses=_NOT_FOUND, tags=['knowledge'])
def get_kb(article_id: int) -> dict[str, Any]:
    """Read a local article."""
    return _article_or_404(kb.get(article_id))


@app.put('/api/kb/{article_id}', response_model=KBArticle,
         responses=_NOT_FOUND, tags=['knowledge'])
def edit_kb(article_id: int, request: KBEditRequest) -> dict[str, Any]:
    """Edit markdown, invalidating any previous approval."""
    return _article_or_404(kb.update(article_id, request.content_md))


@app.post('/api/kb/{article_id}/approve', response_model=KBArticle,
          responses=_NOT_FOUND, tags=['knowledge'])
def approve_kb(article_id: int) -> dict[str, Any]:
    """Approve the current local article revision."""
    return _article_or_404(kb.update(article_id))


@app.post('/api/chat', response_class=NdjsonStream, tags=['knowledge'])
def post_chat(request: ChatRequest) -> StreamingResponse:
    """Stream a guarded SOP answer."""
    if request.messages[-1].role != 'user' or not request.messages[-1].content.strip():
        raise HTTPException(422, 'Chat must end with a nonempty user message')
    events = rag.chat_stream([message.model_dump() for message in request.messages])
    return NdjsonStream(rag.to_ndjson(events), headers=STREAM_HEADERS)


@app.get('/api/gaps', response_model=GapsReport, tags=['knowledge'])
def get_gaps() -> dict[str, Any]:
    """Read cached knowledge coverage, gaps first and then descending size."""
    return gaps.read_report()


@app.get('/api/metrics', tags=['knowledge'])
def get_metrics() -> dict[str, Any]:
    """Read the canonical evaluation report without running evaluations."""
    from eval.common import read_metrics

    return read_metrics()


@app.get('/api/problems', tags=['problems'])
def list_problems(
    module: Annotated[str, Query(description='Dominant SAP module.')] = '',
    min_size: Annotated[int, Query(ge=1, description='Minimum member count.')] = 4,
    q: Annotated[str, Query(max_length=200, description='Candidate label, id or SOP search.')] = '',
    sort: Annotated[ProblemSort, Query(description='Coverage sorts weakest first.')] = 'priority',
    page: Annotated[int, Query(ge=1, description='One-based page number.')] = 1,
    page_size: Annotated[int, Query(ge=1, le=100, description='Maximum rows per page.')] = 25,
) -> ProblemPage:
    """List synthetic recurring-problem candidates."""
    return problems.list_problems(module, min_size, q, sort, page, page_size)


@app.post('/api/problems/match', tags=['problems'])
def match_problems(request: ProblemMatchRequest) -> ProblemMatches:
    """Find candidates containing the given incident ids."""
    return problems.match(request.incident_ids)


@app.get('/api/problems/records', tags=['problems'])
def list_problem_records(
    status: Annotated[ProblemRecordStatus | None, Query(description='Approval filter.')] = None,
) -> list[ProblemRecord]:
    """List local human-review records."""
    return problem_records.list_records(status)


@app.put('/api/problems/records/{rid}', responses=_NOT_FOUND, tags=['problems'])
def edit_problem_record(rid: int, request: ProblemRecordEdit) -> ProblemRecord:
    """Save a new markdown revision and clear its previous approval."""
    record = problem_records.update(rid, request.content_md)
    if record is None:
        raise HTTPException(404, 'Unknown problem record id')
    return record


@app.post('/api/problems/records/{rid}/approve', responses=_NOT_FOUND, tags=['problems'])
def approve_problem_record(rid: int) -> ProblemRecord:
    """Approve the current local problem record revision."""
    record = problem_records.update(rid)
    if record is None:
        raise HTTPException(404, 'Unknown problem record id')
    return record


@app.get('/api/problems/{id}', responses=_NOT_FOUND, tags=['problems'])
def get_problem(id: str) -> ProblemDetail:
    """Read a candidate, its evidence and its generated markdown template."""
    problem = problems.get_problem(id)
    if problem is None:
        raise HTTPException(404, 'Unknown problem candidate id')
    return problem


@app.post('/api/problems/{id}/record', responses=_NOT_FOUND, tags=['problems'])
def create_problem_record(id: str) -> ProblemRecord:
    """Create or reopen the local record for a candidate."""
    problem = get_problem(id)
    return problem_records.create(problem.id, problem.draft_md)


def add_demo_routes(application: FastAPI, dist: Path) -> None:
    """Register file serving and SPA fallback after all API routes."""
    root = dist.resolve()

    @application.get("/{path:path}", include_in_schema=False)
    def demo_frontend(path: str) -> FileResponse:
        """Serve only files inside dist; reserve the entire API namespace."""
        if path == "api" or path.startswith("api/"):
            raise HTTPException(404, "Not Found")
        target = (root / path).resolve()
        if not target.is_relative_to(root):
            raise HTTPException(404, "Not Found")
        if target.is_file():
            return FileResponse(target)
        index = root / "index.html"
        if not index.is_file():
            raise HTTPException(404, "Demo frontend missing; run `npm run build` in frontend/.")
        return FileResponse(index)


if get_settings().demo:
    add_demo_routes(app, get_settings().repo_root / "frontend/dist")
