#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
if [[ ! -f .venv/bin/activate ]]; then
  echo 'Missing venv. Run: python -m venv .venv and install backend/requirements.txt' >&2
  exit 1
fi
source .venv/bin/activate
if ! (cd backend && python -c 'from app.llm import reachable; raise SystemExit(0 if reachable(3.0) else 1)'); then
  echo 'Ollama is not reachable. Start it with: ollama serve' >&2
  exit 1
fi
missing=0
check_file() {
  if [[ ! -f "$1" ]]; then
    echo "Missing $1. Run: $2" >&2
    missing=1
  fi
}
check_file data/index/manifest.json 'cd backend && python -m app.ingest --rebuild'
check_file backend/models/routing.joblib 'cd backend && python -m app.routing --train'
check_file frontend/dist/index.html 'cd frontend && npm run build'
[[ $missing -eq 0 ]] || exit 1
cd backend
echo 'Open http://localhost:8000'
exec python -m app.serve
