#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
echo "Setting up Roshi's Voice ID MCP (https://roshi.voice-id.local/)..."
python3 "${SCRIPT_DIR}/bootstrap_mcp.py" --cli doctor
echo "Done! Launch Studio with: python3 bootstrap_mcp.py --cli hosting open-dashboard"
