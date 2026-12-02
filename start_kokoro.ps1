$ErrorActionPreference = 'Stop'
$repo = Join-Path $PSScriptRoot 'tools\Kokoro-FastAPI'
$python = Join-Path $repo '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    throw "Kokoro-FastAPI is not installed. Follow KOKORO_SETUP.md first."
}
$env:PYTHONUTF8 = '1'
$env:PROJECT_ROOT = $repo
$env:USE_GPU = 'true'
$env:PYTHONPATH = "$repo;$repo\api"
$env:MODEL_DIR = 'src/models'
$env:VOICES_DIR = 'src/voices/v1_0'
$env:WEB_PLAYER_PATH = Join-Path $repo 'web'
Push-Location $repo
try {
    & $python -m uvicorn api.src.main:app --host 127.0.0.1 --port 8880
} finally {
    Pop-Location
}
