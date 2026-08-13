<#
    Build the TawfikTunnel GUI on Windows.

    Prerequisites (install once):
      * Rust           https://rustup.rs
      * Node.js LTS    https://nodejs.org
      * WebView2 Runtime (preinstalled on Windows 11)
      * Visual Studio Build Tools with "Desktop development with C++"

    Usage:  ./scripts/build-windows.ps1
#>
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot

if (-not (Get-Command cargo -ErrorAction SilentlyContinue)) {
    throw "Rust (cargo) not found. Install from https://rustup.rs and re-open the terminal."
}
if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
    throw "Node.js not found. Install the LTS from https://nodejs.org."
}

Write-Host ">> Generating icons..."
node (Join-Path $Root "scripts\make-icons.js")

Write-Host ">> Building GUI bundles..."
Set-Location (Join-Path $Root "gui")
npm install
npm run build

Write-Host ">> Done. Installers are in gui\src-tauri\target\release\bundle\"
Write-Host "   (.msi and .exe / NSIS)"
