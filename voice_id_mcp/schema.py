"""Canonical `roshi.identity.v1` shared identity & voiceprint envelope schema.

Aligned 100% with sibling `roshi-face-id-mcp` (`https://roshi.face-id.local/`, port 8818)
and consumer `roshi-live-chat-mcp` (`https://roshi.livechat.local/`, port 8814) so every
Roshi MCP and external app receives identical cross-modal person identity payloads.
"""

from __future__ import annotations

import datetime as dt
import re
from typing import Any

from . import SERVICE_ID

IDENTITY_SCHEMA_VERSION = "roshi.identity.v1"
PERSON_REGISTRY_SCHEMA_VERSION = "roshi.person_registry.v1"

ENTITY_TYPES: tuple[str, ...] = ("human", "ai_agent", "system", "unknown")
CONSENT_STATUSES: tuple[str, ...] = ("consented", "implied_public", "restricted", "revoked")
MATCH_DECISIONS: tuple[str, ...] = ("matched", "ambiguous", "unknown", "insufficient_audio")


def utc_now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(value)))


def slugify_person_name(name: str) -> str:
    raw = str(name or "").strip().lower()
    raw = re.sub(r"[^a-z0-9]+", "-", raw).strip("-")
    return raw or "unnamed-person"


def normalize_entity_type(raw: str | None) -> str:
    val = str(raw or "human").strip().lower().replace("-", "_").replace(" ", "_")
    if val in ("ai", "agent", "bot", "assistant", "ai_agent"):
        return "ai_agent"
    if val in ENTITY_TYPES:
        return val
    return "human"


def normalize_consent_status(raw: str | None) -> str:
    val = str(raw or "consented").strip().lower().replace("-", "_").replace(" ", "_")
    if val in CONSENT_STATUSES:
        return val
    return "consented"


def similarity_to_confidence(similarity: float, threshold: float, margin: float = 0.0) -> float:
    """Convert cosine similarity + threshold + second-best margin into calibrated confidence [0, 1]."""
    sim = clamp(similarity, -1.0, 1.0)
    thr = clamp(threshold, 0.1, 0.99)
    if sim >= thr:
        base = 0.62 + 0.34 * ((sim - thr) / max(1e-6, 1.0 - thr))
    else:
        base = 0.55 * max(0.0, (sim + 0.2) / max(1e-6, thr + 0.2))
    margin_bonus = clamp(margin * 0.45, -0.08, 0.08)
    return round(clamp(base + margin_bonus, 0.0, 0.999), 4)


def build_identity_envelope(
    *,
    decision: str,
    engine_id: str,
    embedding_dim: int,
    threshold: float,
    matches: list[dict[str, Any]],
    audio_quality: dict[str, Any],
    app_id: str = "",
    session_id: str = "",
    segment_id: str = "",
    start_ms: int | None = None,
    end_ms: int | None = None,
    source_sha256: str = "",
    timestamp_utc: str | None = None,
) -> dict[str, Any]:
    """Construct a canonical `roshi.identity.v1` voice recognition envelope."""
    best = matches[0] if matches else None
    margin = 0.0
    if len(matches) >= 2:
        margin = round(float(matches[0].get("similarity", 0.0)) - float(matches[1].get("similarity", 0.0)), 4)
    elif best is not None:
        margin = round(float(best.get("similarity", 0.0)) - float(threshold), 4)

    matched = bool(best and decision == "matched")
    env: dict[str, Any] = {
        "schema_version": IDENTITY_SCHEMA_VERSION,
        "modality": "voice",
        "source": SERVICE_ID,
        "timestamp_utc": timestamp_utc or utc_now_iso(),
        "decision": decision if decision in MATCH_DECISIONS else "unknown",
        "matched": matched,
        "person_id": best["person_id"] if matched else None,
        "speaker_id": best["person_id"] if matched else None,
        "slug": best.get("slug", "") if matched else "",
        "display_name": best["display_name"] if matched else "",
        "role": best.get("role", "") if matched else "",
        "entity_type": best.get("entity_type", "human") if matched else "",
        "similarity": best["similarity"] if best else 0.0,
        "confidence": best["confidence"] if best else 0.0,
        "threshold": round(float(threshold), 4),
        "margin": margin,
        "engine_id": str(engine_id),
        "embedding_dim": int(embedding_dim),
        "app_id": str(app_id or ""),
        "session_id": str(session_id or ""),
        "segment_id": str(segment_id or ""),
        "source_sha256": str(source_sha256 or ""),
        "app_links": best.get("app_links", {}) if matched else {},
        "candidates": matches,
        "modality_signals": {
            "audio_quality": audio_quality,
        },
        "disclosure": (
            "Probabilistic local voiceprint recognition for attribution and workflow routing — "
            "not forensic legal authentication or a sole high-security biometric gate."
        ),
    }
    if start_ms is not None:
        env["start_ms"] = max(0, int(start_ms))
    if end_ms is not None:
        env["end_ms"] = max(int(start_ms or 0), int(end_ms))
    return env
