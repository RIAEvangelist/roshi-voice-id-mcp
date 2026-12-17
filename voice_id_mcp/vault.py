"""Content-Addressed Deduplicated SQLite + FTS5 Voiceprint Vault for Roshi's Voice ID MCP.

Core Guarantee — Zero-Duplication Multi-App Voice Recognition:
  - One canonical SQLite + FTS5 vault (`<TWiN/Roshi-MCP>/voice-id/vault/voiceprints.db`) synced
    with `<TWiN/Roshi-MCP>/shared/person_registry.json` (`roshi.person_registry.v1`).
  - Content-addressed audio blobs keyed by normalized 16 kHz PCM SHA-256 (`audio_blobs`):
    if App A (`roshi-recorder-mcp`) and App B (`roshi-transcription-mcp`) submit the same clip
    or segment, the vault deduplicates automatically — incrementing `reference_count`, recording
    `source_apps`, and NEVER storing duplicate audio or duplicate training embeddings!
  - Multi-engine embeddings (`embeddings` + `centroids`): stores per-sample embeddings per
    engine (`acoustic_v1`, `wespeaker_resnet34_lm_onnx`, etc.) and recomputes quality-weighted
    L2-normalized speaker centroids incrementally, plus one-click `reembed_all` when upgrading
    engines.
  - Full client app registry (`client_apps`) + cross-app external ID links (`app_links`) +
    auditable recognition log (`recognition_log`) + portable SHA-256 bundle export/import.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import math
import os
import secrets
import sqlite3
import wave
from pathlib import Path
from typing import Any

import numpy as np

from .audio_io import TARGET_SAMPLE_RATE, load_audio, pcm16_bytes_to_float32, slice_audio_ms
from .config import get_exports_dir, get_models_dir, get_state_dir, get_vault_dir, load_engine_settings
from .engines import (
    ACOUSTIC_ENGINE_ID,
    EmbeddingResult,
    auto_segment_speech,
    cosine_similarity,
    extract_voiceprint,
)
from .person_registry import (
    clear_voice_ref_in_shared_person,
    find_shared_person,
    list_shared_persons,
    upsert_shared_person,
)
from .policy import (
    assert_app_allowed,
    assert_speaker_allowed,
    is_speaker_ignored,
    load_policy,
)
from .schema import (
    build_identity_envelope,
    normalize_consent_status,
    normalize_entity_type,
    similarity_to_confidence,
    slugify_person_name,
    utc_now_iso,
)

SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS persons (
    person_id TEXT PRIMARY KEY,
    slug TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    aliases_json TEXT NOT NULL DEFAULT '[]',
    role TEXT NOT NULL DEFAULT '',
    entity_type TEXT NOT NULL DEFAULT 'human',
    tags_json TEXT NOT NULL DEFAULT '[]',
    notes TEXT NOT NULL DEFAULT '',
    consent_status TEXT NOT NULL DEFAULT 'consented',
    app_links_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE VIRTUAL TABLE IF NOT EXISTS persons_fts USING fts5(
    person_id UNINDEXED,
    display_name,
    aliases,
    role,
    tags,
    notes
);

CREATE TABLE IF NOT EXISTS audio_blobs (
    pcm_sha256 TEXT PRIMARY KEY,
    source_sha256 TEXT NOT NULL DEFAULT '',
    acoustic_hash TEXT NOT NULL DEFAULT '',
    clip_path TEXT NOT NULL DEFAULT '',
    size_bytes INTEGER NOT NULL DEFAULT 0,
    duration_seconds REAL NOT NULL DEFAULT 0.0,
    voiced_seconds REAL NOT NULL DEFAULT 0.0,
    snr_db REAL NOT NULL DEFAULT 0.0,
    quality_score REAL NOT NULL DEFAULT 0.0,
    reference_count INTEGER NOT NULL DEFAULT 1,
    dedup_hits INTEGER NOT NULL DEFAULT 0,
    source_apps_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    last_referenced_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS voice_samples (
    sample_id TEXT PRIMARY KEY,
    person_id TEXT NOT NULL REFERENCES persons(person_id) ON DELETE CASCADE,
    pcm_sha256 TEXT NOT NULL REFERENCES audio_blobs(pcm_sha256) ON DELETE CASCADE,
    app_id TEXT NOT NULL DEFAULT '',
    source_path TEXT NOT NULL DEFAULT '',
    start_ms INTEGER,
    end_ms INTEGER,
    label TEXT NOT NULL DEFAULT '',
    quality_score REAL NOT NULL DEFAULT 0.0,
    created_at TEXT NOT NULL,
    UNIQUE(person_id, pcm_sha256)
);

CREATE TABLE IF NOT EXISTS embeddings (
    pcm_sha256 TEXT NOT NULL REFERENCES audio_blobs(pcm_sha256) ON DELETE CASCADE,
    engine_id TEXT NOT NULL,
    embedding_dim INTEGER NOT NULL,
    vector_blob BLOB NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (pcm_sha256, engine_id)
);

CREATE TABLE IF NOT EXISTS centroids (
    person_id TEXT NOT NULL REFERENCES persons(person_id) ON DELETE CASCADE,
    engine_id TEXT NOT NULL,
    embedding_dim INTEGER NOT NULL,
    sample_count INTEGER NOT NULL DEFAULT 0,
    total_voiced_seconds REAL NOT NULL DEFAULT 0.0,
    vector_blob BLOB NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (person_id, engine_id)
);

CREATE TABLE IF NOT EXISTS client_apps (
    app_id TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    base_url TEXT NOT NULL DEFAULT '',
    enroll_calls INTEGER NOT NULL DEFAULT 0,
    identify_calls INTEGER NOT NULL DEFAULT 0,
    verify_calls INTEGER NOT NULL DEFAULT 0,
    dedup_saves INTEGER NOT NULL DEFAULT 0,
    registered_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS recognition_log (
    event_id TEXT PRIMARY KEY,
    app_id TEXT NOT NULL DEFAULT '',
    mode TEXT NOT NULL DEFAULT 'identify',
    decision TEXT NOT NULL,
    person_id TEXT,
    display_name TEXT NOT NULL DEFAULT '',
    similarity REAL NOT NULL DEFAULT 0.0,
    confidence REAL NOT NULL DEFAULT 0.0,
    engine_id TEXT NOT NULL DEFAULT '',
    source_sha256 TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
"""


def _write_wav_16k_mono(path: Path, samples: np.ndarray, sample_rate: int = TARGET_SAMPLE_RATE) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    clipped = np.clip(samples.astype(np.float32, copy=False), -1.0, 1.0)
    pcm16 = np.round(clipped * 32767.0).astype(np.int16)
    tmp = path.with_suffix(".wav.tmp")
    with wave.open(str(tmp), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm16.tobytes())
    os.replace(tmp, path)
    return int(path.stat().st_size)


