# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

**Primary: an SAP application-support analyst (L1/L2) working a ticket queue on a company
laptop.** They arrive with a ticket's free text and need two things quickly: which team owns
it, and what the first resolution steps are. They are domain-fluent — FICO, MM, `SU53`,
`SM21` and "L2 vs L3" need no explanation — and they have to justify a handover to the
receiving team, so a short sourced answer is worth more to them than a long unsourced one.
They are repeat users who will see these screens dozens of times a day, which makes density,
keyboard flow and stable layout worth more than onboarding copy.

**Confirmed secondary: a business user asking a procedural question** of the SOP assistant
("how do I release a blocked delivery?"). Not support staff, uses only the assistant screen,
and must be told plainly when no SOP covers the question and when an answer would be unsafe
to give.

Confirmed 2026-11-02, when asked whether the scripted P10 demo audience should come first:
**the analyst at work comes first.** A stakeholder being walked through the demo uses the same
screens and is not a separate design target.

## Product Purpose

Shorten the distance between an incoming SAP support ticket and a defensible first action.
For one pasted ticket the product predicts a destination team, explains any SAP message code
it finds, surfaces similar past incidents, ranks likely root causes, and drafts resolution
steps in which every step cites the incident or SOP step it came from. Around that it keeps
three supporting workflows: a knowledge base of AI-drafted articles that a human approves, an
SOP chatbot for business users, and a report of where the SOP library has no coverage.

Success for the analyst is triaging a ticket end to end without leaving the screen, and being
able to open the source behind any sentence they are about to forward. Success for the project
is a demo that is honest about what it measured: it is a two-week, local, free-tier proof of
concept over synthetic data, and the numbers it reports are smoke tests of the pipeline, not
measures of real-world accuracy.

## Positioning

The mechanism a neighbouring tool could not truthfully copy is **a copilot that shows its own
working and its own doubt, with nothing to call home to.**

- Routing is a three-stage cascade (module → destination → L2/L3) whose intermediate stages,
  confidences and ranked alternatives are all exposed, rather than one asserted team.
- The deterministic results — routing, message lookup, retrieval, ranked causes — are computed
  before the response stream opens and arrive in its first event, so they are on screen before
  the model has written a word and they still arrive when the model is unreachable.
- Citations are checked against the text that was actually in the prompt: any the model
  invented are stripped and counted, and steps left without a citation are flagged rather than
  quietly presented as sourced.
- It runs entirely on a local 3B model on a CPU-only laptop. No paid API, no cloud service, no
  telemetry.

It is not an SAP product and must not borrow SAP's identity; "SAP" in the name describes the
system the tickets come from.

## Operating Context

- **Where:** an internal tool, on a company laptop, 1280–1680px, in a browser alongside the
  real ticketing system. It is never a public or marketing surface. Viewport scope confirmed
  2026-11-02: **laptop only.** No tablet or phone layout is required.
- **Alongside what:** the analyst's source of truth stays SolMan/ServiceNow. This product is a
  reading and drafting surface next to it; nothing is written back automatically.
- **Two run modes:** development (Vite on `:5173` proxying `/api` to FastAPI on `:8000`) and
  demo (`DEMO=1`, FastAPI serving `frontend/dist`). P10 defines a scripted click path through
  all five screens.
- **The machine is the constraint:** an 8 GB CPU-only laptop running one Ollama model at a
  time (`qwen2.5:3b`, `num_ctx` 4096). Generated text arrives slowly enough that streaming,
  perceived progress and cancellation are part of the product, not polish. An SQLite cache
  makes a repeated query fast, and the UI knows whether an answer was cached.
- **Five surfaces,** all Operate mode: Triage workspace (`/`, home and the most important
  screen), Incident explorer (`/incidents`), SOP assistant (`/assistant`), Knowledge base
  (`/knowledge`, tabs Drafts | Approved | Gaps), Results dashboard (`/results`).
- **Human review is a real step in the workflow:** KB drafts are approved by a person and
  editing an approved article returns it to draft; SOP content and message texts await SME
  validation; KPI 3–6 wait on SME grading sheets.

## Capabilities and Constraints

**Confirmed functionality** (live FastAPI surface): `/api/health`, `/api/triage`,
`/api/resolve` (stream), `/api/similar`, `/api/incidents` + `/api/incidents/{id}`,
`/api/message/detect` + `/api/message/{code}`, `/api/sops/{id}`, `/api/kb-draft` (stream),
`/api/kb` list/read/edit/approve, `/api/chat` (stream), `/api/gaps`, `/api/metrics`.

**Hard product constraints, in priority order:**

1. **Read-only.** Nothing writes back to SolMan or SAP. The app only reads local data files
   and its own local SQLite.
2. **Free and local only.** No paid APIs, no cloud services, no telemetry.
3. **All data is synthetic.** Every score is a pipeline smoke test. This must be stated in the
   UI, the README and every report, and must never be presented otherwise.
4. **The LLM writes in exactly three places:** resolution steps, KB drafts and chat answers.
   Routing, retrieval, likely causes, message lookup, gap detection and all scoring are
   deterministic code. The UI should not blur which is which.
5. **Streaming contract:** NDJSON, one event per line — `context` (all deterministic results)
   first, then `token`, then `final`, or `error`. An `error` after `context` must leave the
   deterministic results on screen.
6. **Leakage rule:** evaluation retrieves from the train split only; the demo may search all
   1,800 incidents.

