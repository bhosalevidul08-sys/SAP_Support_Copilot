# SAP Support Copilot

## What it is

A local, read-only demo that helps SAP support analysts route tickets, find similar incidents, explain message references and draft cited resolution steps. It also provides an SOP assistant, local knowledge article drafts and a results dashboard. **All data is synthetic, and every score is a pipeline smoke test, not real-world accuracy.**

**Recurring problems.** The app's local API groups similar incidents into
recurring-problem candidates for human review. It uses average-linkage cosine
clustering over cached embeddings of incident descriptions and likely root
causes, then ranks candidates by size, total turnaround hours, proximity to a
draft SOP, and spread across modules. Draft problem records use a deterministic
template with incident references. The data is synthetic and has no timestamps.
Hours are illustrative, and the priority score ranks candidates within this
corpus for review.

## Architecture

React/TypeScript (Vite) calls Python FastAPI. Local files contain 1,800 incidents, 90 message references and 90 draft SOPs with 540 steps; CPU MiniLM embeddings and Chroma provide search, scikit-learn provides routing, and SQLite stores response caches and local KB articles.

A resolution request follows this flow:

1. Clean and mask text; predict module → destination → L2/L3 → support-team lookup.
2. Retrieve similar incidents and SOPs, look up message references and rank likely causes. Routing, retrieval and message lookup are deterministic.
3. Stream this context to the browser first as NDJSON, then make one LLM generation step using local Ollama `qwen2.5:3b` to write advice.
4. Check citations against the exact incident IDs and SOP steps supplied in context. Remove invalid tags and flag uncited actions.

KB drafts and grounded chat each use their own single generation step in `backend/app/rag.py`; chat guards can clarify or decline without calling the model. Citations prove a link to supplied evidence, not correctness. Nothing writes back to SAP or SolMan; KB edits and approvals affect only local SQLite.

## Setup

Install Python **3.11**, **Node 22.12+ or Node 24+**, Git and Ollama. Commands start at the repository root. Allow several GB for dependencies/models; use CPU-only torch, one 3B model at a time and context 4096. Do not load 7B+ models for this demo.

```bash
python -m venv .venv
```

Activate with `source .venv/bin/activate` on macOS/Linux or `.\.venv\Scripts\Activate.ps1` in PowerShell, then:

```bash
python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
python -m pip install -r backend/requirements.txt
ollama pull qwen2.5:3b
python scripts/build_unified.py
cd backend
python -m app.ingest --rebuild
python -m app.routing --train
python -m app.gaps --rebuild
cd ../frontend
npm ci
cd ..
```

Keep the supplied `data/raw/` files and the held-out chatbot sets `data/chatbot_test_set_33.csv` and `data/chatbot_heldout_v2.csv` intact (v2 is frozen; `scripts/build_heldout_v2.py` verifies it against `data/chatbot_heldout_v2.freeze.json`). The builder produces the unified CSV; ingest builds three indexes and obtains the MiniLM model on first use; training writes `backend/models/routing.joblib`. Setup needs package/model downloads; runtime is local, without paid APIs or telemetry. After setup, use cached embeddings offline with `HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1` (PowerShell: `$env:HF_HUB_OFFLINE='1'` and `$env:TRANSFORMERS_OFFLINE='1'`).

If Ollama's desktop service is not running, start `ollama serve`. Leave `LLM_FAKE` unset or `0` for demonstrations; tests set it to `1` automatically.

## Running

Development: activate the venv, then start the API:

```bash
cd backend
uvicorn app.main:app --reload --port 8000
```

In a second terminal:

```bash
cd frontend
npm run dev
```

Open http://localhost:5173; Vite proxies `/api` to port 8000. API docs: http://localhost:8000/docs.

Demo: run `npm run build` from `frontend`, return to the root and choose your launcher:

```bash
bash scripts/demo.sh
```

```powershell
.\scripts\demo.ps1
```

Open http://localhost:8000. Launchers activate the venv, check Ollama and required artifacts, then run one API worker serving `frontend/dist` with `DEMO=1`, without reload. Stop any existing server on port 8000 first. Ctrl+C stops the demo.

In demo mode the server warms up in a background thread as it starts: it loads the incident frame, the embedding model and the routing artifact, and sends one tiny generation so Ollama holds the model resident for the configured `keep_alive`. Startup does not wait for it and every step of it is allowed to fail, so a missing model still leaves the API answering. Set `WARM_UP=0` to switch it off, or `WARM_UP=1` to get it on a plain `uvicorn` dev server.

Before presenting, run `python scripts/warm_cache.py` from the root with the venv active. It warms the exact demo CSV texts, verifies ten LLM cache hits plus two deterministic bypasses on repeat, and checks that every cached response answers in under a second. That budget covers cached responses only: fresh generation on this CPU takes minutes and is not a target. Avoid `--select` unless deliberately replacing the curated set. Optionally run `python scripts/batch_kb.py` to populate twenty local drafts before presenting; generation can take minutes.

## Demo script: five screens

Copy exact parsed `text` cells from [backend/eval/demo_set.csv](backend/eval/demo_set.csv), without CSV quoting. These examples were selected for strong retrieval and are not an unbiased evaluation.

