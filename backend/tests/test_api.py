"""The HTTP surface and the retrieval functions behind it.

The endpoints are exercised through ``TestClient``, which runs the real app including
its lifespan, so these also prove that startup touches nothing heavy.
"""

from __future__ import annotations

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app import retrieve
from app.main import app
from app.retrieve import MAX_PAGE_SIZE


@pytest.fixture(scope="module")
def client() -> TestClient:
    """A client over the real application."""
    with TestClient(app) as test_client:
        yield test_client


# ---------------------------------------------------------------------------- health


def test_health_reports_the_collection_counts(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["counts"] == {"incidents": 1800, "sops": 90, "messages": 90}
    assert body["status"] == "ok"
    assert body["synthetic_data"] is True
    assert body["llm_fake"] is True, "the suite must run against the fake LLM"
    assert body["embed_model"] == "sentence-transformers/all-MiniLM-L6-v2"
    assert isinstance(body["llm_reachable"], bool)


def test_health_never_raises_when_ollama_is_absent(monkeypatch: pytest.MonkeyPatch) -> None:
    """A missing or hung Ollama must degrade to False, not break the endpoint."""
    from app import main

    def _boom(*_: object, **__: object) -> bool:
        raise RuntimeError("connection refused")

    monkeypatch.setattr("ollama.Client", _boom)
    assert main.llm_reachable(timeout=0.1) is False


def test_openapi_document_is_servable(client: TestClient) -> None:
    """/docs is generated from this; a broken schema would fail here first."""
    response = client.get("/openapi.json")
    assert response.status_code == 200
    schema = response.json()
    assert schema["info"]["title"] == "SAP Support Copilot API"
    assert "/api/similar" in schema["paths"]
    assert client.get("/docs").status_code == 200


# --------------------------------------------------------------------------- similar


def test_similar_returns_k_items_sorted_by_score(client: TestClient) -> None:
    response = client.post(
        "/api/similar",
        json={"text": "Posting period not open for account type S in company code 4100", "k": 5},
    )
    assert response.status_code == 200
    items = response.json()
    assert len(items) == 5
    scores = [item["score"] for item in items]
    assert scores == sorted(scores, reverse=True)
    assert all(0.0 <= score <= 1.0 for score in scores)
    assert set(items[0]) >= {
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
    }


def test_similar_respects_the_module_filter(client: TestClient) -> None:
    response = client.post(
        "/api/similar",
        json={"text": "transport request stuck during import", "k": 4, "module": "Basis"},
    )
    assert response.status_code == 200
    items = response.json()
    assert len(items) == 4
    assert {item["module"] for item in items} == {"Basis"}


def test_similar_descriptions_have_no_synthetic_boilerplate(client: TestClient) -> None:
    response = client.post(
        "/api/similar", json={"text": "Posting period not open", "k": 10, "module": "FICO"}
    )
    for item in response.json():
        assert "Synthetic SolMan ticket." not in item["description"]
        assert "constructed training example" not in item["description"]


def test_similar_rejects_an_empty_query(client: TestClient) -> None:
    response = client.post("/api/similar", json={"text": "", "k": 5})
    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)


def test_similar_rejects_unknown_fields(client: TestClient) -> None:
    response = client.post("/api/similar", json={"text": "hello", "train_only": True})
    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)


# ------------------------------------------------------- leakage guard (library level)


def test_train_only_returns_only_training_rows() -> None:
    hits = retrieve.similar("Posting period not open", k=10, train_only=True)
    assert len(hits) == 10
    assert {hit["split"] for hit in hits} == {"train"}


def test_without_train_only_other_splits_are_reachable(unified: pd.DataFrame) -> None:
    """The demo is allowed to search everything, so the guard must really be a flag."""
    test_row = unified[unified["split"] == "test"].iloc[0]
    hits = retrieve.similar(test_row["description"], k=5)
    assert any(hit["split"] != "train" for hit in hits)


