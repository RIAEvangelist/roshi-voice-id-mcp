"""Cross-MCP Shared Person Identity Registry (`<TWiN/Roshi-MCP>/shared/person_registry.json`).

Shared directly between `roshi-voice-id-mcp` (`https://roshi.voice-id.local/`, port 8817)
and `roshi-face-id-mcp` (`https://roshi.face-id.local/`, port 8818) — and readable by any
Roshi MCP (`roshi-live-chat-mcp`, `roshi-transcription-mcp`, `roshi-recorder-mcp`,
`roshi-audio-sentiment-mcp`, `roshi-visual-sentiment-mcp`, `roshi-google-meet-mcp`, etc.).

Guarantees:
  - Enrolling a person in Voice ID or Face ID automatically resolves to the SAME canonical
    `person_id` (`per_<12hex>`) via exact ID, normalized `slug`, or alias lookup.
  - Uses a lightweight lockfile + atomic `os.replace` so concurrent writes from Voice ID and
    Face ID never clobber each other's modality refs (`voice_id_ref` / `face_id_ref`).
"""

from __future__ import annotations

import contextlib
import json
import os
import secrets
import time
from pathlib import Path
from typing import Any, Iterator

from .config import get_shared_dir, sync_to_shared_speaker_rosters
from .schema import (
    PERSON_REGISTRY_SCHEMA_VERSION,
    normalize_consent_status,
    normalize_entity_type,
    slugify_person_name,
    utc_now_iso,
)


def person_registry_path(shared_dir: Path | str | None = None) -> Path:
    base = Path(shared_dir).expanduser().resolve() if shared_dir else get_shared_dir()
    return base / "person_registry.json"


@contextlib.contextmanager
def _registry_lock(reg_path: Path, timeout: float = 5.0) -> Iterator[None]:
    reg_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = reg_path.with_suffix(".lock")
    deadline = time.monotonic() + timeout
    fd: int | None = None
    while True:
        try:
            fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_RDWR)
            os.write(fd, f"{os.getpid()}\n".encode("ascii"))
            break
        except FileExistsError:
            # Clear stale lock older than 30s
            try:
                if lock_path.is_file() and (time.time() - lock_path.stat().st_mtime) > 30.0:
                    lock_path.unlink(missing_ok=True)
                    continue
            except OSError:
                pass
            if time.monotonic() >= deadline:
                break
            time.sleep(0.03)
    try:
        yield
    finally:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
            try:
                lock_path.unlink(missing_ok=True)
            except OSError:
                pass


def _load_unlocked(reg_path: Path) -> dict[str, Any]:
    if not reg_path.is_file():
        return {
            "schema_version": PERSON_REGISTRY_SCHEMA_VERSION,
            "updated_at": utc_now_iso(),
            "persons": {},
        }
    try:
        raw = json.loads(reg_path.read_text(encoding="utf-8"))
        if isinstance(raw, dict) and isinstance(raw.get("persons"), dict):
            raw.setdefault("schema_version", PERSON_REGISTRY_SCHEMA_VERSION)
            return raw
    except Exception:
        pass
    return {
        "schema_version": PERSON_REGISTRY_SCHEMA_VERSION,
        "updated_at": utc_now_iso(),
        "persons": {},
    }


def _save_unlocked(reg_path: Path, payload: dict[str, Any]) -> None:
    reg_path.parent.mkdir(parents=True, exist_ok=True)
    payload["schema_version"] = PERSON_REGISTRY_SCHEMA_VERSION
    payload["updated_at"] = utc_now_iso()
    tmp = reg_path.with_suffix(f".json.tmp.{os.getpid()}")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, reg_path)


def list_shared_persons(shared_dir: Path | str | None = None) -> list[dict[str, Any]]:
    reg_path = person_registry_path(shared_dir)
    data = _load_unlocked(reg_path)
    return sorted(
        (v for v in (data.get("persons") or {}).values() if isinstance(v, dict)),
        key=lambda p: (str(p.get("display_name") or "").lower(), str(p.get("person_id") or "")),
    )


def find_shared_person(
    identifier: str,
    shared_dir: Path | str | None = None,
) -> dict[str, Any] | None:
    needle = str(identifier or "").strip()
    if not needle:
        return None
    slug_needle = slugify_person_name(needle)
    low = needle.lower()
    persons = (_load_unlocked(person_registry_path(shared_dir)).get("persons") or {})
    if needle in persons:
        return persons[needle]
    for rec in persons.values():
        if not isinstance(rec, dict):
            continue
        if str(rec.get("person_id") or "").lower() == low:
            return rec
        if str(rec.get("slug") or "").lower() == slug_needle:
            return rec
        if str(rec.get("display_name") or "").strip().lower() == low:
            return rec
        for alias in rec.get("aliases") or []:
            if str(alias).strip().lower() == low or slugify_person_name(str(alias)) == slug_needle:
                return rec
    return None


