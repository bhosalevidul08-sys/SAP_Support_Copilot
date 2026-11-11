$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
if (-not (Test-Path -LiteralPath '.venv/Scripts/Activate.ps1' -PathType Leaf)) {
    throw 'Missing venv. Run: python -m venv .venv and install backend/requirements.txt'
}
. ./.venv/Scripts/Activate.ps1
Push-Location backend
try {
    python -c 'from app.llm import reachable; raise SystemExit(0 if reachable(3.0) else 1)'
    if ($LASTEXITCODE -ne 0) { throw 'Ollama is not reachable. Start it with: ollama serve' }
} finally { Pop-Location }
$missing = $false
@(
    @('data/index/manifest.json', 'cd backend; python -m app.ingest --rebuild'),
    @('backend/models/routing.joblib', 'cd backend; python -m app.routing --train'),
    @('frontend/dist/index.html', 'cd frontend; npm run build')
) | ForEach-Object {
    if (-not (Test-Path -LiteralPath $_[0] -PathType Leaf)) {
        Write-Host "Missing $($_[0]). Run: $($_[1])"
        $missing = $true
    }
}
if ($missing) { throw 'Build the missing demo prerequisites above, then rerun this script.' }
Set-Location backend
Write-Host 'Open http://localhost:8000'
python -m app.serve
exit $LASTEXITCODE
