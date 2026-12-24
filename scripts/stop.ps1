<#
.SYNOPSIS
  Stop the services that start.ps1 started. Services it only reused keep running.
#>
[CmdletBinding()]
param()
. (Join-Path $PSScriptRoot "common.ps1")

$processes = @(Get-StartedProcesses)
if (-not $processes.Count) { Write-Host "start.ps1 has not started anything."; return }
[array]::Reverse($processes)
foreach ($entry in $processes) {
    $process = Get-Process -Id $entry.id -ErrorAction SilentlyContinue
    # Windows reuses process ids, so the start time must match as well.
    if ($process -and $process.StartTime.ToUniversalTime().ToString("o") -eq "$($entry.started)") {
        & taskkill.exe /PID $entry.id /T /F | Out-Null
        Write-Host "$($entry.name) stopped"
    } else {
        Write-Host "$($entry.name) was not running"
    }
}
Remove-Item $PidFile
