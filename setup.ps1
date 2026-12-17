#!/usr/bin/env pwsh
$ErrorActionPreference = "Stop"
Write-Host "Setting up Roshi's Voice ID MCP (https://roshi.voice-id.local/)..."
python "$PSScriptRoot\bootstrap_mcp.py" --cli doctor
Write-Host "Done! Launch Studio with: python bootstrap_mcp.py --cli hosting open-dashboard"
