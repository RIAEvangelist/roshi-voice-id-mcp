---
name: roshi-voice-id-mcp
description: >-
  100% local shared voice recognition, speaker verification, content-addressed voiceprint
  deduplication, and multi-app speaker identity registry (`https://roshi.voice-id.local/`,
  port 8817) aligned with `roshi-face-id-mcp` (`shared/person_registry.json` &
  `roshi.identity.v1`). Use whenever enrolling a person's voice once for multiple apps,
  identifying who is speaking (1:N), verifying a claimed speaker (1:1), mapping diarization
  clusters to canonical names, or opening Voice ID Studio.
---

# Roshi's Voice ID MCP (`roshi-voice-id-mcp`)

A single canonical, 100% local voiceprint vault so multiple apps and Roshi MCPs
(`roshi-live-chat-mcp`, `roshi-transcription-mcp`, `roshi-recorder-mcp`, `roshi-ftr-mcp`,
`roshi-google-meet-mcp`, `roshi-audio-sentiment-mcp`, `roshi-speech-mcp`, `roshi-emissary-mcp`,
Arcane OS apps, Hermes, OpenClaw, Codex, Claude Code, and Antigravity) recognize voices
without duplicating enrollment audio or training datasets.

## Canonical Endpoints & Contracts

- **Studio Dashboard & REST/SSE API**: `https://roshi.voice-id.local/` (Port `8817`, `auto_start=False`)
- **Shared Person Registry**: `<TWiN/Roshi-MCP>/shared/person_registry.json` (`roshi.person_registry.v1`, shared natively with `roshi-face-id-mcp` at `https://roshi.face-id.local/`)
- **Recognition Envelope**: `roshi.identity.v1` (`modality: "voice"`)
- **Agent Board Channel**: `identity` (`identity.voice.recognized`, `identity.voice.enrolled`, `identity.voice.unknown`, `identity.voice.profile_updated`)

## Key MCP Tools

| Tool | Purpose |
|---|---|
| `voice_id_doctor` | Inspect vault stats, dedup savings, local engines, and connected siblings |
| `enroll_voice` | Enroll a person's audio file/segment/PCM with automatic SHA-256 deduplication |
| `enroll_from_segments` | Batch-enroll multiple timestamped speaker segments from one recording |
| `identify_speaker` | 1:N voice recognition returning ranked candidates + `roshi.identity.v1` |
| `verify_speaker` | 1:1 speaker verification against a claimed person with impostor margin |
| `identify_timeline` | Map multi-speaker diarization clusters (`D0`, `D1`, ...) to canonical people |
| `list_speakers` / `get_speaker` | FTS5 search & inspect voiceprint samples, centroids, and Face ID links |
| `manage_speaker` | Upsert metadata, link external app IDs, merge duplicates, or delete (dry-run safe) |
| `register_client_app` | Register consuming apps & track cross-app dedup savings |
| `manage_engines` | Switch/download optional local ONNX neural engines (`WeSpeaker`, `CAM++`, `TitaNet`) & re-embed |
| `manage_voiceprint_bundle` | Export/import portable SHA-256 voiceprint bundles (embeddings-only by default) |
| `manage_privacy_policy` | Inspect/update biometric privacy & ignore policy (respects CLI locks) |
| `manage_hosting` / `open_dashboard` | Control Local-Only / opt-in Intranet LAN hosting & open Voice ID Studio |

## Drop-In HTTP Integration for Any Local App

```bash
curl -k -X POST https://roshi.voice-id.local/api/v1/identify \
  -H "Content-Type: application/json" \
  -d '{"audio_path": "/path/to/clip.wav", "app_id": "my-app"}'
```
