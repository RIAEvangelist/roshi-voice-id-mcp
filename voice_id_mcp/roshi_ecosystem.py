"""Zero-dependency Roshi / TWiN ecosystem discovery, Server Manager & Agent Board integration.

Connects `roshi-voice-id-mcp` (`https://roshi.voice-id.local/`, port 8817) cleanly to:
  - `roshi-server-manager-mcp` (`https://roshi.servers.local/`) — auto_start=False registration
  - `roshi-environment-mcp` (`https://roshi.env.local/`) & `roshi-model-manager-mcp` (`https://roshi.models.local/`)
  - `roshi-agent-board-mcp` (`https://roshi.board.local/`) — `identity.voice.*` events on `identity` channel
  - Twin sibling `roshi-face-id-mcp` (`https://roshi.face-id.local/`, port 8818) via `shared/person_registry.json`
  - Consuming audio/voice siblings: `roshi-live-chat-mcp`, `roshi-transcription-mcp`, `roshi-recorder-mcp`,
    `roshi-ftr-mcp`, `roshi-audio-sentiment-mcp`, `roshi-google-meet-mcp`, `roshi-speech-mcp`, `roshi-emissary-mcp`
"""

from __future__ import annotations

import json
import os
import ssl
import threading
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from . import CANONICAL_URL, DEFAULT_PORT, LOCAL_HOSTNAME, SERVICE_BLURB, SERVICE_ID, SERVICE_NAME
from .config import get_service_root

SERVER_MANAGER_URL = os.environ.get("ROSHI_SERVER_MANAGER_URL", "https://roshi.servers.local").rstrip("/")
MODEL_MANAGER_URL = os.environ.get("ROSHI_MODEL_MANAGER_URL", "https://roshi.models.local").rstrip("/")
ENVIRONMENT_MANAGER_URL = os.environ.get("ROSHI_ENVIRONMENT_MANAGER_URL", "https://roshi.env.local").rstrip("/")
AGENT_BOARD_URL = os.environ.get("ROSHI_AGENT_BOARD_URL", "https://roshi.board.local").rstrip("/")
FACE_ID_URL = os.environ.get("ROSHI_FACE_ID_URL", "https://roshi.face-id.local").rstrip("/")
LIVE_CHAT_URL = os.environ.get("ROSHI_LIVE_CHAT_URL", "https://roshi.livechat.local").rstrip("/")
AUDIO_SENTIMENT_URL = os.environ.get("ROSHI_AUDIO_SENTIMENT_URL", "https://roshi.audio-sentiment.local").rstrip("/")
SPEECH_DAEMON_URL = os.environ.get("ROSHI_SPEECH_DAEMON_URL", "https://roshi.speech.local").rstrip("/")
RECORDER_URL = os.environ.get("ROSHI_RECORDER_URL", "https://roshi.recorder.local").rstrip("/")
FTR_URL = os.environ.get("ROSHI_FTR_URL", "https://roshi.ftr.local").rstrip("/")
MEET_URL = os.environ.get("ROSHI_MEET_URL", "https://roshi.meet.local").rstrip("/")

_FALLBACK_LOOPBACK_PORTS: dict[str, int] = {
    "roshi.servers.local": 8790,
    "roshi.models.local": 8780,
    "roshi.speech.local": 8765,
    "roshi.board.local": 8785,
    "roshi.recorder.local": 8786,
    "roshi.env.local": 8795,
    "roshi.ftr.local": 8801,
    "roshi.meet.local": 8807,
    "roshi.livechat.local": 8814,
    "roshi.audio-sentiment.local": 8815,
    "roshi.visual-sentiment.local": 8816,
    "roshi.voice-id.local": 8817,
    "roshi.face-id.local": 8818,
}

_OPENER_CACHE: tuple[str, int | None, urllib.request.OpenerDirector] | None = None


def _local_ca_path() -> Path:
    return Path.home() / ".roshi-server-manager-mcp" / "certs" / "roshi-local-ca.crt"


def _local_ssl_context(ca_path: Path | None = None) -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    target = ca_path or _local_ca_path()
    if target.is_file():
        try:
            ctx.load_verify_locations(cafile=str(target))
            return ctx
        except Exception:
            pass
    return ssl._create_unverified_context()


def _get_local_opener() -> urllib.request.OpenerDirector:
    global _OPENER_CACHE
    ca_path = _local_ca_path()
    ca_key = str(ca_path)
    try:
        ca_mtime = int(ca_path.stat().st_mtime) if ca_path.is_file() else None
    except OSError:
        ca_mtime = None
    if _OPENER_CACHE and _OPENER_CACHE[0] == ca_key and _OPENER_CACHE[1] == ca_mtime:
        return _OPENER_CACHE[2]
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        urllib.request.HTTPSHandler(context=_local_ssl_context(ca_path)),
    )
    _OPENER_CACHE = (ca_key, ca_mtime, opener)
    return opener


