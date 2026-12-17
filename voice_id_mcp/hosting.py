"""Local-Only / Opt-In Intranet (LAN) HTTP + SSE Daemon & Hosting Controller for Roshi's Voice ID MCP.

Follows Roshi Ecosystem Rules 4, 10, 12, 14, and 16:
  - Strictly `local_only` (`127.0.0.1`, port `8817`, canonical `https://roshi.voice-id.local/`) by default.
  - Opt-in `intranet` (`0.0.0.0`) with mandatory Bearer token + offline QR `#pair=` + `roshi_lan_session` cookie.
  - Registers with `roshi-server-manager-mcp` (`auto_start=False`, on-demand policy).
  - Exposes REST + SSE endpoints for `roshi-live-chat-mcp`, `roshi-transcription-mcp`, `roshi-recorder-mcp`,
    `roshi-audio-sentiment-mcp`, `roshi-face-id-mcp`, Arcane OS apps, Hermes, and custom scripts.
"""

from __future__ import annotations

import base64
import json
import os
import queue
import secrets
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import numpy as np

from . import CANONICAL_URL, DEFAULT_PORT, LOCAL_HOSTNAME, SERVICE_BLURB, SERVICE_ID, SERVICE_NAME, __version__
from .audio_io import TARGET_SAMPLE_RATE
from .config import get_state_dir, load_engine_settings, save_engine_settings
from .desktop_app import (
    build_manifest_json,
    dismiss_app_install,
    find_installed_pwa_or_app,
    install_local_desktop_app,
    load_app_install_state,
    open_dashboard_window,
)
from .engines import download_onnx_model, list_engines
from .lan_share import (
    _is_loopback_http,
    bind_http_server_with_fallback,
    wrap_handler_with_lan_share,
)
from .live_monitor import LiveVoiceMonitor, list_input_devices, record_mic_clip
from .policy import PolicyLockedError, PolicyViolationError, load_policy, save_policy
from .process_identity import apply_current_process_identity
from .roshi_ecosystem import (
    ecosystem_status,
    publish_agent_board_identity,
    register_async,
    register_with_server_manager,
)
from .schema import utc_now_iso
from .vault import VoiceIDVault

REPO_ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = REPO_ROOT / "assets"

_SSE_LOCK = threading.Lock()
_SSE_SUBSCRIBERS: list[queue.Queue[str]] = []


def broadcast_sse(event_type: str, payload: dict[str, Any]) -> None:
    msg = f"event: {event_type}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"
    with _SSE_LOCK:
        dead: list[queue.Queue[str]] = []
        for q in _SSE_SUBSCRIBERS:
            try:
                q.put_nowait(msg)
            except Exception:
                dead.append(q)
        for q in dead:
            _SSE_SUBSCRIBERS.remove(q)


def _mask_token(tok: str) -> str:
    if not tok or len(tok) < 10:
        return "***"
    return f"{tok[:6]}...{tok[-4:]}"


def _service_worker_js_bytes() -> bytes:
    return (
        b"self.addEventListener('install', () => self.skipWaiting());\n"
        b"self.addEventListener('activate', (e) => e.waitUntil(self.clients.claim()));\n"
        b"self.addEventListener('fetch', (e) => e.respondWith(fetch(e.request)));\n"
    )


def get_app_install_status(state_dir: Path | str | None = None) -> dict[str, Any]:
    st = load_app_install_state(state_dir)
    found = find_installed_pwa_or_app(state_dir=state_dir)
    return {
        "installed": bool(found.get("installed") or st.get("installed")),
        "dismissed": bool(st.get("dismissed")),
        "canonical_url": CANONICAL_URL,
        "installed_app": found,
    }


def _hosting_path(state_dir: Path | str | None = None) -> Path:
    return get_state_dir(state_dir) / "hosting.json"


def _pid_path(state_dir: Path | str | None = None) -> Path:
    return get_state_dir(state_dir) / "daemon.pid"


def _detect_lan_ips() -> list[str]:
    ips: set[str] = set()
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        if ip and not ip.startswith("127."):
            ips.add(ip)
    except Exception:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = str(info[4][0])
            if ip and not ip.startswith("127.") and not ip.startswith("169.254."):
                ips.add(ip)
    except Exception:
        pass
    return sorted(ips)


