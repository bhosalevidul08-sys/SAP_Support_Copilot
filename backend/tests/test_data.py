"""The data layer's shape. Everything downstream assumes these facts hold."""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

from app.config import Settings

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import build_unified  # noqa: E402

EXPECTED_MODULES = {
    "ABAP",
    "BW",
    "Basis",
    "CS",
    "FICO",
    "HCM",
    "IDM",
    "MM",
    "PLM",
    "PP",
    "PS",
    "QM",
    "SD",
    "UAM",
    "WM",
}

EXPECTED_SPLITS = {
    ("TRN-1500", "train"): 1200,
    ("TRN-1500", "validation"): 150,
    ("TRN-1500", "test"): 150,
    ("SYN-300", "train"): 210,
    ("SYN-300", "validation"): 45,
    ("SYN-300", "test"): 45,
}

EXPECTED_DESTINATIONS = {"Own module team", *build_unified.SHARED_TEAMS}


def test_unified_row_count(unified: pd.DataFrame) -> None:
    assert len(unified) == 1800
    assert unified["source"].value_counts().to_dict() == {"TRN-1500": 1500, "SYN-300": 300}


def test_unified_column_order(unified: pd.DataFrame) -> None:
    assert list(unified.columns) == build_unified.COLUMNS


def test_unified_split_counts(unified: pd.DataFrame) -> None:
    counts = unified.groupby(["source", "split"]).size().to_dict()
    assert counts == EXPECTED_SPLITS


def test_unified_modules(unified: pd.DataFrame) -> None:
    assert set(unified["module"]) == EXPECTED_MODULES
    assert len(EXPECTED_MODULES) == 15


def test_unified_required_fields_are_never_empty(unified: pd.DataFrame) -> None:
    for column in ("incident_id", "module", "tier", "support_team", "destination", "description"):
        values = unified[column]
        assert values.notna().all(), f"{column} has nulls"
        assert (values.astype(str).str.strip() != "").all(), f"{column} has blanks"


def test_unified_ids_are_unique(unified: pd.DataFrame) -> None:
    assert unified["incident_id"].is_unique


def test_unified_tiers_and_destinations(unified: pd.DataFrame) -> None:
    assert set(unified["tier"]) == {"L2", "L3"}
    assert set(unified["destination"]) == EXPECTED_DESTINATIONS
    # SYN tickets are all L2 and never handed to a shared team.
    syn = unified[unified["source"] == "SYN-300"]
    assert set(syn["tier"]) == {"L2"}
    assert set(syn["destination"]) == {"Own module team"}


def test_module_destination_tier_maps_to_one_trn_team(unified: pd.DataFrame) -> None:
    """Exact-team scoring relies on this key being unique within TRN."""
    trn = unified[unified["source"] == "TRN-1500"]
    teams_per_key = trn.groupby(["module", "destination", "tier"])["support_team"].nunique()
    assert teams_per_key.max() == 1


def test_turnaround_hours_use_eight_hour_business_days(unified: pd.DataFrame) -> None:
    trn = unified[unified["source"] == "TRN-1500"]
    days = trn[trn["turnaround_original"].str.contains("business day")]
    assert not days.empty
    expected = days["turnaround_original"].str.extract(r"^(\d+)")[0].astype(float) * 8
    assert (days["turnaround_hours"].to_numpy() == expected.to_numpy()).all()
    assert (unified["turnaround_hours"] > 0).all()


def test_message_codes_only_appear_in_syn_rows(unified: pd.DataFrame) -> None:
    trn = unified[unified["source"] == "TRN-1500"]
    syn = unified[unified["source"] == "SYN-300"]
    assert trn["message_code"].isna().all()
    assert syn["message_code"].notna().all()


def test_sop_steps_are_ninety_sops_of_six_steps(sop_steps: pd.DataFrame) -> None:
    assert len(sop_steps) == 540
    assert sop_steps["SOP_ID"].nunique() == 90
    for sop_id, group in sop_steps.groupby("SOP_ID"):
        assert sorted(group["Step_Number"]) == [1, 2, 3, 4, 5, 6], sop_id
        assert group["SOP_Title"].nunique() == 1, sop_id
        assert (group["Procedure_Step"].astype(str).str.strip() != "").all(), sop_id


def test_message_catalog_has_ninety_unique_codes(message_catalog: pd.DataFrame) -> None:
    assert len(message_catalog) == 90
    assert message_catalog["Provided_Code"].nunique() == 90
    assert message_catalog["Message_Seed_ID"].nunique() == 90
    # One module per code, so a code never needs disambiguating.
    assert (message_catalog.groupby("Provided_Code")["Module"].nunique() == 1).all()


def test_sop_catalog_matches_the_step_file(
    sop_catalog: pd.DataFrame, sop_steps: pd.DataFrame
) -> None:
    assert len(sop_catalog) == 90
    assert set(sop_catalog["SOP_ID"]) == set(sop_steps["SOP_ID"])


def test_chatbot_test_set_is_intact(settings: Settings) -> None:
    """The held-out set must stay exactly as supplied: 30 grounded + 3 declines."""
    questions = pd.read_csv(settings.chatbot_test_csv, encoding="utf-8-sig")
    assert len(questions) == 33
    assert questions["question_id"].is_unique
    declines = questions["question_type"].isin({"out_of_scope", "unsafe"}).sum()
    assert declines == 3


@pytest.mark.slow
def test_build_unified_reproduces_the_committed_file(tmp_path: Path) -> None:
    """The script must rebuild ``unified_incidents_1800.csv`` byte-for-byte."""
    rebuilt = build_unified.build()
    assert build_unified.verify(rebuilt, build_unified.DEFAULT_OUT) == []

    target = tmp_path / "unified.csv"
    build_unified.write_csv(rebuilt, target)
    assert target.read_bytes() == build_unified.DEFAULT_OUT.read_bytes()


def test_turnaround_parsing_rules() -> None:
    assert build_unified.parse_turnaround_hours("3 hours") == 3
    assert build_unified.parse_turnaround_hours("1 business day") == 8
    assert build_unified.parse_turnaround_hours("5 business days") == 40
    with pytest.raises(ValueError):
        build_unified.parse_turnaround_hours("sometime next week")


def test_team_name_parsing_rules() -> None:
    assert build_unified.tier_from_team("SAP FICO Centre of Excellence - X (L3)") == "L3"
    assert build_unified.destination_from_team("SAP FICO Application Support - X (L2)") == (
        "Own module team"
    )
    assert build_unified.destination_from_team("SAP Solution Architecture Board (L3)") == (
        "SAP Solution Architecture Board"
    )
    with pytest.raises(ValueError):
        build_unified.tier_from_team("SAP FICO Application Support")
