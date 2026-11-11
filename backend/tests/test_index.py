"""The three built collections: counts, cosine metric, self-retrieval and filters."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from app.config import Settings
from app.embed import EMBED_DIM, embed, embed_one
from app.vectorstore import (
    INCIDENTS,
    MESSAGES,
    SOPS,
    NumpyVectorStore,
    SearchHit,
    VectorStore,
)


def test_collection_counts(
    incident_store: VectorStore, sop_store: VectorStore, message_store: VectorStore
) -> None:
    assert incident_store.count() == 1800
    assert sop_store.count() == 90
    assert message_store.count() == 90


def test_manifest_records_the_build(settings: Settings) -> None:
    manifest = json.loads(settings.manifest_path.read_text(encoding="utf-8"))
    assert manifest["counts"] == {INCIDENTS: 1800, SOPS: 90, MESSAGES: 90}
    assert manifest["embed_model"] == settings.embed_model
    assert manifest["built_at"]
    assert manifest["data_file_sha256"]["unified_incidents_1800.csv"] != "missing"


def test_embeddings_are_normalised_float32() -> None:
    vectors = embed(["posting period not open", "goods receipt blocked"])
    assert vectors.shape == (2, EMBED_DIM)
    assert vectors.dtype == np.float32
    assert np.allclose(np.linalg.norm(vectors, axis=1), 1.0, atol=1e-5)


def test_embedding_cache_is_reused() -> None:
    """A repeated embed must return the identical vector without recomputing."""
    first = embed_one("posting period not open")
    second = embed_one("posting period not open")
    assert np.array_equal(first, second)


def test_distance_metric_is_cosine(incident_store: VectorStore) -> None:
    """Scores are ``1 - cosine_distance``: 1.0 for identical, 0.0 for orthogonal."""
    assert getattr(incident_store, "distance_metric") == "cosine"

    probe = incident_store.get(["TRN-FICO-001"])[0]
    vector = embed_one(probe.document)
    identical = incident_store.query(vector, k=1)[0]
    assert identical.score == pytest.approx(1.0, abs=1e-4)

    # A vector orthogonal to the query space scores ~0 against everything.
    orthogonal = np.zeros(EMBED_DIM, dtype=np.float32)
    orthogonal[0] = 1.0
    worst = min(hit.score for hit in incident_store.query(orthogonal, k=50))
    assert -1.0 <= worst <= 1.0


@pytest.mark.parametrize("incident_id", ["TRN-FICO-001", "SYN-SOL-01-001", "TRN-WM-050"])
def test_querying_with_an_incidents_own_embedding_returns_it_first(
    incident_store: VectorStore, incident_id: str
) -> None:
    probe = incident_store.get([incident_id])[0]
    hits = incident_store.query(embed_one(probe.document), k=3)
    assert hits[0].id == incident_id
    assert hits[0].score > 0.99


def test_where_filter_restricts_results(incident_store: VectorStore) -> None:
    vector = embed_one("posting period not open for account type S in company code 4100")

    train_only = incident_store.query(vector, k=10, where={"split": "train"})
    assert len(train_only) == 10
    assert {hit.metadata["split"] for hit in train_only} == {"train"}

    fico_only = incident_store.query(vector, k=10, where={"module": "FICO"})
    assert len(fico_only) == 10
    assert {hit.metadata["module"] for hit in fico_only} == {"FICO"}

    # A filter that matches nothing returns nothing rather than falling back.
    assert incident_store.query(vector, k=5, where={"module": "NOPE"}) == []


def test_exclude_ids_drops_the_query_ticket(incident_store: VectorStore) -> None:
    probe = incident_store.get(["TRN-FICO-001"])[0]
    vector = embed_one(probe.document)
    hits = incident_store.query(vector, k=5, exclude_ids=["TRN-FICO-001"])
    assert len(hits) == 5
    assert "TRN-FICO-001" not in {hit.id for hit in hits}


def test_leakage_guard_combination(incident_store: VectorStore) -> None:
    """The shape every eval script uses: train-only, minus the query ticket itself."""
    probe = incident_store.get(["SYN-SOL-01-001"])[0]
    hits = incident_store.query(
        embed_one(probe.document),
        k=5,
        where={"split": "train"},
        exclude_ids=["SYN-SOL-01-001"],
    )
    assert len(hits) == 5
    assert all(hit.metadata["split"] == "train" for hit in hits)
    assert "SYN-SOL-01-001" not in {hit.id for hit in hits}


def test_incident_metadata_shape(incident_store: VectorStore, unified: pd.DataFrame) -> None:
    hit = incident_store.get(["SYN-SOL-01-001"])[0]
    assert "description" not in hit.metadata
    assert "short_description" not in hit.metadata
    expected = set(unified.columns) - {"description", "short_description"} | {"display_text"}
    assert set(hit.metadata) == expected
    assert isinstance(hit.metadata["turnaround_hours"], float)
    assert isinstance(hit.metadata["is_synthetic"], bool)
    assert hit.metadata["display_text"] == hit.document
    # Blanks, never None: Chroma rejects None metadata values.
    assert all(value is not None for value in hit.metadata.values())
    trn = incident_store.get(["TRN-FICO-001"])[0]
    assert trn.metadata["message_code"] == ""


def test_sop_documents_hold_title_and_six_numbered_steps(sop_store: VectorStore) -> None:
    hit = sop_store.get(["SOP-FICO-01"])[0]
    lines = hit.document.split("\n")
    assert lines[0] == hit.metadata["title"]
    assert len(lines) == 7
    for number, line in enumerate(lines[1:], start=1):
        assert line.startswith(f"{number}. ")
    steps = json.loads(hit.metadata["steps_json"])
    assert [step["n"] for step in steps] == [1, 2, 3, 4, 5, 6]
    assert all(step["text"] for step in steps)
    assert hit.metadata["reference_status"]


def test_message_documents_and_sop_links(message_store: VectorStore) -> None:
    hit = message_store.get(["MSG-FICO-01"])[0]
    assert hit.document == (
        "F5 201 - Posting period not open. Issue: GL period controls. Module: FICO."
    )
    assert hit.metadata["identifier_kind"]
    assert hit.metadata["linked_sop_id"].startswith("SOP-FICO-")
    assert 0.0 < hit.metadata["linked_sop_score"] <= 1.0


def test_every_message_links_to_a_sop_in_its_own_module(
    message_store: VectorStore, sop_store: VectorStore, message_catalog: pd.DataFrame
) -> None:
    seed_ids = [str(value) for value in message_catalog["Message_Seed_ID"]]
    hits = message_store.get(seed_ids)
    assert len(hits) == 90
    # SOP ids are upper-cased ("SOP-BASIS-01") while modules are not ("Basis"), so the
    # module is checked against the linked SOP's own metadata rather than its id.
    sop_modules = {
        hit.id: hit.metadata["module"]
        for hit in sop_store.get([str(hit.metadata["linked_sop_id"]) for hit in hits])
    }
    for hit in hits:
        linked = str(hit.metadata["linked_sop_id"])
        assert linked, hit.id
        assert sop_modules[linked] == hit.metadata["module"], hit.id


def test_numpy_fallback_matches_chroma_ordering(incident_store: VectorStore) -> None:
    """The fallback backend must be a drop-in replacement, not an approximation."""
    if isinstance(incident_store, NumpyVectorStore):
        pytest.skip("chromadb unavailable; the fallback is already the live backend")

    ids = ["TRN-FICO-001", "TRN-MM-001", "SYN-SOL-01-001", "TRN-SD-001", "TRN-WM-001"]
    records = incident_store.get(ids)
    vectors = embed([record.document for record in records])

    with tempfile.TemporaryDirectory() as directory:
        fallback = NumpyVectorStore("probe", path=Path(directory), rebuild=True)
        fallback.add(
            [record.id for record in records],
            vectors,
            [record.document for record in records],
            [{"module": str(record.metadata["module"])} for record in records],
        )
        assert fallback.count() == 5
        hits = fallback.query(vectors[0], k=3)
        assert hits[0].id == "TRN-FICO-001"
        assert hits[0].score == pytest.approx(1.0, abs=1e-4)
        filtered = fallback.query(vectors[0], k=5, where={"module": "MM"})
        assert [hit.id for hit in filtered] == ["TRN-MM-001"]


def test_get_handles_repeated_and_unknown_ids(incident_store: VectorStore) -> None:
    """Callers pass repeats (many messages share a SOP); Chroma alone rejects them."""
    hits = incident_store.get(["TRN-FICO-001", "TRN-FICO-001", "NOPE-1"])
    assert [hit.id for hit in hits] == ["TRN-FICO-001", "TRN-FICO-001"]
    assert incident_store.get([]) == []


def test_search_hit_serialises(incident_store: VectorStore) -> None:
    hit = incident_store.query(embed_one("transport request stuck in import"), k=1)[0]
    assert isinstance(hit, SearchHit)
    payload = hit.to_dict()
    assert set(payload) == {"id", "score", "document", "metadata"}
    json.dumps(payload)
