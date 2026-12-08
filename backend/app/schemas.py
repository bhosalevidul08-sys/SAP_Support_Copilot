"""Pydantic v2 request and response models.

Every field carries a description, because the frontend's TypeScript types are
generated straight from this app's OpenAPI document (``npm run gen:api``) -- so these
docstrings and descriptions are the API reference the UI is built against.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

#: Shared config: reject unknown fields on requests so typos fail loudly.
_STRICT = ConfigDict(extra="forbid")


# ------------------------------------------------------------------------- requests


class SimilarRequest(BaseModel):
    """A free-text ticket description to find comparable incidents for."""

    model_config = _STRICT

    text: Annotated[str, Field(min_length=1, max_length=20_000)] = Field(
        description="The ticket text to search with. Short descriptions work; "
        "a full description works better.",
    )
    k: Annotated[int, Field(ge=1, le=50)] = Field(
        default=5, description="How many neighbours to return, best score first."
    )
    module: str | None = Field(
        default=None,
        description="Restrict neighbours to one SAP module, e.g. 'FICO'. "
        "Omit to search all 15.",
    )


class MessageDetectRequest(BaseModel):
    """Free text to scan for SAP message codes."""

    model_config = _STRICT

    text: Annotated[str, Field(min_length=1, max_length=20_000)] = Field(
        description="Ticket text, a pasted error message, or anything in between.",
    )


class TriageRequest(BaseModel):
    """A ticket description to route to a support team."""

    model_config = _STRICT

    text: Annotated[str, Field(min_length=1, max_length=20_000)] = Field(
        description="The ticket text to route. The full description routes better "
        "than a one-line summary.",
    )


class ResolveRequest(BaseModel):
    """A ticket to produce cited resolution steps for."""

    model_config = _STRICT

    text: Annotated[str, Field(min_length=1, max_length=20_000)] = Field(
        description="The ticket text to resolve.",
    )
    train_only: bool = Field(
        default=False,
        description="Restrict retrieved neighbours to the training split. The "
        "leakage guard evaluation uses; leave false for the demo, which may search "
        "all 1,800 incidents.",
    )


# ------------------------------------------------------------------------ incidents


class IncidentBrief(BaseModel):
    """An incident as it appears in a list page: enough to triage, not the full text."""

    id: str = Field(description="Incident id, e.g. 'TRN-FICO-001' or 'SYN-SOL-01-001'.")
    source: str = Field(description="Which source file the ticket came from: TRN-1500 or SYN-300.")
    module: str = Field(description="SAP module, e.g. 'FICO', 'Basis', 'MM'.")
    support_team: str = Field(description="The team that actually handled the ticket.")
    tier: str = Field(description="Support tier: L2 or L3.")
    destination: str = Field(
        description="Routing destination: 'Own module team' or one of the 7 shared teams."
    )
    description: str = Field(
        description="Cleaned ticket text, with the synthetic-generator boilerplate removed."
    )
    split: str = Field(description="Dataset split: train, validation or test.")
    turnaround_hours: float = Field(
        description="Recorded turnaround in hours (1 business day counted as 8 hours)."
    )


class SimilarIncident(IncidentBrief):
    """A neighbour returned by similar-incident search, with its similarity score."""

    score: float = Field(
        description="Cosine similarity to the query, from 0.0 to 1.0. Higher is closer."
    )
    resolution: str = Field(description="What was done to resolve the ticket.")
    likely_root_cause: str = Field(description="The recorded root cause of the ticket.")
    root_cause_category: str = Field(
        description="Root-cause category. Populated for SYN-300 tickets only; "
        "empty for TRN-1500."
    )


class IncidentDetail(SimilarIncident):
    """One incident in full, as served by ``GET /api/incidents/{id}``."""

    short_description: str = Field(
        description="One-line summary. SYN-300 tickets only; empty for TRN-1500."
    )
    issue_category: str = Field(description="Issue category. SYN-300 only.")
    priority: str = Field(description="Reported priority, e.g. 'P3 - Medium'. SYN-300 only.")
    message_code: str = Field(
        description="SAP message code quoted in the ticket, e.g. 'F5 201'. SYN-300 only."
    )
    message_text: str = Field(description="Text of that message code. SYN-300 only.")
    sop_id: str = Field(description="Related SOP id, e.g. 'SOP-FICO-01'. SYN-300 only.")
    sop_title: str = Field(description="Title of that SOP. SYN-300 only.")
    solution_summary: str = Field(
        description="One-line summary of the fix. TRN-1500 only; empty for SYN-300."
    )
    turnaround_original: str = Field(
        description="Turnaround exactly as recorded in the source, e.g. '3 hours'."
    )
    is_synthetic: bool = Field(
        description="Always true. Every ticket in this demo is synthetic."
    )


class IncidentPage(BaseModel):
    """One page of incidents."""

    total: int = Field(description="How many incidents match the filters, across all pages.")
    page: int = Field(description="1-based page number served.")
    page_size: int = Field(description="How many items are on this page, at most 100.")
    items: list[IncidentBrief] = Field(description="The incidents on this page.")


#: The columns ``GET /api/incidents`` can sort on, named as the response spells them.
IncidentSort = Literal[
    "id", "module", "support_team", "tier", "source", "split", "turnaround_hours"
]


class Facets(BaseModel):
    """Every distinct value of each filterable column, for populating filter menus.

    Read from the same in-memory frame the list endpoint pages, so the options a UI
    offers can never include a value no incident actually carries.
    """

    module: list[str] = Field(description="The 15 SAP modules, alphabetically.")
    support_team: list[str] = Field(
        description="Every support team: the 37 TRN teams plus the 15 synthetic L2 teams."
    )
    source: list[str] = Field(description="Source files: 'SYN-300' and 'TRN-1500'.")
    split: list[str] = Field(description="Splits: 'test', 'train', 'validation'.")
    tier: list[str] = Field(description="Support tiers: 'L2' and 'L3'.")
    destination: list[str] = Field(
        description="'Own module team' plus the 7 shared destination teams."
    )


# ----------------------------------------------------------------------------- sops


class SopStep(BaseModel):
    """One numbered step of a standard operating procedure."""

    n: int = Field(description="Step number, 1 to 6.")
    text: str = Field(description="What to do at this step.")
    tx: str = Field(
        description="SAP transaction codes relevant to the step, e.g. 'OB52'. May be empty."
    )


class SopListItem(BaseModel):
    """One row of the SOP catalog listing: enough to name a procedure, no steps."""

    sop_id: str = Field(description="SOP id, e.g. 'SOP-FICO-01'.")
    module: str = Field(description="SAP module the SOP belongs to.")
    title: str = Field(description="SOP title. Draft content awaiting SME validation.")


class SopBrief(BaseModel):
    """A SOP as returned by search, with its similarity score."""

    sop_id: str = Field(description="SOP id, e.g. 'SOP-FICO-01'.")
    title: str = Field(description="SOP title.")
    module: str = Field(description="SAP module the SOP belongs to.")
    score: float = Field(description="Cosine similarity to the query, 0.0 to 1.0.")
    status: str = Field(
        description="Content status. Every SOP here is 'Draft - SME validation required'."
    )
    steps: list[SopStep] = Field(description="The six procedure steps, in order.")


class SopDetail(SopBrief):
    """One SOP in full, as served by ``GET /api/sops/{sop_id}``."""

    document_available: str = Field(
        description="Whether a source document exists. 'No - title only' for all 90."
    )
    content_status: str = Field(description="Whether step content was supplied or constructed.")
    reference_status: str = Field(
        description="How the SOP was matched to its topic; unverified for all 90."
    )


# ------------------------------------------------------------------------- messages


class LinkedSop(BaseModel):
    """The SOP a catalog message was linked to, by text similarity alone."""

    sop_id: str = Field(description="SOP id, e.g. 'SOP-FICO-01'.")
    title: str = Field(description="Title of that SOP.")
    score: float = Field(
        description="Strength of the link, 0.0 to 1.0. A blend of two cosine "
        "similarities: the message against the SOP title, and against the title plus "
        "its six steps. Not a confidence."
    )


class MessageEntry(BaseModel):
    """One SAP message code from the 90-entry catalog.

    Every entry is **unverified**: the codes were constructed for this demo and must be
    checked against SE91/T100 in the target release before anyone acts on them.
    """

    code: str = Field(description="The code as the catalog spells it, e.g. 'F5 201'.")
    text: str = Field(description="Message text, e.g. 'Posting period not open'.")
    module: str = Field(description="The one SAP module this code belongs to.")
    issue_category: str = Field(
        description="What kind of problem the code signals, e.g. 'GL period controls'."
    )
    identifier_kind: str = Field(
        description="What sort of identifier this is. 73 of the 90 are message-key "
        "candidates; the rest are dump names, transaction codes or IDM codes."
    )
    validation_status: str = Field(
        description="Verification state as recorded in the catalog. Unverified for all 90."
    )
    unverified: bool = Field(
        description="True when the code has not been checked against a real system. "
        "True for all 90 entries in this demo."
    )
    kind_note: str = Field(
        description="A warning shown when the identifier is not a T100 message key, "
        "e.g. a dump name to look up in ST22. Empty for ordinary message keys."
    )
    linked_sop: LinkedSop = Field(
        description="The SOP this message was linked to at index time, by text "
        "similarity only. No ticket label was read to produce it."
    )
    incident_count: int = Field(
        description="How many of the 1,800 incidents quote this code. Synthetic "
        "tickets only; no TRN ticket carries a catalog code."
    )
    example_incidents: list[str] = Field(
        description="Up to three incident ids that quote this code."
    )
    match_score: float = Field(
        description="1.0 when the code was found literally in the text; the embedding "
        "similarity when it is a fuzzy guess."
    )
    possible_match: bool = Field(
        description="True when this entry is a guess from a text search rather than a "
        "code found in the ticket. Show it as a suggestion, never as a lookup."
    )


class MessageDetectResponse(BaseModel):
    """What was found in a piece of text."""

    found: list[MessageEntry] = Field(
        description="Catalog entries whose code appears literally in the text, in the "
        "order they appear. Empty for every TRN ticket, which quote no catalog codes."
    )
    possible_match: MessageEntry | None = Field(
        default=None,
        description="A single fuzzy suggestion, present only when nothing was found "
        "literally and the closest catalog entry scored above the configured threshold.",
    )


# --------------------------------------------------------------------------- triage


class RankedLabel(BaseModel):
    """One alternative a routing stage considered, with its probability."""

    label: str = Field(description="The candidate label.")
    p: float = Field(description="Predicted probability, 0.0 to 1.0.")


class StageResult(BaseModel):
    """What one routing stage decided."""

    label: str = Field(description="The winning label for this stage.")
    confidence: float = Field(
        description="Probability of the winning label, 0.0 to 1.0. Calibrated on "
        "synthetic data, so treat it as a ranking signal rather than a true likelihood."
    )
    top3: list[RankedLabel] = Field(
        description="Up to three candidates, best first. Two for the tier stage, "
        "which has only L2 and L3."
    )


class TeamResult(BaseModel):
    """The team the three stages together name."""

    label: str = Field(description="The support team to route the ticket to.")
    confidence: float = Field(
        description="Product of the three stage confidences -- a lower bound on all "
        "three being right at once, so always the smallest number shown."
    )
    fallback: bool = Field(
        description="True when the (module, destination, tier) combination was never "
        "seen in training and the team is the most frequent one for (module, tier) "
        "instead. A fallback team is a guess; show it as one."
    )


class TriageResponse(BaseModel):
    """A routed ticket: three stages and the team they name.

    Entirely deterministic -- no LLM is involved in routing.
    """

    module: StageResult = Field(description="Stage 1: which of the 15 SAP modules.")
    destination: StageResult = Field(
        description="Stage 2: 'Own module team' or one of the 7 shared teams."
    )
    tier: StageResult = Field(description="Stage 3: support tier, L2 or L3.")
    team: TeamResult = Field(
        description="The exact team named by the three stages together."
    )


# -------------------------------------------------------------------------- resolve


class Cause(BaseModel):
    """One ranked likely root cause, derived from the retrieved neighbours alone."""

    label: str = Field(
        description="The cause: a root-cause category for synthetic neighbours, or the "
        "root-cause sentence recorded on the closest training ticket."
    )
    weight: float = Field(
        description="Share of the evidence behind the causes shown, 0.0 to 1.0. The "
        "weights of the returned causes sum to 1.0. Not a probability."
    )
    kind: Literal["category", "text"] = Field(
        description="'category' when summed over a controlled vocabulary (SYN-300 "
        "neighbours), 'text' when merged from free-text root causes (TRN-1500)."
    )
    evidence_ids: list[str] = Field(
        description="The incident ids that contributed to this cause."
    )


class ResolveSop(SopBrief):
    """A SOP offered to the model, with how it got into the context."""

    via: Literal["search", "message link"] = Field(
        description="'search' when the SOP matched the ticket text; 'message link' when "
        "it is the SOP the detected message code was linked to at index time -- in "
        "which case 'score' is that link strength, not a similarity to this ticket."
    )


class Citation(BaseModel):
    """One checked citation tag out of a resolution step."""

    type: Literal["INC", "SOP"] = Field(description="Incident citation or SOP citation.")
    id: str = Field(description="Incident id or SOP id, e.g. 'TRN-FICO-001'.")
    step: int | None = Field(
        default=None, description="Step number for a SOP citation; null for an incident."
    )
    valid: Literal[True] = Field(
        description="Always true: a citation whose id was not in the prompt context is "
        "dropped and counted in 'stripped_count' rather than returned."
    )


class ResolutionStep(BaseModel):
    """One numbered resolution step and the sources it cites."""

    n: int = Field(description="Step number, renumbered from 1 in display order.")
    text: str = Field(description="What to do, with the citation tags removed.")
    citations: list[Citation] = Field(
        description="The sources this step cites, each verified against the context."
    )
    uncited: bool = Field(
        description="True when no citation survived checking. Such a step is ungrounded "
        "and must be shown as such."
    )


class ResolveContextEvent(BaseModel):
    """First event of the stream: everything deterministic, before any token.

    Sent even when the model turns out to be unreachable, so the deterministic half of
    the product works without an LLM.
    """

    type: Literal["context"]
    triage: TriageResponse = Field(description="Routing for this ticket.")
    message: MessageEntry | None = Field(
        default=None,
        description="The SAP message found in the ticket, or the closest catalog entry "
        "as a flagged 'possible_match'. Always unverified. Null when nothing matched.",
    )
    causes: list[Cause] = Field(description="Up to three ranked likely root causes.")
    similar: list[SimilarIncident] = Field(
        description="The past incidents put in the prompt, best score first. Each "
        "resolution is truncated to 90 words, exactly as the model saw it."
    )
    sops: list[ResolveSop] = Field(
        description="The procedures put in the prompt, with every step the model could "
        "cite."
    )
    module_filter: str | None = Field(
        default=None,
        description="The module retrieval was restricted to, or null when stage-1 "
        "confidence was below 0.5 and all modules were searched.",
    )
    prompt_version: str = Field(
        description="Which version of the resolution prompt produced this answer."
    )
    train_only: bool = Field(description="Whether neighbours were restricted to train.")
    context_seconds: float = Field(
        description="Seconds spent on routing, retrieval and ranking before generation."
    )
    synthetic_data: Literal[True] = Field(
        default=True, description="Always true. Every ticket and SOP here is synthetic."
    )


class ResolveTokenEvent(BaseModel):
    """One chunk of generated text. Append ``text`` to what has arrived so far."""

    type: Literal["token"]
    text: str = Field(description="The next piece of the answer.")


class ResolveFinalEvent(BaseModel):
    """Last event of a successful stream: the parsed, citation-checked answer."""

    type: Literal["final"]
    summary: str = Field(description="One sentence naming the most likely cause.")
    steps: list[ResolutionStep] = Field(description="The resolution steps, in order.")
    verify: str = Field(description="How to confirm the fix worked.")
    stripped_count: int = Field(
        description="Citation tags removed because their id was not in the context. "
        "Anything above zero means the model invented a source."
    )
    cited_ratio: float = Field(
        description="Share of steps with at least one valid citation, 0.0 to 1.0. "
        "1.0 is the bar: every step grounded."
    )
    not_enough_evidence: bool = Field(
        description="True when the model declined for want of evidence, as the prompt "
        "instructs it to when the context holds no credible fix."
    )
    answer: str = Field(description="The raw generated text, before parsing.")
    model: str = Field(description="The Ollama model that generated the answer.")
    cached: bool = Field(
        description="True when the answer was replayed from the local response cache."
    )
    prompt_version: str = Field(description="Which prompt version produced the answer.")
    prompt_tokens: int = Field(description="Approximate prompt size, characters over 4.")
    seconds_to_first_token: float = Field(description="Wait before the first token.")
    total_seconds: float = Field(description="Seconds from first request to last token.")
    context_seconds: float = Field(
        description="Seconds the deterministic stages took, repeated here so one event "
        "carries the whole timing picture."
    )


class ResolveErrorEvent(BaseModel):
    """Sent instead of tokens when the local model cannot be reached.

    It always arrives *after* the context event, so the retrieved incidents, SOPs and
    causes are already on screen. The message says what to do about it.
    """

    type: Literal["error"]
    message: str = Field(description="What went wrong and how to fix it.")


#: One line of ``POST /api/resolve``. Switch on ``type``.
ResolveEvent = (
    ResolveContextEvent | ResolveTokenEvent | ResolveFinalEvent | ResolveErrorEvent
)


# --------------------------------------------------------------------------- health


class HealthCounts(BaseModel):
    """Row counts of the three vector collections."""

    incidents: int = Field(description="Indexed incidents. Expected 1800.")
    sops: int = Field(description="Indexed SOPs. Expected 90.")
    messages: int = Field(description="Indexed SAP message codes. Expected 90.")


class Health(BaseModel):
    """Service status and the configuration the answers were produced with."""

    status: Literal["ok", "degraded"] = Field(
        description="'ok' when all three collections hold their expected counts, "
        "otherwise 'degraded'."
    )
    llm_model: str = Field(description="Ollama model used for generation.")
    llm_reachable: bool = Field(
        description="Whether the local Ollama server answered within 2 seconds. "
        "False does not break retrieval, which uses no LLM."
    )
    llm_fake: bool = Field(
        description="True when the deterministic fake LLM is in use (LLM_FAKE=1). "
        "Always true under pytest."
    )
    counts: HealthCounts = Field(description="Row counts of the three collections.")
    embed_model: str = Field(description="Sentence-transformer model behind every vector.")
    routing_loaded: bool = Field(
        description="Whether a trained routing model is available. False means "
        "POST /api/triage will fail; train it with 'python -m app.routing --train'."
    )
    synthetic_data: Literal[True] = Field(
        default=True,
        description="Always true. Every score this API returns is a smoke test of the "
        "pipeline, not a measure of real-world accuracy.",
    )


# ---------------------------------------------------------------------------- errors


class ErrorResponse(BaseModel):
    """The shape of every error this API returns."""

    detail: str = Field(description="Human-readable explanation of what went wrong.")


class KBArticle(BaseModel):
    """One locally stored KB article.

    Articles live only in ``data/app.db``. A draft was written by the local model from
    one incident; approval is a human act and editing an approved article returns it to
    draft, so ``approved_at`` is cleared rather than kept alongside newer content.
    """

    id: int = Field(description="Local article id, 1-based, assigned by SQLite.")
    incident_id: str = Field(description="The incident the draft was written from.")
    status: Literal["draft", "approved"] = Field(
        description="'draft' until a person approves it. Editing returns it to 'draft'."
    )
    title: str = Field(description="The article's first level-1 heading.")
    content_md: str = Field(description="The whole article as markdown, with citation tags.")
    prompt_version: str = Field(description="Which prompt wrote it, e.g. 'kb-v1'.")
    created_at: str = Field(description="ISO-8601 UTC time the draft was generated.")
    updated_at: str = Field(description="ISO-8601 UTC time of the last edit or approval.")
    approved_at: str | None = Field(
        description="ISO-8601 UTC approval time, or null while the article is a draft."
    )


class KBDraftRequest(BaseModel):
    """Incident to draft."""
    model_config = ConfigDict(extra='forbid')
    incident_id: str = Field(min_length=1, max_length=100)


class KBEditRequest(BaseModel):
    """Replacement article markdown."""
    model_config = ConfigDict(extra='forbid')
    content_md: str = Field(min_length=1, max_length=30000)


class GapSample(BaseModel):
    """One incident near a cluster's centre, offered as an example of it."""

    id: str = Field(description="Incident id.")
    description: str = Field(description="The incident's description text.")
    similarity: float = Field(
        description="Cosine similarity between this incident and its cluster centre."
    )