**Terminology the UI uses as-is:** module (15: ABAP, BW, Basis, CS, FICO, HCM, IDM, MM, PLM,
PP, PS, QM, SD, UAM, WM); destination ("Own module team" or one of 7 shared teams); tier
(L2 | L3); support team; turnaround hours (1 business day = 8 h); incident id
(`TRN-FICO-001`, `SYN-SOL-01-001`); SOP id (`SOP-FICO-01`); citation forms `[INC:<id>]` and
`[SOP:<id>#<step>]`.

**Data shapes:** 1,800 incidents (1,500 TRN + 300 SYN); 90 SOPs × 6 steps; 90 message codes,
of which 17 are not standard SAP message keys (dump names, transaction markers, IDM codes); 60
knowledge clusters of which 12 are currently gaps; 33 held-out chatbot questions (30 grounded,
3 that must be declined).

**Explicitly undecided / not yet true:**

- SME grading has not been collected, so KPI 3, 4, 5 and 6 have no values and
  `retrieval.sme_hit_rate` is null. Screens must render "Not run yet" with the command that
  produces the number — not a zero and not a blank.
- Routing accuracy currently misses its targets: module 0.810 against a 0.85 target, exact team
  0.400 against 0.60 (it does beat the 0.06 majority baseline). This is a product fact the UI
  must respect rather than style around — see Product Principles.
- No connector to a real ticketing system, no real tickets, no verified message texts and no
  approved SOPs exist. Future work must not imply any of them.

## Brand Commitments

- **Name:** SAP Support Copilot. No logo or wordmark asset exists.
- **Voice (the user's binding brief):** calm, precise, evidence-first enterprise tool.
  Information-dense but legible — tables, chips, side drawers. Not a marketing site.
- **Honesty markers that must stay visible but not alarming.** Four exact strings, quoted here
  as literal UI copy:
  - `Synthetic demo data` — global.
  - `Unverified` — SAP message codes.
  - `Draft SOP: SME validation required` — SOP content.
  - `AI draft` — KB articles until approved.
- **Binding exclusions the user named:** no generic SaaS hero; no purple/blue gradients; no
  glassmorphism; no emoji; not oversized rounded cards everywhere; no imitation of SAP Fiori
  or any real company's branding.
- **Both light and dark themes are required**, system default, the choice persisted in
  `localStorage` inside try/catch.

Recorded as given. Choosing the palette, type and components that satisfy this is later visual
work, not product truth.

## Evidence on Hand

Real and usable:

- `data/unified_incidents_1800.csv` — 1,800 labelled incidents with splits, teams, root causes
  and resolutions; the corpus behind every screen.
- `data/raw/SAP_SolMan_SOP_Steps_540.csv` — 90 SOPs × 6 steps with transaction hints, all
  marked "Draft - SME validation required".
- `data/raw/SAP_SolMan_Labeled_Incidents_300.xlsx` — sheets `Message_Catalog` (90 codes, all
  unverified) and `SOP_Catalog`.
- `data/chatbot_test_set_33.csv` — held-out chatbot test set. Test only; never used for tuning.
- `backend/eval/results/metrics.json` — the only numbers any screen or document may quote,
  including per-module accuracy, a 15×15 module confusion matrix, retrieval hit rates at three
  thresholds, message detection and SOP-link accuracy, and `generated_at` timestamps.
- `data/index/gaps.json` — 60 clusters, 12 flagged as uncovered, with a calibrated threshold.

Absences future work must not fabricate: no real customer tickets, no verified SAP message
texts, no SME-approved SOPs, no SME grades, no testimonials, customers, benchmarks, pricing,
licensing or deployment claims, and no real-world accuracy figures.

## Product Principles

1. **Evidence before assertion.** Every generated claim carries a chip to the incident or SOP
   step it came from, and that chip opens the source. A step with no valid citation is flagged,
   not hidden; invented citations are stripped and counted in view.
2. **Deterministic first, generated second.** The screen must be useful before the model
   speaks, and must stay useful if the model never does. Routing, message, causes and similar
   incidents land on the first event; an LLM failure is an inline condition, never a blank page.
3. **Show the doubt at its real size.** Honest confidence percentages, the cascade's three
   stages with their ranked alternatives rather than one asserted team, low-confidence and
   fallback states given their own treatment, and measured numbers shown against their targets
   — including the two currently missed.
4. **Synthetic provenance is permanent, calm and legible.** The four honesty markers are part
   of the interface, not a disclaimer to be minimised, and never styled as alarm.
5. **Built for the analyst's hundredth ticket, not their first.** Density, keyboard-complete
   flows, stable layout under streaming, and no motion or ornament that costs a repeat user
   time.

## Accessibility & Inclusion

**Standard, confirmed 2026-11-02: WCAG 2.2 AA.** Future work is audited against it.

Product-specific requirements from the user's brief, all binding:

- Full keyboard use: `Ctrl+Enter` runs, `Esc` closes a drawer and returns focus to the chip
  that opened it, `Enter` sends in chat and `Shift+Enter` adds a newline.
- Visible focus everywhere.
- `aria-live` for streaming text, so an answer arriving token by token is announced rather than
  silently filling in.
- Light and dark themes both intentional, both meeting AA contrast.
- AA's use-of-colour criterion applies squarely to this product's riskiest displays: the 15×15
  confusion-matrix heatmap, pass/fail KPI tiles, confidence chips, tier and gap status. Each
  needs a non-colour carrier — label, value, pattern or text.
