<#
.SYNOPSIS
  Start the demo telemetry service, Prometheus, the dashboard API and the dashboard.
.DESCRIPTION
  A service that is already running is reused, so running this twice starts nothing twice.
  No fault is triggered and no diagnosis is run. Logs go to .run\.
.PARAMETER PrometheusPath
  Path to prometheus.exe. Defaults to $env:PROMETHEUS_BIN, then to prometheus on PATH.
.PARAMETER ArtifactDir
  Show the run artifacts in this folder instead of backend\runs\live.
.EXAMPLE
  .\scripts\start.ps1 -PrometheusPath C:\tools\prometheus\prometheus.exe
#>
[CmdletBinding()]
param(
    [string]$PrometheusPath = $env:PROMETHEUS_BIN,
    [string]$ArtifactDir = $env:CORROBORIX_ARTIFACT_DIR
)
. (Join-Path $PSScriptRoot "common.ps1")
Assert-BackendReady
if (-not (Test-Path (Join-Path $Frontend "node_modules"))) {
    throw "The frontend dependencies are missing. Run .\scripts\setup.ps1 first."
}
New-Item -ItemType Directory -Force $RunDir | Out-Null

if (-not $PrometheusPath) {
    $found = Get-Command prometheus -ErrorAction SilentlyContinue
    if ($found) { $PrometheusPath = $found.Source }
}
if ($PrometheusPath -and -not (Test-Path $PrometheusPath -PathType Leaf)) {
    throw "Prometheus was not found at '$PrometheusPath'."
}
if ($ArtifactDir) { $ArtifactDir = (Resolve-Path $ArtifactDir).Path }

$started = @(Get-StartedProcesses | Where-Object { Get-Process -Id $_.id -ErrorAction SilentlyContinue })

function Start-Service-Once($Name, [int]$Port, $Url, $Marker, $File, [string[]]$Arguments, $Folder) {
    if (Test-PortInUse $Port) {
        if (Test-Service $Url $Marker) {
            Write-Host ("{0,-16} already running on port {1}, reused" -f $Name, $Port)
            return
        }
        throw "Port $Port is in use by something that is not $Name. Stop it, then run this again."
    }
    $log = Join-Path $RunDir ($Name -replace " ", "-")
    $process = Start-Process -FilePath $File -ArgumentList $Arguments -WorkingDirectory $Folder `
        -WindowStyle Hidden -PassThru -RedirectStandardOutput "$log.out.log" -RedirectStandardError "$log.err.log"
    $script:started += [pscustomobject]@{
        name = $Name; id = $process.Id; started = $process.StartTime.ToUniversalTime().ToString("o")
    }
    ConvertTo-Json @($script:started) | Out-File $PidFile -Encoding utf8
    $deadline = (Get-Date).AddSeconds(60)
    while (-not (Test-Service $Url $Marker)) {
        if ($process.HasExited -or (Get-Date) -gt $deadline) {
            Get-Content "$log.err.log" -Tail 15 | Write-Host
            throw "$Name did not start. See $log.err.log"
        }
        Start-Sleep -Milliseconds 300
    }
    Write-Host ("{0,-16} started on port {1}" -f $Name, $Port)
}

Start-Service-Once "demo telemetry" 8100 "http://127.0.0.1:8100/health" "corroborix-demo-service" `
    $Python @("-m", "corroborix.cli", "start-demo", "--config", $Config) $Backend

if ($PrometheusPath -or (Test-PortInUse 9090)) {
    $data = Join-Path $RunDir "prometheus-data"
    Start-Service-Once "prometheus" 9090 "http://127.0.0.1:9090/-/healthy" "Prometheus" `
        $PrometheusPath @("--config.file=examples/prometheus.yml", "--web.listen-address=127.0.0.1:9090",
        "--storage.tsdb.path=`"$data`"") $Backend
} else {
    Write-Warning "Prometheus was not found, so there is no live telemetry. Pass -PrometheusPath or set PROMETHEUS_BIN."
}

$previous = $env:CORROBORIX_ARTIFACT_DIR
$env:CORROBORIX_ARTIFACT_DIR = $ArtifactDir
try {
    Start-Service-Once "dashboard api" 8000 "http://127.0.0.1:8000/health" '"service":"corroborix"' `
        $Python @("-m", "uvicorn", "corroborix.api.app:app", "--host", "127.0.0.1", "--port", "8000") $Backend
} finally {
    $env:CORROBORIX_ARTIFACT_DIR = $previous
}

$env:VITE_DATA_MODE = "api"
$env:VITE_API_BASE_URL = "http://127.0.0.1:8000"
$node = (Get-Command node.exe).Source
Start-Service-Once "dashboard" 5173 "http://127.0.0.1:5173/" "Corroborix" `
    $node @("node_modules/vite/bin/vite.js", "--host", "127.0.0.1", "--port", "5173", "--strictPort") $Frontend

Write-Host ""
Write-Host "Dashboard:  http://127.0.0.1:5173"
Write-Host "API docs:   http://127.0.0.1:8000/docs"
Write-Host "No fault is active. To run the demonstration: .\scripts\demo.ps1"
Write-Host "To stop what was started here:               .\scripts\stop.ps1"
