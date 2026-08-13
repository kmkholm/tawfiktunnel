<#
    End-to-end test for TawfikTunnel (Windows / PowerShell).

      1. builds the CLI
      2. starts the Flask demo on $Port (if not already up)
      3. opens a tunnel with the CLI
      4. fetches the PUBLIC url and checks /health returns status "ok"

    Requires a reachable control server. With the default configuration this is
    the public tunnelto.dev service. To test against your own self-hosted
    server, set $env:CTRL_HOST / $env:CTRL_PORT before running.

    Usage:  ./scripts/test-tunnel.ps1 -Port 8000
#>
param([int]$Port = 8000)

$ErrorActionPreference = "Stop"
$Host_ = if ($env:CTRL_HOST) { $env:CTRL_HOST } else { "tunnelto.dev" }
$Root = Split-Path -Parent $PSScriptRoot
$Bin = Join-Path $Root "core\target\release\tawfiktunnel.exe"

$flask = $null
$tunnel = $null
try {
    Write-Host ">> Building CLI (release)..."
    Push-Location (Join-Path $Root "core")
    cargo build --release -p tawfiktunnel
    Pop-Location

    $healthy = $false
    try { $healthy = (Invoke-WebRequest "http://localhost:$Port/health" -UseBasicParsing -TimeoutSec 2).StatusCode -eq 200 } catch {}
    if (-not $healthy) {
        Write-Host ">> Starting Flask demo on port $Port..."
        $env:PORT = "$Port"
        $flask = Start-Process -PassThru -WindowStyle Hidden python `
            -ArgumentList (Join-Path $Root "examples\flask-demo\app.py")
        for ($i = 0; $i -lt 20; $i++) {
            try { if ((Invoke-WebRequest "http://localhost:$Port/health" -UseBasicParsing -TimeoutSec 2).StatusCode -eq 200) { break } } catch {}
            Start-Sleep -Milliseconds 500
        }
    }
    Write-Host ">> Local server is up."

    $log = New-TemporaryFile
    Write-Host ">> Opening tunnel..."
    $tunnel = Start-Process -PassThru -WindowStyle Hidden -RedirectStandardOutput $log `
        -RedirectStandardError "$log.err" $Bin -ArgumentList "--port", "$Port"

    $url = $null
    $pattern = "https?://[a-zA-Z0-9-]+\.$([regex]::Escape($Host_))"
    for ($i = 0; $i -lt 30; $i++) {
        $text = (Get-Content $log, "$log.err" -Raw -ErrorAction SilentlyContinue)
        $m = [regex]::Match($text, $pattern)
        if ($m.Success) { $url = $m.Value; break }
        Start-Sleep -Seconds 1
    }

    if (-not $url) {
        Write-Host "FAIL: could not obtain a public URL."
        Get-Content $log, "$log.err" -ErrorAction SilentlyContinue
        exit 1
    }

    Write-Host ">> Public URL: $url"
    Start-Sleep -Seconds 2
    $resp = (Invoke-WebRequest "$url/health" -UseBasicParsing -TimeoutSec 15).Content
    if ($resp -match '"status":"ok"') {
        Write-Host "PASS: public URL served the local Flask app."
        exit 0
    } else {
        Write-Host "FAIL: public URL did not return a healthy response."
        exit 1
    }
}
finally {
    if ($tunnel) { Stop-Process -Id $tunnel.Id -ErrorAction SilentlyContinue }
    if ($flask) { Stop-Process -Id $flask.Id -ErrorAction SilentlyContinue }
}
