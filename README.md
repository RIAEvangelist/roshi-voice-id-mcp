<!-- mcp-name: io.github.RIAEvangelist/roshi-voice-id-mcp -->

<p align="center">
  <a href="https://riaevangelist.github.io/roshi-voice-id-mcp/">
    <img src="assets/roshi-voice-id-mcp-header.png" alt="Roshi's Voice ID MCP — Shared Local Voice Recognition & Deduplicated Voiceprint Registry" width="100%" />
  </a>
</p>

<h1 align="center">Roshi's Voice ID MCP</h1>

<p align="center">
  <strong>100% local shared voice recognition, speaker verification &amp; content-addressed voiceprint registry — enroll once, recognize across every app with zero duplication.</strong>
</p>

<p align="center">
  <a href="https://riaevangelist.github.io/roshi-voice-id-mcp/">Documentation Site</a> ·
  <a href="https://riaevangelist.github.io/roshi-voice-id-mcp/integration.html">Multi-App Integration</a> ·
  <a href="https://riaevangelist.github.io/roshi-voice-id-mcp/privacy.html">Biometric Privacy</a> ·
  <a href="https://roshi.thewizardnexus.com/">Roshi MCP Storefront</a> ·
  <a href="https://thewizardnexus.com/">TWiN Hub</a> ·
  <a href="https://github.com/RIAEvangelist/roshi-voice-id-mcp">GitHub Repository</a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/version-0.1.0-d4a853?style=flat-square" alt="Version 0.1.0" />
  <img src="https://img.shields.io/badge/python-%3E%3D3.10-38bdf8?style=flat-square" alt="Python >= 3.10" />
  <img src="https://img.shields.io/badge/MCP-stdio%20%2B%20REST%20%2B%20SSE-08101c?style=flat-square&labelColor=d4a853" alt="MCP" />
  <img src="https://img.shields.io/badge/AI%20Hosts-Hermes%20%7C%20Antigravity%20%7C%20Claude%20%7C%20Codex%20%7C%20VS%20Code-38bdf8?style=flat-square" alt="AI Hosts" />
  <img src="https://img.shields.io/badge/platforms-Windows%20%7C%20macOS%20%7C%20Linux-34d399?style=flat-square" alt="Platforms" />
  <img src="https://img.shields.io/badge/license-MIT-d4a853?style=flat-square" alt="MIT License" />
</p>

<p align="center">
  <strong>Available On:</strong>
  <a href="https://github.com/RIAEvangelist/roshi-voice-id-mcp">GitHub</a> ·
  <a href="https://pypi.org/project/roshi-voice-id-mcp/">PyPI</a> ·
  <a href="https://registry.modelcontextprotocol.io/">Official MCP Registry</a> ·
  <a href="https://glama.ai/mcp/servers/@RIAEvangelist/roshi-voice-id-mcp">Glama Directory</a>
</p>

> **100% Local-First Notice:** `roshi-voice-id-mcp` is designed to be **installed and run locally on your own machine, device, or private server** — never as a cloud SaaS. Voice enrollment clips, speaker embeddings, and person records stay strictly on hardware you control (`https://roshi.voice-id.local/`, `local_only` by default; optional Bearer-authenticated Intranet/LAN hosting is opt-in only).

---

## Why Roshi's Voice ID MCP?

Every audio app — live voice chat, diarized transcription, courtroom recordings, meeting assistants, voice emotion trackers, and custom local tools — usually builds its own isolated speaker-training folder, duplicating the exact same voice samples over and over.

**Roshi's Voice ID MCP** gives your entire local AI ecosystem **one canonical, content-addressed voiceprint registry**:

- **Zero-Duplication Content-Addressed Storage**: Every enrollment clip is hashed by normalized 16 kHz PCM SHA-256 + perceptual acoustic fingerprint. If `roshi-recorder-mcp` and `roshi-transcription-mcp` submit the same recording segment, `roshi-voice-id-mcp` deduplicates it automatically (`deduplicated: true`), tracks provenance across apps, and never duplicates audio or training embeddings.
- **Shared Cross-Modal Person Identity (`roshi.person_registry.v1`)**: Syncs atomically with `<TWiN/Roshi-MCP>/shared/person_registry.json` alongside twin sibling **`roshi-face-id-mcp`** (`https://roshi.face-id.local/`, port `8818`), so Voice ID and Face ID resolve to the exact same canonical `person_id` (`per_...`).
- **100% Local Multi-Backend Voiceprint Engines**:
  - **Built-in `acoustic_v1` (96-dim)**: Always ready with zero external model downloads (VAD + 24-band log-mel timbre + 16-dim MFCC/delta + pitch $F_0$ autocorrelation + spectral shape).
  - **Optional Neural ONNX (`onnxruntime`, ~0 MB VRAM)**: One-click local download of **WeSpeaker ResNet34-LM (256-dim)**, **3D-Speaker CAM++ (512-dim)**, or **NVIDIA NeMo TitaNet-Small (192-dim)** — plus one-click `reembed_all` to upgrade every stored canonical clip cleanly without re-recording anyone.
