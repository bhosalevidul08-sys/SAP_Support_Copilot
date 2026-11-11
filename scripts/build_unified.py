"""Build ``data/unified_incidents_1800.csv`` from the raw source files.

The unified file merges two very different sources into one flat schema:

* **TRN-1500** -- ``SAP_Incident_and_CR_Training_Dataset.xlsx`` (sheet ``All Records``).
  Free-text incidents with a resolution and a turnaround string. Module names carry an
  ``SAP `` prefix and team names an ``(L2)``/``(L3)`` suffix, both of which are split
  out into their own columns. The 80/10/10 split is generated here, stratified on
  ``module|tier`` with ``random_state=42``.
* **SYN-300** -- ``SAP_SolMan_Labeled_Incidents_300.csv``. Fully labelled synthetic
  SolMan tickets that already carry their own ``Dataset_Split`` (assigned by message
  seed, so test scenarios and message codes never appear in training). All L2, all
  routed to their own module team.

Both sources are synthetic, so ``is_synthetic`` is ``True`` for all 1,800 rows.

Usage::

    python scripts/build_unified.py                            # write the canonical file
    python scripts/build_unified.py --out tmp/u.csv            # write elsewhere
    python scripts/build_unified.py --out tmp/u.csv --verify   # ... and diff against canonical
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import pandas as pd
from sklearn.model_selection import train_test_split

REPO_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = REPO_ROOT / "data" / "raw"
DEFAULT_OUT = REPO_ROOT / "data" / "unified_incidents_1800.csv"

TRN_XLSX = RAW_DIR / "SAP_Incident_and_CR_Training_Dataset.xlsx"
TRN_SHEET = "All Records"
SYN_CSV = RAW_DIR / "SAP_SolMan_Labeled_Incidents_300.csv"

#: Teams that take work from every module. A TRN ticket handled by one of these is a
#: cross-module handover; anything else stays with the module's own L2/L3 team.
SHARED_TEAMS = (
    "SAP ABAP Development",
    "SAP BW and Analytics Support",
    "SAP Basis and Technical Operations",
    "SAP Integration and Interfaces - PI/PO",
    "SAP Master Data Management Team",
    "SAP Security and Authorisations - UAM",
    "SAP Solution Architecture Board",
)

OWN_MODULE_TEAM = "Own module team"

#: One business day of effort, in hours.
HOURS_PER_BUSINESS_DAY = 8

#: Prefix stamped on every SYN root cause; the hedge belongs in the UI, not the data.
SYN_CAUSE_PREFIX = "Candidate cause (unverified): "

#: Final column order of the unified file.
COLUMNS = [
    "source",
    "incident_id",
    "split",
    "module",
    "destination",
    "tier",
    "support_team",
    "short_description",
    "description",
    "issue_category",
    "root_cause_category",
    "priority",
    "message_code",
    "message_text",
    "sop_id",
    "sop_title",
    "likely_root_cause",
    "resolution",
    "solution_summary",
    "turnaround_original",
    "turnaround_hours",
    "is_synthetic",
]

_TEAM_SUFFIX_RE = re.compile(r"\s*\((L[23])\)\s*$")
_TURNAROUND_RE = re.compile(
    r"^\s*([0-9]+(?:\.[0-9]+)?)\s+(hour|business day)s?\s*$", re.IGNORECASE
)


def tier_from_team(team: str) -> str:
    """Return ``L2`` or ``L3`` from a TRN support-team name's suffix."""
    match = _TEAM_SUFFIX_RE.search(team)
    if match is None:
        raise ValueError(f"support team has no (L2)/(L3) suffix: {team!r}")
    return match.group(1)


def team_base_name(team: str) -> str:
    """Return a TRN support-team name with its ``(L2)``/``(L3)`` suffix removed."""
    return _TEAM_SUFFIX_RE.sub("", team).strip()


def destination_from_team(team: str) -> str:
    """Map a TRN support team to a routing destination.

    One of the seven shared teams, or ``Own module team`` when the ticket stays
    inside the module that owns it.
    """
    base = team_base_name(team)
    return base if base in SHARED_TEAMS else OWN_MODULE_TEAM


