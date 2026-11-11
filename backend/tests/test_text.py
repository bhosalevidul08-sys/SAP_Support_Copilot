"""Text cleaning and PII masking.

Two things matter here. The SYN boilerplate must be gone, or all 300 synthetic tickets
retrieve each other on their shared wrapper sentences. And masking must not touch SAP
identifiers -- a copilot that redacts ``F5 201`` as a phone number is useless.
"""

from __future__ import annotations

import pandas as pd
import pytest

from app.text import SYN_PREFIX, SYN_SUFFIX, clean_text, incident_text, mask_pii


def test_syn_boilerplate_is_removed_from_every_synthetic_description(
    unified: pd.DataFrame,
) -> None:
    syn = unified[unified["source"] == "SYN-300"]
    assert len(syn) == 300
    # The raw data really does carry the wrapper on all 300 rows ...
    assert syn["description"].str.startswith(SYN_PREFIX).all()
    assert syn["description"].str.endswith(SYN_SUFFIX).all()
    # ... and clean_text really does remove it from all 300.
    cleaned = syn["description"].map(clean_text)
    assert not cleaned.str.contains(SYN_PREFIX, regex=False).any()
    assert not cleaned.str.contains(SYN_SUFFIX, regex=False).any()
    assert (cleaned.str.len() > 0).all()


def test_clean_text_collapses_whitespace_and_handles_blanks() -> None:
    assert clean_text("  a   b\n\tc  ") == "a b c"
    assert clean_text(None) == ""
    assert clean_text(float("nan")) == ""
    assert clean_text(f"{SYN_PREFIX} Body here. {SYN_SUFFIX}") == "Body here."


def test_mask_pii_masks_an_email() -> None:
    masked, count = mask_pii("Please email jane.doe@example.com about the dump.")
    assert count == 1
    assert "jane.doe@example.com" not in masked
    assert "[EMAIL]" in masked


@pytest.mark.parametrize(
    "phone",
    ["+358 40 123 4567", "0401234567", "040-123-4567", "+44 20 7946 0958"],
)
def test_mask_pii_masks_a_phone_number(phone: str) -> None:
    masked, count = mask_pii(f"Caller left {phone} as a callback.")
    assert count == 1
    assert "[PHONE]" in masked


@pytest.mark.parametrize("identifier", ["F5 201", "SU53", "4100"])
def test_mask_pii_leaves_sap_identifiers_alone(identifier: str) -> None:
    text = f"Message {identifier} was raised during the posting run."
    masked, count = mask_pii(text)
    assert count == 0
    assert masked == text


def test_mask_pii_leaves_other_sap_identifiers_alone() -> None:
    text = (
        "Transport DEVK900123 moved to QAS; company code 4100, period 001 2026, "
        "transaction F-28 and message F5 102 were all involved. SU53 showed S_TCODE."
    )
    masked, count = mask_pii(text)
    assert count == 0
    assert masked == text


def test_mask_pii_masks_an_explicitly_named_user_id() -> None:
    masked, count = mask_pii("The user ID JSMITH is locked; userid a.koski is fine.")
    assert count == 2
    assert "JSMITH" not in masked
    assert "a.koski" not in masked
    assert masked.count("[USER]") == 2


def test_real_corpus_needs_no_masking(unified: pd.DataFrame) -> None:
    """All data is synthetic and carries no contact details; record that as a fact."""
    total = sum(mask_pii(incident_text(row))[1] for row in unified.to_dict(orient="records"))
    assert total == 0


def test_incident_text_prefers_the_short_description_when_present() -> None:
    row = {
        "short_description": "GL period controls: Posting period not open",
        "description": f"{SYN_PREFIX} The close failed. {SYN_SUFFIX}",
    }
    assert incident_text(row) == "GL period controls: Posting period not open. The close failed."


def test_incident_text_falls_back_to_the_description() -> None:
    assert incident_text({"short_description": None, "description": " A   TRN ticket. "}) == (
        "A TRN ticket."
    )
    assert incident_text({"description": "Only a description."}) == "Only a description."


def test_incident_text_matches_the_source_split(unified: pd.DataFrame) -> None:
    """TRN rows have no short description; SYN rows always do."""
    trn = unified[unified["source"] == "TRN-1500"]
    syn = unified[unified["source"] == "SYN-300"]
    assert trn["short_description"].isna().all()
    assert syn["short_description"].notna().all()
    first_syn = syn.iloc[0].to_dict()
    assert incident_text(first_syn).startswith(clean_text(first_syn["short_description"]))
