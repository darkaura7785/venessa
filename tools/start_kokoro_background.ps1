$ErrorActionPreference = 'Stop'
$repo = Join-Path $PSScriptRoot 'Kokoro-FastAPI'
$python = Join-Path $repo '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Kokoro-FastAPI is not installed.' }
$env:PYTHONUTF8 = '1'
$env:PROJECT_ROOT = $repo
$env:USE_GPU = 'true'
$env:PYTHONPATH = "$repo;$repo\api"
$env:MODEL_DIR = 'src/models'
$env:VOICES_DIR = 'src/voices/v1_0'
$env:WEB_PLAYER_PATH = Join-Path $repo 'web'
$stdout = Join-Path $repo 'kokoro-server.stdout.log'
$stderr = Join-Path $repo 'kokoro-server.stderr.log'
$proc = Start-Process -FilePath $python -ArgumentList @(
    '-m', 'uvicorn', 'api.src.main:app', '--host', '127.0.0.1', '--port', '8880'
) -WorkingDirectory $repo -WindowStyle Hidden -RedirectStandardOutput $stdout `
  -RedirectStandardError $stderr -PassThru
Write-Output "Kokoro PID: $($proc.Id)"
for ($attempt = 0; $attempt -lt 90; $attempt++) {
    try {
        $health = Invoke-RestMethod 'http://127.0.0.1:8880/health' -TimeoutSec 2
        $health | ConvertTo-Json -Compress
        exit 0
    } catch {
        Start-Sleep -Seconds 2
    }
}
Get-Content $stderr -Tail 60
throw 'Kokoro FastAPI did not become healthy within 180 seconds.'