def parse_turnaround_hours(value: str) -> float:
    """Convert a TRN turnaround string to hours (1 business day = 8 hours)."""
    match = _TURNAROUND_RE.match(str(value))
    if match is None:
        raise ValueError(f"unrecognised turnaround time: {value!r}")
    amount = float(match.group(1))
    if match.group(2).lower() == "business day":
        return amount * HOURS_PER_BUSINESS_DAY
    return amount


def assign_splits(strata: pd.Series, random_state: int = 42) -> pd.Series:
    """Assign train/validation/test labels 80/10/10, stratified on ``strata``.

    Two ``train_test_split`` calls: 80/20, then the held-out 20% halved. Returns a
    Series of labels aligned to ``strata.index``.
    """
    positions = list(range(len(strata)))
    _, holdout = train_test_split(
        positions, test_size=0.2, random_state=random_state, stratify=strata
    )
    _, test = train_test_split(
        holdout,
        test_size=0.5,
        random_state=random_state,
        stratify=strata.iloc[holdout],
    )
    labels = pd.Series("train", index=strata.index, dtype="object")
    labels.iloc[holdout] = "validation"
    labels.iloc[test] = "test"
    return labels


def load_trn() -> pd.DataFrame:
    """Load and normalise the 1,500 TRN incidents."""
    raw = pd.read_excel(TRN_XLSX, sheet_name=TRN_SHEET)
    out = pd.DataFrame(index=raw.index)
    out["source"] = "TRN-1500"
    out["incident_id"] = raw["Incident Number"].astype(str).str.strip()
    out["module"] = raw["Module"].astype(str).str.removeprefix("SAP ").str.strip()
    out["support_team"] = raw["Support Team"].astype(str).str.strip()
    out["tier"] = out["support_team"].map(tier_from_team)
    out["destination"] = out["support_team"].map(destination_from_team)
    out["short_description"] = pd.NA
    out["description"] = raw["Description"].astype(str).str.strip()
    out["issue_category"] = pd.NA
    out["root_cause_category"] = pd.NA
    out["priority"] = pd.NA
    out["message_code"] = pd.NA
    out["message_text"] = pd.NA
    out["sop_id"] = pd.NA
    out["sop_title"] = pd.NA
    out["likely_root_cause"] = raw["Likely Root Cause"].astype(str).str.strip()
    out["resolution"] = raw["Solution Provided"].astype(str).str.strip()
    out["solution_summary"] = raw["Summary of Solution"].astype(str).str.strip()
    out["turnaround_original"] = raw["Turnaround Time"].astype(str).str.strip()
    out["turnaround_hours"] = out["turnaround_original"].map(parse_turnaround_hours)
    out["is_synthetic"] = True
    out["split"] = assign_splits(out["module"] + "|" + out["tier"])
    return out[COLUMNS]


def load_syn() -> pd.DataFrame:
    """Load and normalise the 300 SYN SolMan tickets."""
    raw = pd.read_csv(SYN_CSV, encoding="utf-8-sig")
    out = pd.DataFrame(index=raw.index)
    out["source"] = "SYN-300"
    out["incident_id"] = raw["Incident_Number"].astype(str).str.strip()
    out["split"] = raw["Dataset_Split"].astype(str).str.strip()
    out["module"] = raw["Module"].astype(str).str.strip()
    out["destination"] = OWN_MODULE_TEAM
    out["tier"] = "L2"
    out["support_team"] = raw["Support_Team"].astype(str).str.strip()
    out["short_description"] = raw["Short_Description"].astype(str).str.strip()
    out["description"] = raw["Description"].astype(str).str.strip()
    out["issue_category"] = raw["Issue_Category"].astype(str).str.strip()
    out["root_cause_category"] = raw["Root_Cause_Category"].astype(str).str.strip()
    out["priority"] = raw["Priority"].astype(str).str.strip()
    out["message_code"] = raw["SAP_Message_Reference"].astype(str).str.strip()
    out["message_text"] = raw["Message_Text"].astype(str).str.strip()
    out["sop_id"] = raw["Related_SOP_ID"].astype(str).str.strip()
    out["sop_title"] = raw["Related_SOP_Title"].astype(str).str.strip()
    out["likely_root_cause"] = (
        raw["Likely_Root_Cause"].astype(str).str.removeprefix(SYN_CAUSE_PREFIX).str.strip()
    )
    out["resolution"] = raw["Proposed_Resolution_Steps"].astype(str).str.strip()
    # Summary_Of_Solution is the same boilerplate sentence on every row and carries no
    # signal, so it is dropped rather than allowed to leak into retrieval or display.
    out["solution_summary"] = pd.NA
    out["turnaround_hours"] = raw["Turnaround_Time_Hours"].astype(float)
    out["turnaround_original"] = out["turnaround_hours"].map(lambda hours: f"{hours} hours")
    out["is_synthetic"] = True
    return out[COLUMNS]


