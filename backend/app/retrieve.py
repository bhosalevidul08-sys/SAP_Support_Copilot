"""Deterministic retrieval. No LLM anywhere in this module.

Three access patterns, deliberately served by three different things:

* **Semantic search** (:func:`similar`, :func:`search_sops`) goes through the vector
  store. This is what the copilot uses to find comparable tickets and procedures.
* **Browsing** (:func:`list_incidents`) goes through an in-memory pandas frame loaded
  once from the unified CSV. Paging and substring filtering over 1,800 rows is a frame
  operation; routing it through a vector store would be slower and less exact.
* **Message lookup** (:func:`find_codes`, :func:`message_entry`, :func:`fuzzy_message`)
  is exact-match first: one compiled regex over the 90 catalog codes, with the
  embedding search used only as a fallback when the ticket quotes no code at all.

The ``train_only`` flag on :func:`similar` is the leakage guard every eval script uses:
it restricts neighbours to ``split == "train"``, and ``exclude_id`` keeps a ticket from
retrieving itself.
"""

from __future__ import annotations

import json
import re
import threading
from copy import deepcopy
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

import pandas as pd

from .config import Settings, get_settings
from .embed import embed_one
from .text import clean_text, incident_text
from .vectorstore import INCIDENTS, MESSAGES, SOPS, SearchHit, VectorStore, open_store

#: Fields returned for every similar-incident hit, in display order.
INCIDENT_FIELDS = (
    "id",
    "score",
    "source",
    "module",
    "support_team",
    "tier",
    "destination",
    "description",
    "resolution",
    "likely_root_cause",
    "root_cause_category",
    "turnaround_hours",
    "split",
)

#: Columns :func:`list_incidents` can filter on by exact match.
FILTERABLE = ("module", "support_team", "source", "split", "tier", "destination")

#: Response field -> frame column for the columns :func:`list_incidents` can sort on.
#: Keyed by the name the API returns (``id``), not the name the CSV uses
#: (``incident_id``), so a caller sorts by what it can see.
SORTABLE = {
    "id": "incident_id",
    "module": "module",
    "support_team": "support_team",
    "tier": "tier",
    "source": "source",
    "split": "split",
    "turnaround_hours": "turnaround_hours",
}

#: Largest page :func:`list_incidents` will serve.
MAX_PAGE_SIZE = 100

#: The ``Identifier_Kind`` value that means "this really is a T100-style message key".
#: The other 17 of the 90 catalog entries are dumps, transaction codes or IDM codes, and
#: :func:`message_entry` says so rather than letting an analyst search SE91 in vain.
STANDARD_KIND = "Representative SAP message candidate"

#: What to tell the analyst when ``identifier_kind`` is not :data:`STANDARD_KIND`.
KIND_NOTES = {
    "Dump / technical identifier (not necessarily T100 message)": (
        "Dump name, not a T100 message key -- look it up in ST22, not SE91."
    ),
    "Transaction / operational marker (not T100 message)": (
        "Transaction code or operational marker, not a T100 message key."
    ),
    "Illustrative IDM/application code": (
        "Illustrative IDM/application code, not an SAP T100 message key."
    ),
}

#: How many example incidents :func:`message_entry` names.
MAX_EXAMPLE_INCIDENTS = 3

_frame: pd.DataFrame | None = None
_frame_lock = threading.Lock()
_stores: dict[str, VectorStore] = {}
_stores_lock = threading.Lock()
_catalog: "MessageCatalog | None" = None
_catalog_lock = threading.Lock()


# ------------------------------------------------------------------ lazy singletons


def _store(name: str) -> VectorStore:
    """Return the named collection, opening it on first use."""
    store = _stores.get(name)
    if store is None:
        with _stores_lock:
            store = _stores.get(name)
            if store is None:
                store = open_store(name)
                _stores[name] = store
    return store