def load_hosting_config(state_dir: Path | str | None = None) -> dict[str, Any]:
    path = _hosting_path(state_dir)
    cfg: dict[str, Any] = {
        "mode": "local_only",
        "port": DEFAULT_PORT,
        "local_hostname": LOCAL_HOSTNAME,
        "require_auth": True,
        "bearer_token": "",
        "updated_at": "",
    }
    if path.is_file():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                cfg.update(raw)
        except Exception:
            pass
    if not cfg.get("bearer_token"):
        cfg["bearer_token"] = "rsh_" + secrets.token_urlsafe(24)
        save_hosting_config(cfg, state_dir=state_dir)
    return cfg


def save_hosting_config(cfg: dict[str, Any], state_dir: Path | str | None = None) -> dict[str, Any]:
    path = _hosting_path(state_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    merged = dict(cfg)
    merged["updated_at"] = utc_now_iso()
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(merged, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    if sys.platform != "win32":
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    return merged


def _is_port_open(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", int(port)), timeout=0.35):
            return True
    except OSError:
        return False


def get_hosting_status(state_dir: Path | str | None = None) -> dict[str, Any]:
    cfg = load_hosting_config(state_dir)
    port = int(cfg.get("port") or DEFAULT_PORT)
    running = _is_port_open(port)
    mode = "intranet" if cfg.get("mode") == "intranet" else "local_only"
    bind_host = "0.0.0.0" if mode == "intranet" else "127.0.0.1"
    lan_ips = _detect_lan_ips()
    pid = None
    pp = _pid_path(state_dir)
    if pp.is_file():
        try:
            pid = int(pp.read_text(encoding="utf-8").strip())
        except Exception:
            pid = None
    return {
        "service_id": SERVICE_ID,
        "service_name": SERVICE_NAME,
        "version": __version__,
        "running": running,
        "pid": pid if running else None,
        "mode": mode,
        "expected_exposure": mode,
        "bind_host": bind_host,
        "port": port,
        "local_hostname": LOCAL_HOSTNAME,
        "canonical_url": CANONICAL_URL,
        "require_auth": bool(cfg.get("require_auth", True)),
        "token_preview": _mask_token(str(cfg.get("bearer_token") or "")),
        "lan_ips": lan_ips,
    }


def start_daemon_background(state_dir: Path | str | None = None) -> dict[str, Any]:
    st = get_hosting_status(state_dir)
    if st["running"]:
        register_async(
            port=st["port"],
            bind_host=st["bind_host"],
            expected_exposure=st["expected_exposure"],
            pid=st.get("pid"),
        )
        return {"status": "already_running", **st}

    env = os.environ.copy()
    if state_dir is not None:
        env["ROSHI_VOICE_ID_STATE_DIR"] = str(Path(state_dir).expanduser().resolve())
    env["PYTHONPATH"] = f"{REPO_ROOT}{os.pathsep}{env.get('PYTHONPATH', '')}".rstrip(os.pathsep)

    cmd = [sys.executable, "-m", "voice_id_mcp.cli", "hosting", "run"]
    kwargs: dict[str, Any] = {
        "cwd": str(REPO_ROOT),
        "env": env,
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
    }
    if sys.platform == "win32":
        kwargs["creationflags"] = (
            getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200)
            | getattr(subprocess, "DETACHED_PROCESS", 0x8)
            | getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        )
    else:
        kwargs["start_new_session"] = True
    subprocess.Popen(cmd, **kwargs)

    deadline = time.monotonic() + 8.0
    while time.monotonic() < deadline:
        if _is_port_open(st["port"]):
            break
        time.sleep(0.15)
    return {"status": "started", **get_hosting_status(state_dir)}


def stop_daemon(state_dir: Path | str | None = None) -> dict[str, Any]:
    pp = _pid_path(state_dir)
    pid = None
    if pp.is_file():
        try:
            pid = int(pp.read_text(encoding="utf-8").strip())
        except Exception:
            pid = None
    stopped = False
    if pid and pid > 0:
        try:
            if sys.platform == "win32":
                subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True, timeout=5)
            else:
                os.kill(pid, 15)
            stopped = True
        except Exception:
            pass
        pp.unlink(missing_ok=True)
    return {"status": "stopped" if stopped else "not_running", **get_hosting_status(state_dir)}


def manage_hosting_action(
    action: str = "status",
    *,
    port: int | None = None,
    state_dir: Path | str | None = None,
) -> dict[str, Any]:
    act = str(action or "status").strip().lower().replace("-", "_")
    cfg = load_hosting_config(state_dir)
    if port is not None:
        cfg["port"] = int(port)
        save_hosting_config(cfg, state_dir=state_dir)

    if act == "status":
        return get_hosting_status(state_dir)
    if act == "start":
        return start_daemon_background(state_dir)
    if act == "stop":
        return stop_daemon(state_dir)
    if act == "enable_intranet":
        cfg["mode"] = "intranet"
        cfg["require_auth"] = True
        save_hosting_config(cfg, state_dir=state_dir)
        stop_daemon(state_dir)
        res = start_daemon_background(state_dir)
        register_with_server_manager(port=cfg["port"], bind_host="0.0.0.0", expected_exposure="intranet")
        return {"status": "intranet_enabled", **res}
    if act == "disable_intranet":
        cfg["mode"] = "local_only"
        save_hosting_config(cfg, state_dir=state_dir)
        stop_daemon(state_dir)
        res = start_daemon_background(state_dir)
        register_with_server_manager(port=cfg["port"], bind_host="127.0.0.1", expected_exposure="local_only")
        return {"status": "local_only_enabled", **res}
    if act == "rotate_token":
        cfg["bearer_token"] = "rsh_" + secrets.token_urlsafe(24)
        save_hosting_config(cfg, state_dir=state_dir)
        return {"status": "token_rotated", **get_hosting_status(state_dir)}
    raise ValueError(f"Unknown hosting action: {action}")


def create_http_server(
    *,
    vault: VoiceIDVault | None = None,
    state_dir: Path | str | None = None,
    bind_host: str | None = None,
    port: int | None = None,
) -> tuple[ThreadingHTTPServer, int, VoiceIDVault, LiveVoiceMonitor]:
    """Create the HTTP/SSE daemon server wrapped cleanly with LAN Share auth & QR pairing."""
    st_dir = get_state_dir(state_dir)
    v = vault or VoiceIDVault(state_dir=st_dir)
    cfg = load_hosting_config(st_dir)
    eff_mode = "intranet" if cfg.get("mode") == "intranet" else "local_only"
    eff_host = bind_host or ("0.0.0.0" if eff_mode == "intranet" else "127.0.0.1")
    eff_port = int(port if port is not None else cfg.get("port") or DEFAULT_PORT)

    live_monitor = LiveVoiceMonitor(v, on_event=lambda ev: broadcast_sse("voiceid.live", ev))

    from .dashboard_studio import render_dashboard_html

    class VoiceIDHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt: str, *args: Any) -> None:  # noqa: D401
            return

        def _send_bytes(self, code: int, body: bytes, content_type: str, extra_headers: dict[str, str] | None = None) -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for k, val in (extra_headers or {}).items():
                self.send_header(k, val)
            self.end_headers()
            self.wfile.write(body)

        def _send_json(self, code: int, payload: Any) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self._send_bytes(code, raw, "application/json; charset=utf-8")

        def _read_json(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length") or "0")
            if length <= 0:
                return {}
            raw = self.rfile.read(min(length, 64 * 1024 * 1024))
            if not raw.strip():
                return {}
            parsed = json.loads(raw.decode("utf-8"))
            return parsed if isinstance(parsed, dict) else {}

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            qs = urllib.parse.parse_qs(parsed.query)

            if path == "/":
                html_doc = render_dashboard_html().encode("utf-8")
                self._send_bytes(200, html_doc, "text/html; charset=utf-8")
                return

            if path == "/manifest.webmanifest":
                raw_m = json.dumps(build_manifest_json(), indent=2).encode("utf-8")
                self._send_bytes(200, raw_m, "application/manifest+json; charset=utf-8")
                return

            if path == "/sw.js":
                self._send_bytes(200, _service_worker_js_bytes(), "application/javascript; charset=utf-8")
                return

            if path.startswith("/assets/"):
                fname = Path(path[len("/assets/") :]).name
                asset = (ASSETS_DIR / fname).resolve()
                if asset.is_file() and asset.parent == ASSETS_DIR.resolve():
                    ct = "image/png" if asset.suffix.lower() == ".png" else "application/octet-stream"
                    self._send_bytes(200, asset.read_bytes(), ct)
                    return
                self._send_json(404, {"error": "asset_not_found"})
                return

            if path == "/api/v1/health":
                st = v.stats()
                eng = list_engines(models_dir=v.models_dir, state_dir=st_dir)
                self._send_json(
                    200,
                    {
                        "status": "ok",
                        "service": SERVICE_ID,
                        "name": SERVICE_NAME,
                        "version": __version__,
                        "canonical_url": CANONICAL_URL,
                        "active_engine": eng["active_engine"],
                        "person_count": st["person_count"],
                        "unique_audio_blobs": st["unique_audio_blobs"],
                        "dedup_hits": st["dedup_hits"],
                    },
                )
                return

            if path == "/api/v1/status":
                self._send_json(
                    200,
                    {
                        "service": SERVICE_ID,
                        "name": SERVICE_NAME,
                        "version": __version__,
                        "canonical_url": CANONICAL_URL,
                        "stats": v.stats(),
                        "engines": list_engines(models_dir=v.models_dir, state_dir=st_dir),
                        "engine_settings": load_engine_settings(st_dir),
                        "policy": load_policy(st_dir),
                        "hosting": get_hosting_status(st_dir),
                        "live": live_monitor.status(),
                        "audio_devices": list_input_devices(),
                        "ecosystem": ecosystem_status(),
                    },
                )
                return

            if path in ("/api/v1/persons", "/api/v1/speakers"):
                q = (qs.get("q") or qs.get("query") or [""])[0]
                tag = (qs.get("tag") or [""])[0]
                app_id = (qs.get("app_id") or [""])[0]
                inc_shared = (qs.get("include_shared") or ["0"])[0] in ("1", "true", "yes")
                items = v.list_persons(query=q, tag=tag, app_id=app_id, include_unlinked_shared=inc_shared)
                self._send_json(200, {"ok": True, "count": len(items), "persons": items, "speakers": items})
                return

            if path.startswith("/api/v1/persons/") or path.startswith("/api/v1/speakers/"):
                pid = urllib.parse.unquote(path.split("/", 4)[-1])
                detail = v.get_person_detail(pid)
                if not detail:
                    self._send_json(404, {"ok": False, "error": "not_found", "identifier": pid})
                    return
                self._send_json(200, {"ok": True, "person": detail})
                return

            if path == "/api/v1/apps":
                apps = v.list_client_apps()
                self._send_json(200, {"ok": True, "count": len(apps), "apps": apps})
                return

            if path == "/api/v1/engines":
                self._send_json(
                    200,
                    {
                        "ok": True,
                        **list_engines(models_dir=v.models_dir, state_dir=st_dir),
                        "settings": load_engine_settings(st_dir),
                    },
                )
                return

            if path == "/api/v1/policy":
                self._send_json(200, {"ok": True, "policy": load_policy(st_dir)})
                return

            if path == "/api/v1/live/status":
                self._send_json(200, {"ok": True, **live_monitor.status(), "devices": list_input_devices()})
                return

            if path == "/api/v1/hosting":
                self._send_json(200, {"ok": True, **get_hosting_status(st_dir)})
                return

            if path == "/api/v1/app/status":
                self._send_json(200, get_app_install_status(state_dir=st_dir))
                return

            if path == "/api/v1/events":
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "keep-alive")
                self.end_headers()
                q_sub: queue.Queue[str] = queue.Queue(maxsize=64)
                with _SSE_LOCK:
                    _SSE_SUBSCRIBERS.append(q_sub)
                try:
                    self.wfile.write(f"event: ready\ndata: {json.dumps({'service': SERVICE_ID, 'ts': utc_now_iso()})}\n\n".encode("utf-8"))
                    self.wfile.flush()
                    while True:
                        try:
                            msg = q_sub.get(timeout=15.0)
                            self.wfile.write(msg.encode("utf-8"))
                            self.wfile.flush()
                        except queue.Empty:
                            self.wfile.write(b": keepalive\n\n")
                            self.wfile.flush()
                except Exception:
                    pass
                finally:
                    with _SSE_LOCK:
                        if q_sub in _SSE_SUBSCRIBERS:
                            _SSE_SUBSCRIBERS.remove(q_sub)
                return

            self._send_json(404, {"error": "not_found", "path": path})

        def do_POST(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path.rstrip("/")
            try:
                body = self._read_json()
            except Exception as exc:
                self._send_json(400, {"ok": False, "error": "invalid_json", "detail": str(exc)})
                return

            try:
                if path in ("/api/v1/persons", "/api/v1/speakers"):
                    p = v.upsert_person(
                        display_name=str(body.get("display_name") or ""),
                        person_id=body.get("person_id") or body.get("speaker_id"),
                        aliases=body.get("aliases"),
                        role=body.get("role"),
                        entity_type=body.get("entity_type") or body.get("speaker_type"),
                        tags=body.get("tags"),
                        notes=body.get("notes"),
                        consent_status=body.get("consent_status"),
                        app_links=body.get("app_links"),
                    )
                    broadcast_sse("identity.voice.profile_updated", p)
                    self._send_json(200, {"ok": True, "person": p})
                    return

                if path == "/api/v1/persons/merge":
                    res = v.merge_persons(
                        source_identifier=str(body.get("source") or body.get("source_person_id") or ""),
                        target_identifier=str(body.get("target") or body.get("target_person_id") or ""),
                        dry_run=bool(body.get("dry_run", True)),
                        confirm=bool(body.get("confirm", False)),
                    )
                    self._send_json(200, {"ok": True, **res})
                    return

                if path == "/api/v1/enroll":
                    res = v.enroll_voice(
                        display_name=str(body.get("display_name") or ""),
                        person_id=body.get("person_id") or body.get("speaker_id"),
                        audio_path=body.get("audio_path"),
                        audio_b64=body.get("audio_b64"),
                        pcm16_b64=body.get("pcm16_b64"),
                        sample_rate=int(body.get("sample_rate") or TARGET_SAMPLE_RATE),
                        start_ms=body.get("start_ms"),
                        end_ms=body.get("end_ms"),
                        app_id=str(body.get("app_id") or ""),
                        external_app_id=str(body.get("external_app_id") or ""),
                        aliases=body.get("aliases"),
                        role=body.get("role"),
                        entity_type=body.get("entity_type") or body.get("speaker_type"),
                        tags=body.get("tags"),
                        notes=body.get("notes"),
                        consent_status=body.get("consent_status"),
                        label=str(body.get("label") or ""),
                        engine=str(body.get("engine") or "auto"),
                        force_low_quality=bool(body.get("force_low_quality", False)),
                    )
                    if res.get("ok"):
                        broadcast_sse("identity.voice.enrolled", res)
                        if load_engine_settings(st_dir).get("publish_agent_board_events", True):
                            p = res.get("person") or {}
                            publish_agent_board_identity(
                                topic="identity.voice.enrolled",
                                subject=f"Voiceprint enrolled: {p.get('display_name', '')}",
                                envelope={"schema_version": "roshi.identity.v1", "modality": "voice", "person": p, "deduplicated": res.get("deduplicated")},
                                summary=f"Voice sample {'deduplicated' if res.get('deduplicated') else 'enrolled'} for {p.get('display_name', '')} ({p.get('sample_count', 0)} samples).",
                            )
                    self._send_json(200, res)
                    return

                if path == "/api/v1/identify":
                    res = v.identify_speaker(
                        audio_path=body.get("audio_path"),
                        audio_b64=body.get("audio_b64"),
                        pcm16_b64=body.get("pcm16_b64"),
                        sample_rate=int(body.get("sample_rate") or TARGET_SAMPLE_RATE),
                        start_ms=body.get("start_ms"),
                        end_ms=body.get("end_ms"),
                        app_id=str(body.get("app_id") or ""),
                        session_id=str(body.get("session_id") or ""),
                        segment_id=str(body.get("segment_id") or ""),
                        candidate_person_ids=body.get("candidate_person_ids") or body.get("candidate_speaker_ids"),
                        group_tag=str(body.get("group_tag") or ""),
                        top_k=int(body.get("top_k") or 5),
                        threshold=float(body["threshold"]) if body.get("threshold") is not None else None,
                        engine=str(body.get("engine") or "auto"),
                    )
                    broadcast_sse("identity.voice.recognized", res)
                    self._send_json(200, res)
                    return

                if path == "/api/v1/verify":
                    res = v.verify_speaker(
                        claimed_person=str(body.get("claimed_person") or body.get("person_id") or body.get("speaker_id") or ""),
                        audio_path=body.get("audio_path"),
                        audio_b64=body.get("audio_b64"),
                        pcm16_b64=body.get("pcm16_b64"),
                        sample_rate=int(body.get("sample_rate") or TARGET_SAMPLE_RATE),
                        start_ms=body.get("start_ms"),
                        end_ms=body.get("end_ms"),
                        app_id=str(body.get("app_id") or ""),
                        threshold=float(body["threshold"]) if body.get("threshold") is not None else None,
                        engine=str(body.get("engine") or "auto"),
                    )
                    self._send_json(200, res)
                    return

                if path == "/api/v1/identify/timeline":
                    res = v.identify_timeline(
                        audio_path=str(body.get("audio_path") or ""),
                        segments=body.get("segments"),
                        app_id=str(body.get("app_id") or ""),
                        candidate_person_ids=body.get("candidate_person_ids"),
                        group_tag=str(body.get("group_tag") or ""),
                        threshold=float(body["threshold"]) if body.get("threshold") is not None else None,
                        engine=str(body.get("engine") or "auto"),
                    )
                    self._send_json(200, res)
                    return

                if path == "/api/v1/apps":
                    rec = v.register_client_app(
                        app_id=str(body.get("app_id") or ""),
                        display_name=str(body.get("display_name") or ""),
                        description=str(body.get("description") or ""),
                        base_url=str(body.get("base_url") or ""),
                    )
                    self._send_json(200, {"ok": True, "app": rec})
                    return

                if path == "/api/v1/engines/download":
                    res = download_onnx_model(str(body.get("model_key") or "wespeaker_resnet34_lm"), models_dir=v.models_dir)
                    self._send_json(200, {"ok": True, **res})
                    return

                if path == "/api/v1/engines/reembed":
                    res = v.reembed_all(engine=str(body.get("engine") or "auto"))
                    self._send_json(200, res)
                    return

                if path == "/api/v1/engines/settings":
                    updated = save_engine_settings(body, state_dir=st_dir)
                    self._send_json(200, {"ok": True, "settings": updated})
                    return

                if path == "/api/v1/policy":
                    updated = save_policy(body, state_dir=st_dir, from_cli=False)
                    self._send_json(200, {"ok": True, "policy": updated})
                    return

                if path == "/api/v1/bundles/export":
                    res = v.export_voiceprint_bundle(
                        output_path=body.get("output_path"),
                        person_ids=body.get("person_ids"),
                        include_audio_clips=bool(body.get("include_audio_clips", False)),
                    )
                    self._send_json(200, res)
                    return

                if path == "/api/v1/bundles/import":
                    res = v.import_voiceprint_bundle(
                        str(body.get("bundle_path") or ""),
                        app_id=str(body.get("app_id") or "bundle-import"),
                    )
                    self._send_json(200, res)
                    return

                if path == "/api/v1/live/start":
                    res = live_monitor.start(
                        device=body.get("device"),
                        window_seconds=float(body.get("window_seconds") or 2.5),
                    )
                    self._send_json(200, {"ok": True, **res})
                    return

                if path == "/api/v1/live/stop":
                    res = live_monitor.stop()
                    self._send_json(200, {"ok": True, **res})
                    return

                if path == "/api/v1/live/record-enroll":
                    dur = float(body.get("duration_seconds") or 4.0)
                    audio = record_mic_clip(dur, device=body.get("device"))
                    pcm = np.round(np.clip(audio, -1.0, 1.0) * 32767.0).astype(np.int16).tobytes()
                    res = v.enroll_voice(
                        display_name=str(body.get("display_name") or ""),
                        person_id=body.get("person_id"),
                        pcm16_b64=base64.b64encode(pcm).decode("ascii"),
                        sample_rate=TARGET_SAMPLE_RATE,
                        app_id="roshi-voice-id-studio-mic",
                        role=body.get("role"),
                        tags=body.get("tags"),
                        label=str(body.get("label") or f"Mic capture ({dur:.1f}s)"),
                    )
                    self._send_json(200, res)
                    return

                if path == "/api/v1/hosting":
                    act = str(body.get("action") or "status")
                    res = manage_hosting_action(act, port=body.get("port"), state_dir=st_dir)
                    self._send_json(200, {"ok": True, **res})
                    return

                if path == "/api/v1/app/install":
                    if not _is_loopback_http(self.client_address[0], self.headers):
                        self._send_json(403, {"error": "loopback_only"})
                        return
                    self._send_json(200, install_local_desktop_app(state_dir=st_dir))
                    return

                if path == "/api/v1/app/dismiss-install":
                    self._send_json(200, dismiss_app_install(state_dir=st_dir))
                    return

                if path == "/api/v1/app/open":
                    if not _is_loopback_http(self.client_address[0], self.headers):
                        self._send_json(403, {"error": "loopback_only"})
                        return
                    self._send_json(200, open_dashboard_window(state_dir=st_dir))
                    return

                self._send_json(404, {"ok": False, "error": "not_found", "path": path})
            except (PolicyLockedError, PolicyViolationError) as exc:
                self._send_json(403, {"ok": False, "error": type(exc).__name__, "message": str(exc)})
            except FileNotFoundError as exc:
                self._send_json(404, {"ok": False, "error": "file_not_found", "message": str(exc)})
            except ValueError as exc:
                self._send_json(400, {"ok": False, "error": "bad_request", "message": str(exc)})
            except Exception as exc:
                self._send_json(500, {"ok": False, "error": "internal_error", "message": str(exc)})

        def do_DELETE(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path.rstrip("/")
            qs = urllib.parse.parse_qs(parsed.query)
            if path.startswith("/api/v1/persons/") or path.startswith("/api/v1/speakers/"):
                pid = urllib.parse.unquote(path.split("/", 4)[-1])
                confirm = (qs.get("confirm") or ["false"])[0].lower() in ("1", "true", "yes")
                res = v.delete_person(pid, dry_run=not confirm, confirm=confirm)
                self._send_json(200, {"ok": True, **res})
                return
            self._send_json(404, {"ok": False, "error": "not_found"})

    def _lan_state(_handler: Any) -> dict[str, Any]:
        c = load_hosting_config(st_dir)
        return {
            "intranet_enabled": c.get("mode") == "intranet",
            "require_auth": bool(c.get("require_auth", True)),
            "bearer_token": str(c.get("bearer_token") or ""),
            "port": int(c.get("port") or eff_port),
            "lan_ips": _detect_lan_ips(),
        }

    wrapped = wrap_handler_with_lan_share(
        VoiceIDHandler,
        service_name=SERVICE_NAME,
        local_hostname=LOCAL_HOSTNAME,
        get_state_fn=_lan_state,
    )
    server, actual_port, _fell_back = bind_http_server_with_fallback(ThreadingHTTPServer, eff_host, eff_port, wrapped)
    return server, actual_port, v, live_monitor


def run_daemon_forever(state_dir: Path | str | None = None, port: int | None = None) -> None:
    apply_current_process_identity(plugin_id=SERVICE_ID, display_name=SERVICE_NAME)
    st_dir = get_state_dir(state_dir)
    st_dir.mkdir(parents=True, exist_ok=True)
    server, actual_port, _vault, live_monitor = create_http_server(state_dir=st_dir, port=port)
    cfg = load_hosting_config(st_dir)
    if actual_port != int(cfg.get("port") or DEFAULT_PORT):
        cfg["port"] = actual_port
        save_hosting_config(cfg, state_dir=st_dir)
    _pid_path(st_dir).write_text(f"{os.getpid()}\n", encoding="utf-8")

    mode = "intranet" if cfg.get("mode") == "intranet" else "local_only"
    register_async(
        port=actual_port,
        bind_host="0.0.0.0" if mode == "intranet" else "127.0.0.1",
        expected_exposure=mode,
        pid=os.getpid(),
        command=sys.executable,
        args=["-m", "voice_id_mcp.cli", "hosting", "run"],
    )
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        live_monitor.stop()
        server.server_close()
        _pid_path(st_dir).unlink(missing_ok=True)
