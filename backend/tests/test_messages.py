"""Tests for SAP message detection, the catalog entry shape and the two endpoints.

The detection regex is the part most likely to go wrong quietly: several catalog codes
are bare digit pairs ("00 003", "06 403"), so a regex that is one word boundary short
would fire on company codes and document numbers all over the TRN corpus. Several tests
here exist only to pin that down.
"""

from __future__ import annotations

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app import retrieve
from app.main import app


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(app)


# -------------------------------------------------------------------------- find_codes


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Users cannot post: message F5 201 posting period not open.", ["F5 201"]),
        ("the log shows f5201 again", ["F5 201"]),
        ("job cancelled with F5  201 after the period change", ["F5 201"]),
        ("Short dump TIME_OUT in the nightly load", ["TIME_OUT"]),
        ("time_out raised during the extract", ["TIME_OUT"]),
        ("lock entries left behind, see SM12 and SM13", ["SM12", "SM13"]),
        ("transport TK 248 is stuck in the import queue", ["TK 248"]),
        ("authorisation check failed, user ran SU53", ["SU53"]),
        ("provisioning failed with PROV 101 in IDM", ["PROV 101"]),
    ],
)
def test_find_codes_finds_the_code_however_it_is_written(
    text: str, expected: list[str]
) -> None:
    assert [entry["code"] for entry in retrieve.find_codes(text)] == expected


def test_find_codes_returns_nothing_on_a_trn_description() -> None:
    """No TRN ticket quotes a catalog code, so the right answer is an empty list."""
    incident = retrieve.get_incident("TRN-FICO-001")
    assert incident is not None
    assert retrieve.find_codes(incident["description"]) == []


def test_find_codes_is_clean_across_the_whole_trn_corpus() -> None:
    """A single false positive here would poison every TRN resolution prompt."""
    rows = retrieve.frame()
    trn = rows[rows["source"] == "TRN-1500"]
    offenders = {
        str(row["incident_id"]): [entry["code"] for entry in found]
        for row in trn.to_dict(orient="records")
        if (found := retrieve.find_codes(str(row["display_text"])))
    }
    assert offenders == {}


def test_find_codes_does_not_fire_inside_a_longer_identifier() -> None:
    """'00 003' must not match a document number, and 'SM12' not 'SM123'."""
    assert retrieve.find_codes("document 4100003 was posted") == []
    assert retrieve.find_codes("ran report ZSM12_CHECK") == []
    assert retrieve.find_codes("object SAPSQL_ARRAY_INSERT_DUPRECX") == []
    assert [e["code"] for e in retrieve.find_codes("check 00 003 on the user")] == ["00 003"]


def test_find_codes_de_duplicates_and_keeps_order_of_appearance() -> None:
    text = "first TK 248, then SU53, then TK248 again"
    assert [entry["code"] for entry in retrieve.find_codes(text)] == ["TK 248", "SU53"]


def test_find_codes_of_empty_text_is_empty() -> None:
    assert retrieve.find_codes("") == []


def test_every_syn_test_ticket_has_its_own_code_detected() -> None:
    """The detection half of the messages KPI, pinned as a test."""
    rows = retrieve.frame()
    syn_test = rows[(rows["source"] == "SYN-300") & (rows["split"] == "test")]
    assert len(syn_test) == 45
    for row in syn_test.to_dict(orient="records"):
        codes = {
            retrieve.normalise_code(entry["code"])
            for entry in retrieve.find_codes(str(row["display_text"]))
        }
        assert retrieve.normalise_code(row["message_code"]) in codes, row["incident_id"]


# ------------------------------------------------------------------------- the catalog


def test_the_catalog_holds_all_ninety_codes(message_catalog: pd.DataFrame) -> None:
    known = retrieve.catalog()
    assert len(known.entries) == 90
    for code in message_catalog["Provided_Code"]:
        assert known.get(code) is not None, code


def test_message_entry_accepts_any_spelling_of_the_code() -> None:
    canonical = retrieve.message_entry("F5 201")
    assert canonical is not None
    for spelling in ("f5201", "F5  201", " f5 201 ", "F5201"):
        assert retrieve.message_entry(spelling) == canonical


def test_message_entry_is_unknown_for_a_code_outside_the_catalog() -> None:
    assert retrieve.message_entry("ZZ 999") is None
    assert retrieve.message_entry("") is None


def test_a_message_entry_carries_everything_the_ui_needs() -> None:
    entry = retrieve.message_entry("F5 201")
    assert entry is not None
    assert entry["code"] == "F5 201"
    assert entry["text"] == "Posting period not open"
    assert entry["module"] == "FICO"
    assert entry["issue_category"] == "GL period controls"
    assert entry["unverified"] is True
    assert entry["kind_note"] == "", "an ordinary message key needs no warning"
    assert entry["linked_sop"]["sop_id"].startswith("SOP-FICO-")
    assert entry["linked_sop"]["title"]
    assert 0.0 < entry["linked_sop"]["score"] <= 1.0
    assert entry["incident_count"] >= 1
    assert 1 <= len(entry["example_incidents"]) <= retrieve.MAX_EXAMPLE_INCIDENTS
    assert entry["match_score"] == 1.0
    assert entry["possible_match"] is False