def frame(settings: Settings | None = None) -> pd.DataFrame:
    """Return the unified incident frame, loaded once and shared.

    A ``search_blob`` column is precomputed so substring search is one vectorised
    pass rather than three per request.
    """
    global _frame
    if _frame is None:
        with _frame_lock:
            if _frame is None:
                settings = settings or get_settings()
                loaded = pd.read_csv(settings.unified_csv, encoding="utf-8-sig")
                for column in loaded.columns:
                    if column not in ("turnaround_hours", "is_synthetic"):
                        loaded[column] = loaded[column].fillna("").astype(str)
                loaded["display_text"] = [
                    incident_text(row) for row in loaded.to_dict(orient="records")
                ]
                loaded["search_blob"] = (
                    loaded["incident_id"]
                    + " "
                    + loaded["display_text"]
                    + " "
                    + loaded["resolution"]
                ).str.lower()
                _frame = loaded
    return _frame


def reset_caches() -> None:
    """Drop the cached frame, catalog and stores. Used by tests; not used in the app."""
    global _frame, _catalog
    with _frame_lock:
        _frame = None
    with _catalog_lock:
        _catalog = None
    with _stores_lock:
        _stores.clear()


def collection_counts() -> dict[str, int]:
    """Row counts of the three collections, for ``/api/health``."""
    return {name: _store(name).count() for name in (INCIDENTS, SOPS, MESSAGES)}


# --------------------------------------------------------------------- incident hits


def _incident_from_hit(hit: SearchHit) -> dict[str, Any]:
    """Map a vector-store hit onto the similar-incident shape."""
    metadata = hit.metadata
    return {
        "id": hit.id,
        "score": round(float(hit.score), 6),
        "source": str(metadata.get("source", "")),
        "module": str(metadata.get("module", "")),
        "support_team": str(metadata.get("support_team", "")),
        "tier": str(metadata.get("tier", "")),
        "destination": str(metadata.get("destination", "")),
        "description": str(metadata.get("display_text") or hit.document),
        "resolution": str(metadata.get("resolution", "")),
        "likely_root_cause": str(metadata.get("likely_root_cause", "")),
        "root_cause_category": str(metadata.get("root_cause_category", "")),
        "turnaround_hours": float(metadata.get("turnaround_hours") or 0.0),
        "split": str(metadata.get("split", "")),
    }


def similar(
    text: str,
    k: int = 5,
    module: str | None = None,
    train_only: bool = False,
    exclude_id: str | None = None,
) -> list[dict[str, Any]]:
    """Return the ``k`` incidents most similar to ``text``, best score first.

    ``module`` restricts to one module, ``train_only`` to the training split (the
    leakage guard every eval uses), and ``exclude_id`` drops one incident -- normally
    the query ticket itself.
    """
    cleaned = clean_text(text)
    if not cleaned or k <= 0:
        return []

    where: dict[str, str] = {}
    if module:
        where["module"] = module
    if train_only:
        where["split"] = "train"

    hits = _store(INCIDENTS).query(
        embed_one(cleaned),
        k=k,
        where=where or None,
        exclude_ids=[exclude_id] if exclude_id else None,
    )
    results = [_incident_from_hit(hit) for hit in hits]
    results.sort(key=lambda row: row["score"], reverse=True)
    return results


# -------------------------------------------------------------------------- sop hits


