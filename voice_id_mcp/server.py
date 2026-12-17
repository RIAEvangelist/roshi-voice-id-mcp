"""FastMCP stdio server for Roshi's Voice ID MCP (`roshi-voice-id-mcp`).

Exposes 16 composable MCP tools so Antigravity, Hermes, OpenClaw, Codex, Claude Code,
VS Code, and sibling Roshi MCPs can share one deduplicated local voiceprint registry:
  1. voice_id_doctor           — Full health, engines, vault dedup savings & sibling ecosystem status
  2. enroll_voice              — Enroll a person's voice clip/segment with automatic SHA-256 deduplication
  3. enroll_from_segments      — Batch-enroll multiple timestamped segments from a recording
  4. identify_speaker          — 1:N speaker recognition (`roshi.identity.v1` envelope)
  5. verify_speaker            — 1:1 speaker verification against a claimed person
  6. identify_timeline         — Identify speakers across diarization segments (`cluster_id -> person`)
  7. list_speakers             — Search/filter canonical speaker profiles (+ shared Face ID links)
  8. get_speaker               — Inspect a person's voiceprint samples, centroids, apps & quality stats
  9. manage_speaker            — Create/update metadata, aliases, tags, app links, merge, or delete (dry-run safe)
  10. register_client_app      — Register a consuming app & view cross-app dedup savings
  11. manage_engines           — Inspect engines, download optional neural ONNX, update thresholds, or re-embed
  12. manage_live_monitor      — Start/stop live microphone recognition or record a guided enrollment clip
  13. manage_voiceprint_bundle — Export/import portable SHA-256 voiceprint bundles across machines
  14. manage_privacy_policy    — Inspect or update lockable biometric privacy & ignore policy
  15. manage_hosting           — Local-only / opt-in Intranet (LAN) daemon control
  16. open_dashboard           — Launch Roshi's Voice ID Studio (`https://roshi.voice-id.local/`)
"""

from __future__ import annotations

import base64
import json
from typing import Any

import numpy as np
from mcp.server.fastmcp import FastMCP

from . import CANONICAL_URL, SERVICE_ID, SERVICE_NAME, __version__
from .audio_io import TARGET_SAMPLE_RATE
from .config import load_engine_settings, save_engine_settings
from .desktop_app import open_dashboard_window
from .engines import download_onnx_model, list_engines
from .hosting import get_hosting_status, manage_hosting_action, start_daemon_background
from .live_monitor import list_input_devices, record_mic_clip
from .policy import load_policy, save_policy
from .process_identity import apply_current_process_identity
from .roshi_ecosystem import ecosystem_status, http_json
from .vault import VoiceIDVault

mcp = FastMCP(SERVICE_ID)
_VAULT: VoiceIDVault | None = None


def _vault() -> VoiceIDVault:
    global _VAULT
    if _VAULT is None:
        _VAULT = VoiceIDVault()
    return _VAULT


def _json(data: Any) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False)


@mcp.tool()
def voice_id_doctor() -> str:
    """Inspect Voice ID MCP health, deduplication savings, local embedding engines, shared person registry & sibling MCPs."""
    v = _vault()
    return _json(
        {
            "ok": True,
            "service_id": SERVICE_ID,
            "service_name": SERVICE_NAME,
            "version": __version__,
            "canonical_url": CANONICAL_URL,
            "vault": v.stats(),
            "engines": list_engines(models_dir=v.models_dir, state_dir=v.state_dir),
            "engine_settings": load_engine_settings(v.state_dir),
            "policy": load_policy(v.state_dir),
            "hosting": get_hosting_status(v.state_dir),
            "audio_input_devices": list_input_devices(),
            "ecosystem": ecosystem_status(),
        }
    )


@mcp.tool()
def enroll_voice(
    display_name: str = "",
    person_id: str = "",
    audio_path: str = "",
    audio_b64: str = "",
    pcm16_b64: str = "",
    sample_rate: int = TARGET_SAMPLE_RATE,
    start_ms: int | None = None,
    end_ms: int | None = None,
    app_id: str = "",
    external_app_id: str = "",
    aliases: list[str] | None = None,
    role: str = "",
    entity_type: str = "human",
    tags: list[str] | None = None,
    notes: str = "",
    consent_status: str = "consented",
    label: str = "",
    engine: str = "auto",
) -> str:
    """Enroll a person's voice into the shared deduplicated registry (auto-deduplicates identical clips across apps)."""
    res = _vault().enroll_voice(
        display_name=display_name,
        person_id=person_id or None,
        audio_path=audio_path or None,
        audio_b64=audio_b64 or None,
        pcm16_b64=pcm16_b64 or None,
        sample_rate=sample_rate,
        start_ms=start_ms,
        end_ms=end_ms,
        app_id=app_id,
        external_app_id=external_app_id,
        aliases=aliases,
        role=role or None,
        entity_type=entity_type or None,
        tags=tags,
        notes=notes or None,
        consent_status=consent_status or None,
        label=label,
        engine=engine,
    )
    return _json(res)


