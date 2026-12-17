"""Convenience wrapper to launch Roshi's Voice ID standalone CLI."""

import sys
from voice_id_mcp.cli import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