def _steps_from_metadata(metadata: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Decode a SOP record's ``steps_json`` into ``[{n, text, tx}]``."""
    raw = metadata.get("steps_json") or "[]"
    try:
        steps = json.loads(str(raw))
    except json.JSONDecodeError:
        return []
    return [
        {"n": int(step["n"]), "text": str(step["text"]), "tx": str(step.get("tx", ""))}
        for step in steps
    ]


def _sop_from_hit(hit: SearchHit) -> dict[str, Any]:
    """Map a vector-store hit onto the SOP shape."""
    metadata = hit.metadata
    return {
        "sop_id": hit.id,
        "title": str(metadata.get("title", "")),
        "module": str(metadata.get("module", "")),
        "score": round(float(hit.score), 6),
        "status": str(metadata.get("status", "")),
        "steps": _steps_from_metadata(metadata),
    }


def search_sops(text: str, k: int = 3, module: str | None = None) -> list[dict[str, Any]]:
    """Return the ``k`` SOPs most similar to ``text``, best score first."""
    cleaned = clean_text(text)
    if not cleaned or k <= 0:
        return []
    hits = _store(SOPS).query(
        embed_one(cleaned), k=k, where={"module": module} if module else None
    )
    results = [_sop_from_hit(hit) for hit in hits]
    results.sort(key=lambda row: row["score"], reverse=True)
    return results


# --------------------------------------------------------------------- single records


def get_incident(incident_id: str) -> dict[str, Any] | None:
    """Return one incident with its full detail, or ``None`` if the id is unknown."""
    rows = frame()
    matches = rows[rows["incident_id"] == incident_id]
    if matches.empty:
        return None
    row = matches.iloc[0].to_dict()
    detail = {
        "id": str(row["incident_id"]),
        "score": 1.0,
        "source": str(row["source"]),
        "module": str(row["module"]),
        "support_team": str(row["support_team"]),
        "tier": str(row["tier"]),
        "destination": str(row["destination"]),
        "description": str(row["display_text"]),
        "resolution": str(row["resolution"]),
        "likely_root_cause": str(row["likely_root_cause"]),
        "root_cause_category": str(row["root_cause_category"]),
        "turnaround_hours": float(row["turnaround_hours"]),
        "split": str(row["split"]),
        "short_description": str(row["short_description"]),
        "issue_category": str(row["issue_category"]),
        "priority": str(row["priority"]),
        "message_code": str(row["message_code"]),
        "message_text": str(row["message_text"]),
        "sop_id": str(row["sop_id"]),
        "sop_title": str(row["sop_title"]),
        "solution_summary": str(row["solution_summary"]),
        "turnaround_original": str(row["turnaround_original"]),
        "is_synthetic": bool(row["is_synthetic"]),
    }
    return detail


def get_sop(sop_id: str) -> dict[str, Any] | None:
    """Return one SOP with its steps, or ``None`` if the id is unknown."""
    records = _store(SOPS).get([sop_id])
    if not records:
        return None
    record = records[0]
    sop = _sop_from_hit(record)
    sop["score"] = 1.0
    sop["document_available"] = str(record.metadata.get("document_available", ""))
    sop["content_status"] = str(record.metadata.get("content_status", ""))
    sop["reference_status"] = str(record.metadata.get("reference_status", ""))
    return sop


def list_sops() -> list[dict[str, Any]]:
    """Return all 90 SOP ids with their module and title, ordered by id.

    The catalog is small and fixed, so this is the whole list rather than a page: a
    client picking starter questions or naming a procedure needs the titles, not the
    steps, and the ordering by id groups the six procedures of each module together.
    """
    return [
        {
            "sop_id": record.id,
            "module": str(record.metadata.get("module", "")),
            "title": str(record.metadata.get("title", "")),
        }
        for record in sorted(_store(SOPS).all(), key=lambda record: record.id)
    ]


# ------------------------------------------------------------------------- browsing


def _brief(row: Mapping[str, Any]) -> dict[str, Any]:
    """The short incident shape used in list pages."""
    return {
        "id": str(row["incident_id"]),
        "source": str(row["source"]),
        "module": str(row["module"]),
        "support_team": str(row["support_team"]),
        "tier": str(row["tier"]),
        "destination": str(row["destination"]),
        "description": str(row["display_text"]),
        "split": str(row["split"]),
        "turnaround_hours": float(row["turnaround_hours"]),
    }


def list_incidents(
    filters: Mapping[str, str] | None = None,
    q: str | None = None,
    page: int = 1,
    page_size: int = 25,
    sort: str | None = None,
    descending: bool = False,
) -> dict[str, Any]:
    """Return one page of incidents.

    ``filters`` matches exactly on any of :data:`FILTERABLE`; blank values are ignored.
    ``q`` is a case-insensitive substring over the incident id, the cleaned description
    and the resolution. ``page`` is 1-based and ``page_size`` is capped at
    :data:`MAX_PAGE_SIZE`.

    ``sort`` names one of :data:`SORTABLE` -- the response field, not the CSV column --
    and ``descending`` reverses it. The sort is stable, so rows that tie keep their
    corpus order and paging stays deterministic; with no ``sort`` the corpus order is
    served unchanged.
    """
    rows = frame()
    page = max(1, int(page))
    page_size = max(1, min(int(page_size), MAX_PAGE_SIZE))

    mask = pd.Series(True, index=rows.index)
    for key, value in (filters or {}).items():
        if value in (None, ""):
            continue
        if key not in FILTERABLE:
            raise ValueError(f"cannot filter on {key!r}; allowed: {', '.join(FILTERABLE)}")
        mask &= rows[key] == value
    if q and q.strip():
        mask &= rows["search_blob"].str.contains(q.strip().lower(), regex=False)

    matched = rows[mask]
    if sort:
        if sort not in SORTABLE:
            raise ValueError(
                f"cannot sort on {sort!r}; allowed: {', '.join(sorted(SORTABLE))}"
            )
        matched = matched.sort_values(
            SORTABLE[sort], ascending=not descending, kind="stable"
        )
    total = int(len(matched))
    start = (page - 1) * page_size
    window = matched.iloc[start : start + page_size]
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [_brief(row) for row in window.to_dict(orient="records")],
    }