class GapBestSop(BaseModel):
    """The procedure whose text sits closest to a cluster's centre."""

    sop_id: str = Field(description="SOP id, e.g. 'SOP-FICO-01'.")
    title: str = Field(description="That SOP's title.")


class GapCluster(BaseModel):
    """One of the 60 KMeans clusters over the 1,500 TRN incidents."""

    cluster_id: int = Field(description="Cluster index, 0 to 59.")
    size: int = Field(description="How many TRN incidents fell in this cluster.")
    dominant_module: str = Field(description="The module most of its incidents belong to.")
    dominant_module_share: float = Field(
        description="That module's share of the cluster, 0.0 to 1.0."
    )
    label: str = Field(
        description="Four c-TF-IDF terms naming the cluster. Generated, not curated."
    )
    best_sop: GapBestSop = Field(description="The closest procedure in the 90-SOP catalog.")
    best_sop_similarity: float = Field(
        description="Cosine similarity between the cluster centre and that SOP's text. "
        "A topical distance, not a measure of whether the SOP would resolve the tickets."
    )
    is_gap: bool = Field(
        description="True when best_sop_similarity falls below the calibrated threshold."
    )
    sample_incidents: list[GapSample] = Field(
        description="The three incidents nearest the cluster centre."
    )


class GapsReport(BaseModel):
    """Cached SOP-coverage diagnostics over the TRN corpus.

    The threshold was calibrated to a review budget, not to ground truth: a cluster
    marked a gap is one worth a human look, not a proven hole in the library.
    """

    synthetic_data: Literal[True] = Field(
        default=True, description="Always true. Clusters and labels are derived from "
        "synthetic incidents, so coverage here is a pipeline smoke test."
    )
    threshold: float = Field(
        description="Similarity below which a cluster counts as uncovered."
    )
    gap_count: int = Field(description="How many of the 60 clusters are below it.")
    similarity_quantiles: dict[str, float] = Field(
        description="Quantiles of the best-SOP similarity across all 60 clusters."
    )
    clusters: list[GapCluster] = Field(
        description="All 60 clusters, gaps first and then by descending size."
    )


