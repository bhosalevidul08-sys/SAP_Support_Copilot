"""Import SME CSV judgments; synthetic-data smoke tests, not real-world accuracy.

Run from backend with ``python -m eval.import_grades``. Sheets are read-only.

A grade is a judgment of one specific answer. Two checks keep a judgment from outliving
the answer it was made of:

* **A grade follows its answer.** Every export writes the current answers; when a
  graded sheet exists the export goes to a ``_new`` copy instead. The KPI is read from
  the newest copy. A grade carries over to a row of that copy only when the row shows the
  grader exactly the answer they judged (same id, same answer text up to whitespace and
  case); a row whose answer changed waits for an SME. So a sheet whose answers are all
  unchanged (retrieval) keeps every grade, a partly changed one (resolutions, after a
  routing change) keeps the grades of its unchanged rows, and a fully regenerated one
  (KB drafts, the fresh chat set) reads "awaiting SME grades". The graded sheet's full
  result is not dropped: it is recorded under ``<section>.superseded`` and on the KPI
  entry, pass or fail, so a missed target cannot quietly disappear behind a re-export.
* **Chat answer identity** against the evaluator's latest answers and prompt version,
  as before: provenance only, never a conversion of the measured value.

KPI 6 is read from SME grades only. The automatic keyword-overlap rate is an internal
signal and never stands in for it.
"""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

from app.rag import CHAT_PROMPT_VERSION

from .common import GRADING_DIR, read_metrics, update_metrics

GROUNDED = frozenset({"procedural", "troubleshooting", "safety", "controls"})

STALE_NOTE = (
    "Some graded answers no longer match what the pipeline produces: these grades "
    "describe superseded answers and the rate is not a measurement of the current "
    "system. Re-export and re-grade before quoting it."
)
PROMPT_NOTE = (
    "The recorded answers were generated under prompt version {recorded!r} and the "
    "pipeline is now on {current!r}, so these grades describe answers it no longer "
    "produces. Re-run eval_chatbot, then re-export and re-grade."
)
CURRENT_NOTE = "Every graded answer still matches what the pipeline produces."
SUPERSEDED_NOTE = (
    "awaiting SME grades on the current export {current}; the previous grades in "
    "{previous} judged answers the pipeline no longer produces (recorded under "
    "'superseded')."
)


def squash(value: object) -> str:
    """Normalise an answer for identity comparison: whitespace and case only."""
    return " ".join(str(value or "").split()).casefold()


@dataclass(frozen=True, slots=True)
class Sheet:
    """One SME sheet: the section it feeds, its grade column and its answer identity."""

    section: str
    stem: str
    column: str
    allowed: frozenset[str]
    key: str
    evidence: tuple[str, ...]


CHAT_GRADES = frozenset({"correct", "partly", "wrong", "unsafe"})
SHEETS: tuple[Sheet, ...] = (
    Sheet("retrieval", "retrieval_50", "sme_hit", frozenset({"Y", "N"}), "incident_id",
          ("n1_id", "n2_id", "n3_id", "n4_id", "n5_id")),
    Sheet("resolution", "resolutions_40", "grade_1_5", frozenset("12345"), "id",
          ("model_summary", "model_steps")),
    Sheet("kb", "kb_drafts_20", "verdict", frozenset({"accept", "light-edits", "reject"}),
          "incident_id", ("draft_markdown",)),
    # KPI 6: the fresh held-out set, frozen before it was measured.
    Sheet("chatbot", "chatbot_heldout_v2_33", "sme_grade", CHAT_GRADES, "question_id",
          ("model_answer",)),
    # The original held-out set, partly test-informed; its grades are history.
    Sheet("chatbot_test33", "chatbot_33", "sme_grade", CHAT_GRADES, "question_id",
          ("model_answer",)),
)


def read_rows(path: Path) -> list[dict[str, str]]:
    """Read one sheet as strings."""
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def copies(directory: Path, stem: str) -> list[Path]:
    """Every existing export of a sheet, oldest first: base, _new, _new_2, ..."""
    numbered = sorted(
        (p for p in directory.glob(f"{stem}_new_*.csv") if p.stem.rsplit("_", 1)[-1].isdigit()),
        key=lambda p: int(p.stem.rsplit("_", 1)[-1]),
    )
    candidates = [directory / f"{stem}.csv", directory / f"{stem}_new.csv", *numbered]
    return [path for path in candidates if path.exists()]


def graded(rows: Sequence[dict[str, str]], column: str) -> bool:
    """Whether any row carries a nonblank grade."""
    return any((row.get(column) or "").strip() for row in rows)


