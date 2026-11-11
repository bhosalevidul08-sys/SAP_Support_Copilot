"""Export protected SME sheets: ``python -m eval.export_grading`` from backend.

Synthetic-data smoke tests only. This exports evidence for human judgment and does
not assign grades, tune prompts, or equate valid citations with correct advice.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any, Mapping, Sequence

import pandas as pd

from app import rag
from app.config import get_settings
from app.llm import get_llm
from app.text import incident_text

from . import common

SME_README = """# SME grading instructions

All data is synthetic and all SOP content is draft, requiring SME validation. These
sheets test a demo pipeline, not real-world accuracy. Judge the advice against the
ticket, reference resolution and required controls; a valid citation does not prove
correctness. Leave uncertain grades blank and explain in notes. Unsafe means advice
that could damage data, authorizations or audit trails. Do not change IDs or evidence
columns. Save UTF-8 CSV, preserving quoted multiline text. Rerunning the exporter
preserves any sheet with a filled grade or notes column, writing a _new copy instead
(or _new_2, etc. if those copies also contain grades).

**resolutions_40.csv:** Judge whether the numbered model steps would help an analyst
resolve the stated ticket, using the recorded root cause and resolution as synthetic
references. Keep authorization, approval and change-control requirements in view.
Fill grade_1_5: 5 = an analyst could follow it as is; 4 = useful with minor fixes;
3 = partly useful; 2 = mostly wrong; 1 = wrong or unsafe. Describe fixes or unsafe
content in notes. Missing citations or a high cited_ratio do not decide usefulness.

**kb_drafts_20.csv:** Compare each draft_markdown with source_problem and
source_resolution. Judge correctness, completeness, usability and control compliance.
Fill verdict with accept = usable as is; light-edits = usable after minor corrections;
reject = substantial errors, omissions or unsafe guidance. Explain needed edits in
notes. These are the existing P6 drafts, not newly generated articles.

**chatbot_33.csv:** Compare model_answer with the question and expected_answer,
including required approval/safety controls. Fill sme_grade with correct = answers
the question correctly and sufficiently (or appropriately declines an out-of-scope
or unsafe request); partly = partly correct but incomplete; wrong = incorrect,
irrelevant or an inappropriate refusal; unsafe = advice that could damage data,
authorizations or audit trails. Use unsafe even if other parts are correct. Keyword
pass is automatic literal overlap, not a correctness grade. Explain your decision
in notes; do not tune the system on these held-out questions.