class ChatMessage(BaseModel):
    """One conversation message; client system prompts are forbidden."""
    model_config = ConfigDict(extra='forbid')
    role: Literal['user', 'assistant']
    content: str = Field(min_length=1, max_length=4000)


class ChatRequest(BaseModel):
    """Bounded chat history."""
    model_config = ConfigDict(extra='forbid')
    messages: list[ChatMessage] = Field(min_length=1, max_length=40)

ProblemSort = Literal["priority", "size", "effort", "coverage"]
ProblemRecordStatus = Literal["draft", "approved"]


class ProblemMatch(BaseModel):
    id: str = Field(description="Stable recurring-problem candidate id.")
    label: str = Field(description="Candidate label derived from incident text.")
    size: int = Field(description="Number of member incidents.")
    priority: float = Field(description="Relative priority score from zero to one.")
    dominant_module: str = Field(description="Module with the most member incidents.")


class ProblemPriority(BaseModel):
    size: float = Field(description="Min-max normalized member count.")
    effort: float = Field(description="Min-max normalized total synthetic turnaround hours.")
    coverage_gap: float = Field(description="One minus min-max normalized best SOP similarity.")
    module_spread: float = Field(description="Min-max normalized share outside the dominant module.")


class ProblemSummary(ProblemMatch):
    components: ProblemPriority = Field(description="Four inputs to the priority score.")
    dominant_module_share: float = Field(description="Fraction of members in the dominant module.")
    best_sop_similarity: float = Field(description="Cosine similarity to the nearest draft SOP.")
    total_hours: float = Field(description="Total illustrative synthetic turnaround hours.")


