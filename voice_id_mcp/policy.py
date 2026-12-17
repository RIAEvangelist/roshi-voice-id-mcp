"""Lockable biometric privacy, consent & speaker ignore policy for Roshi's Voice ID MCP.

Enforces:
  - CLI-lockable policy file (`privacy_policy.json` in `<TWiN/Roshi-MCP>/voice-id/state/`)
  - Ignored speakers / person IDs (blocked from enrollment and recognition)
  - Optional embedding-only mode (`store_audio_clips=False` stores voiceprint vectors only)
  - Consent verification gate (`require_consent_for_enrollment`)
  - Never allows an MCP tool call to unlock a CLI-locked policy (`PolicyLockedError`).
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from .config import get_state_dir
from .schema import utc_now_iso


class PolicyLockedError(PermissionError):
    """Raised when an MCP/HTTP call attempts to modify a CLI-locked privacy policy."""


class PolicyViolationError(PermissionError):
    """Raised when a speaker or action is blocked by the active privacy policy."""


DEFAULT_POLICY: dict[str, Any] = {
    "locked": False,
    "locked_at": "",
    "store_audio_clips": True,
    "require_consent_for_enrollment": False,
    "allow_unknown_enrollment_from_apps": True,
    "ignore_speakers": [],
    "blocked_apps": [],
    "min_match_threshold": 0.55,
    "min_verify_threshold": 0.60,
    "updated_at": "",
}


def policy_path(state_dir: Path | str | None = None) -> Path:
    return get_state_dir(state_dir) / "privacy_policy.json"


def load_policy(state_dir: Path | str | None = None) -> dict[str, Any]:
    path = policy_path(state_dir)
    pol = dict(DEFAULT_POLICY)
    if path.is_file():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                pol.update(raw)
        except Exception:
            pass
    pol["ignore_speakers"] = sorted({str(x).strip() for x in (pol.get("ignore_speakers") or []) if str(x).strip()})
    pol["blocked_apps"] = sorted({str(x).strip() for x in (pol.get("blocked_apps") or []) if str(x).strip()})
    return pol


def save_policy(
    updates: dict[str, Any],
    *,
    state_dir: Path | str | None = None,
    from_cli: bool = False,
) -> dict[str, Any]:
    current = load_policy(state_dir)
    if current.get("locked") and not from_cli:
        raise PolicyLockedError(
            "Privacy policy is CLI-locked. Only the local CLI (`roshi-voice-id-cli policy unlock`) can unlock it."
        )
    merged = dict(current)
    for k, v in (updates or {}).items():
        if v is None:
            continue
        if k == "locked" and not from_cli and v is False and current.get("locked"):
            raise PolicyLockedError("Only the local CLI can unlock a locked privacy policy.")
        merged[k] = v
    if merged.get("locked") and not current.get("locked"):
        merged["locked_at"] = utc_now_iso()
    merged["updated_at"] = utc_now_iso()
    path = policy_path(state_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(merged, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    if sys.platform != "win32":
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    return load_policy(state_dir)


def assert_app_allowed(app_id: str | None, state_dir: Path | str | None = None) -> None:
    if not app_id:
        return
    pol = load_policy(state_dir)
    blocked = {a.lower() for a in pol.get("blocked_apps") or []}
    if app_id.strip().lower() in blocked:
        raise PolicyViolationError(f"Client app '{app_id}' is blocked by the local Voice ID privacy policy.")


def is_speaker_ignored(
    *,
    person_id: str = "",
    display_name: str = "",
    slug: str = "",
    state_dir: Path | str | None = None,
) -> bool:
    pol = load_policy(state_dir)
    ignored = {x.lower() for x in (pol.get("ignore_speakers") or [])}
    if not ignored:
        return False
    for candidate in (person_id, display_name, slug):
        if candidate and candidate.strip().lower() in ignored:
            return True
    return False


def assert_speaker_allowed(
    *,
    person_id: str = "",
    display_name: str = "",
    slug: str = "",
    consent_status: str = "consented",
    is_enrollment: bool = False,
    state_dir: Path | str | None = None,
) -> None:
    pol = load_policy(state_dir)
    if is_speaker_ignored(person_id=person_id, display_name=display_name, slug=slug, state_dir=state_dir):
        raise PolicyViolationError(
            f"Speaker '{display_name or person_id}' is on the local privacy ignore list."
        )
    if consent_status == "revoked":
        raise PolicyViolationError(
            f"Voiceprint consent for '{display_name or person_id}' is marked revoked."
        )
    if is_enrollment and pol.get("require_consent_for_enrollment") and consent_status != "consented":
        raise PolicyViolationError(
            f"Enrollment blocked: privacy policy requires consent_status='consented' (got '{consent_status}')."
        )
