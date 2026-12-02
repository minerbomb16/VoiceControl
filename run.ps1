#!/usr/bin/env pwsh
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
try {
    uv run voicescope
} catch {
    Write-Host ""
    Write-Host "Could not start VoiceScope." -ForegroundColor Red
    Write-Host "Try: uv sync" -ForegroundColor Yellow
    Read-Host "Press Enter to close"
}
