$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ProjectRoot

function Require-Command([string]$Name, [string]$InstallHint) {
    if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
        throw "$Name is required. $InstallHint"
    }
}

Require-Command 'py' 'Install Python 3.11 from https://www.python.org/downloads/windows/ and enable the Python launcher.'
$PyVersion = (& py -3.11 --version 2>&1 | Out-String).Trim()
if ($LASTEXITCODE -ne 0) { throw 'Python 3.11 was not found. Install Python 3.11 and rerun this setup.' }
Write-Host "Using $PyVersion"

if (-not (Test-Path '.venv\Scripts\python.exe')) {
    Write-Host 'Creating project virtual environment...'
    & py -3.11 -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Could not create .venv.' }
}
Write-Host 'Updating pip...'
& .\.venv\Scripts\python.exe -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw 'pip upgrade failed.' }

Write-Host 'Installing Vanessa Python dependencies...'
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'Python dependency installation failed.' }

Require-Command 'node' 'Install Node.js 22 LTS from https://nodejs.org/ and rerun this setup.'
Require-Command 'npm' 'Install Node.js 22 LTS from https://nodejs.org/ and rerun this setup.'
$NodeMajor = [int]((& node --version).Trim().TrimStart('v').Split('.')[0])
if ($NodeMajor -lt 22) { throw 'Vanessa Desktop requires Node.js 22 or newer. Install Node.js 22 LTS and rerun.' }
Write-Host 'Installing desktop interface dependencies...'
Push-Location (Join-Path $ProjectRoot 'VanessaDesktop')
try {
    & npm ci
    if ($LASTEXITCODE -ne 0) { throw 'Desktop dependencies installation failed.' }
    Write-Host 'Building Vanessa Desktop for Windows...'
    & npm run package:win
    if ($LASTEXITCODE -ne 0) { throw 'Vanessa Desktop packaging failed.' }
} finally { Pop-Location }

$VanessaExe = Join-Path $ProjectRoot 'VanessaDesktopRelease-VoiceTheme20261130\win-unpacked\Vanessa.exe'
if (-not (Test-Path -LiteralPath $VanessaExe -PathType Leaf)) {
    throw "Vanessa Desktop was not created: $VanessaExe"
}

if (-not (Test-Path '.env')) {
    Copy-Item '.env.example' '.env'
    Write-Host 'Created .env from the example. Add provider API keys there if your configuration requires them.'
}
if (-not (Test-Path 'mcp_servers.json') -and (Test-Path 'mcp_servers.example.json')) {
    Copy-Item 'mcp_servers.example.json' 'mcp_servers.json'
    Write-Host 'Created mcp_servers.json from the safe example. Configure optional MCP services as needed.'
}
Write-Host ''
Write-Host 'Setup completed. Start Vanessa with:' -ForegroundColor Green
Write-Host '  .\VanessaDesktopRelease-VoiceTheme20261130\win-unpacked\Vanessa.exe'
Write-Host 'The app starts its Python backend automatically.'
