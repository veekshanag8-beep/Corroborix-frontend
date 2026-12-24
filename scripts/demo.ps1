<#
.SYNOPSIS
  Trigger one demo fault, investigate it, export a report and clear the fault.
.DESCRIPTION
  Uses only the existing Corroborix CLI. This is the only script that triggers a fault, and
  only when you run it. Start the services first with .\scripts\start.ps1.
.PARAMETER Scenario
  A scenario defined in backend\examples\live.yaml.
#>
[CmdletBinding()]
param(
    [ValidateSet("pool_exhaustion", "error_burst", "latency_spike")]
    [string]$Scenario = "pool_exhaustion",
    [int]$WaitSeconds = 25
)
. (Join-Path $PSScriptRoot "common.ps1")
if (-not (Test-Service "http://127.0.0.1:8100/health" "corroborix-demo-service") -or
    -not (Test-Service "http://127.0.0.1:9090/-/healthy" "Prometheus")) {
    throw "The demo service and Prometheus must be running. Run .\scripts\start.ps1 first."
}

# Right after startup, or after an earlier fault, a rule can still be firing. Triggering then
# would mix that condition with this scenario.
Write-Host "Waiting until no detection rule is firing..."
$deadline = (Get-Date).AddSeconds(120)
while ($true) {
    $text = Get-Text "http://127.0.0.1:8000/api/telemetry?window=5m"
    if (-not $text) { throw "The dashboard API does not answer. Run .\scripts\start.ps1 first." }
    $detector = ($text | ConvertFrom-Json).data.detector
    if ($detector -and $detector.evaluated -and -not @($detector.firing).Count) { break }
    if ((Get-Date) -gt $deadline) {
        throw "A detection rule was still firing after 2 minutes. Is a demo fault still active?"
    }
    Start-Sleep -Seconds 3
}

Write-Host "Recording the healthy state..."
Invoke-Corroborix @("run", "--config", $Config, "--polls", "1") | Out-Null

Write-Host "Triggering demo fault '$Scenario' and waiting $WaitSeconds s for telemetry..."
Invoke-Corroborix @("fault-trigger", "--config", $Config, "--scenario", $Scenario) | Out-Null
try {
    Start-Sleep -Seconds $WaitSeconds
    Write-Host "Running detection, investigation and diagnosis..."
    Invoke-Corroborix @("run", "--config", $Config, "--polls", "8", "--interval", "1") | Out-Null
} finally {
    Invoke-Corroborix @("fault-trigger", "--config", $Config, "--scenario", $Scenario, "--disable") | Out-Null
    Write-Host "Fault cleared."
}

$run = Get-Content (Join-Path $Backend "runs\live\latest.json") -Raw -Encoding UTF8 | ConvertFrom-Json
Write-Host ""
Write-Host "Run:        $($run.run_id)"
Write-Host "Outcome:    $($run.outcome)"
if ($run.diagnosis) {
    Invoke-Corroborix @("report-export", "--config", $Config, "--run-id", $run.run_id,
        "--output-dir", "runs/live/reports", "--format", "both") | Out-Null
    Write-Host "Incident:   $($run.incident_id)"
    Write-Host "Diagnosis:  $($run.diagnosis.status), confidence $($run.diagnosis.confidence_grade)"
    Write-Host "Leading:    $($run.diagnosis.leading_hypothesis_id)"
    Write-Host "Stability:  $($run.fragility.result.removal_stability.status) (report-only)"
    Write-Host "Report:     backend\runs\live\reports\$($run.run_id).report.md"
    Write-Host "Dashboard:  http://127.0.0.1:5173/diagnosis/$($run.incident_id)"
} else {
    Write-Host "No new incident. The condition may still be tracked from an earlier run."
}
