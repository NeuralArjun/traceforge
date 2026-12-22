# Runs TraceForge on http://127.0.0.1:8000. -Sample also starts the bundled sample shop.
param([switch]$Sample, [int]$Port = 8000)
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$python = Join-Path $root "backend\.venv\Scripts\python.exe"
if (-not (Test-Path $python)) { throw "Run scripts\setup.ps1 first." }

$shop = $null
if ($Sample) {
    $env:TRACEFORGE_LOCAL_TARGETS = "127.0.0.1:8765"
    $script = Join-Path $root "scripts\sample_site.py"
    $shop = Start-Process $python -ArgumentList "`"$script`"", "--port", "8765" -PassThru -WindowStyle Hidden
}
try {
    & $python -m uvicorn app.main:app --app-dir (Join-Path $root "backend") --host 127.0.0.1 --port $Port
}
finally {
    if ($shop -and -not $shop.HasExited) { Stop-Process -Id $shop.Id -Confirm:$false }
}