def test_exclude_id_drops_the_query_ticket(unified: pd.DataFrame) -> None:
    row = unified[unified["incident_id"] == "TRN-FICO-001"].iloc[0]
    with_self = retrieve.similar(row["description"], k=5)
    assert with_self[0]["id"] == "TRN-FICO-001"

    without_self = retrieve.similar(row["description"], k=5, exclude_id="TRN-FICO-001")
    assert len(without_self) == 5
    assert "TRN-FICO-001" not in {hit["id"] for hit in without_self}


def test_the_eval_guard_combination() -> None:
    """train_only plus exclude_id, exactly as eval_retrieval calls it."""
    hits = retrieve.similar(
        "Posting period not open for account type S",
        k=5,
        train_only=True,
        exclude_id="TRN-FICO-001",
    )
    assert len(hits) == 5
    assert all(hit["split"] == "train" for hit in hits)
    assert "TRN-FICO-001" not in {hit["id"] for hit in hits}


def test_similar_handles_degenerate_input() -> None:
    assert retrieve.similar("", k=5) == []
    assert retrieve.similar("   ", k=5) == []
    assert retrieve.similar("posting period", k=0) == []


# ------------------------------------------------------------------------- incidents


def test_incidents_page_respects_page_size(client: TestClient) -> None:
    response = client.get("/api/incidents", params={"page_size": 7})
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1800
    assert body["page"] == 1
    assert body["page_size"] == 7
    assert len(body["items"]) == 7


def test_incidents_pages_do_not_overlap(client: TestClient) -> None:
    first = client.get("/api/incidents", params={"page": 1, "page_size": 10}).json()
    second = client.get("/api/incidents", params={"page": 2, "page_size": 10}).json()
    assert {item["id"] for item in first["items"]}.isdisjoint(
        {item["id"] for item in second["items"]}
    )


def test_incidents_page_size_is_capped(client: TestClient) -> None:
    response = client.get("/api/incidents", params={"page_size": 500})
    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)
    assert retrieve.list_incidents(page_size=500)["page_size"] == MAX_PAGE_SIZE


def test_incidents_filters(client: TestClient, unified: pd.DataFrame) -> None:
    expected = int((unified["module"] == "FICO").sum())
    body = client.get("/api/incidents", params={"module": "FICO", "page_size": 100}).json()
    assert body["total"] == expected
    assert {item["module"] for item in body["items"]} == {"FICO"}

    syn = client.get("/api/incidents", params={"source": "SYN-300", "page_size": 5}).json()
    assert syn["total"] == 300
    assert {item["source"] for item in syn["items"]} == {"SYN-300"}

    combined = client.get(
        "/api/incidents", params={"module": "FICO", "split": "test", "page_size": 100}
    ).json()
    assert combined["total"] == int(
        ((unified["module"] == "FICO") & (unified["split"] == "test")).sum()
    )


def test_incidents_search_is_a_case_insensitive_substring(
    client: TestClient, unified: pd.DataFrame
) -> None:
    body = client.get("/api/incidents", params={"q": "POSTING PERIOD", "page_size": 20}).json()
    assert body["total"] > 0
    # The search covers description *and* resolution, and a list item carries only the
    # description, so the match is verified against the source row.
    rows = unified.set_index("incident_id")
    for item in body["items"]:
        row = rows.loc[item["id"]]
        haystack = f"{item['id']} {item['description']} {row['resolution']}".lower()
        assert "posting period" in haystack

    # Upper and lower case must return the same page.
    lowered = client.get("/api/incidents", params={"q": "posting period", "page_size": 20}).json()
    assert lowered["total"] == body["total"]

    by_id = client.get("/api/incidents", params={"q": "trn-fico-00"}).json()
    assert by_id["total"] >= 9
    assert all("TRN-FICO-00" in item["id"] for item in by_id["items"])


def test_incidents_filter_rejects_an_unknown_column() -> None:
    with pytest.raises(ValueError, match="cannot filter on"):
        retrieve.list_incidents(filters={"priority": "P1 - High"})


