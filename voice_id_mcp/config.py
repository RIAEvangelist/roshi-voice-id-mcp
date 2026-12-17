"""Unified OS-native TWiN/Roshi storage configuration for Roshi's Voice ID MCP.

Storage Standard (`TWiN/Roshi-MCP`):
  - Windows: `%LOCALAPPDATA%\\TWiN\\Roshi-MCP\\voice-id\\` (`state/`, `vault/`, `models/`, `exports/`, `logs/`)
  - macOS:   `~/Library/Application Support/TWiN/Roshi-MCP/voice-id/`
  - Linux:   `${XDG_DATA_HOME:-~/.local/share}/TWiN/Roshi-MCP/voice-id/`
  - Shared:  `<TWiN/Roshi-MCP>/shared/` (`speaker_rosters.json`, `privacy_patterns.json`, `hf_auth.json`)
  - Overrides: `TWIN_ROSHI_HOME`, `ROSHI_VOICE_ID_HOME`, `ROSHI_VOICE_ID_STATE_DIR`,
               `ROSHI_VOICE_ID_VAULT_DIR`, `ROSHI_VOICE_ID_MODELS_DIR`, `ROSHI_VOICE_ID_EXPORTS_DIR`.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any


def get_twin_roshi_root() -> Path:
    """Return the unified OS-native TWiN/Roshi-MCP shared storage root."""
    override = os.environ.get("TWIN_ROSHI_HOME", "").strip()
    if override:
        return Path(os.path.expanduser(override)).resolve()
    if sys.platform == "win32":
        local_app = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return (Path(local_app) / "TWiN" / "Roshi-MCP").resolve()
    if sys.platform == "darwin":
        return (Path.home() / "Library" / "Application Support" / "TWiN" / "Roshi-MCP").resolve()
    xdg = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return (Path(xdg) / "TWiN" / "Roshi-MCP").resolve()


def get_shared_dir() -> Path:
    """Return `<TWiN/Roshi-MCP>/shared/` for cross-MCP rosters and shared settings."""
    return get_twin_roshi_root() / "shared"


def get_service_root() -> Path:
    """Return `<TWiN/Roshi-MCP>/voice-id/` (overridable via `ROSHI_VOICE_ID_HOME`)."""
    override = os.environ.get("ROSHI_VOICE_ID_HOME", "").strip()
    if override:
        return Path(os.path.expanduser(override)).resolve()
    return get_twin_roshi_root() / "voice-id"


def get_state_dir(state_dir: Path | str | None = None) -> Path:
    if state_dir is not None:
        return Path(state_dir).expanduser().resolve()
    env_val = os.environ.get("ROSHI_VOICE_ID_STATE_DIR", "").strip()
    if env_val:
        return Path(env_val).expanduser().resolve()
    return (get_service_root() / "state").resolve()


def get_vault_dir(vault_dir: Path | str | None = None) -> Path:
    if vault_dir is not None:
        return Path(vault_dir).expanduser().resolve()
    env_val = os.environ.get("ROSHI_VOICE_ID_VAULT_DIR", "").strip()
    if env_val:
        return Path(env_val).expanduser().resolve()
    return (get_service_root() / "vault").resolve()


def get_models_dir(models_dir: Path | str | None = None) -> Path:
    if models_dir is not None:
        return Path(models_dir).expanduser().resolve()
    env_val = os.environ.get("ROSHI_VOICE_ID_MODELS_DIR", "").strip()
    if env_val:
        return Path(env_val).expanduser().resolve()
    return (get_service_root() / "models").resolve()


def get_exports_dir(exports_dir: Path | str | None = None) -> Path:
    if exports_dir is not None:
        return Path(exports_dir).expanduser().resolve()
    env_val = os.environ.get("ROSHI_VOICE_ID_EXPORTS_DIR", "").strip()
    if env_val:
        return Path(env_val).expanduser().resolve()
    return (get_service_root() / "exports").resolve()


def get_logs_dir() -> Path:
    return (get_service_root() / "logs").resolve()


def sync_to_shared_speaker_rosters(speaker_labels: list[str]) -> Path | None:
    """Merge canonical speaker display names/roles into `<TWiN/Roshi-MCP>/shared/speaker_rosters.json`."""
    try:
        shared = get_shared_dir()
        shared.mkdir(parents=True, exist_ok=True)
        path = shared / "speaker_rosters.json"
        existing: dict[str, Any] = {}
        if path.is_file():
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                existing = raw
            elif isinstance(raw, list):
                existing = {"legacy": [str(x) for x in raw if str(x).strip()]}
        clean = sorted({str(x).strip() for x in speaker_labels if str(x).strip()})
        existing["roshi_voice_id_mcp"] = clean
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(existing, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, path)
        return path
    except Exception:
        return None


def load_engine_settings(state_dir: Path | str | None = None) -> dict[str, Any]:
    """Load persistent voiceprint engine, threshold, and ecosystem settings."""
    path = get_state_dir(state_dir) / "engine_settings.json"
    defaults: dict[str, Any] = {
        "preferred_engine": "auto",  # auto | wespeaker_onnx | speechbrain_ecapa | acoustic_v1
        "onnx_model_id": "wespeaker_resnet34_lm",
        "match_threshold": 0.72,
        "verify_threshold": 0.75,
        "ambiguity_margin": 0.04,
        "min_speech_seconds": 0.8,
        "store_audio_clips": True,
        "sync_shared_rosters": True,
        "publish_agent_board_events": True,
        "resource_profile": "balanced",
    }
    if path.is_file():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                defaults.update(raw)
        except Exception:
            pass
    return defaults


def save_engine_settings(updates: dict[str, Any], state_dir: Path | str | None = None) -> dict[str, Any]:
    """Persist updated engine preferences atomically."""
    path = get_state_dir(state_dir) / "engine_settings.json"
    merged = load_engine_settings(state_dir)
    merged.update({k: v for k, v in updates.items() if v is not None})
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(merged, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return merged