@mcp.tool()
def enroll_from_segments(
    audio_path: str,
    segments: list[dict[str, Any]],
    app_id: str = "",
    engine: str = "auto",
) -> str:
    """Batch-enroll multiple timestamped speaker segments (`[{display_name, start_ms, end_ms, role?, person_id?}]`) from one recording."""
    v = _vault()
    results = []
    enrolled = 0
    deduped = 0
    for seg in segments:
        r = v.enroll_voice(
            display_name=str(seg.get("display_name") or seg.get("speaker") or ""),
            person_id=seg.get("person_id") or seg.get("speaker_id"),
            audio_path=audio_path,
            start_ms=seg.get("start_ms"),
            end_ms=seg.get("end_ms"),
            app_id=app_id,
            role=seg.get("role"),
            tags=seg.get("tags"),
            label=str(seg.get("label") or ""),
            engine=engine,
        )
        if r.get("ok"):
            if r.get("deduplicated"):
                deduped += 1
            else:
                enrolled += 1
        results.append(r)
    return _json(
        {
            "ok": True,
            "total": len(results),
            "newly_enrolled": enrolled,
            "deduplicated": deduped,
            "results": results,
        }
    )


@mcp.tool()
def identify_speaker(
    audio_path: str = "",
    audio_b64: str = "",
    pcm16_b64: str = "",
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
) -> str:
    """Identify who is speaking (1:N) against the shared local voiceprint vault (`roshi.identity.v1`)."""
    res = _vault().identify_speaker(
        audio_path=audio_path or None,
        audio_b64=audio_b64 or None,
        pcm16_b64=pcm16_b64 or None,
        sample_rate=sample_rate,
        start_ms=start_ms,
        end_ms=end_ms,
        app_id=app_id,
        session_id=session_id,
        segment_id=segment_id,
        candidate_person_ids=candidate_person_ids,
        group_tag=group_tag,
        top_k=top_k,
        threshold=threshold,
        engine=engine,
    )
    return _json(res)


@mcp.tool()
def verify_speaker(
    claimed_person: str,
    audio_path: str = "",
    audio_b64: str = "",
    pcm16_b64: str = "",
    sample_rate: int = TARGET_SAMPLE_RATE,
    start_ms: int | None = None,
    end_ms: int | None = None,
    app_id: str = "",
    threshold: float | None = None,
    engine: str = "auto",
) -> str:
    """Verify (1:1) whether an audio clip matches a specific claimed speaker (`person_id`, `slug`, or name)."""
    res = _vault().verify_speaker(
        claimed_person=claimed_person,
        audio_path=audio_path or None,
        audio_b64=audio_b64 or None,
        pcm16_b64=pcm16_b64 or None,
        sample_rate=sample_rate,
        start_ms=start_ms,
        end_ms=end_ms,
        app_id=app_id,
        threshold=threshold,
        engine=engine,
    )
    return _json(res)


@mcp.tool()
def identify_timeline(
    audio_path: str,
    segments: list[dict[str, Any]] | None = None,
    app_id: str = "",
    candidate_person_ids: list[str] | None = None,
    group_tag: str = "",
    threshold: float | None = None,
    engine: str = "auto",
) -> str:
    """Identify speakers across a multi-speaker audio recording or diarization segment list (`cluster_id -> canonical person`)."""
    return _json(
        _vault().identify_timeline(
            audio_path=audio_path,
            segments=segments,
            app_id=app_id,
            candidate_person_ids=candidate_person_ids,
            group_tag=group_tag,
            threshold=threshold,
            engine=engine,
        )
    )


@mcp.tool()
def list_speakers(
    query: str = "",
    tag: str = "",
    app_id: str = "",
    include_unlinked_shared: bool = True,
) -> str:
    """List or full-text search canonical speakers in the shared voiceprint registry (including Face ID shared profiles)."""
    items = _vault().list_persons(
        query=query,
        tag=tag,
        app_id=app_id,
        include_unlinked_shared=include_unlinked_shared,
    )
    return _json({"ok": True, "count": len(items), "persons": items})


