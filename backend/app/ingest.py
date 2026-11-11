"""Build the three vector collections every later step queries.

* ``incidents`` -- 1,800 unified tickets. Document = PII-masked cleaned incident text.
* ``sops`` -- 90 SOPs, one document per SOP holding its title and six numbered steps.
* ``messages`` -- 90 catalog message codes, each linked to its nearest SOP *by embedding
  similarity only*.

The message-to-SOP link is deliberately computed from text, never from the SYN tickets'
``sop_id`` column: that column is the ground truth ``eval_messages.py`` scores the link
against, so reading it here would make the evaluation meaningless. See
:func:`link_messages_to_sops` for how the link is scored and where its one weight came
from.

Run as::

    python -m app.ingest              # add anything missing
    python -m app.ingest --rebuild    # drop the collections and start over
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

import numpy as np
import pandas as pd

from .config import Settings, get_settings
from .embed import cache_size, embed
from .text import clean_text, incident_text, mask_pii
from .vectorstore import (
    COLLECTIONS,
    INCIDENTS,
    MESSAGES,
    SOPS,
    Metadata,
    drop_all,
    open_store,
)

#: Unified columns kept out of incident metadata -- the raw text lives in the document.
_TEXT_COLUMNS = ("description", "short_description")

#: Columns read from the ``SOP_Catalog`` sheet onto every SOP record.
_SOP_CATALOG_COLUMNS = {
    "Document_Available": "document_available",
    "Content_Status": "content_status",
    "Reference_Status": "reference_status",
}


def _scalar(value: Any) -> str | int | float | bool:
    """Coerce a pandas cell to something a vector store will accept.

    ``NaN``/``None`` become ``""``: Chroma rejects ``None`` metadata values.
    """
    if value is None:
        return ""
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, (float, np.floating)):
        return "" if pd.isna(value) else float(value)
    try:
        if pd.isna(value):
            return ""
    except (TypeError, ValueError):
        pass
    return str(value).strip()


def _file_hash(path: Path) -> str:
    """SHA-256 of a file, or ``"missing"`` when it is not there."""
    if not path.exists():
        return "missing"
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


# -------------------------------------------------------------------------- incidents


def build_incident_records(
    unified: pd.DataFrame,
) -> tuple[list[str], list[str], list[Metadata], int]:
    """Return ``(ids, documents, metadatas, pii_masks)`` for the 1,800 incidents."""
    ids: list[str] = []
    documents: list[str] = []
    metadatas: list[Metadata] = []
    total_masks = 0

    metadata_columns = [
        column for column in unified.columns if column not in _TEXT_COLUMNS
    ]

    for row in unified.to_dict(orient="records"):
        document, masks = mask_pii(incident_text(row))
        total_masks += masks
        metadata: dict[str, Any] = {
            column: _scalar(row[column]) for column in metadata_columns
        }
        metadata["turnaround_hours"] = float(row["turnaround_hours"])
        metadata["is_synthetic"] = bool(row["is_synthetic"])
        # The document text is also kept on the record so UI and eval code can show a
        # ticket without a second lookup; description/short_description stay out.
        metadata["display_text"] = document
        ids.append(str(row["incident_id"]))
        documents.append(document)
        metadatas.append(metadata)

    return ids, documents, metadatas, total_masks


# ------------------------------------------------------------------------------- sops


def build_sop_records(
    steps: pd.DataFrame, catalog: pd.DataFrame
) -> tuple[list[str], list[str], list[Metadata]]:
    """Return ``(ids, documents, metadatas)`` for the 90 SOPs.

    Each document is the title followed by the six numbered steps with their
    transaction hints in brackets, which is also the exact text the chatbot cites.
    """
    catalog_by_id = {
        str(row["SOP_ID"]).strip(): row for row in catalog.to_dict(orient="records")
    }

    ids: list[str] = []
    documents: list[str] = []
    metadatas: list[Metadata] = []

    ordered = steps.sort_values(["SOP_ID", "Step_Number"], kind="stable")
    for sop_id, group in ordered.groupby("SOP_ID", sort=True):
        sop_id = str(sop_id).strip()
        first = group.iloc[0]
        title = clean_text(first["SOP_Title"])
        lines = [title]
        step_records: list[dict[str, Any]] = []
        for step in group.to_dict(orient="records"):
            number = int(step["Step_Number"])
            text = clean_text(step["Procedure_Step"])
            hints = clean_text(step["Transaction_Hints"])
            lines.append(f"{number}. {text} [{hints}]" if hints else f"{number}. {text}")
            step_records.append({"n": number, "text": text, "tx": hints})

        metadata: dict[str, Any] = {
            "sop_id": sop_id,
            "module": clean_text(first["Module"]),
            "title": title,
            "status": clean_text(first["SOP_Status"]),
            "n_steps": len(step_records),
            "steps_json": json.dumps(step_records, ensure_ascii=False),
        }
        catalog_row = catalog_by_id.get(sop_id, {})
        for source_column, target_key in _SOP_CATALOG_COLUMNS.items():
            metadata[target_key] = _scalar(catalog_row.get(source_column, ""))

        ids.append(sop_id)
        documents.append("\n".join(lines))
        metadatas.append(metadata)

    return ids, documents, metadatas


# --------------------------------------------------------------------------- messages


def build_message_records(
    catalog: pd.DataFrame,
) -> tuple[list[str], list[str], list[Metadata]]:
    """Return ``(ids, documents, metadatas)`` for the 90 catalog message codes."""
    ids: list[str] = []
    documents: list[str] = []
    metadatas: list[Metadata] = []

    for row in catalog.to_dict(orient="records"):
        seed_id = clean_text(row["Message_Seed_ID"])
        code = clean_text(row["Provided_Code"])
        text = clean_text(row["Provided_Text"])
        module = clean_text(row["Module"])
        issue_category = clean_text(row["Issue_Category"])
        ids.append(seed_id)
        documents.append(f"{code} - {text}. Issue: {issue_category}. Module: {module}.")
        metadatas.append(
            {
                "seed_id": seed_id,
                "code": code,
                "text": text,
                "module": module,
                "issue_category": issue_category,
                "identifier_kind": clean_text(row["Identifier_Kind"]),
                "validation_status": clean_text(row["Validation_Status"]),
            }
        )

    return ids, documents, metadatas


def message_link_text(metadata: Metadata) -> str:
    """The text a catalog message is *linked* to a SOP by.

    Deliberately not the document stored in the ``messages`` collection. The stored
    document keeps the code and the module because that is what fuzzy message lookup
    searches; for linking, both hurt. The code itself ("F5 201") carries no procedural
    meaning, and the module is already applied as a hard filter below, so repeating it
    in the text only pulls every message in a module towards the same wording. Dropping
    both took train+validation link accuracy from 72.5% to 83.5% -- see
    ``eval_messages.py --sweep``.
    """
    text = str(metadata.get("text", ""))
    issue = str(metadata.get("issue_category", ""))
    return f"{text}. Issue: {issue}." if issue else f"{text}."


def link_messages_to_sops(
    metadatas: list[Metadata],
    sop_ids: Sequence[str],
    sop_documents: Sequence[str],
    sop_metadatas: Sequence[Metadata],
    settings: Settings | None = None,
) -> list[Metadata]:
    """Attach ``linked_sop_id`` / ``linked_sop_title`` / ``linked_sop_score``.

    The link is the best-scoring SOP *in the same module*, where the score is a weighted
    blend of two cosine similarities against the message's link text: one against the
    SOP title alone, one against the title plus its six steps. The title says what the
    procedure is for; the steps say what it does. Weighting them (``link_title_weight``,
    0.5 by default) beats either on its own.

    Nothing here reads the SYN tickets' ``sop_id`` column -- that is the ground truth
    ``eval_messages.py`` scores this against, so using it would make the number
    meaningless. The weight was chosen on SYN train + validation tickets only.
    """
    settings = settings or get_settings()
    weight = float(settings.link_title_weight)

    titles = [str(meta.get("title", "")) for meta in sop_metadatas]
    modules = np.array([str(meta.get("module", "")) for meta in sop_metadatas])

    # One embed call for everything, so the disk cache is hit once per distinct text.
    link_texts = [message_link_text(meta) for meta in metadatas]
    vectors = embed(link_texts + titles + list(sop_documents))
    message_vectors = vectors[: len(link_texts)]
    title_vectors = vectors[len(link_texts) : len(link_texts) + len(titles)]
    document_vectors = vectors[len(link_texts) + len(titles) :]

    scores = message_vectors @ (weight * title_vectors + (1.0 - weight) * document_vectors).T

    linked: list[Metadata] = []
    for position, metadata in enumerate(metadatas):
        enriched = dict(metadata)
        candidates = np.flatnonzero(modules == str(metadata.get("module", "")))
        if candidates.size == 0:  # a module with no SOPs: fall back to all 90
            candidates = np.arange(len(sop_ids))
        best = int(candidates[int(np.argmax(scores[position, candidates]))])
        enriched["linked_sop_id"] = str(sop_ids[best])
        enriched["linked_sop_title"] = titles[best]
        enriched["linked_sop_score"] = round(float(scores[position, best]), 6)
        linked.append(enriched)
    return linked


# ----------------------------------------------------------------------------- loaders


def load_unified(settings: Settings) -> pd.DataFrame:
    """Load the 1,800-row unified incident file."""
    return pd.read_csv(settings.unified_csv, encoding="utf-8-sig")


def load_sop_steps(settings: Settings) -> pd.DataFrame:
    """Load the 540-row SOP step file."""
    return pd.read_csv(settings.sop_steps_csv, encoding="utf-8-sig")


def load_catalog_sheet(settings: Settings, sheet: str) -> pd.DataFrame:
    """Load one sheet from the labelled-incidents workbook."""
    return pd.read_excel(settings.labeled_incidents_xlsx, sheet_name=sheet)


# -------------------------------------------------------------------------------- run


def ingest(*, rebuild: bool = False, settings: Settings | None = None) -> dict[str, Any]:
    """Build all three collections and write the manifest. Returns the manifest."""
    settings = settings or get_settings()
    settings.index_dir.mkdir(parents=True, exist_ok=True)

    started = time.perf_counter()
    timings: dict[str, float] = {}
    if rebuild:
        drop_all()
        timings["drop"] = time.perf_counter() - started

    # --- incidents ---
    mark = time.perf_counter()
    unified = load_unified(settings)
    incident_ids, incident_docs, incident_meta, pii_masks = build_incident_records(unified)
    timings["incidents_prepare"] = time.perf_counter() - mark

    mark = time.perf_counter()
    incident_vectors = embed(incident_docs)
    timings["incidents_embed"] = time.perf_counter() - mark

    mark = time.perf_counter()
    incident_store = open_store(INCIDENTS, rebuild=rebuild)
    incident_store.add(incident_ids, incident_vectors, incident_docs, incident_meta)
    timings["incidents_store"] = time.perf_counter() - mark

    # --- sops ---
    mark = time.perf_counter()
    sop_steps = load_sop_steps(settings)
    sop_catalog = load_catalog_sheet(settings, "SOP_Catalog")
    sop_ids, sop_docs, sop_meta = build_sop_records(sop_steps, sop_catalog)
    timings["sops_prepare"] = time.perf_counter() - mark

    mark = time.perf_counter()
    sop_vectors = embed(sop_docs)
    timings["sops_embed"] = time.perf_counter() - mark

    mark = time.perf_counter()
    sop_store = open_store(SOPS, rebuild=rebuild)
    sop_store.add(sop_ids, sop_vectors, sop_docs, sop_meta)
    timings["sops_store"] = time.perf_counter() - mark

    # --- messages (linked to SOPs, so the SOP store must already be populated) ---
    mark = time.perf_counter()
    message_catalog = load_catalog_sheet(settings, "Message_Catalog")
    message_ids, message_docs, message_meta = build_message_records(message_catalog)
    message_meta = link_messages_to_sops(
        message_meta, sop_ids, sop_docs, sop_meta, settings
    )
    timings["messages_prepare"] = time.perf_counter() - mark

    mark = time.perf_counter()
    message_vectors = embed(message_docs)
    timings["messages_embed"] = time.perf_counter() - mark

    mark = time.perf_counter()
    message_store = open_store(MESSAGES, rebuild=rebuild)
    message_store.add(message_ids, message_vectors, message_docs, message_meta)
    timings["messages_store"] = time.perf_counter() - mark

    total = time.perf_counter() - started
    manifest: dict[str, Any] = {
        "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "build_seconds": round(total, 3),
        "embed_model": settings.embed_model,
        "embed_cache_vectors": cache_size(),
        "vector_backend": type(incident_store).__name__,
        "counts": {
            INCIDENTS: incident_store.count(),
            SOPS: sop_store.count(),
            MESSAGES: message_store.count(),
        },
        "pii_masks_applied": pii_masks,
        "link_title_weight": float(settings.link_title_weight),
        "timings_seconds": {key: round(value, 3) for key, value in timings.items()},
        "data_file_sha256": {
            path.name: _file_hash(path)
            for path in (
                settings.unified_csv,
                settings.sop_steps_csv,
                settings.labeled_incidents_xlsx,
                settings.trn_xlsx,
                settings.raw_dir / "SAP_SolMan_Labeled_Incidents_300.csv",
                settings.chatbot_test_csv,
            )
        },
    }
    settings.manifest_path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return manifest


def index_is_built(settings: Settings | None = None) -> bool:
    """Whether all three collections exist with their expected row counts."""
    settings = settings or get_settings()
    if not settings.manifest_path.exists():
        return False
    try:
        counts = {name: open_store(name).count() for name in COLLECTIONS}
    except Exception:  # noqa: BLE001 - an unreadable store counts as "not built"
        return False
    return counts == {INCIDENTS: 1800, SOPS: 90, MESSAGES: 90}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the incident/SOP/message indexes.")
    parser.add_argument(
        "--rebuild", action="store_true", help="drop the collections before building"
    )
    args = parser.parse_args(argv)

    manifest = ingest(rebuild=args.rebuild)
    counts = manifest["counts"]
    print(
        f"{counts[INCIDENTS]} incidents / {counts[SOPS]} sops / {counts[MESSAGES]} messages"
        f"  [backend {manifest['vector_backend']}]"
    )
    print(f"PII masks applied: {manifest['pii_masks_applied']}")
    print(f"embedding cache now holds {manifest['embed_cache_vectors']} vectors")
    print("\ntimings (seconds)")
    for key, value in manifest["timings_seconds"].items():
        print(f"  {key:<20} {value:>8.3f}")
    print(f"  {'TOTAL':<20} {manifest['build_seconds']:>8.3f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
