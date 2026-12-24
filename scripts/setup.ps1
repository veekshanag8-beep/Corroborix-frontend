<#
.SYNOPSIS
  Install the backend and frontend dependencies from their lockfiles.
.DESCRIPTION
  Needs uv (or Python 3.11+) and Node.js 20+. Installs only inside backend\.venv and
  frontend\node_modules. Does not start anything.
#>
[CmdletBinding()]
param()
. (Join-Path $PSScriptRoot "common.ps1")

if (-not (Get-Command npm.cmd -ErrorAction SilentlyContinue)) {
    throw "Node.js 20 or newer is required: https://nodejs.org"
}

Write-Host "Installing backend dependencies..."
Push-Location $Backend
try {
    if (Get-Command uv -ErrorAction SilentlyContinue) {
        uv sync --locked --extra dev
    } else {
        Write-Host "uv was not found; using Python and pip (versions come from pyproject.toml, not uv.lock)."
        if (-not (Test-Path $Python)) { python -m venv .venv }
        if ($LASTEXITCODE -eq 0) { & $Python -m pip install -e ".[dev]" }
    }
    if ($LASTEXITCODE -ne 0) { throw "Backend installation failed." }
} finally {
    Pop-Location
}

Write-Host "Installing frontend dependencies..."
Push-Location $Frontend
try {
    npm.cmd ci --no-audit --no-fund
    if ($LASTEXITCODE -ne 0) { throw "Frontend installation failed." }
    if (-not (Test-Path ".env")) { Copy-Item ".env.example" ".env" }
} finally {
    Pop-Location
}
Write-Host "Setup complete. Next: .\scripts\start.ps1 -PrometheusPath <path to prometheus.exe>"