def facet_values(columns: Sequence[str] = FILTERABLE) -> dict[str, list[str]]:
    """Distinct values per filterable column, for populating UI dropdowns."""
    rows = frame()
    return {
        column: sorted(value for value in rows[column].unique() if value)
        for column in columns
        if column in rows.columns
    }


# ------------------------------------------------------------------ message lookup


def normalise_code(code: Any) -> str:
    """Return a message code in its comparable form: upper case, no whitespace.

    ``"F5 201"``, ``"f5201"`` and ``"F5  201"`` all normalise to ``"F5201"``, which is
    how the catalog is keyed and how a ticket's recorded code is compared with it.
    """
    return re.sub(r"\s+", "", str(code or "")).upper()


def _code_pattern(codes: Sequence[str]) -> re.Pattern[str]:
    """Compile one regex that finds any of ``codes`` in free text.

    Three things make this work on real ticket prose:

    * **Longest first.** Alternation is first-match-wins, so ``"RSM 752"`` has to be
      tried before any shorter code that prefixes it.
    * **The internal space matches ``\s*``**, so ``"F5 201"``, ``"F5201"`` and
      ``"F5  201"`` are all the same code.
    * **Explicit word boundaries**, written as lookarounds rather than ``\b`` because
      several codes end in a digit and several contain ``_`` -- the lookarounds say
      exactly what is meant: the code may not sit inside a longer identifier. Without
      them a company code of ``4100003`` would answer to the UAM code ``00 003``.
    """
    ordered = sorted({str(code).strip() for code in codes}, key=lambda c: (-len(c), c))
    alternatives = r"|".join(
        r"\s*".join(re.escape(part) for part in code.split()) for code in ordered
    )
    return re.compile(
        rf"(?<![A-Za-z0-9_])({alternatives})(?![A-Za-z0-9_])", re.IGNORECASE
    )


def _message_entry_from_hit(hit: SearchHit) -> dict[str, Any]:
    """Build the public message entry from a stored ``messages`` record."""
    metadata = hit.metadata
    kind = str(metadata.get("identifier_kind", ""))
    validation = str(metadata.get("validation_status", ""))
    return {
        "code": str(metadata.get("code", "")),
        "text": str(metadata.get("text", "")),
        "module": str(metadata.get("module", "")),
        "issue_category": str(metadata.get("issue_category", "")),
        "identifier_kind": kind,
        "validation_status": validation,
        # Every one of the 90 catalog entries is unverified, and the UI must say so on
        # every screen that shows a code. Derived rather than hard-coded, so real
        # verified data dropped in later would flip this by itself.
        "unverified": validation.upper().startswith("UNVERIFIED"),
        "kind_note": "" if kind == STANDARD_KIND else KIND_NOTES.get(kind, ""),
        "linked_sop": {
            "sop_id": str(metadata.get("linked_sop_id", "")),
            "title": str(metadata.get("linked_sop_title", "")),
            "score": round(float(metadata.get("linked_sop_score") or 0.0), 6),
        },
        "incident_count": 0,
        "example_incidents": [],
        "match_score": 1.0,
        "possible_match": False,
    }