def decode_audio_input(
    *,
    audio_path: str | Path | None = None,
    audio_b64: str | None = None,
    pcm16_b64: str | None = None,
    sample_rate: int = TARGET_SAMPLE_RATE,
    start_ms: int | None = None,
    end_ms: int | None = None,
    resource_profile: str = "balanced",
) -> tuple[np.ndarray, int, str, str]:
    """Decode audio from file path, base64 WAV/audio, or base64 PCM16 into 16 kHz mono float32."""
    if audio_path:
        buf = load_audio(audio_path, target_sr=TARGET_SAMPLE_RATE, resource_profile=resource_profile)
        samples = buf.samples
        if start_ms is not None or end_ms is not None:
            s0 = int(start_ms or 0)
            s1 = int(end_ms) if end_ms is not None else int(round(buf.duration_seconds * 1000))
            samples = slice_audio_ms(samples, buf.sample_rate, s0, s1)
        return samples, buf.sample_rate, buf.sha256, str(buf.source_path)

    if pcm16_b64:
        raw = base64.b64decode(pcm16_b64)
        samples = pcm16_bytes_to_float32(raw, src_sr=int(sample_rate or TARGET_SAMPLE_RATE), target_sr=TARGET_SAMPLE_RATE)
        return samples, TARGET_SAMPLE_RATE, hashlib.sha256(raw).hexdigest(), "memory://pcm16"

    if audio_b64:
        raw = base64.b64decode(audio_b64)
        digest = hashlib.sha256(raw).hexdigest()
        # Try native WAV decode in memory first
        try:
            with wave.open(io.BytesIO(raw), "rb") as wf:
                ch = wf.getnchannels()
                sr = wf.getframerate()
                sw = wf.getsampwidth()
                frames = wf.readframes(wf.getnframes())
            if sw == 2:
                arr = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
            elif sw == 1:
                arr = (np.frombuffer(frames, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
            else:
                arr = np.frombuffer(frames, dtype=np.int32).astype(np.float32) / 2147483648.0
            if ch > 1:
                usable = (len(arr) // ch) * ch
                arr = arr[:usable].reshape(-1, ch).mean(axis=1)
            if sr != TARGET_SAMPLE_RATE and len(arr) > 0:
                x_old = np.linspace(0.0, 1.0, len(arr), dtype=np.float64)
                x_new = np.linspace(0.0, 1.0, max(1, int(round(len(arr) * TARGET_SAMPLE_RATE / sr))), dtype=np.float64)
                arr = np.interp(x_new, x_old, arr.astype(np.float64)).astype(np.float32)
            if start_ms is not None or end_ms is not None:
                arr = slice_audio_ms(arr, TARGET_SAMPLE_RATE, int(start_ms or 0), int(end_ms or len(arr) * 1000 // TARGET_SAMPLE_RATE))
            return arr, TARGET_SAMPLE_RATE, digest, "memory://wav"
        except Exception:
            # Fallback: write temp file and decode via ffmpeg
            tmp = get_vault_dir() / "_tmp_decode.bin"
            tmp.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_bytes(raw)
            try:
                buf = load_audio(tmp, target_sr=TARGET_SAMPLE_RATE, resource_profile=resource_profile)
                arr = buf.samples
                if start_ms is not None or end_ms is not None:
                    arr = slice_audio_ms(arr, buf.sample_rate, int(start_ms or 0), int(end_ms or int(buf.duration_seconds * 1000)))
                return arr, buf.sample_rate, digest, "memory://audio"
            finally:
                tmp.unlink(missing_ok=True)

    raise ValueError("Provide one of: audio_path, audio_b64 (WAV/audio), or pcm16_b64.")


class VoiceIDVault:
    """Content-addressed deduplicated voiceprint vault & multi-app recognition engine."""

    def __init__(
        self,
        vault_dir: Path | str | None = None,
        state_dir: Path | str | None = None,
        models_dir: Path | str | None = None,
        shared_dir: Path | str | None = None,
    ) -> None:
        self.vault_dir = get_vault_dir(vault_dir)
        self.state_dir = get_state_dir(state_dir)
        self.models_dir = get_models_dir(models_dir)
        self.shared_dir = Path(shared_dir).expanduser().resolve() if shared_dir else None
        self.vault_dir.mkdir(parents=True, exist_ok=True)
        self.clips_dir = self.vault_dir / "clips"
        self.db_path = self.vault_dir / "voiceprints.db"
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(SCHEMA_SQL)

    # ── Client App Registry ───────────────────────────────────────────────────

    def register_client_app(
        self,
        *,
        app_id: str,
        display_name: str = "",
        description: str = "",
        base_url: str = "",
    ) -> dict[str, Any]:
        aid = str(app_id or "").strip()
        if not aid:
            raise ValueError("app_id is required")
        now = utc_now_iso()
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM client_apps WHERE app_id = ?", (aid,)).fetchone()
            if row:
                conn.execute(
                    """UPDATE client_apps SET display_name = ?, description = ?, base_url = ?, last_seen_at = ?
                       WHERE app_id = ?""",
                    (
                        display_name.strip() or row["display_name"],
                        description.strip() or row["description"],
                        base_url.strip() or row["base_url"],
                        now,
                        aid,
                    ),
                )
            else:
                conn.execute(
                    """INSERT INTO client_apps (app_id, display_name, description, base_url, registered_at, last_seen_at)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (aid, display_name.strip() or aid, description.strip(), base_url.strip(), now, now),
                )
            updated = conn.execute("SELECT * FROM client_apps WHERE app_id = ?", (aid,)).fetchone()
        return dict(updated) if updated else {"app_id": aid}

    def _touch_app(self, conn: sqlite3.Connection, app_id: str, counter_col: str, dedup_inc: int = 0) -> None:
        aid = str(app_id or "").strip()
        if not aid:
            return
        now = utc_now_iso()
        row = conn.execute("SELECT app_id FROM client_apps WHERE app_id = ?", (aid,)).fetchone()
        if not row:
            conn.execute(
                """INSERT INTO client_apps (app_id, display_name, description, base_url, registered_at, last_seen_at)
                   VALUES (?, ?, '', '', ?, ?)""",
                (aid, aid, now, now),
            )
        if counter_col in ("enroll_calls", "identify_calls", "verify_calls"):
            conn.execute(
                f"UPDATE client_apps SET {counter_col} = {counter_col} + 1, dedup_saves = dedup_saves + ?, last_seen_at = ? WHERE app_id = ?",
                (int(dedup_inc), now, aid),
            )

    def list_client_apps(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM client_apps ORDER BY last_seen_at DESC").fetchall()
        return [dict(r) for r in rows]

    # ── Person / Speaker Profile CRUD (Synced with shared/person_registry.json) ─

    def _row_to_person(self, conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
        pid = str(row["person_id"])
        sample_row = conn.execute(
            """SELECT COUNT(*) AS cnt, COALESCE(SUM(b.voiced_seconds), 0.0) AS voiced_s
               FROM voice_samples s JOIN audio_blobs b ON b.pcm_sha256 = s.pcm_sha256
               WHERE s.person_id = ?""",
            (pid,),
        ).fetchone()
        engines = [
            str(r["engine_id"])
            for r in conn.execute("SELECT engine_id FROM centroids WHERE person_id = ? ORDER BY engine_id", (pid,)).fetchall()
        ]
        shared = find_shared_person(pid, shared_dir=self.shared_dir) or {}
        return {
            "person_id": pid,
            "speaker_id": pid,
            "slug": str(row["slug"]),
            "display_name": str(row["display_name"]),
            "aliases": json.loads(row["aliases_json"] or "[]"),
            "role": str(row["role"] or ""),
            "entity_type": str(row["entity_type"] or "human"),
            "tags": json.loads(row["tags_json"] or "[]"),
            "notes": str(row["notes"] or ""),
            "consent_status": str(row["consent_status"] or "consented"),
            "app_links": json.loads(row["app_links_json"] or "{}"),
            "sample_count": int(sample_row["cnt"]) if sample_row else 0,
            "total_voiced_seconds": round(float(sample_row["voiced_s"]), 2) if sample_row else 0.0,
            "enrolled_engines": engines,
            "face_id_linked": bool((shared.get("face_id_ref") or {}).get("enrolled")),
            "created_at": str(row["created_at"]),
            "updated_at": str(row["updated_at"]),
        }

    def _sync_fts(self, conn: sqlite3.Connection, person: dict[str, Any]) -> None:
        conn.execute("DELETE FROM persons_fts WHERE person_id = ?", (person["person_id"],))
        conn.execute(
            "INSERT INTO persons_fts (person_id, display_name, aliases, role, tags, notes) VALUES (?, ?, ?, ?, ?, ?)",
            (
                person["person_id"],
                person["display_name"],
                " ".join(person.get("aliases") or []),
                person.get("role") or "",
                " ".join(person.get("tags") or []),
                person.get("notes") or "",
            ),
        )

    def _push_shared_person(self, conn: sqlite3.Connection, person_id: str) -> None:
        row = conn.execute("SELECT * FROM persons WHERE person_id = ?", (person_id,)).fetchone()
        if not row:
            return
        p = self._row_to_person(conn, row)
        settings = load_engine_settings(self.state_dir)
        upsert_shared_person(
            person_id=p["person_id"],
            display_name=p["display_name"],
            aliases=p["aliases"],
            role=p["role"],
            entity_type=p["entity_type"],
            tags=p["tags"],
            notes=p["notes"],
            consent_status=p["consent_status"],
            app_links=p["app_links"],
            voice_id_ref={
                "enrolled": p["sample_count"] > 0,
                "sample_count": p["sample_count"],
                "total_voiced_seconds": p["total_voiced_seconds"],
                "engine_ids": p["enrolled_engines"],
                "updated_at": utc_now_iso(),
            },
            sync_rosters=bool(settings.get("sync_shared_rosters", True)),
            shared_dir=self.shared_dir,
        )

    def resolve_person(self, identifier: str) -> dict[str, Any] | None:
        """Resolve a person by `person_id`, `slug`, `display_name`, alias, or `app_id:external_id`."""
        needle = str(identifier or "").strip()
        if not needle:
            return None
        low = needle.lower()
        slug_needle = slugify_person_name(needle)
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM persons WHERE person_id = ? OR lower(slug) = ? OR lower(display_name) = ?",
                (needle, slug_needle, low),
            ).fetchone()
            if row:
                return self._row_to_person(conn, row)
            for r in conn.execute("SELECT * FROM persons").fetchall():
                aliases = [str(a).strip().lower() for a in json.loads(r["aliases_json"] or "[]")]
                if low in aliases or any(slugify_person_name(a) == slug_needle for a in aliases):
                    return self._row_to_person(conn, r)
                links = json.loads(r["app_links_json"] or "{}")
                if ":" in needle:
                    app_k, ext_v = needle.split(":", 1)
                    if str(links.get(app_k.strip(), "")).strip().lower() == ext_v.strip().lower():
                        return self._row_to_person(conn, r)
        return None

    def upsert_person(
        self,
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
    ) -> dict[str, Any]:
        """Create or update a canonical speaker/person profile, linking automatically with shared Face ID profiles."""
        existing = self.resolve_person(person_id or display_name)
        shared_match = (
            find_shared_person(person_id or display_name, shared_dir=self.shared_dir)
            if (person_id or display_name)
            else None
        )
        now = utc_now_iso()

        with self._connect() as conn:
            if existing is None:
                pid = (
                    str(person_id or "").strip()
                    or (str(shared_match["person_id"]) if shared_match else "")
                    or f"per_{secrets.token_hex(6)}"
                )
                clean_name = str(display_name or (shared_match.get("display_name") if shared_match else "") or pid).strip()
                base_slug = slugify_person_name(clean_name)
                slug = base_slug
                suffix = 2
                while conn.execute("SELECT 1 FROM persons WHERE slug = ? AND person_id != ?", (slug, pid)).fetchone():
                    slug = f"{base_slug}-{suffix}"
                    suffix += 1
                merged_aliases = sorted(
                    {
                        str(a).strip()
                        for a in ([*(shared_match.get("aliases") or [])] if shared_match else []) + list(aliases or [])
                        if str(a).strip() and str(a).strip().lower() != clean_name.lower()
                    }
                )
                merged_tags = sorted(
                    {
                        str(t).strip()
                        for t in ([*(shared_match.get("tags") or [])] if shared_match else []) + list(tags or [])
                        if str(t).strip()
                    }
                )
                merged_links = dict((shared_match.get("app_links") or {}) if shared_match else {})
                for k, v in (app_links or {}).items():
                    if str(k).strip():
                        merged_links[str(k).strip()] = str(v).strip()

                clean_role = str(role if role is not None else (shared_match.get("role", "") if shared_match else "")).strip()
                clean_type = normalize_entity_type(entity_type or (shared_match.get("entity_type") if shared_match else "human"))
                clean_notes = str(notes if notes is not None else (shared_match.get("notes", "") if shared_match else "")).strip()
                clean_consent = normalize_consent_status(
                    consent_status or (shared_match.get("consent_status") if shared_match else "consented")
                )

                assert_speaker_allowed(
                    person_id=pid,
                    display_name=clean_name,
                    slug=slug,
                    consent_status=clean_consent,
                    is_enrollment=False,
                    state_dir=self.state_dir,
                )

                conn.execute(
                    """INSERT INTO persons (
                        person_id, slug, display_name, aliases_json, role, entity_type,
                        tags_json, notes, consent_status, app_links_json, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        pid,
                        slug,
                        clean_name,
                        json.dumps(merged_aliases, ensure_ascii=False),
                        clean_role,
                        clean_type,
                        json.dumps(merged_tags, ensure_ascii=False),
                        clean_notes,
                        clean_consent,
                        json.dumps(merged_links, ensure_ascii=False),
                        now,
                        now,
                    ),
                )
                row = conn.execute("SELECT * FROM persons WHERE person_id = ?", (pid,)).fetchone()
                person = self._row_to_person(conn, row)
                self._sync_fts(conn, person)
            else:
                pid = existing["person_id"]
                new_name = display_name.strip() if display_name and display_name.strip() else existing["display_name"]
                new_slug = slugify_person_name(new_name)
                if conn.execute("SELECT 1 FROM persons WHERE slug = ? AND person_id != ?", (new_slug, pid)).fetchone():
                    new_slug = existing["slug"]
                merged_aliases = set(existing["aliases"])
                if aliases is not None:
                    merged_aliases.update(str(a).strip() for a in aliases if str(a).strip())
                merged_aliases.discard(new_name)
                merged_tags = set(existing["tags"])
                if tags is not None:
                    merged_tags.update(str(t).strip() for t in tags if str(t).strip())
                merged_links = dict(existing["app_links"])
                for k, v in (app_links or {}).items():
                    if str(k).strip():
                        merged_links[str(k).strip()] = str(v).strip()
                new_role = role.strip() if role is not None else existing["role"]
                new_type = normalize_entity_type(entity_type) if entity_type is not None else existing["entity_type"]
                new_notes = notes.strip() if notes is not None else existing["notes"]
                new_consent = normalize_consent_status(consent_status) if consent_status is not None else existing["consent_status"]

                conn.execute(
                    """UPDATE persons SET
                        slug = ?, display_name = ?, aliases_json = ?, role = ?, entity_type = ?,
                        tags_json = ?, notes = ?, consent_status = ?, app_links_json = ?, updated_at = ?
                       WHERE person_id = ?""",
                    (
                        new_slug,
                        new_name,
                        json.dumps(sorted(merged_aliases), ensure_ascii=False),
                        new_role,
                        new_type,
                        json.dumps(sorted(merged_tags), ensure_ascii=False),
                        new_notes,
                        new_consent,
                        json.dumps(merged_links, ensure_ascii=False),
                        now,
                        pid,
                    ),
                )
                row = conn.execute("SELECT * FROM persons WHERE person_id = ?", (pid,)).fetchone()
                person = self._row_to_person(conn, row)
                self._sync_fts(conn, person)

            self._push_shared_person(conn, pid)
            return person

    def list_persons(self, *, query: str = "", tag: str = "", app_id: str = "", include_unlinked_shared: bool = False) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if query.strip():
                q = " ".join(f'"{tok}"*' for tok in query.strip().split() if tok)
                rows = conn.execute(
                    """SELECT p.* FROM persons p
                       JOIN persons_fts f ON f.person_id = p.person_id
                       WHERE persons_fts MATCH ?
                       ORDER BY p.display_name COLLATE NOCASE""",
                    (q,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM persons ORDER BY display_name COLLATE NOCASE").fetchall()
            items = [self._row_to_person(conn, r) for r in rows]

        if tag.strip():
            t_low = tag.strip().lower()
            items = [p for p in items if any(t.lower() == t_low for t in p.get("tags") or [])]
        if app_id.strip():
            a_low = app_id.strip().lower()
            items = [p for p in items if any(k.lower() == a_low for k in (p.get("app_links") or {}))]

        if include_unlinked_shared and not query.strip():
            known_ids = {p["person_id"] for p in items}
            for sp in list_shared_persons(self.shared_dir):
                if sp.get("person_id") not in known_ids:
                    items.append(
                        {
                            "person_id": sp["person_id"],
                            "speaker_id": sp["person_id"],
                            "slug": sp.get("slug", ""),
                            "display_name": sp.get("display_name", ""),
                            "aliases": sp.get("aliases", []),
                            "role": sp.get("role", ""),
                            "entity_type": sp.get("entity_type", "human"),
                            "tags": sp.get("tags", []),
                            "notes": sp.get("notes", ""),
                            "consent_status": sp.get("consent_status", "consented"),
                            "app_links": sp.get("app_links", {}),
                            "sample_count": 0,
                            "total_voiced_seconds": 0.0,
                            "enrolled_engines": [],
                            "face_id_linked": bool((sp.get("face_id_ref") or {}).get("enrolled")),
                            "shared_only": True,
                            "created_at": sp.get("created_at", ""),
                            "updated_at": sp.get("updated_at", ""),
                        }
                    )
        return items

    def get_person_detail(self, identifier: str) -> dict[str, Any] | None:
        person = self.resolve_person(identifier)
        if not person:
            return None
        pid = person["person_id"]
        with self._connect() as conn:
            samples = [
                dict(r)
                for r in conn.execute(
                    """SELECT s.sample_id, s.pcm_sha256, s.app_id, s.source_path, s.start_ms, s.end_ms,
                              s.label, s.quality_score, s.created_at,
                              b.duration_seconds, b.voiced_seconds, b.snr_db, b.reference_count,
                              b.dedup_hits, b.clip_path, b.source_apps_json
                       FROM voice_samples s JOIN audio_blobs b ON b.pcm_sha256 = s.pcm_sha256
                       WHERE s.person_id = ?
                       ORDER BY s.created_at DESC""",
                    (pid,),
                ).fetchall()
            ]
            for s in samples:
                s["source_apps"] = json.loads(s.pop("source_apps_json", "[]") or "[]")
            centroids = [
                {
                    "engine_id": str(r["engine_id"]),
                    "embedding_dim": int(r["embedding_dim"]),
                    "sample_count": int(r["sample_count"]),
                    "total_voiced_seconds": round(float(r["total_voiced_seconds"]), 2),
                    "updated_at": str(r["updated_at"]),
                }
                for r in conn.execute("SELECT * FROM centroids WHERE person_id = ?", (pid,)).fetchall()
            ]
        return {**person, "samples": samples, "centroids": centroids}

    def delete_person(self, identifier: str, *, dry_run: bool = True, confirm: bool = False) -> dict[str, Any]:
        person = self.resolve_person(identifier)
        if not person:
            return {"status": "not_found", "identifier": identifier}
        pid = person["person_id"]
        if dry_run or not confirm:
            return {
                "status": "dry_run",
                "action": "delete_person",
                "person_id": pid,
                "display_name": person["display_name"],
                "sample_count": person["sample_count"],
                "note": "Re-run with dry_run=False and confirm=True to permanently remove this person's voiceprints.",
            }
        with self._connect() as conn:
            # Find orphaned audio blobs after cascade delete
            blob_rows = conn.execute(
                "SELECT pcm_sha256 FROM voice_samples WHERE person_id = ?",
                (pid,),
            ).fetchall()
            conn.execute("DELETE FROM persons WHERE person_id = ?", (pid,))
            conn.execute("DELETE FROM persons_fts WHERE person_id = ?", (pid,))
            removed_clips = 0
            for br in blob_rows:
                sha = str(br["pcm_sha256"])
                still = conn.execute("SELECT COUNT(*) AS c FROM voice_samples WHERE pcm_sha256 = ?", (sha,)).fetchone()
                if still and int(still["c"]) == 0:
                    clip_row = conn.execute("SELECT clip_path FROM audio_blobs WHERE pcm_sha256 = ?", (sha,)).fetchone()
                    if clip_row and clip_row["clip_path"]:
                        Path(clip_row["clip_path"]).unlink(missing_ok=True)
                        removed_clips += 1
                    conn.execute("DELETE FROM audio_blobs WHERE pcm_sha256 = ?", (sha,))
        clear_voice_ref_in_shared_person(pid, shared_dir=self.shared_dir)
        return {
            "status": "deleted",
            "person_id": pid,
            "display_name": person["display_name"],
            "removed_clips": removed_clips,
        }

    def merge_persons(
        self,
        *,
        source_identifier: str,
        target_identifier: str,
        dry_run: bool = True,
        confirm: bool = False,
    ) -> dict[str, Any]:
        src = self.resolve_person(source_identifier)
        dst = self.resolve_person(target_identifier)
        if not src or not dst:
            return {"status": "not_found", "source": source_identifier, "target": target_identifier}
        if src["person_id"] == dst["person_id"]:
            return {"status": "noop", "reason": "Source and target refer to the same person.", "person_id": dst["person_id"]}
        if dry_run or not confirm:
            return {
                "status": "dry_run",
                "action": "merge_persons",
                "source": {"person_id": src["person_id"], "display_name": src["display_name"], "sample_count": src["sample_count"]},
                "target": {"person_id": dst["person_id"], "display_name": dst["display_name"], "sample_count": dst["sample_count"]},
                "note": "Re-run with dry_run=False and confirm=True to merge voice samples and aliases into target.",
            }
        with self._connect() as conn:
            src_samples = conn.execute("SELECT * FROM voice_samples WHERE person_id = ?", (src["person_id"],)).fetchall()
            moved = 0
            deduped = 0
            for s in src_samples:
                exists = conn.execute(
                    "SELECT 1 FROM voice_samples WHERE person_id = ? AND pcm_sha256 = ?",
                    (dst["person_id"], s["pcm_sha256"]),
                ).fetchone()
                if exists:
                    deduped += 1
                else:
                    conn.execute(
                        "UPDATE voice_samples SET person_id = ? WHERE sample_id = ?",
                        (dst["person_id"], s["sample_id"]),
                    )
                    moved += 1
            merged_aliases = sorted(set(dst["aliases"]) | set(src["aliases"]) | {src["display_name"]} - {dst["display_name"]})
            merged_tags = sorted(set(dst["tags"]) | set(src["tags"]))
            merged_links = {**src["app_links"], **dst["app_links"]}
            conn.execute(
                "UPDATE persons SET aliases_json = ?, tags_json = ?, app_links_json = ?, updated_at = ? WHERE person_id = ?",
                (
                    json.dumps(merged_aliases, ensure_ascii=False),
                    json.dumps(merged_tags, ensure_ascii=False),
                    json.dumps(merged_links, ensure_ascii=False),
                    utc_now_iso(),
                    dst["person_id"],
                ),
            )
            conn.execute("DELETE FROM persons WHERE person_id = ?", (src["person_id"],))
            conn.execute("DELETE FROM persons_fts WHERE person_id = ?", (src["person_id"],))
            self._recompute_centroids_for_person(conn, dst["person_id"])
            row = conn.execute("SELECT * FROM persons WHERE person_id = ?", (dst["person_id"],)).fetchone()
            updated = self._row_to_person(conn, row)
            self._sync_fts(conn, updated)
            self._push_shared_person(conn, dst["person_id"])
        clear_voice_ref_in_shared_person(src["person_id"], shared_dir=self.shared_dir)
        return {
            "status": "merged",
            "moved_samples": moved,
            "deduplicated_samples": deduped,
            "person": updated,
        }

    # ── Enrollment & Content-Addressed Deduplication ──────────────────────────

    def _recompute_centroids_for_person(self, conn: sqlite3.Connection, person_id: str) -> list[str]:
        rows = conn.execute(
            """SELECT e.engine_id, e.embedding_dim, e.vector_blob, b.quality_score, b.voiced_seconds
               FROM voice_samples s
               JOIN embeddings e ON e.pcm_sha256 = s.pcm_sha256
               JOIN audio_blobs b ON b.pcm_sha256 = s.pcm_sha256
               WHERE s.person_id = ?""",
            (person_id,),
        ).fetchall()
        conn.execute("DELETE FROM centroids WHERE person_id = ?", (person_id,))
        by_engine: dict[str, list[tuple[np.ndarray, float, float]]] = {}
        for r in rows:
            vec = np.frombuffer(r["vector_blob"], dtype=np.float32).copy()
            w = max(0.15, float(r["quality_score"] or 0.5)) * math.sqrt(max(0.5, float(r["voiced_seconds"] or 1.0)))
            by_engine.setdefault(str(r["engine_id"]), []).append((vec, w, float(r["voiced_seconds"] or 0.0)))

        now = utc_now_iso()
        rebuilt: list[str] = []
        for eid, items in by_engine.items():
            dim = len(items[0][0])
            acc = np.zeros(dim, dtype=np.float64)
            total_w = 0.0
            total_voiced = 0.0
            for v, w, vs in items:
                if len(v) != dim:
                    continue
                acc += v.astype(np.float64) * w
                total_w += w
                total_voiced += vs
            if total_w > 0:
                acc /= total_w
            nrm = float(np.linalg.norm(acc))
            if nrm > 1e-9:
                acc /= nrm
            vec32 = acc.astype(np.float32)
            conn.execute(
                """INSERT OR REPLACE INTO centroids (
                    person_id, engine_id, embedding_dim, sample_count, total_voiced_seconds, vector_blob, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (person_id, eid, dim, len(items), round(total_voiced, 3), vec32.tobytes(), now),
            )
            rebuilt.append(eid)
        return rebuilt

    def enroll_voice(
        self,
        *,
        display_name: str = "",
        person_id: str | None = None,
        audio_path: str | Path | None = None,
        audio_b64: str | None = None,
        pcm16_b64: str | None = None,
        sample_rate: int = TARGET_SAMPLE_RATE,
        start_ms: int | None = None,
        end_ms: int | None = None,
        app_id: str = "",
        external_app_id: str = "",
        aliases: list[str] | None = None,
        role: str | None = None,
        entity_type: str | None = None,
        tags: list[str] | None = None,
        notes: str | None = None,
        consent_status: str | None = None,
        label: str = "",
        engine: str = "auto",
        force_low_quality: bool = False,
    ) -> dict[str, Any]:
        """Enroll a voice sample for a person with automatic SHA-256 content-addressed deduplication."""
        assert_app_allowed(app_id, self.state_dir)
        settings = load_engine_settings(self.state_dir)
        pol = load_policy(self.state_dir)

        app_links = {app_id.strip(): external_app_id.strip()} if (app_id.strip() and external_app_id.strip()) else None
        person = self.upsert_person(
            display_name=display_name,
            person_id=person_id,
            aliases=aliases,
            role=role,
            entity_type=entity_type,
            tags=tags,
            notes=notes,
            consent_status=consent_status,
            app_links=app_links,
        )
        assert_speaker_allowed(
            person_id=person["person_id"],
            display_name=person["display_name"],
            slug=person["slug"],
            consent_status=person["consent_status"],
            is_enrollment=True,
            state_dir=self.state_dir,
        )

        samples, sr, source_sha, resolved_src = decode_audio_input(
            audio_path=audio_path,
            audio_b64=audio_b64,
            pcm16_b64=pcm16_b64,
            sample_rate=sample_rate,
            start_ms=start_ms,
            end_ms=end_ms,
            resource_profile=str(settings.get("resource_profile") or "balanced"),
        )
        emb: EmbeddingResult = extract_voiceprint(
            samples,
            sample_rate=sr,
            engine=engine,
            models_dir=self.models_dir,
            state_dir=self.state_dir,
        )
        min_s = float(settings.get("min_speech_seconds") or 0.8)
        if not force_low_quality and float(emb.quality.get("voiced_seconds") or 0.0) < min(0.35, min_s):
            return {
                "ok": False,
                "status": "insufficient_audio",
                "person_id": person["person_id"],
                "display_name": person["display_name"],
                "audio_quality": emb.quality,
                "message": "Clip does not contain enough voiced speech to build a reliable voiceprint.",
            }

        now = utc_now_iso()
        deduplicated_blob = False
        deduplicated_sample = False
        store_clips = bool(pol.get("store_audio_clips", True)) and bool(settings.get("store_audio_clips", True))

        with self._connect() as conn:
            blob_row = conn.execute("SELECT * FROM audio_blobs WHERE pcm_sha256 = ?", (emb.pcm_sha256,)).fetchone()
            if blob_row:
                deduplicated_blob = True
                apps = set(json.loads(blob_row["source_apps_json"] or "[]"))
                if app_id.strip():
                    apps.add(app_id.strip())
                conn.execute(
                    """UPDATE audio_blobs
                       SET reference_count = reference_count + 1,
                           dedup_hits = dedup_hits + 1,
                           source_apps_json = ?,
                           last_referenced_at = ?
                       WHERE pcm_sha256 = ?""",
                    (json.dumps(sorted(apps), ensure_ascii=False), now, emb.pcm_sha256),
                )
                clip_path_str = str(blob_row["clip_path"] or "")
            else:
                clip_path_str = ""
                size_bytes = 0
                if store_clips:
                    clip_file = self.clips_dir / emb.pcm_sha256[:2] / f"{emb.pcm_sha256}.wav"
                    size_bytes = _write_wav_16k_mono(clip_file, samples, sample_rate=sr)
                    clip_path_str = str(clip_file)
                apps = [app_id.strip()] if app_id.strip() else []
                conn.execute(
                    """INSERT INTO audio_blobs (
                        pcm_sha256, source_sha256, acoustic_hash, clip_path, size_bytes,
                        duration_seconds, voiced_seconds, snr_db, quality_score,
                        reference_count, dedup_hits, source_apps_json, created_at, last_referenced_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 0, ?, ?, ?)""",
                    (
                        emb.pcm_sha256,
                        source_sha,
                        emb.acoustic_hash,
                        clip_path_str,
                        size_bytes,
                        float(emb.quality.get("duration_seconds") or 0.0),
                        float(emb.quality.get("voiced_seconds") or 0.0),
                        float(emb.quality.get("snr_db") or 0.0),
                        float(emb.quality.get("quality_score") or 0.0),
                        json.dumps(apps, ensure_ascii=False),
                        now,
                        now,
                    ),
                )

            # Always ensure embedding for active engine AND built-in acoustic_v1 fallback exist
            conn.execute(
                """INSERT OR IGNORE INTO embeddings (pcm_sha256, engine_id, embedding_dim, vector_blob, created_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (emb.pcm_sha256, emb.engine_id, emb.embedding_dim, emb.vector.astype(np.float32).tobytes(), now),
            )
            if emb.engine_id != ACOUSTIC_ENGINE_ID:
                ac_emb = extract_voiceprint(
                    samples,
                    sample_rate=sr,
                    engine=ACOUSTIC_ENGINE_ID,
                    models_dir=self.models_dir,
                    state_dir=self.state_dir,
                )
                conn.execute(
                    """INSERT OR IGNORE INTO embeddings (pcm_sha256, engine_id, embedding_dim, vector_blob, created_at)
                       VALUES (?, ?, ?, ?, ?)""",
                    (emb.pcm_sha256, ac_emb.engine_id, ac_emb.embedding_dim, ac_emb.vector.astype(np.float32).tobytes(), now),
                )

            existing_sample = conn.execute(
                "SELECT sample_id FROM voice_samples WHERE person_id = ? AND pcm_sha256 = ?",
                (person["person_id"], emb.pcm_sha256),
            ).fetchone()
            if existing_sample:
                deduplicated_sample = True
                sample_id = str(existing_sample["sample_id"])
            else:
                sample_id = f"smp_{secrets.token_hex(6)}"
                conn.execute(
                    """INSERT INTO voice_samples (
                        sample_id, person_id, pcm_sha256, app_id, source_path,
                        start_ms, end_ms, label, quality_score, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        sample_id,
                        person["person_id"],
                        emb.pcm_sha256,
                        app_id.strip(),
                        resolved_src,
                        int(start_ms) if start_ms is not None else None,
                        int(end_ms) if end_ms is not None else None,
                        label.strip(),
                        float(emb.quality.get("quality_score") or 0.0),
                        now,
                    ),
                )

            rebuilt = self._recompute_centroids_for_person(conn, person["person_id"])
            self._touch_app(conn, app_id, "enroll_calls", dedup_inc=1 if deduplicated_blob else 0)
            row = conn.execute("SELECT * FROM persons WHERE person_id = ?", (person["person_id"],)).fetchone()
            updated_person = self._row_to_person(conn, row)
            self._push_shared_person(conn, person["person_id"])

        return {
            "ok": True,
            "status": "deduplicated" if deduplicated_sample else "enrolled",
            "deduplicated": deduplicated_blob,
            "deduplicated_for_person": deduplicated_sample,
            "sample_id": sample_id,
            "pcm_sha256": emb.pcm_sha256,
            "acoustic_hash": emb.acoustic_hash,
            "engine_id": emb.engine_id,
            "embedding_dim": emb.embedding_dim,
            "rebuilt_engines": rebuilt,
            "audio_quality": emb.quality,
            "clip_stored": bool(clip_path_str),
            "person": updated_person,
        }

    # ── 1:N Identification, 1:1 Verification & Multi-Speaker Timeline Matching ─

    def _score_against_centroids(
        self,
        conn: sqlite3.Connection,
        vec: np.ndarray,
        engine_id: str,
        *,
        candidate_person_ids: list[str] | None = None,
        group_tag: str = "",
        top_k: int = 5,
        threshold: float = 0.72,
    ) -> list[dict[str, Any]]:
        rows = conn.execute(
            """SELECT c.person_id, c.vector_blob, c.sample_count, p.*
               FROM centroids c JOIN persons p ON p.person_id = c.person_id
               WHERE c.engine_id = ?""",
            (engine_id,),
        ).fetchall()

        cand_set = {str(x).strip() for x in (candidate_person_ids or []) if str(x).strip()}
        tag_low = group_tag.strip().lower()

        scored: list[dict[str, Any]] = []
        for r in rows:
            pid = str(r["person_id"])
            if cand_set and pid not in cand_set and str(r["slug"]) not in cand_set:
                continue
            if is_speaker_ignored(
                person_id=pid,
                display_name=str(r["display_name"]),
                slug=str(r["slug"]),
                state_dir=self.state_dir,
            ):
                continue
            if str(r["consent_status"]) == "revoked":
                continue
            tags = json.loads(r["tags_json"] or "[]")
            if tag_low and not any(str(t).lower() == tag_low for t in tags):
                continue

            cvec = np.frombuffer(r["vector_blob"], dtype=np.float32)
            sim = cosine_similarity(vec, cvec)
            # Also check best individual sample similarity for multi-condition robustness (e.g. mic vs phone)
            s_rows = conn.execute(
                """SELECT e.vector_blob FROM voice_samples s
                   JOIN embeddings e ON e.pcm_sha256 = s.pcm_sha256 AND e.engine_id = ?
                   WHERE s.person_id = ?""",
                (engine_id, pid),
            ).fetchall()
            best_sample_sim = sim
            for sr in s_rows:
                sv = np.frombuffer(sr["vector_blob"], dtype=np.float32)
                best_sample_sim = max(best_sample_sim, cosine_similarity(vec, sv))
            blended_sim = round(0.70 * sim + 0.30 * best_sample_sim, 4)

            scored.append(
                {
                    "person_id": pid,
                    "speaker_id": pid,
                    "slug": str(r["slug"]),
                    "display_name": str(r["display_name"]),
                    "role": str(r["role"] or ""),
                    "entity_type": str(r["entity_type"] or "human"),
                    "tags": tags,
                    "app_links": json.loads(r["app_links_json"] or "{}"),
                    "sample_count": int(r["sample_count"]),
                    "similarity": blended_sim,
                    "centroid_similarity": round(sim, 4),
                    "best_sample_similarity": round(best_sample_sim, 4),
                }
            )

        scored.sort(key=lambda x: x["similarity"], reverse=True)
        top = scored[: max(1, int(top_k))]
        for idx, item in enumerate(top):
            nxt_sim = top[idx + 1]["similarity"] if idx + 1 < len(top) else (threshold - 0.1)
            item["confidence"] = similarity_to_confidence(item["similarity"], threshold, item["similarity"] - nxt_sim)
        return top

    def identify_speaker(
        self,
        *,
        audio_path: str | Path | None = None,
        audio_b64: str | None = None,
        pcm16_b64: str | None = None,
        sample_rate: int = TARGET_SAMPLE_RATE,
        start_ms: int | None = None,
        end_ms: int | None = None,
        app_id: str = "",
        session_id: str = "",
        segment_id: str = "",
        candidate_person_ids: list[str] | None = None,
        group_tag: str = "",
        top_k: int = 5,
        threshold: float | None = None,
        engine: str = "auto",
    ) -> dict[str, Any]:
        """Identify who is speaking (1:N) against the shared voiceprint vault."""
        assert_app_allowed(app_id, self.state_dir)
        settings = load_engine_settings(self.state_dir)
        pol = load_policy(self.state_dir)
        eff_threshold = max(
            float(pol.get("min_match_threshold") or 0.55),
            float(threshold if threshold is not None else settings.get("match_threshold", 0.72)),
        )
        ambiguity_margin = float(settings.get("ambiguity_margin") or 0.04)

        samples, sr, source_sha, _ = decode_audio_input(
            audio_path=audio_path,
            audio_b64=audio_b64,
            pcm16_b64=pcm16_b64,
            sample_rate=sample_rate,
            start_ms=start_ms,
            end_ms=end_ms,
            resource_profile=str(settings.get("resource_profile") or "balanced"),
        )
        emb = extract_voiceprint(
            samples,
            sample_rate=sr,
            engine=engine,
            models_dir=self.models_dir,
            state_dir=self.state_dir,
        )
        if not emb.quality.get("usable"):
            env = build_identity_envelope(
                decision="insufficient_audio",
                engine_id=emb.engine_id,
                embedding_dim=emb.embedding_dim,
                threshold=eff_threshold,
                matches=[],
                audio_quality=emb.quality,
                app_id=app_id,
                session_id=session_id,
                segment_id=segment_id,
                start_ms=start_ms,
                end_ms=end_ms,
                source_sha256=source_sha,
            )
            return {"ok": True, **env, "envelope": env}

        with self._connect() as conn:
            active_engine = emb.engine_id
            vec = emb.vector
            # If requested neural engine has no enrolled centroids yet, cleanly fall back to acoustic_v1 centroids
            has_eng = conn.execute("SELECT 1 FROM centroids WHERE engine_id = ? LIMIT 1", (active_engine,)).fetchone()
            if not has_eng and active_engine != ACOUSTIC_ENGINE_ID:
                ac = extract_voiceprint(
                    samples,
                    sample_rate=sr,
                    engine=ACOUSTIC_ENGINE_ID,
                    models_dir=self.models_dir,
                    state_dir=self.state_dir,
                )
                active_engine = ac.engine_id
                vec = ac.vector

            matches = self._score_against_centroids(
                conn,
                vec,
                active_engine,
                candidate_person_ids=candidate_person_ids,
                group_tag=group_tag,
                top_k=top_k,
                threshold=eff_threshold,
            )
            decision = "unknown"
            if matches and matches[0]["similarity"] >= eff_threshold:
                if len(matches) >= 2 and (matches[0]["similarity"] - matches[1]["similarity"]) < ambiguity_margin:
                    decision = "ambiguous"
                else:
                    decision = "matched"

            env = build_identity_envelope(
                decision=decision,
                engine_id=active_engine,
                embedding_dim=int(len(vec)),
                threshold=eff_threshold,
                matches=matches,
                audio_quality=emb.quality,
                app_id=app_id,
                session_id=session_id,
                segment_id=segment_id,
                start_ms=start_ms,
                end_ms=end_ms,
                source_sha256=source_sha,
            )
            self._touch_app(conn, app_id, "identify_calls")
            conn.execute(
                """INSERT INTO recognition_log (
                    event_id, app_id, mode, decision, person_id, display_name,
                    similarity, confidence, engine_id, source_sha256, created_at
                ) VALUES (?, ?, 'identify', ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    f"evt_{secrets.token_hex(6)}",
                    app_id.strip(),
                    decision,
                    env["person_id"],
                    env["display_name"],
                    float(env["similarity"]),
                    float(env["confidence"]),
                    active_engine,
                    source_sha,
                    utc_now_iso(),
                ),
            )
        return {"ok": True, **env, "envelope": env}

    def verify_speaker(
        self,
        *,
        claimed_person: str,
        audio_path: str | Path | None = None,
        audio_b64: str | None = None,
        pcm16_b64: str | None = None,
        sample_rate: int = TARGET_SAMPLE_RATE,
        start_ms: int | None = None,
        end_ms: int | None = None,
        app_id: str = "",
        threshold: float | None = None,
        engine: str = "auto",
    ) -> dict[str, Any]:
        """Verify (1:1) whether an audio clip matches a specific claimed person."""
        assert_app_allowed(app_id, self.state_dir)
        person = self.resolve_person(claimed_person)
        if not person:
            return {"ok": False, "status": "not_found", "claimed_person": claimed_person, "verified": False}
        assert_speaker_allowed(
            person_id=person["person_id"],
            display_name=person["display_name"],
            slug=person["slug"],
            consent_status=person["consent_status"],
            is_enrollment=False,
            state_dir=self.state_dir,
        )

        settings = load_engine_settings(self.state_dir)
        pol = load_policy(self.state_dir)
        eff_threshold = max(
            float(pol.get("min_verify_threshold") or 0.60),
            float(threshold if threshold is not None else settings.get("verify_threshold", 0.75)),
        )
        samples, sr, source_sha, _ = decode_audio_input(
            audio_path=audio_path,
            audio_b64=audio_b64,
            pcm16_b64=pcm16_b64,
            sample_rate=sample_rate,
            start_ms=start_ms,
            end_ms=end_ms,
            resource_profile=str(settings.get("resource_profile") or "balanced"),
        )
        emb = extract_voiceprint(samples, sample_rate=sr, engine=engine, models_dir=self.models_dir, state_dir=self.state_dir)
        if not emb.quality.get("usable"):
            return {
                "ok": True,
                "verified": False,
                "decision": "insufficient_audio",
                "person_id": person["person_id"],
                "display_name": person["display_name"],
                "similarity": 0.0,
                "confidence": 0.0,
                "threshold": eff_threshold,
                "audio_quality": emb.quality,
            }

        with self._connect() as conn:
            active_engine = emb.engine_id
            vec = emb.vector
            row = conn.execute(
                "SELECT vector_blob FROM centroids WHERE person_id = ? AND engine_id = ?",
                (person["person_id"], active_engine),
            ).fetchone()
            if not row and active_engine != ACOUSTIC_ENGINE_ID:
                ac = extract_voiceprint(samples, sample_rate=sr, engine=ACOUSTIC_ENGINE_ID, models_dir=self.models_dir, state_dir=self.state_dir)
                active_engine = ac.engine_id
                vec = ac.vector
                row = conn.execute(
                    "SELECT vector_blob FROM centroids WHERE person_id = ? AND engine_id = ?",
                    (person["person_id"], active_engine),
                ).fetchone()
            if not row:
                return {
                    "ok": False,
                    "verified": False,
                    "status": "not_enrolled",
                    "person_id": person["person_id"],
                    "display_name": person["display_name"],
                    "message": "Person exists in registry but has no enrolled voiceprints yet.",
                }

            all_scores = self._score_against_centroids(conn, vec, active_engine, top_k=50, threshold=eff_threshold)
            target_score = next((s for s in all_scores if s["person_id"] == person["person_id"]), None)
            best_impostor = next((s for s in all_scores if s["person_id"] != person["person_id"]), None)
            sim = float(target_score["similarity"]) if target_score else 0.0
            impostor_sim = float(best_impostor["similarity"]) if best_impostor else 0.0
            margin = round(sim - impostor_sim, 4) if best_impostor else round(sim - eff_threshold, 4)
            verified = sim >= eff_threshold and (best_impostor is None or sim >= impostor_sim - 0.01)
            conf = similarity_to_confidence(sim, eff_threshold, margin)

            self._touch_app(conn, app_id, "verify_calls")
            conn.execute(
                """INSERT INTO recognition_log (
                    event_id, app_id, mode, decision, person_id, display_name,
                    similarity, confidence, engine_id, source_sha256, created_at
                ) VALUES (?, ?, 'verify', ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    f"evt_{secrets.token_hex(6)}",
                    app_id.strip(),
                    "matched" if verified else "unknown",
                    person["person_id"] if verified else None,
                    person["display_name"] if verified else "",
                    sim,
                    conf,
                    active_engine,
                    source_sha,
                    utc_now_iso(),
                ),
            )

        return {
            "ok": True,
            "verified": verified,
            "decision": "matched" if verified else "unknown",
            "person_id": person["person_id"],
            "speaker_id": person["person_id"],
            "display_name": person["display_name"],
            "role": person["role"],
            "similarity": round(sim, 4),
            "confidence": conf,
            "threshold": round(eff_threshold, 4),
            "best_impostor_similarity": round(impostor_sim, 4) if best_impostor else None,
            "margin_over_impostor": margin,
            "engine_id": active_engine,
            "audio_quality": emb.quality,
            "disclosure": (
                "Probabilistic local voice verification for attribution and workflow routing — "
                "not a sole high-security biometric authentication gate."
            ),
        }

    def identify_timeline(
        self,
        *,
        audio_path: str | Path,
        segments: list[dict[str, Any]] | None = None,
        app_id: str = "",
        candidate_person_ids: list[str] | None = None,
        group_tag: str = "",
        threshold: float | None = None,
        engine: str = "auto",
    ) -> dict[str, Any]:
        """Identify speakers across a multi-speaker recording or diarization cluster list (`cluster_id -> person`)."""
        assert_app_allowed(app_id, self.state_dir)
        settings = load_engine_settings(self.state_dir)
        buf = load_audio(audio_path, target_sr=TARGET_SAMPLE_RATE, resource_profile=str(settings.get("resource_profile") or "balanced"))
        segs = segments or auto_segment_speech(buf.samples, sample_rate=buf.sample_rate)

        results: list[dict[str, Any]] = []
        cluster_votes: dict[str, dict[str, list[float]]] = {}
        person_lookup: dict[str, dict[str, Any]] = {}

        for idx, seg in enumerate(segs):
            s_ms = int(seg.get("start_ms") or 0)
            e_ms = int(seg.get("end_ms") or 0)
            cid = str(seg.get("cluster_id") or seg.get("speaker") or f"SEG_{idx + 1}")
            clip = slice_audio_ms(buf.samples, buf.sample_rate, s_ms, e_ms)
            if len(clip) < 400:
                continue
            pcm_b64 = base64.b64encode(np.round(np.clip(clip, -1.0, 1.0) * 32767.0).astype(np.int16).tobytes()).decode("ascii")
            res = self.identify_speaker(
                pcm16_b64=pcm_b64,
                sample_rate=buf.sample_rate,
                start_ms=s_ms,
                end_ms=e_ms,
                app_id=app_id,
                segment_id=cid,
                candidate_person_ids=candidate_person_ids,
                group_tag=group_tag,
                threshold=threshold,
                engine=engine,
            )
            results.append(
                {
                    "index": idx,
                    "cluster_id": cid,
                    "start_ms": s_ms,
                    "end_ms": e_ms,
                    "decision": res["decision"],
                    "matched": res["matched"],
                    "person_id": res["person_id"],
                    "display_name": res["display_name"],
                    "role": res["role"],
                    "similarity": res["similarity"],
                    "confidence": res["confidence"],
                }
            )
            if res["matched"] and res["person_id"]:
                pid = str(res["person_id"])
                cluster_votes.setdefault(cid, {}).setdefault(pid, []).append(float(res["similarity"]))
                person_lookup[pid] = {
                    "person_id": pid,
                    "display_name": res["display_name"],
                    "role": res["role"],
                    "app_links": res.get("app_links", {}),
                }

        cluster_mapping: dict[str, dict[str, Any]] = {}
        for cid, votes in cluster_votes.items():
            best_pid, sims = max(votes.items(), key=lambda kv: (len(kv[1]), sum(kv[1]) / len(kv[1])))
            meta = person_lookup[best_pid]
            cluster_mapping[cid] = {
                **meta,
                "matched_segments": len(sims),
                "mean_similarity": round(sum(sims) / len(sims), 4),
            }

        return {
            "ok": True,
            "audio_path": str(buf.source_path),
            "source_sha256": buf.sha256,
            "duration_seconds": buf.duration_seconds,
            "segment_count": len(results),
            "cluster_mapping": cluster_mapping,
            "segments": results,
        }

    # ── Re-Embedding, Stats & Portable SHA-256 Bundles ────────────────────────

    def reembed_all(self, *, engine: str = "auto") -> dict[str, Any]:
        """Re-compute embeddings & centroids from stored canonical clips (e.g. after downloading neural ONNX)."""
        reembedded = 0
        skipped_no_clip = 0
        engines_touched: set[str] = set()
        now = utc_now_iso()
        with self._connect() as conn:
            blobs = conn.execute("SELECT pcm_sha256, clip_path FROM audio_blobs").fetchall()
            for b in blobs:
                cp = str(b["clip_path"] or "")
                if not cp or not Path(cp).is_file():
                    skipped_no_clip += 1
                    continue
                buf = load_audio(cp, target_sr=TARGET_SAMPLE_RATE)
                emb = extract_voiceprint(
                    buf.samples,
                    sample_rate=buf.sample_rate,
                    engine=engine,
                    models_dir=self.models_dir,
                    state_dir=self.state_dir,
                )
                conn.execute(
                    """INSERT OR REPLACE INTO embeddings (pcm_sha256, engine_id, embedding_dim, vector_blob, created_at)
                       VALUES (?, ?, ?, ?, ?)""",
                    (b["pcm_sha256"], emb.engine_id, emb.embedding_dim, emb.vector.astype(np.float32).tobytes(), now),
                )
                engines_touched.add(emb.engine_id)
                reembedded += 1

            pids = [str(r["person_id"]) for r in conn.execute("SELECT person_id FROM persons").fetchall()]
            for pid in pids:
                self._recompute_centroids_for_person(conn, pid)
                self._push_shared_person(conn, pid)

        return {
            "ok": True,
            "reembedded_blobs": reembedded,
            "skipped_without_clip": skipped_no_clip,
            "persons_rebuilt": len(pids),
            "engines": sorted(engines_touched),
        }

    def stats(self) -> dict[str, Any]:
        """Return deduplication savings, vault counts, and recent activity telemetry."""
        with self._connect() as conn:
            p_cnt = int(conn.execute("SELECT COUNT(*) FROM persons").fetchone()[0])
            s_cnt = int(conn.execute("SELECT COUNT(*) FROM voice_samples").fetchone()[0])
            b_row = conn.execute(
                """SELECT COUNT(*) AS uniq_blobs,
                          COALESCE(SUM(size_bytes), 0) AS bytes_stored,
                          COALESCE(SUM(voiced_seconds), 0.0) AS voiced_s,
                          COALESCE(SUM(reference_count), 0) AS total_refs,
                          COALESCE(SUM(dedup_hits), 0) AS dedup_hits,
                          COALESCE(SUM(dedup_hits * size_bytes), 0) AS bytes_saved,
                          COALESCE(SUM(dedup_hits * voiced_seconds), 0.0) AS seconds_saved
                   FROM audio_blobs"""
            ).fetchone()
            a_cnt = int(conn.execute("SELECT COUNT(*) FROM client_apps").fetchone()[0])
            e_rows = conn.execute("SELECT engine_id, COUNT(*) AS c FROM centroids GROUP BY engine_id").fetchall()
            recent = [
                dict(r)
                for r in conn.execute("SELECT * FROM recognition_log ORDER BY created_at DESC LIMIT 20").fetchall()
            ]

        return {
            "person_count": p_cnt,
            "sample_count": s_cnt,
            "unique_audio_blobs": int(b_row["uniq_blobs"]),
            "total_blob_references": int(b_row["total_refs"]),
            "dedup_hits": int(b_row["dedup_hits"]),
            "bytes_stored": int(b_row["bytes_stored"]),
            "bytes_saved_by_dedup": int(b_row["bytes_saved"]),
            "total_voiced_seconds": round(float(b_row["voiced_s"]), 2),
            "seconds_saved_by_dedup": round(float(b_row["seconds_saved"]), 2),
            "connected_app_count": a_cnt,
            "centroids_by_engine": {str(r["engine_id"]): int(r["c"]) for r in e_rows},
            "recent_recognitions": recent,
            "vault_db": str(self.db_path),
        }

    def export_voiceprint_bundle(
        self,
        *,
        output_path: str | Path | None = None,
        person_ids: list[str] | None = None,
        include_audio_clips: bool = False,
    ) -> dict[str, Any]:
        """Export portable SHA-256 verified JSON voiceprint bundle (embeddings only by default — zero raw audio)."""
        out_path = (
            Path(output_path).expanduser().resolve()
            if output_path
            else (get_exports_dir() / f"voiceprints_bundle_{utc_now_iso().replace(':', '').replace('-', '')}.json")
        )
        out_path.parent.mkdir(parents=True, exist_ok=True)
        id_filter = {str(x).strip() for x in (person_ids or []) if str(x).strip()}

        with self._connect() as conn:
            persons = self.list_persons()
            if id_filter:
                persons = [p for p in persons if p["person_id"] in id_filter or p["slug"] in id_filter]
            bundle_persons: list[dict[str, Any]] = []
            for p in persons:
                pid = p["person_id"]
                centroids = []
                for r in conn.execute("SELECT * FROM centroids WHERE person_id = ?", (pid,)).fetchall():
                    vec = np.frombuffer(r["vector_blob"], dtype=np.float32).tolist()
                    centroids.append(
                        {
                            "engine_id": str(r["engine_id"]),
                            "embedding_dim": int(r["embedding_dim"]),
                            "sample_count": int(r["sample_count"]),
                            "total_voiced_seconds": float(r["total_voiced_seconds"]),
                            "vector": [round(float(x), 6) for x in vec],
                        }
                    )
                samples = []
                for sr in conn.execute(
                    """SELECT s.pcm_sha256, s.app_id, s.label, s.quality_score, b.duration_seconds,
                              b.voiced_seconds, b.snr_db, b.acoustic_hash, b.clip_path
                       FROM voice_samples s JOIN audio_blobs b ON b.pcm_sha256 = s.pcm_sha256
                       WHERE s.person_id = ?""",
                    (pid,),
                ).fetchall():
                    embs = {}
                    for er in conn.execute("SELECT engine_id, vector_blob FROM embeddings WHERE pcm_sha256 = ?", (sr["pcm_sha256"],)).fetchall():
                        embs[str(er["engine_id"])] = [round(float(x), 6) for x in np.frombuffer(er["vector_blob"], dtype=np.float32).tolist()]
                    item: dict[str, Any] = {
                        "pcm_sha256": str(sr["pcm_sha256"]),
                        "acoustic_hash": str(sr["acoustic_hash"]),
                        "app_id": str(sr["app_id"]),
                        "label": str(sr["label"]),
                        "duration_seconds": float(sr["duration_seconds"]),
                        "voiced_seconds": float(sr["voiced_seconds"]),
                        "snr_db": float(sr["snr_db"]),
                        "quality_score": float(sr["quality_score"]),
                        "embeddings": embs,
                    }
                    if include_audio_clips and sr["clip_path"] and Path(sr["clip_path"]).is_file():
                        item["wav_b64"] = base64.b64encode(Path(sr["clip_path"]).read_bytes()).decode("ascii")
                    samples.append(item)
                bundle_persons.append({**p, "centroids": centroids, "samples": samples})

        payload = {
            "schema_version": "roshi.voiceid.bundle.v1",
            "exported_at": utc_now_iso(),
            "include_audio_clips": bool(include_audio_clips),
            "person_count": len(bundle_persons),
            "persons": bundle_persons,
        }
        raw = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
        digest = hashlib.sha256(raw).hexdigest()
        out_path.write_bytes(raw)
        return {
            "ok": True,
            "path": str(out_path),
            "sha256": digest,
            "person_count": len(bundle_persons),
            "size_bytes": len(raw),
            "include_audio_clips": bool(include_audio_clips),
        }

    def import_voiceprint_bundle(self, bundle_path: str | Path, *, app_id: str = "bundle-import") -> dict[str, Any]:
        """Import a portable voiceprint bundle cleanly with full SHA-256 deduplication."""
        p = Path(bundle_path).expanduser().resolve()
        data = json.loads(p.read_text(encoding="utf-8"))
        imported_persons = 0
        imported_samples = 0
        deduped_samples = 0
        now = utc_now_iso()

        for prec in data.get("persons") or []:
            person = self.upsert_person(
                display_name=str(prec.get("display_name") or ""),
                person_id=prec.get("person_id"),
                aliases=prec.get("aliases"),
                role=prec.get("role"),
                entity_type=prec.get("entity_type"),
                tags=prec.get("tags"),
                notes=prec.get("notes"),
                consent_status=prec.get("consent_status"),
                app_links=prec.get("app_links"),
            )
            imported_persons += 1
            with self._connect() as conn:
                for smp in prec.get("samples") or []:
                    sha = str(smp.get("pcm_sha256") or "")
                    if not sha:
                        continue
                    blob_row = conn.execute("SELECT pcm_sha256 FROM audio_blobs WHERE pcm_sha256 = ?", (sha,)).fetchone()
                    if not blob_row:
                        clip_path_str = ""
                        size_b = 0
                        if smp.get("wav_b64"):
                            clip_file = self.clips_dir / sha[:2] / f"{sha}.wav"
                            clip_file.parent.mkdir(parents=True, exist_ok=True)
                            raw_wav = base64.b64decode(smp["wav_b64"])
                            clip_file.write_bytes(raw_wav)
                            clip_path_str = str(clip_file)
                            size_b = len(raw_wav)
                        conn.execute(
                            """INSERT INTO audio_blobs (
                                pcm_sha256, source_sha256, acoustic_hash, clip_path, size_bytes,
                                duration_seconds, voiced_seconds, snr_db, quality_score,
                                reference_count, dedup_hits, source_apps_json, created_at, last_referenced_at
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 0, ?, ?, ?)""",
                            (
                                sha,
                                sha,
                                str(smp.get("acoustic_hash") or ""),
                                clip_path_str,
                                size_b,
                                float(smp.get("duration_seconds") or 0.0),
                                float(smp.get("voiced_seconds") or 0.0),
                                float(smp.get("snr_db") or 0.0),
                                float(smp.get("quality_score") or 0.6),
                                json.dumps([app_id], ensure_ascii=False),
                                now,
                                now,
                            ),
                        )
                    else:
                        deduped_samples += 1
                        conn.execute(
                            "UPDATE audio_blobs SET reference_count = reference_count + 1, dedup_hits = dedup_hits + 1 WHERE pcm_sha256 = ?",
                            (sha,),
                        )
                    for eid, vec_list in (smp.get("embeddings") or {}).items():
                        vec = np.array(vec_list, dtype=np.float32)
                        conn.execute(
                            """INSERT OR IGNORE INTO embeddings (pcm_sha256, engine_id, embedding_dim, vector_blob, created_at)
                               VALUES (?, ?, ?, ?, ?)""",
                            (sha, str(eid), len(vec), vec.tobytes(), now),
                        )
                    exists_s = conn.execute(
                        "SELECT 1 FROM voice_samples WHERE person_id = ? AND pcm_sha256 = ?",
                        (person["person_id"], sha),
                    ).fetchone()
                    if not exists_s:
                        conn.execute(
                            """INSERT INTO voice_samples (
                                sample_id, person_id, pcm_sha256, app_id, source_path, label, quality_score, created_at
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                            (
                                f"smp_{secrets.token_hex(6)}",
                                person["person_id"],
                                sha,
                                str(smp.get("app_id") or app_id),
                                str(p),
                                str(smp.get("label") or ""),
                                float(smp.get("quality_score") or 0.6),
                                now,
                            ),
                        )
                        imported_samples += 1
                self._recompute_centroids_for_person(conn, person["person_id"])
                self._push_shared_person(conn, person["person_id"])

        return {
            "ok": True,
            "imported_persons": imported_persons,
            "imported_samples": imported_samples,
            "deduplicated_samples": deduped_samples,
        }
