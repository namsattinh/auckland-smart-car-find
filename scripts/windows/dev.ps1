# Optional Windows PowerShell helper for local development (the production system never depends on Windows).
# Usage:  powershell -ExecutionPolicy Bypass -File scripts\windows\dev.ps1 setup|test|start|enroll|collect
param([Parameter(Mandatory = $true)][string]$Command)
$ErrorActionPreference = "Stop"
$Root = Resolve-Path "$PSScriptRoot\..\.."
$env:ACF_DB_PATH = "$Root\.local\acf.db"
$env:ACF_BACKUP_DIR = "$Root\.local\backups"
if (-not $env:ACF_PROVIDERS) { $env:ACF_PROVIDERS = "fixture"; $env:ACF_ALLOW_FIXTURE_PROVIDER = "1" }
$env:PYTHONPATH = "$Root\backend"
New-Item -ItemType Directory -Force "$Root\.local" | Out-Null
$Py = "$Root\.venv\Scripts\python.exe"
switch ($Command) {
  "setup" {
    uv venv -p 3.12 "$Root\.venv"
    $env:VIRTUAL_ENV = "$Root\.venv"
    uv pip sync "$Root\backend\requirements.txt" "$Root\backend\requirements-dev.txt"
    & $Py -m acf.cli migrate
  }
  "test" { Push-Location "$Root\backend"; & $Py -m pytest -q; Pop-Location }
  "start" { & "$Root\.venv\Scripts\uvicorn.exe" --factory acf.api:app_factory --host 127.0.0.1 --port 8765 }
  "worker" { & $Py -m acf.worker }
  default { & $Py -m acf.cli $Command }
}