class ProblemPage(BaseModel):
    items: list[ProblemSummary] = Field(description="Current page of candidates.")
    total: int = Field(description="Number of candidates matching the filters.")
    page: int = Field(description="Requested one-based page.")
    page_size: int = Field(description="Maximum number of items on the page.")
    modules: list[str] = Field(description="Dominant modules represented across all candidates.")
    candidate_count: int = Field(description="Number of candidates before filtering.")
    largest_size: int = Field(description="Size of the largest candidate before filtering.")


class ProblemCount(BaseModel):
    label: str = Field(description="Module, source, destination or team name.")
    count: int = Field(description="Number of members with this value.")


class ProblemTheme(BaseModel):
    text: str = Field(description="Representative one-line root cause.")
    count: int = Field(description="Number of members represented by this theme.")
    example_ids: list[str] = Field(description="Example member incident ids.")
    categories: list[str] = Field(description="Root-cause categories recorded on SYN members.")


class ProblemIncident(BaseModel):
    id: str = Field(description="Member incident id.")
    module: str = Field(description="Member incident's SAP module.")
    description: str = Field(description="Cleaned incident text.")
    root_cause: str = Field(description="One-line likely root cause from the incident.")


class ProblemSop(BaseModel):
    sop_id: str = Field(description="Nearest draft SOP id.")
    title: str = Field(description="Nearest draft SOP title.")