def test_incidents_sort_orders_both_ways(client: TestClient) -> None:
    """Sorting is by the response field name, in either direction."""
    ascending = client.get(
        "/api/incidents", params={"sort": "turnaround_hours", "page_size": 20}
    ).json()
    hours = [item["turnaround_hours"] for item in ascending["items"]]
    assert hours == sorted(hours)

    descending = client.get(
        "/api/incidents",
        params={"sort": "turnaround_hours", "order": "desc", "page_size": 20},
    ).json()
    assert [item["turnaround_hours"] for item in descending["items"]] == sorted(
        (item["turnaround_hours"] for item in descending["items"]), reverse=True
    )

    by_id = client.get("/api/incidents", params={"sort": "id", "page_size": 5}).json()
    ids = [item["id"] for item in by_id["items"]]
    assert ids == sorted(ids)


def test_incidents_sort_is_stable_and_pages_without_overlap(client: TestClient) -> None:
    """A column with few distinct values must still page deterministically."""
    params = {"sort": "module", "page_size": 50}
    first = client.get("/api/incidents", params={**params, "page": 1}).json()
    second = client.get("/api/incidents", params={**params, "page": 2}).json()
    assert first["total"] == second["total"] == 1800
    assert not {item["id"] for item in first["items"]} & {
        item["id"] for item in second["items"]
    }
    # Stable: re-requesting the same page returns the same rows in the same order.
    again = client.get("/api/incidents", params={**params, "page": 2}).json()
    assert [item["id"] for item in again["items"]] == [
        item["id"] for item in second["items"]
    ]


def test_incidents_sort_combines_with_filters_and_search(client: TestClient) -> None:
    body = client.get(
        "/api/incidents",
        params={
            "module": "FICO",
            "q": "posting period",
            "sort": "turnaround_hours",
            "order": "desc",
            "page_size": 50,
        },
    ).json()
    assert body["items"], "the filtered, searched, sorted page should not be empty"
    assert {item["module"] for item in body["items"]} == {"FICO"}
    hours = [item["turnaround_hours"] for item in body["items"]]
    assert hours == sorted(hours, reverse=True)


def test_incidents_sort_rejects_an_unknown_column(client: TestClient) -> None:
    """An unsortable column is a client error, from the function and over HTTP."""
    with pytest.raises(ValueError, match="cannot sort on"):
        retrieve.list_incidents(sort="description")
    assert client.get("/api/incidents", params={"sort": "description"}).status_code == 422


def test_facets_endpoint_serves_the_filter_options(client: TestClient) -> None:
    response = client.get("/api/facets")
    assert response.status_code == 200
    body = response.json()
    assert body == retrieve.facet_values()
    assert len(body["module"]) == 15
    assert body["tier"] == ["L2", "L3"]
    assert "Own module team" in body["destination"]


def test_incident_detail(client: TestClient) -> None:
    response = client.get("/api/incidents/SYN-SOL-01-001")
    assert response.status_code == 200
    body = response.json()
    assert body["id"] == "SYN-SOL-01-001"
    assert body["module"] == "FICO"
    assert body["message_code"] == "F5 201"
    assert body["sop_id"] == "SOP-FICO-01"
    assert body["is_synthetic"] is True
    assert "Synthetic SolMan ticket." not in body["description"]

    trn = client.get("/api/incidents/TRN-FICO-001").json()
    assert trn["solution_summary"]
    assert trn["message_code"] == ""


def test_unknown_incident_is_a_clear_404(client: TestClient) -> None:
    response = client.get("/api/incidents/NOPE-1")
    assert response.status_code == 404
    detail = response.json()["detail"]
    assert isinstance(detail, str)
    assert "NOPE-1" in detail


# ------------------------------------------------------------------------------ sops


def test_sops_endpoint_lists_the_whole_catalog(client: TestClient) -> None:
    """All 90 SOPs, ordered by id, with module and title and no steps."""
    response = client.get("/api/sops")
    assert response.status_code == 200
    body = response.json()
    assert len(body) == 90
    assert [row["sop_id"] for row in body] == sorted(row["sop_id"] for row in body)
    assert set(body[0]) == {"sop_id", "module", "title"}
    assert len({row["module"] for row in body}) == 15
    assert all(row["title"] for row in body)
    fico = next(row for row in body if row["sop_id"] == "SOP-FICO-01")
    assert fico["module"] == "FICO"