@dataclass(frozen=True, slots=True)
class MessageCatalog:
    """The 90 catalog codes: their entries, and the one regex that finds them."""

    entries: dict[str, dict[str, Any]]
    pattern: re.Pattern[str]

    def get(self, code: Any) -> dict[str, Any] | None:
        """Return the entry for ``code`` in any spelling, or ``None`` if unknown."""
        entry = self.entries.get(normalise_code(code))
        return deepcopy(entry) if entry is not None else None


def catalog() -> MessageCatalog:
    """Return the message catalog, built once from the index and the unified file."""
    global _catalog
    if _catalog is None:
        with _catalog_lock:
            if _catalog is None:
                _catalog = _build_catalog(_store(MESSAGES))
    return _catalog


def _build_catalog(store: VectorStore) -> MessageCatalog:
    """Read every message record and attach its incident counts."""
    rows = frame()
    codes = rows["message_code"].map(normalise_code)
    counts = codes[codes != ""].value_counts().to_dict()
    examples: dict[str, list[str]] = {}
    for normalised, incident_id in zip(codes, rows["incident_id"]):
        if not normalised:
            continue
        bucket = examples.setdefault(normalised, [])
        if len(bucket) < MAX_EXAMPLE_INCIDENTS:
            bucket.append(str(incident_id))

    entries: dict[str, dict[str, Any]] = {}
    for hit in store.all():
        entry = _message_entry_from_hit(hit)
        normalised = normalise_code(entry["code"])
        entry["incident_count"] = int(counts.get(normalised, 0))
        entry["example_incidents"] = examples.get(normalised, [])
        entries[normalised] = entry
    return MessageCatalog(
        entries=entries, pattern=_code_pattern([e["code"] for e in entries.values()])
    )


def find_codes(text: str) -> list[dict[str, Any]]:
    """Return the catalog entries whose code appears in ``text``.

    Exact matching only, in catalog order of first appearance, de-duplicated. No TRN
    description contains a catalog code, so an empty list on a TRN ticket is the
    correct answer rather than a miss.
    """
    if not text:
        return []
    known = catalog()
    found: list[dict[str, Any]] = []
    seen: set[str] = set()
    for match in known.pattern.finditer(str(text)):
        normalised = normalise_code(match.group(0))
        if normalised in seen:
            continue
        entry = known.get(normalised)
        if entry is None:  # a spelling variant the catalog does not key on
            continue
        seen.add(normalised)
        found.append(entry)
    return found


def fuzzy_message(text: str) -> dict[str, Any] | None:
    """Return the closest catalog message by embedding similarity, or ``None``.

    This is the fallback for a ticket that describes a message without quoting its
    code. It answers only above ``message_fuzzy_threshold`` and the entry it returns is
    flagged ``possible_match``, because a guess presented as a lookup is worse than no
    answer at all.
    """
    cleaned = clean_text(text)
    if not cleaned:
        return None
    hits = _store(MESSAGES).query(embed_one(cleaned), k=1)
    if not hits:
        return None
    hit = hits[0]
    if hit.score < get_settings().message_fuzzy_threshold:
        return None
    entry = catalog().get(str(hit.metadata.get("code", "")))
    if entry is None:
        return None
    entry["match_score"] = round(float(hit.score), 6)
    entry["possible_match"] = True
    return entry


def message_entry(code: str) -> dict[str, Any] | None:
    """Return one catalog entry by code, in any spelling, or ``None`` if unknown."""
    return catalog().get(code)


def detect_messages(text: str) -> dict[str, Any]:
    """Find the message codes in ``text``, falling back to a fuzzy guess.

    The fuzzy search only runs when nothing was matched exactly: a code written in the
    ticket is always a better answer than the nearest catalog neighbour.
    """
    found = find_codes(text)
    return {
        "found": found,
        "possible_match": None if found else fuzzy_message(text),
    }
