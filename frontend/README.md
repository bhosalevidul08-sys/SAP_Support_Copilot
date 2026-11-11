# SAP Support Copilot frontend

React and TypeScript frontend for triage, incident search, the SOP assistant, knowledge articles and evaluation results.
All data is synthetic; scores are pipeline smoke tests, not real-world accuracy.

From this directory:

```sh
npm install
npm run gen:api  # backend running at http://localhost:8000
npm run dev     # http://localhost:5173, /api proxied to :8000
npm run build
npm run lint
npm test
```

Vite requires modern Node. This project includes Node 22 as a development-only tool
because this laptop has system Node 20.11. npm scripts select the local runtime.
For fresh setup, use Node 22.12+ (`.nvmrc` is provided); include optional dependencies
so Windows native Vite/Tailwind/linter bindings install correctly. TypeScript is pinned
to v5 for the API generator's peer dependency. `oxlint` comes from the Vite template.

`src/api/schema.d.ts` is generated, not hand-edited. `client.ts` infers GET/POST bodies,
path/query parameters and JSON responses from it. P6 KB/gaps/metrics have dynamic JSON
response schemas; their field values remain `unknown` until consumers narrow them.
Chat/KB events validate the common envelope; resolution event types are also exported
from the generated schema. Streaming hooks own cancellation, stale-request protection,
context/text/final/error/status state and KB query invalidation on draft completion.

