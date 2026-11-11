"""Shared helpers for every evaluation script.

The single rule this module exists to enforce: all metrics land in **one** file,
``backend/eval/results/metrics.json``, and each script owns exactly one section of it.
:func:`update_metrics` reads the file, replaces one section and writes it back
atomically, so running one eval never clobbers another's numbers and a crash mid-write
cannot leave a half-written file. The dashboard and the README read only that file.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import pandas as pd

from app.config import Settings, get_settings

#: Stamped into every metrics file. The demo must never present its scores as real.
DATA_NOTE = "Synthetic data: smoke test, not real-world accuracy"

#: Valid values of the unified ``split`` column.
SPLITS = ("train", "validation", "test")

EVAL_DIR = Path(__file__).resolve().parent
RESULTS_DIR = EVAL_DIR / "results"
GRADING_DIR = EVAL_DIR / "grading"
METRICS_PATH = RESULTS_DIR / "metrics.json"


# ----------------------------------------------------------------------------- data


def load_unified(settings: Settings | None = None) -> pd.DataFrame:
    """Load the 1,800-row unified incident file with blanks as empty strings."""
    settings = settings or get_settings()
    frame = pd.read_csv(settings.unified_csv, encoding="utf-8-sig")
    for column in frame.columns:
        if column not in ("turnaround_hours", "is_synthetic"):
            frame[column] = frame[column].fillna("").astype(str)
    return frame


def split_rows(frame: pd.DataFrame, split: str, source: str | None = None) -> pd.DataFrame:
    """Return the rows of one split, optionally from one source file.

    ``source`` is ``"TRN-1500"`` or ``"SYN-300"``. Most scoring is TRN-only, because
    SYN tickets are all L2 with their own 15 team names.
    """
    if split not in SPLITS:
        raise ValueError(f"unknown split {split!r}; expected one of {', '.join(SPLITS)}")
    rows = frame[frame["split"] == split]
    if source:
        rows = rows[rows["source"] == source]
    return rows.reset_index(drop=True)


def test_rows(frame: pd.DataFrame, source: str | None = None) -> pd.DataFrame:
    """The held-out test split."""
    return split_rows(frame, "test", source)


def train_rows(frame: pd.DataFrame, source: str | None = None) -> pd.DataFrame:
    """The training split -- the only split retrieval evaluation may retrieve from."""
    return split_rows(frame, "train", source)


def stratified_sample(
    frame: pd.DataFrame, n: int, by: str = "module", random_state: int = 42
) -> pd.DataFrame:
    """Take ``n`` rows spread as evenly as possible across the values of ``by``.

    Used to build SME grading sheets: a reviewer should see every module, not 50 rows
    of whichever module happens to be largest.
    """
    if n >= len(frame):
        return frame.reset_index(drop=True)
    groups = [group for _, group in frame.groupby(by, sort=True)]
    shuffled = [
        group.sample(frac=1.0, random_state=random_state).reset_index(drop=True)
        for group in groups
    ]
    picked: list[pd.DataFrame] = []
    taken = 0
    depth = 0
    while taken < n:
        progressed = False
        for group in shuffled:
            if depth < len(group):
                picked.append(group.iloc[[depth]])
                taken += 1
                progressed = True
                if taken == n:
                    break
        if not progressed:
            break
        depth += 1
    return pd.concat(picked, ignore_index=True)


# -------------------------------------------------------------------------- metrics


def read_metrics() -> dict[str, Any]:
    """Return the current metrics file, or an empty dict if there is none."""
    if not METRICS_PATH.exists():
        return {}
    try:
        return json.loads(METRICS_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def update_metrics(section: str, data: dict[str, Any] | list[dict[str, Any]]) -> dict[str, Any]:
    """Replace one section of ``metrics.json`` and return the whole updated document.

    The write goes to a temporary file in the same directory and is then moved into
    place with :func:`os.replace`, which is atomic on both Windows and POSIX.
    Object sections receive a timestamp; canonical KPI lists retain their array shape.
    """
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    metrics = read_metrics()
    metrics[section] = data if isinstance(data, list) else {
        **data,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    metrics["data_note"] = DATA_NOTE
    temporary = METRICS_PATH.with_suffix(f".json.tmp{os.getpid()}")
    temporary.write_text(
        json.dumps(metrics, indent=2, ensure_ascii=False, sort_keys=False) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, METRICS_PATH)
    return metrics


# -------------------------------------------------------------------- grading sheets


def grading_path(name: str) -> Path:
    """Where an SME grading sheet lives, e.g. ``grading_path("retrieval_50.csv")``."""
    GRADING_DIR.mkdir(parents=True, exist_ok=True)
    return GRADING_DIR / name


def has_grades(path: Path, columns: Iterable[str]) -> bool:
    """Whether ``path`` exists and already carries at least one filled-in grade.

    Grading sheets are hand-edited, so a rerun must never silently overwrite an SME's
    work. If this returns ``True`` the caller writes to ``*_new.csv`` instead.
    """
    if not path.exists():
        return False
    try:
        existing = pd.read_csv(path, encoding="utf-8-sig", dtype=str, keep_default_na=False)
    except (OSError, UnicodeError, pd.errors.ParserError, pd.errors.EmptyDataError):
        # An unreadable sheet may contain human work: fail closed, never replace it.
        return True
    for column in columns:
        if column in existing.columns:
            filled = existing[column].fillna("").astype(str).str.strip()
            if (filled != "").any():
                return True
    return False


def write_grading_sheet(
    frame: pd.DataFrame, name: str, grade_columns: Iterable[str]
) -> tuple[Path, bool]:
    """Write an SME grading sheet, never overwriting existing grades.

    Returns ``(path_written, was_diverted)``. When the target already holds grades the
    sheet goes to ``<stem>_new.csv`` and ``was_diverted`` is ``True``. If that copy
    is also graded, numbered ``_new_2``, ``_new_3`` copies preserve it as well.
    """
    target = grading_path(name)
    grade_columns = list(grade_columns)
    original = target
    copy_number = 0
    while has_grades(target, grade_columns):
        copy_number += 1
        suffix = "_new" if copy_number == 1 else f"_new_{copy_number}"
        target = original.with_name(f"{original.stem}{suffix}{original.suffix}")
    diverted = target != original
    frame.to_csv(target, index=False, encoding="utf-8-sig", lineterminator="\n")
    return target, diverted