def test_sop_detail(client: TestClient) -> None:
    response = client.get("/api/sops/SOP-FICO-01")
    assert response.status_code == 200
    body = response.json()
    assert body["sop_id"] == "SOP-FICO-01"
    assert body["module"] == "FICO"
    assert [step["n"] for step in body["steps"]] == [1, 2, 3, 4, 5, 6]
    assert body["steps"][0]["tx"] == "OB52"
    assert "SME validation required" in body["status"]
    assert body["reference_status"]


def test_unknown_sop_is_a_clear_404(client: TestClient) -> None:
    response = client.get("/api/sops/SOP-NOPE-99")
    assert response.status_code == 404
    assert "SOP-NOPE-99" in response.json()["detail"]


def test_search_sops_returns_k_sorted(unified: pd.DataFrame) -> None:
    sops = retrieve.search_sops("opening and closing GL posting periods", k=3)
    assert len(sops) == 3
    assert [sop["score"] for sop in sops] == sorted(
        (sop["score"] for sop in sops), reverse=True
    )
    assert all(len(sop["steps"]) == 6 for sop in sops)

    fico = retrieve.search_sops("period close", k=3, module="FICO")
    assert {sop["module"] for sop in fico} == {"FICO"}
    assert retrieve.search_sops("", k=3) == []


# ---------------------------------------------------------------------------- facets


def test_facet_values_cover_the_filterable_columns() -> None:
    facets = retrieve.facet_values()
    assert len(facets["module"]) == 15
    assert facets["source"] == ["SYN-300", "TRN-1500"]
    assert facets["split"] == ["test", "train", "validation"]
    assert facets["tier"] == ["L2", "L3"]
    assert len(facets["support_team"]) == 37 + 15  # 37 TRN teams plus 15 SYN L2 teams


def test_metrics_reads_canonical_report(client: TestClient) -> None:
    """Dashboard data must come from the shared evaluation metrics file."""
    from eval.common import read_metrics

    response = client.get('/api/metrics')
    assert response.status_code == 200
    assert response.json() == read_metrics()


# --------------------------------------------------------------------------- warm-up


def test_warm_up_is_off_unless_asked_for(monkeypatch: pytest.MonkeyPatch) -> None:
    """It is a demo convenience: the dev server and the test suite stay lazy."""
    from app.config import Settings

    monkeypatch.delenv("WARM_UP", raising=False)
    monkeypatch.delenv("DEMO", raising=False)
    assert Settings().warm_up is False
    monkeypatch.setenv("DEMO", "1")
    assert Settings().warm_up is True
    monkeypatch.setenv("WARM_UP", "0")
    assert Settings().warm_up is False


def test_warm_up_reports_each_stage_and_never_raises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A warm-up that could break startup would be worse than a cold first answer."""
    from app import llm, main

    calls: list[str] = []

    class Stub:
        def chat(self, messages: object, **kwargs: object) -> str:
            calls.append(str(kwargs.get("use_cache")))
            return "OK"

    monkeypatch.setattr(llm, "get_llm", lambda: Stub())
    timings = main.warm_up_blocking()
    assert set(timings) == {"incidents", "embed_model", "routing", "llm"}
    assert all(value >= 0 for value in timings.values())
    # The cache is bypassed on purpose: a cache hit would answer without ever reaching
    # Ollama, so the model would not become resident.
    assert calls == ["False"]

    def unreachable() -> None:
        raise RuntimeError("Ollama is not reachable")

    monkeypatch.setattr(llm, "get_llm", unreachable)
    degraded = main.warm_up_blocking()
    assert "llm" not in degraded and "routing" in degraded


def test_warm_up_loads_the_encoder_rather_than_encoding_a_cached_string(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Every text the warm-up could encode is already SHA-1 cached on disk.

    Encoding one would hit that cache and never construct the SentenceTransformer,
    leaving the most expensive lazy singleton for the first real request -- which is
    what the first version of this did, returning in 0.287 s with MiniLM still cold.
    """
    from app import embed, llm, main

    loaded: list[str] = []
    monkeypatch.setattr(embed, "get_model", lambda: loaded.append("model"))
    monkeypatch.setattr(llm, "get_llm", lambda: None)
    main.warm_up_blocking()
    assert loaded == ["model"]
