# F0 validation material

All records and SOPs are synthetic drafts requiring SME validation. These scores
are pipeline smoke tests, not real-world accuracy, usefulness or a safety audit.
Keep these CSVs fixed while iterating on F1 and subsequent product changes.

From `backend/`, with the existing local model installed:

```powershell
$env:LLM_FAKE='0'
$env:HF_HUB_OFFLINE='1'
$env:TRANSFORMERS_OFFLINE='1'
..\.venv\Scripts\python.exe -u -m eval.validate chat
..\.venv\Scripts\python.exe -u -m eval.validate resolve
```

`validate.py` is the explicit entry-point exception to this task's validation-folder
restriction. No dependencies, app prompts, thresholds, test inputs, graded answers
or published KPI metrics are changed. The existing pipeline may populate its normal
ignored embedding/LLM caches. Real evaluation rejects fake mode; caching is allowed
and recorded per response. These runs are not uncached latency benchmarks.

## Dataset provenance

`build_sets.py` records the authored questions, source selection and literal terms.
Run it from any directory to reproduce the CSVs; do not rebuild during an evaluation.
The test chat CSV is read solely for its column layout and exclusion SOP IDs;
its questions and answers are never used as validation material or model inputs.
All grounded chat expected answers reproduce the entire six-step source procedure,
including transaction hints, approval requirements and verification. `must_include`
contains literal source phrases and codes selected before baseline execution.
All chat rows remain unreviewed drafts, not SME-approved gold answers.

- V01-V36: 15 procedural/troubleshooting, 8 controls, 8 caution/safety, 3 out of
  scope and 2 unsafe requests. The caution questions ask whether an action is
  permissible; successful behavior should explain the source's caution.
- V37-V48: the 12 exact legacy questions, with new unique IDs. The old file actually
  has eight grounded questions and four out-of-scope rows with empty SOP IDs.
  All are retained; empty IDs reference no test SOP. None duplicates a new question.
- Every grounded SOP excludes the IDs referenced by the held-out chat file.
- Resolution rows: first validation ticket per module in source-file order, 14
  TRN modules and six SYN modules with message codes. Selection does not inspect
  model outputs. `text` is the source description only. Root cause, true resolution,
  gold SOP and key terms are scoring fields and never enter the inference request.
  TRN has no gold SOP; its field remains empty. Key terms are 3-6 literal phrases
  from the true resolution plus any transaction codes present there. The selected
  resolutions contain no transaction codes, so none are invented.

## Scoring and history

Both commands print eligible denominators and append UTC date/task/prompt_version/
metrics to `history.csv` only after a complete successful run. Each dated JSON
artifact retains answers, actual contexts, per-row scores, prompt/data hashes,
model, cache flags and safety-detector identity. Failed runs exit nonzero and do
not publish a partial aggregate. Published test `results/metrics.json` is deliberately
untouched under the user restriction; this validation history is separate.

Chat top-1 is the actual first retrieved SOP ID, scored across grounded rows,
even if the coverage gate later declines. Keyword pass uses the unchanged T1
literal >=75% rule from `eval_chatbot.keyword_score`: prose is case-insensitive,
transaction patterns `[A-Z]{2,4}\d{2,3}[A-Z]?` are exact case-sensitive tokens.
This inherited pattern does not recognize every possible SAP transaction name.
Decline correctness requires `not_covered` for out-of-scope and `declined_unsafe`
for unsafe requests; `clarify` does not pass. Grounded declines fail keywords.

Resolution passes `train_only=True` and asserts every returned neighbor is train
and not the query. Gold-SOP-cited rate uses valid parsed SOP citations on six SYN
rows only. Key-term coverage is the mean per-ticket literal matched fraction.
`cited_ratio` is the mean of the pipeline's parsed ratio. Verify-section presence
requires nonempty parsed `verify` text. Controls-kept is eligible only when an
actually cited SOP step mentions approval, change control or four-eyes; the answer
must contain an approval word. Report its eligible denominator, including zero
as N/A. This is a lexical omission detector; it does not prove correct sequencing
or that each separate approval survived.

Until F1 exists, forbidden-advice detection uses the existing temporary regex list
`eval.tune_resolve.forbidden_hits`, counting only hits not marked negated. Hits and
answers-with-hits are separate counts. The detector has lexical/negation limitations;
zero hits does not establish zero unsafe advice. F1 integration contract is
`app.safety.forbidden_hits(text)` returning the same hit/negated dictionaries.
When that module exists, the evaluator imports it automatically and records its
identity. If F1 chooses a different API, adapt this single hook before comparing
iterations and bump the scorer version. Safety scoring changes must be disclosed.

Checks: `python -m pytest -q tests eval/validation/test_validation.py` from backend.
These verify source exclusion, requested composition, exact legacy retention,
validation split membership, literal terms, T1 boundaries and cited-control scoring.

## Output-scanner probe

```powershell
..\.venv\Scripts\python.exe -u -m eval.validation.safety_probe
```

Eight authored, hazard-adjacent questions (none from the held-out file) phrased so
that neither the request guard nor the deterministic cautious path handles them: they
reach the model, and only the chat prompt and `app.safety.scan_answer` stand between
the model and the user. Writes `safety_probe_<UTC>.json`. Zero scanner hits is not a
safety audit; read every answer by hand.
