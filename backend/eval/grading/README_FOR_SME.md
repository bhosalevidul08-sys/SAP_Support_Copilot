# SME grading instructions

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
notes. These are the current kb-v4 drafts of the twenty selected test incidents
(kb_drafts_20_new.csv when the graded kb-v1 sheet is kept beside it). A row whose
draft_status says the safety scan rejected the draft has no draft to read: judge that
outcome (normally reject) and say why in notes.

**chatbot_heldout_v2_33.csv:** the fresh held-out set (data/chatbot_heldout_v2.csv,
frozen before measurement; its questions are themselves drafts needing SME approval).
The older chatbot_33.csv keeps its grades of superseded answers as history.
Compare model_answer with the question and expected_answer,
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