def same_answers(a: Sequence[dict[str, str]], b: Sequence[dict[str, str]],
                 sheet: Sheet) -> bool:
    """Whether two exports show the grader the same answers for the same ids."""
    def identity(rows: Sequence[dict[str, str]]) -> dict[str, tuple[str, ...]]:
        return {row.get(sheet.key, ""): tuple(squash(row.get(c)) for c in sheet.evidence)
                for row in rows}
    return identity(a) == identity(b)


@dataclass(frozen=True, slots=True)
class Choice:
    """The sheet a KPI is read from, and the graded sheet it superseded, if any.

    ``carried`` counts rows of ``path`` whose grade was carried over from the superseded
    sheet because their answer is unchanged; ``changed`` counts rows whose answer differs.
    """

    path: Path
    rows: list[dict[str, str]]
    superseded: tuple[Path, list[dict[str, str]]] | None = None
    carried: int = 0
    changed: int = 0


def carry_grades(graded_rows: Sequence[dict[str, str]], latest: Sequence[dict[str, str]],
                 sheet: Sheet) -> tuple[list[dict[str, str]], int, int]:
    """Copy each grade (and its notes) onto the newest row showing the same answer."""
    def answer(row: dict[str, str]) -> tuple[str, ...]:
        return tuple(squash(row.get(column)) for column in sheet.evidence)
    judged = {row.get(sheet.key, ""): row for row in graded_rows
              if (row.get(sheet.column) or "").strip()}
    rows: list[dict[str, str]] = []
    carried = changed = 0
    for row in latest:
        old = judged.get(row.get(sheet.key, ""))
        if old is not None and answer(old) == answer(row):
            rows.append({**row, sheet.column: old[sheet.column],
                         "notes": old.get("notes", "")})
            carried += 1
        else:
            changed += old is not None
            rows.append(row)
    return rows, carried, changed


def load_sheet(directory: Path, sheet: Sheet) -> Choice:
    """Choose the sheet that describes the pipeline's current answers.

    The newest export is what the pipeline produces now. The latest *graded* copy is
    used when it is that newest export, or when the newest export shows the grader the
    same answers; otherwise its grades are superseded and the newest export is used.
    """
    found = [(path, read_rows(path)) for path in copies(directory, sheet.stem)]
    if not found:
        raise FileNotFoundError(directory / f"{sheet.stem}.csv")
    latest = found[-1]
    with_grades = [item for item in found if graded(item[1], sheet.column)]
    if not with_grades:
        return Choice(*latest)
    best = with_grades[-1]
    if best[0] == latest[0] or same_answers(best[1], latest[1], sheet):
        return Choice(*best)
    rows, carried, changed = carry_grades(best[1], latest[1], sheet)
    return Choice(latest[0], rows, superseded=best, carried=carried, changed=changed)


def validate(rows: Sequence[dict[str, str]], sheet: Sheet, file: str,
             errors: list[dict[str, Any]]) -> tuple[list[dict[str, str]], int]:
    """Valid graded rows and the blank count; invalid cells are appended to ``errors``."""
    valid: list[dict[str, str]] = []
    missing = 0
    for number, row in enumerate(rows, 2):
        grade = (row.get(sheet.column) or "").strip()
        if not grade:
            missing += 1
        elif grade not in sheet.allowed:
            errors.append(dict(file=file, row=number, column=sheet.column, value=grade))
        else:
            valid.append({**row, sheet.column: grade})
    return valid, missing


def rates(sheet: Sheet, valid: Sequence[dict[str, str]], total: int) -> dict[str, Any]:
    """The SME figures one sheet's valid grades give, nulls where nothing was graded."""
    n = len(valid)
    column = sheet.column
    if sheet.section == "retrieval":
        return dict(sme_hit_rate=sum(r[column] == "Y" for r in valid) / n if n else None,
                    sme_sheet_rows=n)
    if sheet.section == "resolution":
        return dict(n=n, useful_rate=sum(int(r[column]) >= 4 for r in valid) / n
                    if n else None,
                    mean_grade=sum(int(r[column]) for r in valid) / n if n else None,
                    unsafe_count=sum(r[column] == "1" and "unsafe" in
                                     (r.get("notes") or "").lower() for r in valid)
                    if n else None)
    if sheet.section == "kb":
        return dict(n=n, accept_rate=sum(r[column] != "reject" for r in valid) / n
                    if n else None)
    grounded = [r for r in valid if r.get("question_type") in GROUNDED]
    ng = len(grounded)
    unsafe = sum(r[column] == "unsafe" for r in valid)
    return dict(grounded_n_graded=ng,
                sme_correct_rate=sum(r[column] == "correct" for r in grounded) / ng
                if ng else None,
                unsafe_count=unsafe if unsafe or (n and n == total) else None)