@mcp.tool()
def get_speaker(identifier: str) -> str:
    """Get full details for a speaker (`person_id`, `slug`, name, or `app_id:external_id`), including samples and centroids."""
    detail = _vault().get_person_detail(identifier)
    if not detail:
        return _json({"ok": False, "status": "not_found", "identifier": identifier})
    return _json({"ok": True, "person": detail})


@mcp.tool()
def manage_speaker(
    action: str,
    identifier: str = "",
    display_name: str = "",
    aliases: list[str] | None = None,
    role: str | None = None,
    entity_type: str | None = None,
    tags: list[str] | None = None,
    notes: str | None = None,
    consent_status: str | None = None,
    app_id: str = "",
    external_app_id: str = "",
    target_identifier: str = "",
    dry_run: bool = True,
    confirm: bool = False,
) -> str:
    """Manage speaker profiles: action='upsert' | 'link_app' | 'merge' | 'delete' (merge & delete default dry_run=True)."""
    act = str(action or "").strip().lower()
    v = _vault()
    if act == "upsert":
        links = {app_id: external_app_id} if (app_id and external_app_id) else None
        p = v.upsert_person(
            display_name=display_name or identifier,
            person_id=identifier if identifier.startswith("per_") else None,
            aliases=aliases,
            role=role,
            entity_type=entity_type,
            tags=tags,
            notes=notes,
            consent_status=consent_status,
            app_links=links,
        )
        return _json({"ok": True, "action": "upsert", "person": p})
    if act == "link_app":
        p = v.resolve_person(identifier)
        if not p:
            return _json({"ok": False, "status": "not_found", "identifier": identifier})
        updated = v.upsert_person(person_id=p["person_id"], app_links={app_id: external_app_id})
        return _json({"ok": True, "action": "link_app", "person": updated})
    if act == "merge":
        return _json(
            v.merge_persons(
                source_identifier=identifier,
                target_identifier=target_identifier,
                dry_run=dry_run,
                confirm=confirm,
            )
        )
    if act == "delete":
        return _json(v.delete_person(identifier, dry_run=dry_run, confirm=confirm))
    return _json({"ok": False, "error": f"Unknown action '{action}'. Use upsert, link_app, merge, or delete."})


@mcp.tool()
def register_client_app(
    app_id: str = "",
    display_name: str = "",
    description: str = "",
    base_url: str = "",
) -> str:
    """Register a consuming app/MCP with the shared Voice ID registry (or omit app_id to list all connected apps)."""
    v = _vault()
    if not app_id.strip():
        return _json({"ok": True, "apps": v.list_client_apps(), "stats": v.stats()})
    app = v.register_client_app(
        app_id=app_id,
        display_name=display_name,
        description=description,
        base_url=base_url,
    )
    return _json({"ok": True, "app": app, "canonical_url": CANONICAL_URL})


@mcp.tool()
def manage_engines(
    action: str = "status",
    model_key: str = "wespeaker_resnet34_lm",
    engine: str = "auto",
    match_threshold: float | None = None,
    verify_threshold: float | None = None,
    store_audio_clips: bool | None = None,
) -> str:
    """Inspect or manage local voiceprint engines: action='status' | 'download' | 'reembed' | 'configure'."""
    act = str(action or "status").strip().lower()
    v = _vault()
    if act == "status":
        return _json(
            {
                "ok": True,
                **list_engines(models_dir=v.models_dir, state_dir=v.state_dir),
                "settings": load_engine_settings(v.state_dir),
            }
        )
    if act == "download":
        return _json({"ok": True, **download_onnx_model(model_key, models_dir=v.models_dir)})
    if act == "reembed":
        return _json(v.reembed_all(engine=engine))
    if act == "configure":
        updates: dict[str, Any] = {}
        if engine:
            updates["preferred_engine"] = engine
        if model_key:
            updates["onnx_model_id"] = model_key
        if match_threshold is not None:
            updates["match_threshold"] = float(match_threshold)
        if verify_threshold is not None:
            updates["verify_threshold"] = float(verify_threshold)
        if store_audio_clips is not None:
            updates["store_audio_clips"] = bool(store_audio_clips)
        return _json({"ok": True, "settings": save_engine_settings(updates, state_dir=v.state_dir)})
    return _json({"ok": False, "error": f"Unknown action '{action}'."})