def build() -> pd.DataFrame:
    """Return the full 1,800-row unified frame: TRN rows first, then SYN."""
    unified = pd.concat([load_trn(), load_syn()], ignore_index=True)
    unified["turnaround_hours"] = unified["turnaround_hours"].astype(float)
    unified["is_synthetic"] = unified["is_synthetic"].astype(bool)
    return unified[COLUMNS]


def write_csv(frame: pd.DataFrame, path: Path) -> None:
    """Write the unified frame as UTF-8-with-BOM CSV with LF line endings."""
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False, encoding="utf-8-sig", lineterminator="\n")


def _normalise_for_compare(frame: pd.DataFrame) -> pd.DataFrame:
    """Make a frame comparable regardless of how CSV round-trips blanks and dtypes."""
    out = frame.copy()
    for column in out.columns:
        if column == "turnaround_hours":
            out[column] = out[column].astype(float)
        elif column == "is_synthetic":
            out[column] = out[column].astype(bool)
        else:
            blanked = out[column].astype("object").where(out[column].notna(), "")
            out[column] = blanked.astype(str)
    return out.reset_index(drop=True)


def verify(built: pd.DataFrame, reference_path: Path) -> list[str]:
    """Compare a freshly built frame with the committed file.

    Returns a list of human-readable difference descriptions; empty means identical.
    """
    reference = pd.read_csv(reference_path, encoding="utf-8-sig")
    problems: list[str] = []

    if list(built.columns) != list(reference.columns):
        problems.append(
            "column order differs:\n"
            f"  built: {list(built.columns)}\n"
            f"  file : {list(reference.columns)}"
        )
        return problems
    if built.shape != reference.shape:
        problems.append(f"shape differs: built {built.shape} vs file {reference.shape}")
        return problems

    left = _normalise_for_compare(built)
    right = _normalise_for_compare(reference)
    for column in left.columns:
        mismatch = left[column] != right[column]
        count = int(mismatch.sum())
        if count:
            first = int(mismatch.idxmax())
            problems.append(
                f"column {column!r}: {count} differing rows; first at index {first}\n"
                f"  built: {left.at[first, column]!r}\n"
                f"  file : {right.at[first, column]!r}"
            )
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the unified incident file.")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="output CSV path")
    parser.add_argument(
        "--verify",
        action="store_true",
        help=f"after building, diff against {DEFAULT_OUT.name}",
    )
    args = parser.parse_args(argv)

    unified = build()
    write_csv(unified, args.out)
    print(f"wrote {args.out} -- {len(unified)} rows x {len(unified.columns)} columns")
    print(unified.groupby(["source", "split"]).size().to_string())

    if args.verify:
        problems = verify(unified, DEFAULT_OUT)
        if problems:
            print(f"\nVERIFY FAILED against {DEFAULT_OUT}:")
            for problem in problems:
                print(f"- {problem}")
            return 1
        print(f"\nVERIFY OK -- identical to {DEFAULT_OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
