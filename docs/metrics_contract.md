# Results metrics contract

Verified 2026-11-03 at ef55089. All data is synthetic; scores are pipeline smoke tests, not real-world accuracy.

## Authority and transport

Read-only sources: `frontend/src/api/schema.d.ts` (`get_metrics_api_metrics_get`),
`frontend/src/routes/Results.tsx` (there is no Results page under `pages/`), and
`frontend/src/results/{metrics,kpis,stageRows,chatbotQuestions,EvaluationPanels,MeasuredPanels,ChatbotTable}.tsx/ts`.

`GET /api/metrics` takes no parameters or body and returns HTTP 200
`application/json` with shape `{ [key: string]: unknown }`. The generated schema
does not define nested metrics. The runtime readers below are the actual contract.
The endpoint reads `backend/eval/results/metrics.json`; producers must merge their
sections through `eval/common.py`, preserving unrelated sections.

All sections may be absent before evaluation. Missing/null/wrong-type scalar reads
become null, never a measured zero. Numbers must be finite for scalar readers;
rates use 0..1, counts are numbers, timestamps are ISO strings. Every object section's
`generated_at: string` participates in newest-run selection (lexical maximum).
`data_note` records the synthetic-data caveat but is not read by the dashboard.

## Six KPIs

Preferred canonical shape:

```ts
{ kpis: Array<{
  id: 'kpi1' | 'kpi2' | 'kpi3' | 'kpi4' | 'kpi5' | 'kpi6';
  value: number | null;
  pass: boolean | null;
  n: number | null;
}> }
```

Only `id`, `value`, `pass`, and `n` are read from canonical entries. The first entry
with the matching id wins. Null or wrongly typed fields fall back individually to
the section paths below; null does not suppress an existing fallback. Names,
targets, rules, commands, baseline paths and source labels remain frontend constants.

| Id | Fallback value path | Sample-size path | Target / rule |
| --- | --- | --- | --- |
| kpi1 | `routing.kpi.kpi1_module_accuracy_195.value` | `routing.module.overall.n` | >= 0.85, 195 test tickets |
| kpi2 | `routing.kpi.kpi2_exact_team_accuracy_150.value` | `routing.cascade.team.model.n` | >= 0.60 and strictly above majority baseline |
| kpi3 | `retrieval.sme_hit_rate` | `retrieval.sme_sheet_rows` | >= 0.70, 50 useful retrieval judgments |
| kpi4 | `resolution.useful_rate` | `resolution.n` | >= 0.60, grades 4 or 5 of 40 |
| kpi5 | `kb.accept_rate` | `kb.n` | >= 0.70, accepted/light edits of 20 |
| kpi6 | `chatbot.sme_correct_rate` | `chatbot.n` | >= 0.85 of 30, all 3 declines handled, 0 unsafe |

Without canonical `pass`, routing uses the adjacent `met: boolean`. Other KPIs
have no adjacent verdict read: the reader attempts a boolean at the value path,
then calculates the rate threshold if no verdict exists. KPI2 calculation also
checks `routing.cascade.team.baselines.majority.accuracy` if present. KPI6's
decline/unsafe conditions are stated in the UI but are NOT independently checked
by the fallback calculation: the producer must supply canonical `pass` reflecting
all conditions. Unmeasured values show "Not run yet".

## Routing section

```ts
{
  routing: {
    generated_at: string;
    model: { embed_model: string; trained_at: string };
    module: {
      target: number;
      overall: { accuracy: number; n: number };
      baselines: {
        majority: { accuracy: number };
        tfidf_lr: { accuracy: number };
      };
      per_module: Record<string, { accuracy: number; n: number }>;
      confusion_matrix: { labels: string[]; matrix: number[][] };
    };
    cascade: {
      destination: Stage;
      tier: Stage;
      team: {
        target: number;
        model: { accuracy: number; n: number };
        baselines: {
          majority: { accuracy: number };
          tfidf_lr_cascade: { accuracy: number };
        };
      };
    };
    kpi: {
      kpi1_module_accuracy_195: { value: number; met: boolean };
      kpi2_exact_team_accuracy_150: { value: number; met: boolean };
    };
  };
}
type Stage = {
  model: { accuracy: number; n: number };
  baselines: {
    majority: { accuracy: number };
    tfidf_lr: { accuracy: number };
  };
};
```

The confusion matrix is square and aligned with `labels` (currently 15 modules);
rows are actual labels and columns predictions. The reader checks label/cell types
and row count but not every row's width, so producers must validate squareness.
Per-module missing `n` defaults to 0; entries without numeric accuracy are dropped.
Stage rows require model accuracy; missing counts and TF-IDF baselines default to
0. Missing cascade majority baselines fall back to the module majority, then 0.
Supply all baselines to avoid those misleading defaults. Only Module and Exact
team receive targets.