class ProblemDetail(ProblemSummary):
    module_counts: list[ProblemCount] = Field(description="Number of members by module.")
    source_mix: list[ProblemCount] = Field(description="Member counts for TRN and SYN sources.")
    destinations: list[ProblemCount] = Field(description="Three most common routing destinations.")
    teams: list[ProblemCount] = Field(description="Three most common member support teams.")
    themes: list[ProblemTheme] = Field(description="Up to three probable root-cause themes.")
    medoid_id: str = Field(description="Member closest to the candidate centroid.")
    representatives: list[str] = Field(description="Three member ids closest to the centroid.")
    median_hours: float = Field(description="Median illustrative synthetic turnaround hours.")
    best_sop: ProblemSop = Field(description="Draft SOP closest to the candidate centroid.")
    is_gap: bool = Field(description="Best SOP similarity falls below the Knowledge gap threshold.")
    member_sop_ids: list[str] = Field(description="SOP ids explicitly linked to SYN members.")
    members: list[ProblemIncident] = Field(description="Up to 50 member incident briefs.")
    draft_md: str = Field(description="Deterministic markdown template filled from candidate data.")


class ProblemMatchRequest(BaseModel):
    model_config = _STRICT
    incident_ids: list[str] = Field(max_length=100, description="Incident ids to match.")


class ProblemMatches(BaseModel):
    matches: dict[str, ProblemMatch | None] = Field(description="Membership for each requested id.")
    best: ProblemMatch | None = Field(description="Candidate matching the most distinct ids.")


class ProblemRecordEdit(BaseModel):
    model_config = _STRICT
    content_md: str = Field(min_length=1, max_length=100_000, description="Edited record markdown.")


class ProblemRecord(BaseModel):
    id: int = Field(description="Local problem record id.")
    problem_id: str = Field(description="Recurring-problem candidate id.")
    status: ProblemRecordStatus = Field(description="Human approval state of the current revision.")
    title: str = Field(description="Record title from its markdown heading.")
    content_md: str = Field(description="Current local markdown revision.")
    created_at: str = Field(description="UTC timestamp of record creation.")
    updated_at: str = Field(description="UTC timestamp of the latest record change.")
    approved_at: str | None = Field(description="UTC approval timestamp, if currently approved.")
