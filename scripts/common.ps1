# Shared by the scripts in this folder. Dot-source it; it starts nothing.

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Backend = Join-Path $Root "backend"
$Frontend = Join-Path $Root "frontend"
$RunDir = Join-Path $Root ".run"
$PidFile = Join-Path $RunDir "processes.json"
$Config = "examples/live.yaml"
$Python = Join-Path $Backend ".venv\Scripts\python.exe"

function Test-PortInUse([int]$Port) {
    $client = New-Object System.Net.Sockets.TcpClient
    try {
        return $client.ConnectAsync("127.0.0.1", $Port).Wait(500) -and $client.Connected
    } catch {
        return $false
    } finally {
        $client.Close()
    }
}

function Get-Text([string]$Url) {
    try {
        return (Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 3).Content
    } catch {
        return $null
    }
}

# Every service is identified by what it answers, not only by its port.
function Test-Service([string]$Url, [string]$Marker) {
    $text = Get-Text $Url
    if ($text -is [byte[]]) { $text = [System.Text.Encoding]::UTF8.GetString($text) }
    return ($null -ne $text) -and $text.Contains($Marker)
}

function Get-StartedProcesses {
    if (-not (Test-Path $PidFile)) { return @() }
    $data = Get-Content $PidFile -Raw | ConvertFrom-Json
    return @($data | ForEach-Object { $_ })
}

function Assert-BackendReady {
    if (-not (Test-Path $Python)) {
        throw "The backend environment is missing. Run .\scripts\setup.ps1 first."
    }
}

function Invoke-Corroborix([string[]]$Arguments) {
    Assert-BackendReady
    Push-Location $Backend
    try {
        & $Python -m corroborix.cli @Arguments
        if ($LASTEXITCODE -ne 0) { throw "corroborix $($Arguments[0]) failed (exit code $LASTEXITCODE)." }
    } finally {
        Pop-Location
    }
}
