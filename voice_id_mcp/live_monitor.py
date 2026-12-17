"""Optional live microphone capture & continuous speaker recognition monitor.

Uses `sounddevice` when available for:
  - 1-click guided microphone enrollment (`record_mic_clip`)
  - Continuous live "Who is speaking right now?" monitoring (`LiveVoiceMonitor`)
    publishing `identity.voice.recognized` events to SSE listeners & Agent Board.
"""

from __future__ import annotations

import base64
import threading
import time
from typing import Any, Callable

import numpy as np

from .audio_io import TARGET_SAMPLE_RATE
from .config import load_engine_settings
from .roshi_ecosystem import publish_agent_board_identity
from .schema import utc_now_iso
from .vault import VoiceIDVault


def list_input_devices() -> list[dict[str, Any]]:
    try:
        import sounddevice as sd  # type: ignore

        devs = sd.query_devices()
        out = []
        for idx, d in enumerate(devs):
            if int(d.get("max_input_channels") or 0) > 0:
                out.append(
                    {
                        "index": idx,
                        "name": str(d.get("name") or f"Input {idx}"),
                        "channels": int(d.get("max_input_channels") or 1),
                        "default_samplerate": int(d.get("default_samplerate") or TARGET_SAMPLE_RATE),
                    }
                )
        return out
    except Exception:
        return []


def record_mic_clip(duration_seconds: float = 4.0, device: int | None = None) -> np.ndarray:
    """Record a mono 16 kHz float32 clip from the local microphone."""
    import sounddevice as sd  # type: ignore

    dur = max(0.8, min(20.0, float(duration_seconds)))
    n_samples = int(round(dur * TARGET_SAMPLE_RATE))
    rec = sd.rec(n_samples, samplerate=TARGET_SAMPLE_RATE, channels=1, dtype="float32", device=device)
    sd.wait()
    return rec.reshape(-1).astype(np.float32)


class LiveVoiceMonitor:
    """Background sliding-window microphone speaker recognizer."""

    def __init__(self, vault: VoiceIDVault, on_event: Callable[[dict[str, Any]], None] | None = None) -> None:
        self.vault = vault
        self.on_event = on_event
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._running = False
        self._device: int | None = None
        self._window_s: float = 2.5
        self._latest: dict[str, Any] | None = None
        self._last_error: str = ""
        self._last_person_id: str | None = None

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "running": self._running,
                "device": self._device,
                "window_seconds": self._window_s,
                "latest": self._latest,
                "last_error": self._last_error,
                "devices_available": len(list_input_devices()),
            }

    def start(self, *, device: int | None = None, window_seconds: float = 2.5) -> dict[str, Any]:
        with self._lock:
            if self._running:
                return {"status": "already_running", **self.status()}
            self._device = device
            self._window_s = max(1.2, min(6.0, float(window_seconds)))
            self._stop.clear()
            self._last_error = ""
            self._running = True
            self._thread = threading.Thread(target=self._loop, daemon=True, name="roshi-voice-id-live")
            self._thread.start()
        return {"status": "started", **self.status()}

    def stop(self) -> dict[str, Any]:
        self._stop.set()
        with self._lock:
            self._running = False
        return {"status": "stopped", **self.status()}

    def _loop(self) -> None:
        settings = load_engine_settings(self.vault.state_dir)
        while not self._stop.is_set():
            try:
                audio = record_mic_clip(self._window_s, device=self._device)
                if self._stop.is_set():
                    break
                pcm = np.round(np.clip(audio, -1.0, 1.0) * 32767.0).astype(np.int16).tobytes()
                res = self.vault.identify_speaker(
                    pcm16_b64=base64.b64encode(pcm).decode("ascii"),
                    sample_rate=TARGET_SAMPLE_RATE,
                    app_id="roshi-voice-id-studio-live",
                )
                event = {
                    "type": "voiceid.live",
                    "timestamp_utc": utc_now_iso(),
                    "decision": res.get("decision"),
                    "matched": bool(res.get("matched")),
                    "person_id": res.get("person_id"),
                    "display_name": res.get("display_name", ""),
                    "role": res.get("role", ""),
                    "similarity": res.get("similarity", 0.0),
                    "confidence": res.get("confidence", 0.0),
                    "audio_quality": (res.get("modality_signals") or {}).get("audio_quality", {}),
                }
                with self._lock:
                    self._latest = event
                if self.on_event:
                    try:
                        self.on_event(event)
                    except Exception:
                        pass
                if (
                    event["matched"]
                    and event["person_id"]
                    and event["person_id"] != self._last_person_id
                    and settings.get("publish_agent_board_events", True)
                ):
                    self._last_person_id = str(event["person_id"])
                    publish_agent_board_identity(
                        topic="identity.voice.recognized",
                        subject=f"Voice recognized: {event['display_name']}",
                        envelope=res.get("envelope") or res,
                        summary=f"Recognized {event['display_name']} ({event['confidence']*100:.0f}% confidence) via live mic.",
                    )
            except Exception as exc:
                with self._lock:
                    self._last_error = str(exc)
                    self._running = False
                return
            time.sleep(0.15)