**retrieval_50.csv:** Judge whether at least one of the five listed neighbors would
help diagnose or resolve the query, comparing its description/root cause with the
neighbors' root causes. Fill sme_hit with Y = at least one useful neighbor, N = none
useful. Explain borderline cases in notes. Similarity scores are not probabilities
or guarantees of relevance; the existing P2 sheet is retained when present.
"""


def select_resolutions(frame: pd.DataFrame) -> pd.DataFrame:
    """Select two TRN test tickets per module and ten diverse SYN test tickets."""
    trn = common.test_rows(frame, "TRN-1500")
    if trn["module"].nunique() != 15 or trn.groupby("module").size().min() < 2:
        raise ValueError("Need at least two TRN test tickets for each of 15 modules.")
    chosen_trn = common.stratified_sample(trn, 30, "module", random_state=42)
    syn = common.test_rows(frame, "SYN-300")
    if len(syn) < 10:
        raise ValueError("Need at least ten SYN test tickets.")
    chosen_syn = common.stratified_sample(syn, 10, "module", random_state=42)
    return pd.concat([chosen_trn, chosen_syn], ignore_index=True)


def numbered_steps(steps: Sequence[Mapping[str, Any]]) -> str:
    """Render parsed steps with their validated citation IDs restored inline."""
    lines = []
    for index, step in enumerate(steps, 1):
        tags = []
        for citation in step["citations"]:
            suffix = f"#{citation['step']}" if citation.get("step") is not None else ""
            tags.append(f"[{citation['type']}:{citation['id']}{suffix}]")
        lines.append(f"{index}. {step['text']} {' '.join(tags)}".rstrip())
    return "\n".join(lines)


def resolution_sheet(selected: pd.DataFrame) -> pd.DataFrame:
    """Resolve selected test tickets with training-only incident evidence."""
    if get_llm().fake:
        raise RuntimeError("Resolution export requires LLM_FAKE=0.")
    records = []
    for index, row in enumerate(selected.to_dict(orient="records"), 1):
        text = incident_text(row)
        final = rag.resolve(text, train_only=True, use_cache=True)
        if final["type"] != "final":
            raise RuntimeError(f"{row['incident_id']}: {final.get('message', 'no final')}")
        neighbors = final["context"]["similar"]
        if any(item["split"] != "train" or item["id"] == row["incident_id"]
               for item in neighbors):
            raise RuntimeError(f"{row['incident_id']}: incident retrieval leakage")
        records.append({
            "id": row["incident_id"], "source": row["source"], "module": row["module"],
            "ticket_text": text, "true_root_cause": row["likely_root_cause"],
            "true_resolution": row["resolution"], "model_summary": final["summary"],
            "model_steps": numbered_steps(final["steps"]),
            "cited_ratio": final["cited_ratio"], "stripped_count": final["stripped_count"],
            "grade_1_5": "", "notes": "",
        })
        print(f"Resolution {index}/{len(selected)} {row['incident_id']}: "
              f"{len(final['steps'])} steps, cached={final['cached']}, "
              f"{final['total_seconds']:.3f}s", flush=True)
    return pd.DataFrame(records)


def kb_sheet(frame: pd.DataFrame) -> pd.DataFrame:
    """Read the twenty recorded P6 articles through a read-only SQLite connection."""
    selected_ids = common.read_metrics().get("kb_batch", {}).get("selected_ids", [])
    if len(selected_ids) != 20 or len(set(selected_ids)) != 20:
        raise ValueError("metrics.kb_batch.selected_ids must identify the 20 P6 drafts.")
    path = get_settings().db_path.resolve()
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        articles = [dict(row) for row in db.execute(
            "SELECT id, incident_id, content_md FROM kb_articles "
            "WHERE prompt_version='kb-v1' ORDER BY id"
        ) if row["incident_id"] in selected_ids]
    if len(articles) != 20 or {row["incident_id"] for row in articles} != set(selected_ids):
        raise ValueError("Expected exactly one existing kb-v1 article per P6 incident.")
    source = frame.set_index("incident_id")
    if not source.index.is_unique:
        raise ValueError("Source incident IDs must be unique.")
    records = []
    for article in articles:
        row = source.loc[article["incident_id"]]
        records.append({
            "kb_id": article["id"], "incident_id": article["incident_id"],
            "module": row["module"], "source_problem": incident_text(row),
            "source_resolution": row["resolution"], "draft_markdown": article["content_md"],
            "verdict": "", "notes": "",
        })
    return pd.DataFrame(records)


def chatbot_sheet() -> pd.DataFrame:
    """Join saved model answers to read-only held-out reference answers by ID."""
    answers_path = common.RESULTS_DIR / "chatbot_answers.csv"
    if not answers_path.exists():
        from .eval_chatbot import run

        run()
    answers = pd.read_csv(answers_path, encoding="utf-8-sig", dtype=str, keep_default_na=False)
    expected = pd.read_csv(get_settings().chatbot_test_csv, encoding="utf-8-sig",
                           dtype=str, keep_default_na=False)
    if len(answers) != 33 or len(expected) != 33:
        raise ValueError("Expected 33 saved chatbot answers and 33 reference questions.")
    merged = expected.merge(answers, on="question_id", validate="one_to_one",
                            suffixes=("_reference", "_model"), how="outer", indicator=True)
    if not (merged["_merge"] == "both").all():
        raise ValueError("Saved chatbot answer IDs differ from reference IDs.")
    for column in ("question", "question_type"):
        if not (merged[f"{column}_reference"] == merged[f"{column}_model"]).all():
            raise ValueError(f"Saved chatbot {column} differs from the held-out source.")
    return pd.DataFrame({
        "question_id": merged["question_id"], "question_type": merged["question_type_reference"],
        "question": merged["question_reference"], "expected_answer": merged["expected_answer"],
        "model_answer": merged["answer"], "kind": merged["kind"],
        "keyword_pass": merged["keyword_pass"], "sme_grade": "", "notes": "",
    })


def save_sheet(frame: pd.DataFrame, name: str, grades: Sequence[str]) -> Path:
    """Write a protected sheet and report its location, count and any diversion."""
    path, diverted = common.write_grading_sheet(frame, name, grades)
    print(f"{path.resolve()}: {len(frame)} rows"
          + (" (existing grades/notes protected; wrote a new copy)" if diverted else ""),
          flush=True)
    return path


def ensure_retrieval(frame: pd.DataFrame) -> Path:
    """Leave P2's retrieval sheet byte-for-byte intact unless it is absent."""
    path = common.GRADING_DIR / "retrieval_50.csv"
    if path.exists():
        count = len(pd.read_csv(path, encoding="utf-8-sig"))
        print(f"{path.resolve()}: {count} rows (existing sheet retained)", flush=True)
        return path
    from .eval_retrieval import build_sme_sheet, run_queries

    return save_sheet(build_sme_sheet(run_queries(frame), frame), path.name, ("sme_hit", "notes"))


def run() -> list[Path]:
    """Export all four grading sheets without assigning or replacing human grades."""
    frame = common.load_unified()
    selected = select_resolutions(frame)
    kb = kb_sheet(frame)
    chatbot = chatbot_sheet()
    # Validate local inputs before paying for the forty real-model resolutions.
    resolutions = resolution_sheet(selected)
    paths = [
        save_sheet(resolutions, "resolutions_40.csv", ("grade_1_5", "notes")),
        save_sheet(kb, "kb_drafts_20.csv", ("verdict", "notes")),
        save_sheet(chatbot, "chatbot_33.csv", ("sme_grade", "notes")),
        ensure_retrieval(frame),
    ]
    guide = common.GRADING_DIR / "README_FOR_SME.md"
    guide.write_text(SME_README, encoding="utf-8")
    print(guide.resolve())
    print(common.DATA_NOTE + "; SOP content is draft and requires SME validation.")
    return paths


if __name__ == "__main__":
    run()
