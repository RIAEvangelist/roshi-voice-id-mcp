"""Universal local audio/video loader, PCM normalizer, multi-channel splitter & SHA-256 hasher.

Supports WAV natively via Python `wave` + `numpy`, and decodes MP3, M4A, FLAC, OGG, OPUS,
WMA, MP4, MKV, MOV, WEBM, and multi-channel FTR stems via `ffmpeg` under bounded resource caps.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from .resources import apply_subprocess_limits, compute_resource_budget

TARGET_SAMPLE_RATE = 16000


@dataclass
class AudioBuffer:
    samples: np.ndarray  # float32 mono in [-1.0, 1.0]
    sample_rate: int
    channels_original: int
    duration_seconds: float
    sha256: str
    source_path: str
    per_channel: list[np.ndarray] | None = None


def find_ffmpeg() -> str | None:
    return shutil.which("ffmpeg")


def find_ffprobe() -> str | None:
    return shutil.which("ffprobe")


def sha256_file(path: Path | str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def probe_audio_metadata(path: Path | str, resource_profile: str = "balanced") -> dict[str, Any]:
    """Probe channels, duration, codec, and sample rate via wave or ffprobe."""
    p = Path(path).expanduser().resolve()
    if not p.is_file():
        raise FileNotFoundError(f"Audio file not found: {p}")

    meta: dict[str, Any] = {
        "path": str(p),
        "filename": p.name,
        "size_bytes": p.stat().st_size,
        "sha256": sha256_file(p),
        "channels": 1,
        "sample_rate": TARGET_SAMPLE_RATE,
        "duration_seconds": 0.0,
        "codec": p.suffix.lower().lstrip("."),
    }

    if p.suffix.lower() == ".wav":
        try:
            with wave.open(str(p), "rb") as wf:
                ch = wf.getnchannels()
                sr = wf.getframerate()
                nframes = wf.getnframes()
                meta["channels"] = int(ch)
                meta["sample_rate"] = int(sr)
                meta["duration_seconds"] = round(nframes / float(sr or 1), 3)
                meta["codec"] = f"pcm_{wf.getsampwidth() * 8}bit"
                return meta
        except Exception:
            pass

    ffprobe = find_ffprobe()
    if ffprobe:
        budget = compute_resource_budget(resource_profile)
        env, popen_kwargs = apply_subprocess_limits(os.environ.copy(), budget)
        cmd = [
            ffprobe,
            "-v",
            "quiet",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(p),
        ]
        try:
            proc = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=30, **popen_kwargs)
            if proc.returncode == 0 and proc.stdout.strip():
                info = json.loads(proc.stdout)
                fmt = info.get("format") or {}
                if fmt.get("duration"):
                    meta["duration_seconds"] = round(float(fmt["duration"]), 3)
                for st in info.get("streams") or []:
                    if st.get("codec_type") == "audio":
                        meta["channels"] = int(st.get("channels") or 1)
                        meta["sample_rate"] = int(st.get("sample_rate") or TARGET_SAMPLE_RATE)
                        meta["codec"] = str(st.get("codec_name") or meta["codec"])
                        if not meta["duration_seconds"] and st.get("duration"):
                            meta["duration_seconds"] = round(float(st["duration"]), 3)
                        break
        except Exception:
            pass
    return meta


def _resample_linear(samples: np.ndarray, src_sr: int, dst_sr: int) -> np.ndarray:
    if src_sr == dst_sr or len(samples) == 0:
        return samples.astype(np.float32, copy=False)
    ratio = dst_sr / float(src_sr)
    out_len = max(1, int(round(len(samples) * ratio)))
    x_old = np.linspace(0.0, 1.0, num=len(samples), dtype=np.float64)
    x_new = np.linspace(0.0, 1.0, num=out_len, dtype=np.float64)
    return np.interp(x_new, x_old, samples.astype(np.float64)).astype(np.float32)


def _load_wav_native(path: Path, target_sr: int, keep_channels: bool) -> tuple[np.ndarray, int, list[np.ndarray] | None]:
    with wave.open(str(path), "rb") as wf:
        ch = wf.getnchannels()
        sr = wf.getframerate()
        sw = wf.getsampwidth()
        nframes = wf.getnframes()
        raw = wf.readframes(nframes)

    if sw == 1:
        arr = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    elif sw == 2:
        arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    elif sw == 4:
        arr = np.frombuffer(raw, dtype=np.int32).astype(np.float32) / 2147483648.0
    else:
        raise ValueError(f"Unsupported WAV sample width: {sw * 8}-bit")

    if ch > 1:
        usable = (len(arr) // ch) * ch
        mat = arr[:usable].reshape(-1, ch)
        mono = mat.mean(axis=1)
        per_ch = [_resample_linear(mat[:, idx], sr, target_sr) for idx in range(ch)] if keep_channels else None
    else:
        mono = arr
        per_ch = [_resample_linear(arr, sr, target_sr)] if keep_channels else None

    return _resample_linear(mono, sr, target_sr), ch, per_ch


def _decode_via_ffmpeg(
    path: Path,
    *,
    target_sr: int,
    channels: int,
    resource_profile: str = "balanced",
) -> np.ndarray:
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError(
            f"FFmpeg is required to decode {path.suffix!r} audio files. Install FFmpeg or convert to PCM WAV."
        )
    budget = compute_resource_budget(resource_profile)
    env, popen_kwargs = apply_subprocess_limits(os.environ.copy(), budget)
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-v",
        "error",
        "-threads",
        str(budget.ffmpeg_threads),
        "-i",
        str(path),
        "-vn",
        "-ac",
        str(channels),
        "-ar",
        str(target_sr),
        "-f",
        "f32le",
        "-",
    ]
    proc = subprocess.run(cmd, env=env, capture_output=True, timeout=300, **popen_kwargs)
    if proc.returncode != 0:
        err = (proc.stderr or b"").decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"FFmpeg failed to decode {path.name}: {err[-500:]}")
    raw = proc.stdout or b""
    usable = len(raw) - (len(raw) % 4)
    if usable <= 0:
        return np.zeros(0, dtype=np.float32)
    return np.frombuffer(raw[:usable], dtype=np.float32).copy()


def load_audio(
    path: Path | str,
    *,
    target_sr: int = TARGET_SAMPLE_RATE,
    keep_channels: bool = False,
    resource_profile: str = "balanced",
) -> AudioBuffer:
    """Load any supported audio/video file into a 16 kHz float32 AudioBuffer."""
    p = Path(path).expanduser().resolve()
    if not p.is_file():
        raise FileNotFoundError(f"Audio file not found: {p}")

    digest = sha256_file(p)
    if p.suffix.lower() == ".wav":
        try:
            mono, ch_orig, per_ch = _load_wav_native(p, target_sr=target_sr, keep_channels=keep_channels)
            return AudioBuffer(
                samples=mono,
                sample_rate=target_sr,
                channels_original=ch_orig,
                duration_seconds=round(len(mono) / float(target_sr), 3),
                sha256=digest,
                source_path=str(p),
                per_channel=per_ch,
            )
        except Exception:
            pass

    meta = probe_audio_metadata(p, resource_profile=resource_profile)
    ch_orig = max(1, int(meta.get("channels") or 1))
    if keep_channels and ch_orig > 1:
        interleaved = _decode_via_ffmpeg(p, target_sr=target_sr, channels=ch_orig, resource_profile=resource_profile)
        usable = (len(interleaved) // ch_orig) * ch_orig
        mat = interleaved[:usable].reshape(-1, ch_orig) if usable > 0 else np.zeros((0, ch_orig), dtype=np.float32)
        per_ch = [mat[:, i].copy() for i in range(ch_orig)]
        mono = mat.mean(axis=1).astype(np.float32) if len(mat) > 0 else np.zeros(0, dtype=np.float32)
    else:
        mono = _decode_via_ffmpeg(p, target_sr=target_sr, channels=1, resource_profile=resource_profile)
        per_ch = [mono] if keep_channels else None

    return AudioBuffer(
        samples=mono,
        sample_rate=target_sr,
        channels_original=ch_orig,
        duration_seconds=round(len(mono) / float(target_sr), 3),
        sha256=digest,
        source_path=str(p),
        per_channel=per_ch,
    )


def pcm16_bytes_to_float32(raw_pcm16: bytes, *, src_sr: int = TARGET_SAMPLE_RATE, target_sr: int = TARGET_SAMPLE_RATE) -> np.ndarray:
    """Decode signed 16-bit little-endian mono PCM bytes into normalized float32."""
    usable = len(raw_pcm16) - (len(raw_pcm16) % 2)
    if usable <= 0:
        return np.zeros(0, dtype=np.float32)
    arr = np.frombuffer(raw_pcm16[:usable], dtype=np.int16).astype(np.float32) / 32768.0
    return _resample_linear(arr, src_sr, target_sr)


def slice_audio_ms(samples: np.ndarray, sample_rate: int, start_ms: int, end_ms: int) -> np.ndarray:
    i0 = max(0, int(round((start_ms / 1000.0) * sample_rate)))
    i1 = min(len(samples), int(round((end_ms / 1000.0) * sample_rate)))
    if i1 <= i0:
        return np.zeros(0, dtype=np.float32)
    return samples[i0:i1]


def format_ts_ms(ms: int) -> str:
    ms = max(0, int(ms))
    s, rem = divmod(ms, 1000)
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    return f"{h:02d}:{m:02d}:{s:02d}.{rem:03d}"


def build_waveform_peaks(samples: np.ndarray, num_bins: int = 160) -> list[float]:
    """Compute compact downsampled peak envelope for Studio waveform rendering."""
    if len(samples) == 0 or num_bins <= 0:
        return []
    n = min(num_bins, len(samples))
    edges = np.linspace(0, len(samples), n + 1, dtype=np.int64)
    peaks: list[float] = []
    for i in range(n):
        seg = samples[edges[i] : edges[i + 1]]
        pk = float(np.max(np.abs(seg))) if len(seg) > 0 else 0.0
        peaks.append(round(min(1.0, pk), 4))
    return peaks