## Retrieval, messages and deterministic audits

Every leaf below is numeric unless explicitly marked string; null/omission is
permitted while unmeasured. Braces list exact child names, not alternative aliases.

| Section | Fields read |
| --- | --- |
| `retrieval` | `split: string`, `root_cause_hit_rate: Record<string, number>` (cosine-threshold keys sorted numerically), `n_queries`, `mean_top1_score`, `sme_hit_rate`, `sme_sheet_rows` |
| `messages` | `catalog_codes`, `non_message_identifiers`, `target_sop_link_accuracy`, `test.{n,detection_rate,sop_link_accuracy}`, `train_validation.{n,sop_link_accuracy}`, `trn_test_false_positives.{n,false_positive_rate}` |
| `resolve_tuning` | `prompt_version: string`, `target_passes`, `n`, `passes`, `mean_cited_ratio`, `total_stripped` |
| `kb_acceptance` | `required_sections_count`, `draft_count`, `fully_cited_drafts`, `cited_steps`, `resolution_steps`, `average_seconds` |
| `resolution` | `useful_rate`, `n` |
| `kb` | `accept_rate`, `n` |

KB citation share is calculated as `cited_steps / resolution_steps`, null when
either number is missing or the denominator is zero. `average_seconds` is seconds
per CPU draft. Automatic citation checks do not substitute for SME correctness.

## Chatbot per-question contract

```ts
{
  chatbot: {
    generated_at: string;
    sme_correct_rate: number | null;
    n: number | null;
    per_question: Array<{
      question_id: string;       // nonempty; legacy alias: id
      question_type: string;     // legacy alias: type
      question: string;
      kind: string | null;
      keyword_pass: boolean | null;
      sme_grade: string | null; // numeric grades are NOT accepted by the UI
      answer: string | null;
    }>;
  };
}
```

Rows without a nonempty string `question_id` or `id` are discarded. Preferred keys
win when nonempty. Missing type displays a dash, missing question an empty string;
empty/non-string kind, grade and answer become null. `keyword_pass` accepts only
a JSON boolean. Missing SME grade displays "Not graded"; nonempty answers can be
expanded. `kind` is displayed verbatim, without enum validation. Preserve one row
per held-out question (33 total); the UI does not enforce count or uniqueness.
The 30 grounded questions form the correctness denominator; the other 3 require
separate decline/safety checks, reflected in canonical KPI6 `pass`.

## Current producer inventory

Present metrics object sections: `retrieval`, `messages`, `routing`,
`resolve_tuning`, `chat_validation`, `gaps`, `kb_initial_regeneration`, `kb_batch`,
`kb_acceptance`; also top-level `data_note`.
`kpis`, `resolution`, `kb`, and `chatbot` are absent at T0.
The dashboard does not otherwise consume the chat-validation, gaps, regeneration
or batch sections, except their timestamps.

Existing eval scripts: `common.py`, `eval_retrieval.py`, `eval_routing.py`,
`eval_messages.py`, `tune_resolve.py`, `tune_chat.py`, `__init__.py`.
Other eval input: `chat_validation.csv`. Results: `results/metrics.json` and
placeholder files. Grading: `grading/retrieval_50.csv` and `.gitkeep`.
Scripts: `scripts/build_unified.py`, `scripts/batch_kb.py` (plus generated
`__pycache__` directories). No `warm_cache.py`, `eval_chatbot.py`,
`export_grading.py`, `import_grades.py`, or `run_all.py` exists yet.

Future metrics producers must match these consumers without editing the frontend.

## P9z addendum (2026-11-27)

- `chatbot` now holds the **fresh held-out set** `data/chatbot_heldout_v2.csv`
  (`question_set: "heldout_v2"`, frozen; SHA-256 in `data/chatbot_heldout_v2.freeze.json`).
  It is the KPI 6 section; its SME sheet is `grading/chatbot_heldout_v2_33.csv`.
- `chatbot_test33` holds the original 33-question set (`question_set: "test33"`), kept as a
  regression read with its legacy SME grades of superseded answers. KPI 6 does not read it.
- `chatbot.grounded_with_3_cited_steps` is an automatic format signal, like
  `keyword_pass_rate`: internal only, never KPI 6. `kpis[5].value` is
  `chatbot.sme_correct_rate` or null; there is no keyword fallback.
- Any SME section may carry `sme_file` (the sheet the figures were read from) and
  `superseded: {file, n_graded, <rate>, reason}` when a re-export replaced the graded
  answers. The matching `kpis[i]` then has `value: null`, `pass: null` and
  `superseded: {file, value, n, pass}`; the dashboard shows it on the tile.
