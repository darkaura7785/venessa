$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path -LiteralPath $PSScriptRoot).Path
$uiPath = Join-Path $projectRoot 'VanessaDesktop'
Push-Location $uiPath
try {
    npm install
    if ($LASTEXITCODE -ne 0) { throw 'Vanessa desktop dependencies could not be installed.' }
    npm run package:win
    if ($LASTEXITCODE -ne 0) { throw 'Vanessa desktop application packaging failed.' }
}
finally { Pop-Location }
$appPath = Join-Path $projectRoot 'VanessaDesktopRelease-VoiceTheme20261130\win-unpacked\Vanessa.exe'
if (-not (Test-Path -LiteralPath $appPath -PathType Leaf)) { throw "Vanessa application was not created: $appPath" }
Write-Output $appPath