def upsert_shared_person(
    *,
    display_name: str = "",
    person_id: str | None = None,
    aliases: list[str] | None = None,
    role: str | None = None,
    entity_type: str | None = None,
    tags: list[str] | None = None,
    notes: str | None = None,
    consent_status: str | None = None,
    app_links: dict[str, str] | None = None,
    voice_id_ref: dict[str, Any] | None = None,
    sync_rosters: bool = True,
    shared_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Create or merge a canonical person in `<TWiN/Roshi-MCP>/shared/person_registry.json`."""
    reg_path = person_registry_path(shared_dir)
    with _registry_lock(reg_path):
        data = _load_unlocked(reg_path)
        persons: dict[str, dict[str, Any]] = data.setdefault("persons", {})

        existing: dict[str, Any] | None = None
        if person_id and person_id in persons:
            existing = persons[person_id]
        elif display_name:
            slug_target = slugify_person_name(display_name)
            low_name = display_name.strip().lower()
            for rec in persons.values():
                if not isinstance(rec, dict):
                    continue
                if str(rec.get("slug") or "") == slug_target or str(rec.get("display_name") or "").strip().lower() == low_name:
                    existing = rec
                    break
                if any(str(a).strip().lower() == low_name for a in (rec.get("aliases") or [])):
                    existing = rec
                    break

        now = utc_now_iso()
        if existing is None:
            pid = str(person_id or "").strip() or f"per_{secrets.token_hex(6)}"
            clean_name = str(display_name or pid).strip()
            rec = {
                "person_id": pid,
                "slug": slugify_person_name(clean_name),
                "display_name": clean_name,
                "aliases": sorted({str(a).strip() for a in (aliases or []) if str(a).strip() and str(a).strip().lower() != clean_name.lower()}),
                "role": str(role or "").strip(),
                "entity_type": normalize_entity_type(entity_type),
                "tags": sorted({str(t).strip() for t in (tags or []) if str(t).strip()}),
                "notes": str(notes or "").strip(),
                "consent_status": normalize_consent_status(consent_status),
                "app_links": {str(k).strip(): str(v).strip() for k, v in (app_links or {}).items() if str(k).strip()},
                "voice_id_ref": voice_id_ref
                or {"enrolled": False, "sample_count": 0, "engine_ids": [], "updated_at": ""},
                "face_id_ref": {"enrolled": False, "sample_count": 0, "engine_ids": [], "updated_at": ""},
                "created_at": now,
                "updated_at": now,
            }
            persons[pid] = rec
        else:
            rec = dict(existing)
            if display_name and display_name.strip():
                rec["display_name"] = display_name.strip()
                rec["slug"] = slugify_person_name(rec["display_name"])
            if aliases is not None:
                merged_aliases = set(str(a).strip() for a in (rec.get("aliases") or []) if str(a).strip())
                merged_aliases.update(str(a).strip() for a in aliases if str(a).strip())
                merged_aliases.discard(rec["display_name"])
                rec["aliases"] = sorted(merged_aliases)
            if role is not None:
                rec["role"] = str(role).strip()
            if entity_type is not None:
                rec["entity_type"] = normalize_entity_type(entity_type)
            if tags is not None:
                merged_tags = set(str(t).strip() for t in (rec.get("tags") or []) if str(t).strip())
                merged_tags.update(str(t).strip() for t in tags if str(t).strip())
                rec["tags"] = sorted(merged_tags)
            if notes is not None:
                rec["notes"] = str(notes).strip()
            if consent_status is not None:
                rec["consent_status"] = normalize_consent_status(consent_status)
            if app_links:
                links = dict(rec.get("app_links") or {})
                for k, v in app_links.items():
                    if str(k).strip():
                        links[str(k).strip()] = str(v).strip()
                rec["app_links"] = links
            if voice_id_ref is not None:
                rec["voice_id_ref"] = dict(voice_id_ref)
            rec.setdefault("face_id_ref", {"enrolled": False, "sample_count": 0, "engine_ids": [], "updated_at": ""})
            rec["updated_at"] = now
            persons[rec["person_id"]] = rec

        _save_unlocked(reg_path, data)
        if sync_rosters:
            labels = [
                f"{p.get('display_name')} ({p.get('role')})" if p.get("role") else str(p.get("display_name") or "")
                for p in persons.values()
                if isinstance(p, dict) and p.get("display_name")
            ]
            sync_to_shared_speaker_rosters(labels)
        return rec


def clear_voice_ref_in_shared_person(person_id: str, shared_dir: Path | str | None = None) -> None:
    """Clear `voice_id_ref` (preserving `face_id_ref`!) when voice enrollment is deleted."""
    reg_path = person_registry_path(shared_dir)
    with _registry_lock(reg_path):
        data = _load_unlocked(reg_path)
        persons = data.get("persons") or {}
        rec = persons.get(person_id)
        if not isinstance(rec, dict):
            return
        rec["voice_id_ref"] = {"enrolled": False, "sample_count": 0, "engine_ids": [], "updated_at": utc_now_iso()}
        rec["updated_at"] = utc_now_iso()
        # Only delete the person entry altogether if neither voice nor face has samples
        face_ref = rec.get("face_id_ref") or {}
        if not face_ref.get("enrolled") and int(face_ref.get("sample_count") or 0) == 0:
            persons.pop(person_id, None)
        _save_unlocked(reg_path, data)