def _loopback_fallback_url(url: str) -> str | None:
    try:
        parsed = urllib.parse.urlparse(url)
    except Exception:
        return None
    port = _FALLBACK_LOOPBACK_PORTS.get((parsed.hostname or "").lower())
    if not port:
        return None
    path = parsed.path or "/"
    if parsed.query:
        path += f"?{parsed.query}"
    return f"http://127.0.0.1:{port}{path}"


def _open_json(req: urllib.request.Request, *, timeout: float) -> dict[str, Any] | None:
    try:
        with _get_local_opener().open(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            if 200 <= resp.status < 300:
                parsed = json.loads(raw) if raw.strip() else {}
                return parsed if isinstance(parsed, dict) else {"data": parsed}
    except Exception:
        return None
    return None


def http_json(method: str, url: str, payload: dict[str, Any] | None = None, timeout: float = 0.7) -> dict[str, Any] | None:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    res = _open_json(urllib.request.Request(url, data=data, headers=headers, method=method), timeout=timeout)
    if res is not None:
        return res
    fb = _loopback_fallback_url(url)
    if fb:
        return _open_json(urllib.request.Request(fb, data=data, headers=headers, method=method), timeout=timeout)
    return None


def is_service_running(base_url: str, health_path: str = "/api/v1/health") -> bool:
    return http_json("GET", f"{base_url.rstrip('/')}{health_path}", timeout=0.45) is not None


def is_server_manager_running() -> bool:
    return is_service_running(SERVER_MANAGER_URL)


def is_agent_board_running() -> bool:
    return is_service_running(AGENT_BOARD_URL, "/api/health") or is_service_running(AGENT_BOARD_URL, "/api/v1/health")


def is_sibling_installed(plugin_name: str) -> bool:
    plugin_dir = Path.home() / ".gemini" / "config" / "plugins" / plugin_name
    scratch_dir = Path(__file__).resolve().parent.parent.parent / plugin_name
    return plugin_dir.is_dir() or (Path.home() / ".cache" / plugin_name).is_dir() or scratch_dir.is_dir()


def publish_agent_board_identity(
    *,
    topic: str,
    subject: str,
    envelope: dict[str, Any],
    summary: str = "",
    channel: str = "identity",
    priority: str = "normal",
) -> dict[str, Any]:
    """Publish a `roshi.identity.v1` voice event onto Roshi's Agent Board (`identity.voice.*`)."""
    if not is_agent_board_running():
        return {"status": "agent_board_offline", "posted": False}
    payload = {
        "scope": "channel",
        "channel_name": channel,
        "sender_id": SERVICE_ID,
        "topic": topic,
        "subject": subject,
        "priority": priority,
        "body": summary or json.dumps(envelope, ensure_ascii=False),
        "metadata": {"schema_version": envelope.get("schema_version", "roshi.identity.v1"), "envelope": envelope},
    }
    for ep in ("/api/messages", "/api/v1/messages"):
        res = http_json("POST", f"{AGENT_BOARD_URL}{ep}", payload, timeout=0.9)
        if res is not None:
            return {"status": "posted", "posted": True, "topic": topic, "response": res}
    return {"status": "failed", "posted": False, "topic": topic}


def register_with_server_manager(
    *,
    server_id: str = SERVICE_ID,
    name: str = SERVICE_NAME,
    local_hostname: str = LOCAL_HOSTNAME,
    port: int = DEFAULT_PORT,
    bind_host: str = "127.0.0.1",
    expected_exposure: str = "local_only",
    pid: int | None = None,
    command: str | list[str] | None = None,
    args: list[str] | None = None,
    health_path: str = "/api/v1/health",
    blurb: str = SERVICE_BLURB,
    icon_path: str | Path | None = None,
    category: str = "ai",
    avatar_preset: str = "media-wave",
    tags: list[str] | None = None,
) -> dict[str, Any]:
    """Register with `roshi-server-manager-mcp` (`auto_start=False`, on-demand policy)."""
    alias = local_hostname[:-6] + ".localhost" if local_hostname.endswith(".local") else f"{local_hostname}.localhost"
    if not is_server_manager_running():
        return {
            "status": "server_manager_offline",
            "registered": False,
            "local_hostname": local_hostname,
            "localhost_alias": alias,
            "canonical_url": f"https://{local_hostname}/",
        }

    exp = expected_exposure if expected_exposure in ("local_only", "intranet", "exposed_internet") else "local_only"
    repo_root = Path(__file__).resolve().parent.parent
    logo_path = Path(icon_path) if icon_path else (repo_root / "assets" / "logo.png")
    payload: dict[str, Any] = {
        "server_id": server_id,
        "name": name,
        "blurb": blurb,
        "local_hostname": local_hostname,
        "port": int(port),
        "bind_host": bind_host,
        "expected_exposure": exp,
        "category": category,
        "avatar_kind": "preset",
        "avatar_value": avatar_preset,
        "health_url": f"https://{local_hostname}{health_path}",
        "tags": list(tags or ["roshi-mcp", "twin", "voice-id", "speaker-recognition", "voiceprint", "identity"]),
        "auto_start": False,
        "managed": False,
        "allow_port_conflict": True,
        "repo_path": str(repo_root),
        "cwd": str(get_service_root()),
    }
    if pid:
        payload["pid"] = int(pid)
    if command:
        if isinstance(command, list):
            payload["command"] = str(command[0])
            if len(command) > 1 and not args:
                payload["args"] = [str(x) for x in command[1:]]
        else:
            payload["command"] = str(command)
    if args:
        payload["args"] = [str(x) for x in args]
    if logo_path.is_file():
        payload["icon_path"] = str(logo_path)

    res = http_json("POST", f"{SERVER_MANAGER_URL}/api/v1/servers", payload, timeout=4.0)
    return {
        "status": "registered" if (res and res.get("status") == "ok") else "failed",
        "registered": bool(res and res.get("status") == "ok"),
        "canonical_url": f"https://{local_hostname}/",
        "localhost_alias": alias,
        "server_manager": SERVER_MANAGER_URL,
        "response": res,
    }


def register_async(**kwargs: Any) -> None:
    threading.Thread(
        target=register_with_server_manager,
        kwargs=kwargs,
        daemon=True,
        name="roshi-voice-id-register",
    ).start()


def ecosystem_status() -> dict[str, Any]:
    """Return non-blocking availability of connected Roshi ecosystem services."""
    return {
        "canonical_url": CANONICAL_URL,
        "server_manager": {
            "url": SERVER_MANAGER_URL,
            "installed": is_sibling_installed("roshi-server-manager-mcp"),
            "running": is_server_manager_running(),
        },
        "environment_manager": {
            "url": ENVIRONMENT_MANAGER_URL,
            "installed": is_sibling_installed("roshi-environment-mcp"),
            "running": is_service_running(ENVIRONMENT_MANAGER_URL),
        },
        "model_manager": {
            "url": MODEL_MANAGER_URL,
            "installed": is_sibling_installed("roshi-model-manager-mcp"),
            "running": is_service_running(MODEL_MANAGER_URL),
        },
        "agent_board": {
            "url": AGENT_BOARD_URL,
            "installed": is_sibling_installed("roshi-agent-board-mcp"),
            "running": is_agent_board_running(),
        },
        "face_id_mcp": {
            "url": FACE_ID_URL,
            "installed": is_sibling_installed("roshi-face-id-mcp"),
            "running": is_service_running(FACE_ID_URL),
        },
        "live_chat_mcp": {
            "url": LIVE_CHAT_URL,
            "installed": is_sibling_installed("roshi-live-chat-mcp"),
            "running": is_service_running(LIVE_CHAT_URL),
        },
        "audio_sentiment_mcp": {
            "url": AUDIO_SENTIMENT_URL,
            "installed": is_sibling_installed("roshi-audio-sentiment-mcp"),
            "running": is_service_running(AUDIO_SENTIMENT_URL),
        },
        "transcription_mcp": {
            "installed": is_sibling_installed("roshi-transcription-mcp"),
        },
        "recorder_mcp": {
            "url": RECORDER_URL,
            "installed": is_sibling_installed("roshi-recorder-mcp"),
            "running": is_service_running(RECORDER_URL),
        },
        "ftr_mcp": {
            "url": FTR_URL,
            "installed": is_sibling_installed("roshi-ftr-mcp"),
            "running": is_service_running(FTR_URL),
        },
        "google_meet_mcp": {
            "url": MEET_URL,
            "installed": is_sibling_installed("roshi-google-meet-mcp"),
            "running": is_service_running(MEET_URL),
        },
        "speech_mcp": {
            "url": SPEECH_DAEMON_URL,
            "installed": is_sibling_installed("roshi-speech-mcp"),
            "running": is_service_running(SPEECH_DAEMON_URL),
        },
    }