def test_every_entry_is_flagged_unverified() -> None:
    """All 90 codes were constructed for this demo. The UI must never imply otherwise."""
    assert all(entry["unverified"] for entry in retrieve.catalog().entries.values())


@pytest.mark.parametrize(
    ("code", "fragment"),
    [
        ("TIME_OUT", "ST22"),
        ("SAPSQL_ARRAY_INSERT_DUPREC", "Dump name"),
        ("SU53", "Transaction code"),
        ("SM12", "not a T100"),
        ("IDM 204", "IDM"),
    ],
)
def test_a_non_message_identifier_says_what_it_really_is(code: str, fragment: str) -> None:
    entry = retrieve.message_entry(code)
    assert entry is not None
    assert fragment in entry["kind_note"], entry["kind_note"]


def test_exactly_seventeen_entries_are_not_message_keys() -> None:
    """8 dumps, 6 IDM codes and 3 transaction markers, per the source catalog."""
    entries = retrieve.catalog().entries.values()
    noted = [entry for entry in entries if entry["kind_note"]]
    assert len(noted) == 17
    assert all(entry["identifier_kind"] != retrieve.STANDARD_KIND for entry in noted)


def test_every_message_links_to_a_sop_in_its_own_module() -> None:
    for entry in retrieve.catalog().entries.values():
        sop = retrieve.get_sop(entry["linked_sop"]["sop_id"])
        assert sop is not None, entry["code"]
        assert sop["module"] == entry["module"], entry["code"]


def test_incident_counts_agree_with_the_unified_file() -> None:
    rows = retrieve.frame()
    normalised = rows["message_code"].map(retrieve.normalise_code)
    for entry in retrieve.catalog().entries.values():
        expected = int((normalised == retrieve.normalise_code(entry["code"])).sum())
        assert entry["incident_count"] == expected, entry["code"]
        for incident_id in entry["example_incidents"]:
            assert retrieve.get_incident(incident_id) is not None


def test_a_returned_entry_cannot_mutate_the_catalog() -> None:
    """Entries are handed out as copies; a caller editing one must not poison the rest."""
    entry = retrieve.message_entry("F5 201")
    assert entry is not None
    entry["text"] = "tampered"
    entry["linked_sop"]["sop_id"] = "SOP-NOPE-99"
    fresh = retrieve.message_entry("F5 201")
    assert fresh is not None
    assert fresh["text"] == "Posting period not open"
    assert fresh["linked_sop"]["sop_id"].startswith("SOP-FICO-")


# ------------------------------------------------------------------------------ fuzzy


def test_fuzzy_message_answers_a_close_paraphrase() -> None:
    entry = retrieve.fuzzy_message("posting period not open")
    assert entry is not None
    assert entry["code"] == "F5 201"
    assert entry["possible_match"] is True
    assert entry["match_score"] >= 0.60


def test_fuzzy_message_stays_silent_on_unrelated_text() -> None:
    assert retrieve.fuzzy_message("I need to reset my password") is None
    assert retrieve.fuzzy_message("") is None


def test_detect_messages_prefers_an_exact_code_over_a_guess() -> None:
    result = retrieve.detect_messages("posting period not open, message F5 201")
    assert [entry["code"] for entry in result["found"]] == ["F5 201"]
    assert result["possible_match"] is None


def test_detect_messages_falls_back_to_a_guess_when_no_code_is_quoted() -> None:
    result = retrieve.detect_messages("posting period not open")
    assert result["found"] == []
    assert result["possible_match"] is not None
    assert result["possible_match"]["possible_match"] is True


# -------------------------------------------------------------------------- endpoints


def test_get_message_returns_one_entry(client: TestClient) -> None:
    response = client.get("/api/message/F5%20201")
    assert response.status_code == 200
    body = response.json()
    assert body["code"] == "F5 201"
    assert body["unverified"] is True
    assert body["linked_sop"]["sop_id"].startswith("SOP-FICO-")


def test_get_message_accepts_a_code_written_without_the_space(client: TestClient) -> None:
    assert client.get("/api/message/f5201").json() == client.get("/api/message/F5%20201").json()


def test_get_message_404s_on_an_unknown_code(client: TestClient) -> None:
    response = client.get("/api/message/ZZ%20999")
    assert response.status_code == 404
    assert "90 codes" in response.json()["detail"]


def test_detect_endpoint_returns_found_codes_in_order(client: TestClient) -> None:
    response = client.post(
        "/api/message/detect",
        json={"text": "transport TK 248 stuck; also SU53 shows a missing object"},
    )
    assert response.status_code == 200
    body = response.json()
    assert [entry["code"] for entry in body["found"]] == ["TK 248", "SU53"]
    assert body["possible_match"] is None


def test_detect_endpoint_returns_a_possible_match_when_nothing_is_quoted(
    client: TestClient,
) -> None:
    response = client.post("/api/message/detect", json={"text": "posting period not open"})
    body = response.json()
    assert body["found"] == []
    assert body["possible_match"]["code"] == "F5 201"
    assert body["possible_match"]["possible_match"] is True


def test_detect_endpoint_rejects_an_empty_body(client: TestClient) -> None:
    assert client.post("/api/message/detect", json={"text": ""}).status_code == 422
    assert client.post("/api/message/detect", json={}).status_code == 422
    assert (
        client.post("/api/message/detect", json={"text": "x", "k": 3}).status_code == 422
    ), "unknown fields must fail loudly"