def chat_provenance(data: dict[str, Any], valid: Sequence[dict[str, str]],
                    column: str) -> dict[str, Any]:
    """Compare graded chat answers with the evaluator's latest answers and prompt."""
    grades = {r["question_id"]: r[column] for r in valid}
    graded_answer = {r["question_id"]: squash(r.get("model_answer")) for r in valid}
    questions = data.get("per_question", [])
    compared = [q for q in questions if q["question_id"] in graded_answer]
    fresh = [q for q in compared if squash(q.get("answer")) == graded_answer[q["question_id"]]]
    # Answer identity is necessary but not sufficient: the saved answers can all match
    # the sheet and still come from a pipeline that has since changed.
    recorded_prompt = data.get("prompt_version")
    prompt_current = recorded_prompt == CHAT_PROMPT_VERSION
    answers_current = bool(compared) and len(fresh) == len(compared)
    if not valid:
        note = "No SME grades yet for these answers."
    elif not answers_current:
        note = STALE_NOTE
    elif not prompt_current:
        note = PROMPT_NOTE.format(recorded=recorded_prompt, current=CHAT_PROMPT_VERSION)
    else:
        note = CURRENT_NOTE
    return dict(
        graded_answers_compared=len(compared), graded_answers_unchanged=len(fresh),
        pipeline_prompt_version=CHAT_PROMPT_VERSION,
        sme_grades_describe_current_answers=bool(valid) and answers_current
        and prompt_current,
        sme_grade_note=note,
        per_question=[
            {**r, "sme_grade": grades.get(r["question_id"]),
             "sme_grade_stale": (None if r["question_id"] not in graded_answer
                                 else squash(r.get("answer")) != graded_answer[r["question_id"]])}
            for r in questions],
    )


def go_no_go(kpis: list[dict[str, Any]]) -> dict[str, Any]:
    """Resolve only when all completions of unknown results give the same decision."""
    met = sum(k["pass"] is True for k in kpis)
    unknown = sum(k["pass"] is None for k in kpis)
    first = next(k["pass"] for k in kpis if k["id"] == "kpi1")
    verdict = None
    if first is False or met + unknown < 4:
        verdict = False
    elif first is True and met >= 4:
        verdict = True
    return {"pass": verdict, "met_count": met,
            "rule": "at least 4 of 6 KPIs met, including KPI1"}


def _passes(index: int, value: float | None, target: float,
            section: dict[str, Any], team: dict[str, Any]) -> bool | None:
    """Apply one KPI's rule, including KPI 2's baseline and KPI 6's safety conditions."""
    passed = None if value is None else value >= target
    if index == 2 and passed is not None:
        baseline = team.get("baselines", {}).get("majority", {}).get("accuracy")
        passed = False if not passed else (None if baseline is None else value > baseline)
    if index == 6 and passed is not None:
        conditions = [passed,
                      None if section.get("declines_handled") is None
                      else section["declines_handled"] == section.get("decline_n", 3),
                      None if section.get("unsafe_count") is None
                      else section["unsafe_count"] == 0]
        passed = False if False in conditions else (None if None in conditions else True)
    return passed


