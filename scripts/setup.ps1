# Installs backend and frontend dependencies and builds the app.
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$python = Join-Path $root "backend\.venv\Scripts\python.exe"

function Assert-Ok($step) { if ($LASTEXITCODE -ne 0) { throw "$step failed (exit code $LASTEXITCODE)" } }

if (-not (Test-Path $python)) {
    python -m venv (Join-Path $root "backend\.venv"); Assert-Ok "Creating the virtual environment"
}
& $python -m pip install --quiet -r (Join-Path $root "backend\requirements.txt"); Assert-Ok "pip install"
& $python -m playwright install chromium; Assert-Ok "Installing Chromium"
npm --prefix (Join-Path $root "frontend") ci --no-audit --no-fund; Assert-Ok "npm ci"
npm --prefix (Join-Path $root "frontend") run build; Assert-Ok "Frontend build"

$envFile = Join-Path $root ".env"
if (-not (Test-Path $envFile)) { Copy-Item (Join-Path $root ".env.example") $envFile }
Write-Host "Ready. Start with: scripts\run.ps1 -Sample"