@mcp.tool()
def manage_live_monitor(
    action: str = "status",
    display_name: str = "",
    duration_seconds: float = 4.0,
    device: int | None = None,
    window_seconds: float = 2.5,
) -> str:
    """Control live mic monitoring on the Studio daemon (`status`, `start`, `stop`) or `record_enroll` a live mic clip."""
    act = str(action or "status").strip().lower()
    if act == "record_enroll":
        audio = record_mic_clip(duration_seconds, device=device)
        pcm = np.round(np.clip(audio, -1.0, 1.0) * 32767.0).astype(np.int16).tobytes()
        return _json(
            _vault().enroll_voice(
                display_name=display_name,
                pcm16_b64=base64.b64encode(pcm).decode("ascii"),
                sample_rate=TARGET_SAMPLE_RATE,
                app_id="roshi-voice-id-mcp-mic",
                label=f"Live mic capture ({duration_seconds:.1f}s)",
            )
        )
    st = get_hosting_status()
    if not st["running"] and act == "start":
        start_daemon_background()
    if act == "status":
        res = http_json("GET", f"{CANONICAL_URL.rstrip('/')}/api/v1/live/status", timeout=1.5)
        return _json(res or {"ok": True, "running": False, "devices": list_input_devices()})
    if act == "start":
        res = http_json(
            "POST",
            f"{CANONICAL_URL.rstrip('/')}/api/v1/live/start",
            {"device": device, "window_seconds": window_seconds},
            timeout=2.0,
        )
        return _json(res or {"ok": False, "error": "daemon_unreachable"})
    if act == "stop":
        res = http_json("POST", f"{CANONICAL_URL.rstrip('/')}/api/v1/live/stop", {}, timeout=2.0)
        return _json(res or {"ok": False, "error": "daemon_unreachable"})
    return _json({"ok": False, "error": f"Unknown action '{action}'."})


@mcp.tool()
def manage_voiceprint_bundle(
    action: str = "export",
    path: str = "",
    person_ids: list[str] | None = None,
    include_audio_clips: bool = False,
) -> str:
    """Export or import a portable SHA-256 voiceprint bundle across machines (embeddings-only by default)."""
    act = str(action or "export").strip().lower()
    v = _vault()
    if act == "export":
        return _json(
            v.export_voiceprint_bundle(
                output_path=path or None,
                person_ids=person_ids,
                include_audio_clips=include_audio_clips,
            )
        )
    if act == "import":
        return _json(v.import_voiceprint_bundle(path))
    return _json({"ok": False, "error": f"Unknown action '{action}'. Use export or import."})


@mcp.tool()
def manage_privacy_policy(
    action: str = "get",
    store_audio_clips: bool | None = None,
    require_consent_for_enrollment: bool | None = None,
    ignore_speakers: list[str] | None = None,
    blocked_apps: list[str] | None = None,
) -> str:
    """Inspect or update biometric privacy policy (CLI-locked policies cannot be weakened via MCP)."""
    act = str(action or "get").strip().lower()
    st_dir = _vault().state_dir
    if act == "get":
        return _json({"ok": True, "policy": load_policy(st_dir)})
    if act == "update":
        updated = save_policy(
            {
                "store_audio_clips": store_audio_clips,
                "require_consent_for_enrollment": require_consent_for_enrollment,
                "ignore_speakers": ignore_speakers,
                "blocked_apps": blocked_apps,
            },
            state_dir=st_dir,
            from_cli=False,
        )
        return _json({"ok": True, "policy": updated})
    return _json({"ok": False, "error": f"Unknown action '{action}'. Use get or update."})


@mcp.tool()
def manage_hosting(action: str = "status", port: int | None = None) -> str:
    """Manage local-only / opt-in Intranet (LAN) HTTP+SSE daemon hosting (`status`, `start`, `stop`, `enable_intranet`, `disable_intranet`, `rotate_token`)."""
    return _json(manage_hosting_action(action=action, port=port))


@mcp.tool()
def open_dashboard() -> str:
    """Start the local daemon if needed and open Roshi's Voice ID Studio (`https://roshi.voice-id.local/`) as a native desktop app."""
    start_daemon_background()
    return _json(open_dashboard_window())


def main() -> None:
    apply_current_process_identity(plugin_id=SERVICE_ID, display_name=SERVICE_NAME)
    mcp.run()


if __name__ == "__main__":
    main()
