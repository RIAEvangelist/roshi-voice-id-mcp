"""Roshi's Voice ID MCP — Shared Local Voice Recognition & Deduplicated Voiceprint Registry.

Provides one canonical, 100% local voiceprint vault so multiple apps and Roshi MCPs
(`roshi-live-chat-mcp`, `roshi-transcription-mcp`, `roshi-recorder-mcp`, `roshi-ftr-mcp`,
`roshi-google-meet-mcp`, `roshi-audio-sentiment-mcp`, `roshi-speech-mcp`, `roshi-emissary-mcp`,
Arcane OS apps, Hermes, OpenClaw, Codex, Claude Code, Antigravity, and custom scripts)
can identify and verify speakers without ever duplicating enrollment audio or training sets.
"""

from __future__ import annotations

__version__ = "0.1.0"

SERVICE_ID = "roshi-voice-id-mcp"
SERVICE_NAME = "Roshi's Voice ID MCP"
SERVICE_BLURB = (
    "100% local shared voice recognition, speaker verification, content-addressed "
    "voiceprint deduplication, and multi-app speaker identity registry."
)
LOCAL_HOSTNAME = "roshi.voice-id.local"
DEFAULT_PORT = 8817
CANONICAL_URL = f"https://{LOCAL_HOSTNAME}/"
VOICEID_SCHEMA_VERSION = "roshi.voiceid.v1"