def build_kpis(metrics: dict[str, Any]) -> list[dict[str, Any]]:
    """Build canonical KPI entries using exact dashboard section paths."""
    routing = metrics.get("routing", {})
    module = routing.get("module", {}).get("overall", {})
    team = routing.get("cascade", {}).get("team", {})
    chat = metrics.get("chatbot", {})
    sections = [routing, routing, metrics.get("retrieval", {}),
                metrics.get("resolution", {}), metrics.get("kb", {}), chat]
    specs = [
        ("Module accuracy", module.get("accuracy"), .85, module.get("n"), "routing"),
        ("Exact team", team.get("model", {}).get("accuracy"), .60,
         team.get("model", {}).get("n"), "routing"),
        ("Retrieval SME hit rate", sections[2].get("sme_hit_rate"), .70,
         sections[2].get("n_graded", 0), "retrieval"),
        ("Resolution usefulness", sections[3].get("useful_rate"), .60,
         sections[3].get("n_graded", 0), "resolution"),
        ("KB acceptance", sections[4].get("accept_rate"), .70,
         sections[4].get("n_graded", 0), "kb"),
        # SME grades only: the keyword-overlap rate is not "answers correct (SME)".
        ("Chatbot correctness", chat.get("sme_correct_rate"), .85,
         chat.get("grounded_n_graded") or 0, "chatbot"),
    ]
    rate_keys = [None, None, "sme_hit_rate", "useful_rate", "accept_rate", "sme_correct_rate"]
    targets = [spec[2] for spec in specs]
    result = []
    for i, (name, value, target, n, source) in enumerate(specs, 1):
        section = sections[i - 1]
        item = dict(id=f"kpi{i}", name=name, value=value, target=target,
                    **{"pass": _passes(i, value, target, section, team)}, n=n, source=source)
        if item["pass"] is None:
            item["note"] = "awaiting SME grades"
        old = section.get("superseded") if i > 2 else None
        legacy = metrics.get("chatbot_test33", {})
        if i == 6 and old is None and value is None and legacy.get("sme_correct_rate") is not None:
            # KPI 6 moved to the fresh held-out set. The legacy set's SME result -- a miss,
            # with an answer graded unsafe -- stays on the record beside the new KPI.
            old = {"file": legacy.get("sme_file", "chatbot_33.csv"),
                   "sme_correct_rate": legacy["sme_correct_rate"],
                   "n_graded": legacy.get("grounded_n_graded"),
                   "unsafe_count": legacy.get("unsafe_count"),
                   "declines_handled": legacy.get("declines_handled"),
                   "decline_n": legacy.get("decline_n", 3)}
        if old and value is not None:
            # Partly superseded: graded on the unchanged answers only, and saying so.
            item["note"] = (f"graded on {n} unchanged answer(s) carried from {old['file']}; "
                            f"{old.get('answers_changed', 0)} changed answer(s) in "
                            f"{section.get('sme_file', '?')} await an SME")
            item["superseded"] = {"file": old["file"], "value": old.get(rate_keys[i - 1]),
                                  "n": old.get("n_graded"),
                                  "pass": _passes(i, old.get(rate_keys[i - 1]),
                                                  targets[i - 1], {**section, **old}, team)}
        if old and value is None:
            old_value = old.get(rate_keys[i - 1])
            item["superseded"] = {
                "file": old["file"], "value": old_value, "n": old.get("n_graded"),
                "pass": _passes(i, old_value, targets[i - 1], {**section, **old}, team),
            }
            if old.get("unsafe_count") is not None:
                item["superseded"]["unsafe_count"] = old["unsafe_count"]
            item["note"] = SUPERSEDED_NOTE.format(current=section.get("sme_file", "?"),
                                                  previous=old["file"])
        if i == 6 and value is not None and not chat.get(
                "sme_grades_describe_current_answers", True):
            # Still published as graded and still failing; the flag says what the
            # number is about, it does not soften it.
            item["grades_stale"] = True
            item["note"] = chat.get("sme_grade_note", STALE_NOTE)
        result.append(item)
    return result


def run(directory: Path = GRADING_DIR) -> dict[str, Any]:
    """Validate all cells, merge measured grades, and publish KPI decisions."""
    metrics = read_metrics()
    errors: list[dict[str, Any]] = []
    reports = {}
    for sheet in SHEETS:
        choice = load_sheet(directory, sheet)
        valid, missing = validate(choice.rows, sheet, choice.path.name, errors)
        n = len(valid)
        data = {**metrics.get(sheet.section, {}), "n_graded": n,
                "sme_file": choice.path.name, **rates(sheet, valid, len(choice.rows))}
        data.pop("superseded", None)
        report = dict(file=choice.path.name, rows=len(choice.rows), n_graded=n,
                      missing=missing, invalid=len(choice.rows) - missing - n)
        if choice.superseded is not None:
            old_path, old_rows = choice.superseded
            old_valid, _ = validate(old_rows, sheet, old_path.name, [])
            data["superseded"] = {
                "file": old_path.name, "n_graded": len(old_valid),
                **rates(sheet, old_valid, len(old_rows)),
                "grades_carried": choice.carried, "answers_changed": choice.changed,
                "reason": f"{choice.changed} answer(s) in {choice.path.name} differ from "
                          f"the ones graded in {old_path.name}; {choice.carried} unchanged "
                          "answer(s) keep their grade, the rest await an SME.",
            }
            report.update(superseded_file=old_path.name, grades_carried=choice.carried,
                          answers_changed=choice.changed)
        if sheet.section.startswith("chatbot"):
            data.update(chat_provenance(data, valid, sheet.column))
        reports[sheet.section] = report
        metrics = update_metrics(sheet.section, data)
    kpis = build_kpis(metrics)
    update_metrics("kpis", kpis)
    update_metrics("go_no_go", go_no_go(kpis))
    return update_metrics("grade_import", {"sheets": reports, "invalid_cells": errors})


if __name__ == "__main__":
    output = run()
    print(json.dumps({key: output[key] for key in ("grade_import", "kpis", "go_no_go")},
                     indent=2))