- **First-Class Hermes, OpenClaw & Open-Source AI Support**: Standard **MCP (`stdio`)**, standalone **CLI (`roshi-voice-id-cli`)**, and **HTTPS REST + SSE API** (`https://roshi.voice-id.local/`, port `8817`) with zero vendor lock-in.
- **Drop-In Sibling Integration**: Pre-aligned with `roshi-live-chat-mcp`, `roshi-face-id-mcp`, `roshi-transcription-mcp`, `roshi-recorder-mcp`, `roshi-ftr-mcp`, `roshi-audio-sentiment-mcp`, `roshi-google-meet-mcp`, and `roshi-agent-board-mcp` (`identity.voice.*` events).

---

## Quick Start

### 1. Run Setup / Doctor (Zero-Touch Venv Bootstrap)

```bash
# Windows (PowerShell)
.\setup.ps1

# macOS / Linux
./setup.sh
```

### 2. Connect to Hermes, Antigravity, OpenClaw, Claude Code, Codex, or VS Code

```json
{
  "mcpServers": {
    "roshi-voice-id-mcp": {
      "command": "python",
      "args": ["bootstrap_mcp.py"]
    }
  }
}
```

### 3. Open Voice ID Studio & Call from Any App

```bash
# Start daemon and open Voice ID Studio (https://roshi.voice-id.local/)
python bootstrap_mcp.py --cli hosting open-dashboard

# Enroll once (from any app)
python bootstrap_mcp.py --cli enroll --name "Alex Rivera" --audio sample.wav --app-id recorder

# Identify from another app (zero duplicate training data!)
curl -k -X POST https://roshi.voice-id.local/api/v1/identify \
  -H "Content-Type: application/json" \
  -d '{"audio_path": "/path/to/meeting_clip.wav", "app_id": "roshi-live-chat-mcp"}'
```

---

## MCP Tools (16)

| Tool | Purpose |
|---|---|
| `voice_id_doctor` | Health, vault dedup savings, local engines, audio devices & sibling status |
| `enroll_voice` | Enroll audio file/segment/base64 PCM with automatic SHA-256 deduplication |
| `enroll_from_segments` | Batch-enroll multiple timestamped speaker segments from one recording |
| `identify_speaker` | 1:N voice recognition returning ranked candidates + `roshi.identity.v1` |
| `verify_speaker` | 1:1 speaker verification against a claimed person + impostor margin |
| `identify_timeline` | Map multi-speaker diarization clusters (`D0`, `D1`, ...) to canonical people |
| `list_speakers` / `get_speaker` | FTS5 search & detailed sample/centroid/app-link inspection |
| `manage_speaker` | Upsert metadata, link app IDs, merge duplicates, or delete (`dry_run=True` default) |
| `register_client_app` | Register consuming apps & inspect cross-app dedup savings |
| `manage_engines` | Download local ONNX models, update thresholds, or re-embed canonical clips |
| `manage_live_monitor` | Live mic recognition or guided mic enrollment |
| `manage_voiceprint_bundle` | Export/import portable SHA-256 bundles (embeddings-only by default) |
| `manage_privacy_policy` | Inspect/update CLI-lockable biometric privacy & ignore policy |
| `manage_hosting` / `open_dashboard` | Local-Only / opt-in Intranet LAN QR hosting & native Studio launcher |

---

## Storage & Biometric Privacy

- **Unified OS-Native Vault**: `%LOCALAPPDATA%\TWiN\Roshi-MCP\voice-id\` (Windows), `~/Library/Application Support/TWiN/Roshi-MCP/voice-id/` (macOS), `${XDG_DATA_HOME:-~/.local/share}/TWiN/Roshi-MCP/voice-id/` (Linux).
- **Embedding-Only Option**: Set `store_audio_clips=false` to keep mathematical voiceprint vectors only without retaining raw audio clips.
- **Honest Biometric Disclosure**: Voice ID results are probabilistic voiceprint matches for attribution and workflow routing — never presented as forensic legal authentication or a sole high-security authentication gate.

## Accessibility & Internationalization (WAI-ARIA 1.2 + 10 Locales)

- **WAI-ARIA 1.2 & Keyboard Ergonomics:** Semantic landmarks, skip-to-content navigation, accessible labels and live status regions across [`site/app.js`](site/app.js), [`voice_id_mcp/dashboard_studio.py`](voice_id_mcp/dashboard_studio.py), and [`voice_id_mcp/lan_share.py`](voice_id_mcp/lan_share.py).
- **10 Languages with RTL Support (`Intl.Locale`):** Browser auto-detection and switcher support for `en`, `es`, `zh`, `hi`, `ar` (RTL `dir="rtl"`), `pt`, `fr`, `ja`, `de`, and `ko`.

## The Wizard Nexus (TWiN) & Roshi Ecosystem

- **TWiN Hub & Architecture:** [thewizardnexus.com](https://thewizardnexus.com/) · [Technology Overview](https://thewizardnexus.com/technology.html)
- **Roshi MCP Storefront:** [roshi.thewizardnexus.com](https://roshi.thewizardnexus.com/) (a la carte & suite bundles)
- **Connected TWiN Platforms:** [PreCrisis AI](https://precrisis.ai/) · [Redress](https://redress.thewizardnexus.com/) · [Sentinel](https://sentinel.thewizardnexus.com/)

## License

MIT — see [LICENSE](LICENSE).