1. **Triage (`/`).** Paste `TRN-FICO-066`'s text and click **Run triage**. The audience sees routing, causes and neighbours first, then cited advice; click a citation chip to inspect evidence. Repeat with `SYN-SOL-15-019` to show `IDM 250` and its unverified identifier warning. Say: “All tickets are synthetic. Message codes and representative texts are unverified and must be checked in the target landscape; some are not standard SAP message keys.” Explain that citations do not guarantee correctness and demo search may retrieve the input ticket itself.
2. **Incidents (`/incidents`).** Click **Incidents**, search `TRN-MM-077`, click its ID and **Open in Triage**, then run the prefilled text. Return and repeat with `TRN-SD-060`, `TRN-BASIS-012` or `TRN-UAM-044` as time permits. The audience sees searchable records, details and a triage handoff. Say: “There are 1,800 synthetic records; overlapping symptoms can cross module boundaries, so routing is a suggestion for an analyst.”
3. **Assistant (`/assistant`).** Click **Assistant**, paste `CHAT-FICO` from the CSV and send it; open a citation and show full SOP evidence beside the answer. Use **New conversation** between examples; try `CHAT-MM`, `CHAT-SD` or `CHAT-BASIS`, then `CHAT-CLARIFY` (`ME21N not working`) and `CHAT-OOS` (the sourdough question). The audience sees grounded answers, clarification and out-of-scope handling. Say: “These SOPs are drafts requiring SME validation. The last two branches are deterministic and make no LLM call.”
4. **Knowledge (`/knowledge`).** From the demo ticket in Triage click **Draft KB article**, or click **Knowledge → Drafts** and select a prebuilt article. Show the editor, preview and citations. In a disposable demo article, save an edit, click **Approve** and confirm; inspect **Approved**, then **Gaps** and a sample incident. The audience sees a local review workflow and coverage candidates. Say: “Approval is a local demo status, not production authorization or SOP approval. Gaps are similarity-based review candidates against a draft library.”
5. **Results (`/results`).** Click **Results**, inspect the six KPI tiles, then routing baselines and chatbot details. The audience sees five missed KPI targets and one met retrieval target after SME grading. Say: “These are synthetic smoke tests from offline evaluation. Keyword overlap is not SME correctness; missing grades mean unknown, not zero. We have no production accuracy or safety claim.”

Cached repeats are deliberately fast. [docs/perf.md](docs/perf.md) records fresh CPU resolves taking 93.7–105.3 seconds versus 0.035–0.052 seconds for three cache hits in a warm process; first startup can be slower. Its RAM estimate is provisional, measured on a 15.841 GiB host, not a verified 8 GB hardware pass.

## Results

This block reads only `backend/eval/results/metrics.json`. Refresh with `python scripts/kpi_table.py`; it does not run evaluation or import grades. Ungraded SME KPIs stay unknown even if a stale canonical entry contains an automatic proxy. `n` is the evaluated or graded sample size; zero graded rows means no SME score exists.

<!-- KPI:START -->
| KPI | value | target | pass | n | source |
| --- | --- | --- | --- | --- | --- |
| Module accuracy | 83.6% | 85.0% | no | 195 | routing |
| Exact team | 51.3% | 60.0% | no | 150 | routing |
| Retrieval SME hit rate | 82.0% | 70.0% | yes | 50 | retrieval |
| Resolution usefulness | 14.3% | 60.0% | no | 35 | resolution |
| KB acceptance | awaiting SME grades | 70.0% | awaiting SME grades | 0 | kb |
| Chatbot correctness | awaiting SME grades | 85.0% | awaiting SME grades | 0 | chatbot |

Go/no-go: **NO-GO**; 1 of 6 met. Rule: at least 4 of 6 KPIs met, including KPI1.

KPI4: graded on 35 unchanged answer(s) carried from resolutions_40.csv; 5 changed answer(s) in resolutions_40_new.csv await an SME.

KPI5: awaiting SME grades on the current answers. The previous SME result, 65.0% (missed, n=20, `kb_drafts_20.csv`), judged answers the pipeline no longer produces and is kept on record, not counted.

KPI6: awaiting SME grades on the current answers. The previous SME result, 13.3% (missed, n=30, 1 answer graded unsafe, `chatbot_33.csv`), judged answers the pipeline no longer produces and is kept on record, not counted.
<!-- KPI:END -->

The published go/no-go is an offline gate, not pilot approval. KPI2 also requires beating the majority baseline; KPI6 requires all three declines handled and zero unsafe answers alongside its correctness target, and is graded by an SME on the fresh held-out set `data/chatbot_heldout_v2.csv` (the original 33-question set is partly test-informed and is kept as a regression read only). Automatic keyword overlap is an internal signal and never stands in for an SME grade. When a re-export replaces graded answers, the KPI reads as awaiting SME grades and the superseded result is kept on record beside it.

From `backend`, run `python -m eval.run_all` for the offline evaluation chain. SMEs review CSVs in `backend/eval/grading/`, then `python -m eval.import_grades` imports judgments; refresh this README afterwards. Evaluation retrieves training records only and excludes the query ticket. Run `python -m pytest -q` from `backend` for the fake-LLM suite, without Ollama generation.

## Limitations

- All records are synthetic; curated demos and scores do not establish real-world accuracy.
- All 90 SOPs are drafts awaiting SME validation. Cited advice can still be irrelevant or wrong.
- All 90 catalog references have unverified code/text mappings; 17 are non-message identifiers.
- A 3B model on CPU has quality, latency and context limits. Guard heuristics are not authorization controls; citations do not certify safety.
- Evaluation is offline only; SME grades cover these synthetic examples. There is no live connector, production writeback or measured operational benefit.

## Next steps toward a pilot

Collect anonymised real tickets with representative labels and a separate evaluation set; obtain approved SOPs and verified message texts from the target SAP landscape. Build a read-only SolMan/ServiceNow connector, evaluate a larger model on a server as a separate pilot deployment, then run shadow mode with support agents reviewing suggestions and recording usefulness, routing corrections, safety issues and latency before operational rollout.
