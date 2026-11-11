# T10 performance check

All data is synthetic; these are pipeline smoke tests, not real-world accuracy.

Measured 2026-11-04T15:13:37.144063+00:00; Windows-10-10.0.22631-SP0; Python 3.11.4, psutil 7.2.2.

Method: in-process `rag.resolve_stream`, DEMO=1, real CPU-only Ollama. No additional server was started. Times use perf_counter from before eager context construction to each event; first token means first non-final stream chunk. Imports are excluded; the first row includes lazy pipeline initialization. Remaining rows share a warm Python process. No forced Ollama unload/reload.

Non-demo TEST selection: first three incident IDs in lexical order after excluding all demo resolves. `use_cache=False` guarantees fresh generation even if prior evaluations cached a ticket; it also avoids response-cache writes. Demo selection: first three resolve rows, exact CSV text, normal cache enabled; final.cached asserted true. This is demo retrieval (all splits), not a retrieval evaluation.

Model `qwen2.5:3b`; options `{'temperature': 0.2, 'num_ctx': 4096, 'num_predict': 600, 'num_gpu': 0}`; k_incidents=5, k_sops=3.

| Ticket (TEST) | Response cache | Context s | First token s | Final s | Peak RSS GiB |
| --- | --- | ---: | ---: | ---: | ---: |
| SYN-SOL-01-018 | bypassed (fresh) | 3.192 | 75.583 | 103.195 | 0.226 |
| SYN-SOL-01-019 | bypassed (fresh) | 0.033 | 59.275 | 105.331 | 0.226 |
| SYN-SOL-01-020 | bypassed (fresh) | 0.037 | 63.806 | 93.721 | 0.222 |
| TRN-FICO-066 | hit | 0.046 | 0.052 | 0.052 | 0.223 |
| TRN-MM-077 | hit | 0.036 | 0.038 | 0.038 | 0.224 |
| TRN-SD-060 | hit | 0.033 | 0.035 | 0.035 | 0.224 |

RSS sampled every 10 ms with psutil for this Python process only, including loaded retrieval/embedding libraries and sampler overhead. Short peaks between samples may be missed; Ollama and any pre-existing server are separate processes.

Peak uncached Python RSS: **0.226 GiB**. Physical RAM: 15.841 GiB; available before runs: 1.441 GiB.

`ollama ps` before:
```text
NAME          ID              SIZE      PROCESSOR    CONTEXT    RUNNER      UNTIL
qwen2.5:3b    357c53fb659c    2.2 GB    100% CPU     4096       llamacpp    16 minutes from now
```

`ollama ps` after uncached resolves:
```text
NAME          ID              SIZE      PROCESSOR    CONTEXT    RUNNER      UNTIL
qwen2.5:3b    357c53fb659c    2.2 GB    100% CPU     4096       llamacpp    29 minutes from now
```

Ollama SIZE is the CLI's loaded-model footprint, not a sampled process RSS peak. Its decimal GB must not be silently equated with the binary GiB above.

Implementation-plan budget: OS + browser 3–4 GB, model about 2.5–3 GB, backend 0.5–1 GB (total 6–8 GB). Compare the measured footprints with these allowances; system-wide available RAM also reflects unrelated applications.

Uncached latency exceeds 60 seconds: recommend lowering `k_incidents` to **3** and `num_predict` to **450**, then rerunning latency and citation-quality checks. **No config was changed.**

Budget verdict: measured Python RSS is 0.243 decimal GB, below the backend's
0.5–1 GB allowance; the loaded model is 2.2 GB, below its 2.5–3 GB allowance.
Adding the assumed 3–4 GB OS/browser allowance gives approximately **5.44–6.44 GB**,
so these components provisionally fit the 8 GB budget. This is **not a verified
8 GB hardware pass**: psutil detects 15.841 GiB physical RAM, with only 1.441 GiB
available before the run. RSS is resident working set, not committed memory;
paging under pressure can make RSS look smaller. Other running applications are
outside the component estimate. Rerun on actual 8 GB hardware with one server,
one browser and a cold embedding query before declaring a RAM pass.

Existing embedding caches were retained; uncached refers to LLM response generation.
The embedding model need not load when its input vectors already exist. The three
mechanically selected fresh tickets all share FICO message F5A 005, so this small
sample is not representative of modules or prompt lengths. Ollama's internal
prompt-prefix cache was left enabled independently of the application cache.
The 300-test backend suite briefly overlapped the first request (33.62 s test run),
which can affect that row; subsequent rows ran after the suite finished.

Reproduce from repository root:

```powershell
.venv/Scripts/python.exe -u scripts/perf_check.py
```

The script overwrites this report with fresh measurements; retain run-specific
annotations separately if comparing runs. psutil 7.2.2 was installed and `psutil`
added to backend/requirements.txt because resident-memory sampling requires it.
Verification: all six streams emitted context/token/final; three fresh generations
and three cache hits verified through final.cached; backend pytest: 300 passed.
