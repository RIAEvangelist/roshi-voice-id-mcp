"""100% Local Multi-Backend Speaker Embedding & Voice Quality Engine for Roshi's Voice ID MCP.

Tiers (zero cloud upload, privacy-first):
  1. `wespeaker_onnx` — Optional neural WeSpeaker ResNet34-LM / CAM++ / ECAPA-TDNN ONNX
     (`onnxruntime`, ~25–45 MB, ~0 MB VRAM, 256-dim / 192-dim L2-normalized embeddings).
  2. `speechbrain_ecapa` — Optional PyTorch SpeechBrain ECAPA-TDNN when installed locally.
  3. `acoustic_v1` — Always-available zero-dependency 96-dim L2-normalized voiceprint
     combining energy VAD, 24-band log-mel timbre (mean+std), 16-dim MFCC + delta-MFCC,
     pitch F0 autocorrelation statistics, formant-band spectral shape, and HNR.

Also computes:
  - Content-addressed normalized PCM SHA-256 + compact perceptual acoustic hash (for cross-app
    near-duplicate / exact-duplicate detection without re-storing training audio).
  - Speech quality metrics (duration, voiced speech duration, voiced ratio, estimated SNR dB,
    clipping ratio, overall quality_score in [0, 1]) so noisy/silent clips never pollute centroids.
"""

from __future__ import annotations

import hashlib
import math
import os
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from .audio_io import TARGET_SAMPLE_RATE
from .config import get_models_dir, load_engine_settings

ACOUSTIC_ENGINE_ID = "acoustic_v1"
ACOUSTIC_EMBEDDING_DIM = 96

# Curated open-weight neural speaker embedding ONNX models (100% local download on explicit user opt-in)
ONNX_MODEL_CATALOG: dict[str, dict[str, Any]] = {
    "wespeaker_resnet34_lm": {
        "engine_id": "wespeaker_resnet34_lm_onnx",
        "display_name": "WeSpeaker ResNet34-LM (ONNX)",
        "embedding_dim": 256,
        "approx_mb": 26,
        "filename": "wespeaker_en_voxceleb_resnet34_LM.onnx",
        "url": "https://huggingface.co/csukuangfj/speaker-embedding-models/resolve/main/wespeaker_en_voxceleb_resnet34_LM.onnx",
        "license": "Apache-2.0",
        "description": "Fast 256-dim English/multilingual neural speaker embedding (~26 MB, CPU/GPU ONNX, ~0 MB VRAM).",
    },
    "wespeaker_campplus": {
        "engine_id": "wespeaker_campplus_onnx",
        "display_name": "3D-Speaker CAM++ (ONNX)",
        "embedding_dim": 512,
        "approx_mb": 28,
        "filename": "3dspeaker_speech_campplus_sv_en_voxceleb_16k.onnx",
        "url": "https://huggingface.co/csukuangfj/speaker-embedding-models/resolve/main/3dspeaker_speech_campplus_sv_en_voxceleb_16k.onnx",
        "license": "Apache-2.0",
        "description": "High-accuracy 512-dim CAM++ neural speaker verification model (~28 MB ONNX).",
    },
    "nemo_titanet_small": {
        "engine_id": "nemo_titanet_small_onnx",
        "display_name": "NVIDIA NeMo TitaNet-Small (ONNX)",
        "embedding_dim": 192,
        "approx_mb": 25,
        "filename": "nemo_en_titanet_small.onnx",
        "url": "https://huggingface.co/csukuangfj/speaker-embedding-models/resolve/main/nemo_en_titanet_small.onnx",
        "license": "CC-BY-4.0",
        "description": "Compact 192-dim NVIDIA TitaNet speaker embedding aligned with Nemotron diarization pipelines.",
    },
}

_ONNX_SESSION_CACHE: dict[str, Any] = {}
_MEL_FILTER_CACHE: dict[tuple[int, int, int], np.ndarray] = {}


@dataclass
class EmbeddingResult:
    vector: np.ndarray  # float32 unit-normalized
    engine_id: str
    embedding_dim: int
    quality: dict[str, Any]
    pcm_sha256: str
    acoustic_hash: str


def _hz_to_mel(hz: float) -> float:
    return 2595.0 * math.log10(1.0 + hz / 700.0)


def _mel_to_hz(mel: float) -> float:
    return 700.0 * (10.0 ** (mel / 2595.0) - 1.0)


def _mel_filterbank(n_fft: int, sr: int, n_mels: int, fmin: float = 65.0, fmax: float = 7600.0) -> np.ndarray:
    key = (n_fft, sr, n_mels)
    cached = _MEL_FILTER_CACHE.get(key)
    if cached is not None:
        return cached
    n_bins = n_fft // 2 + 1
    mel_pts = np.linspace(_hz_to_mel(fmin), _hz_to_mel(min(fmax, sr * 0.49)), n_mels + 2)
    hz_pts = np.array([_mel_to_hz(m) for m in mel_pts], dtype=np.float64)
    bin_pts = np.floor((n_fft + 1) * hz_pts / sr).astype(np.int64)
    fb = np.zeros((n_mels, n_bins), dtype=np.float32)
    for m in range(1, n_mels + 1):
        left = int(bin_pts[m - 1])
        center = int(bin_pts[m])
        right = int(bin_pts[m + 1])
        if center <= left:
            center = left + 1
        if right <= center:
            right = center + 1
        for k in range(max(0, left), min(n_bins, center)):
            fb[m - 1, k] = (k - left) / float(center - left)
        for k in range(max(0, center), min(n_bins, right)):
            fb[m - 1, k] = (right - k) / float(right - center)
    _MEL_FILTER_CACHE[key] = fb
    return fb


def _dct_matrix(n_mfcc: int, n_mels: int) -> np.ndarray:
    n = np.arange(n_mels, dtype=np.float32)[None, :]
    k = np.arange(n_mfcc, dtype=np.float32)[:, None]
    mat = np.cos(math.pi * k * (n + 0.5) / float(n_mels)).astype(np.float32)
    mat[0, :] *= math.sqrt(1.0 / n_mels)
    mat[1:, :] *= math.sqrt(2.0 / n_mels)
    return mat


def compute_pcm_sha256(samples: np.ndarray) -> str:
    """Compute canonical SHA-256 over normalized 16-bit PCM quantization of 16 kHz mono audio."""
    if len(samples) == 0:
        return hashlib.sha256(b"").hexdigest()
    clipped = np.clip(samples.astype(np.float32, copy=False), -1.0, 1.0)
    pcm16 = np.round(clipped * 32767.0).astype(np.int16).tobytes()
    return hashlib.sha256(pcm16).hexdigest()


def compute_acoustic_hash(vector: np.ndarray) -> str:
    """Compute compact 64-bit sign-projection perceptual hash hex string for fast near-duplicate checks."""
    if len(vector) == 0:
        return "0" * 16
    # Deterministic projection to 64 bits from vector values + pairwise differences
    v = vector.astype(np.float32, copy=False)
    bits = 0
    n = len(v)
    for i in range(64):
        a = float(v[i % n])
        b = float(v[(i * 7 + 13) % n])
        if a >= b:
            bits |= 1 << i
    return f"{bits:016x}"


def _frame_audio(samples: np.ndarray, frame_len: int = 400, hop_len: int = 160) -> np.ndarray:
    if len(samples) < frame_len:
        pad = np.zeros(frame_len, dtype=np.float32)
        pad[: len(samples)] = samples
        return pad[None, :]
    n_frames = 1 + (len(samples) - frame_len) // hop_len
    idx = np.arange(frame_len, dtype=np.int64)[None, :] + (np.arange(n_frames, dtype=np.int64) * hop_len)[:, None]
    return samples[idx]


def analyze_audio_quality(samples: np.ndarray, sample_rate: int = TARGET_SAMPLE_RATE) -> tuple[dict[str, Any], np.ndarray]:
    """Run energy VAD + SNR + clipping analysis; return (quality_dict, voiced_mask_per_frame)."""
    duration_s = round(len(samples) / float(sample_rate or 1), 3)
    if len(samples) < 400:
        return (
            {
                "duration_seconds": duration_s,
                "voiced_seconds": 0.0,
                "voiced_ratio": 0.0,
                "snr_db": 0.0,
                "peak_amplitude": float(np.max(np.abs(samples))) if len(samples) else 0.0,
                "clipping_ratio": 0.0,
                "quality_score": 0.0,
                "usable": False,
                "warnings": ["Audio clip is shorter than 25 ms."],
            },
            np.zeros(0, dtype=bool),
        )

    peak = float(np.max(np.abs(samples)))
    clipping_ratio = float(np.mean(np.abs(samples) >= 0.985))
    frames = _frame_audio(samples, frame_len=400, hop_len=160)
    rms = np.sqrt(np.mean(frames * frames, axis=1) + 1e-12)

    noise_floor = float(np.percentile(rms, 15))
    speech_level = float(np.percentile(rms, 85))
    snr_db = float(20.0 * math.log10((speech_level + 1e-7) / (noise_floor + 1e-7)))
    snr_db = max(0.0, min(60.0, snr_db))

    thr = max(0.008, noise_floor * 2.2, speech_level * 0.22)
    voiced = rms >= thr
    if not np.any(voiced) and speech_level > 0.004:
        voiced = rms >= (speech_level * 0.35)

    voiced_frames = int(np.sum(voiced))
    voiced_seconds = round((voiced_frames * 160.0) / float(sample_rate), 3)
    voiced_ratio = round(voiced_frames / float(max(1, len(rms))), 4)

    warnings: list[str] = []
    if voiced_seconds < 0.8:
        warnings.append(f"Short voiced speech ({voiced_seconds:.2f}s); 2–10s of clean speech improves accuracy.")
    if snr_db < 8.0:
        warnings.append(f"Low estimated SNR ({snr_db:.1f} dB); background noise may reduce match confidence.")
    if clipping_ratio > 0.02:
        warnings.append(f"Detected {clipping_ratio * 100:.1f}% clipped samples.")
    if peak < 0.02:
        warnings.append("Very quiet input audio level.")

    dur_score = min(1.0, voiced_seconds / 3.5)
    snr_score = min(1.0, max(0.0, (snr_db - 4.0) / 22.0))
    clip_penalty = min(0.35, clipping_ratio * 4.0)
    level_score = 1.0 if peak >= 0.04 else (peak / 0.04)
    quality_score = round(max(0.0, min(1.0, (0.45 * dur_score + 0.40 * snr_score + 0.15 * level_score) - clip_penalty)), 4)

    return (
        {
            "duration_seconds": duration_s,
            "voiced_seconds": voiced_seconds,
            "voiced_ratio": voiced_ratio,
            "snr_db": round(snr_db, 2),
            "peak_amplitude": round(peak, 4),
            "clipping_ratio": round(clipping_ratio, 4),
            "quality_score": quality_score,
            "usable": voiced_seconds >= 0.35 and peak >= 0.005,
            "warnings": warnings,
        },
        voiced,
    )


def _estimate_f0_features(frames: np.ndarray, sample_rate: int = TARGET_SAMPLE_RATE) -> np.ndarray:
    """Estimate pitch F0 distribution (Hz) across voiced frames via normalized autocorrelation."""
    min_lag = max(1, int(sample_rate / 420.0))  # ~420 Hz upper bound
    max_lag = min(frames.shape[1] - 2, int(sample_rate / 65.0))  # ~65 Hz lower bound
    f0s: list[float] = []
    hnrs: list[float] = []
    # Cap at 160 evenly spaced frames for fast O(1) bounded CPU cost
    step = max(1, len(frames) // 160)
    for fr in frames[::step]:
        x = fr - float(np.mean(fr))
        e0 = float(np.dot(x, x))
        if e0 < 1e-7:
            continue
        corr = np.correlate(x, x, mode="full")[len(x) - 1 :]
        seg = corr[min_lag:max_lag]
        if len(seg) == 0:
            continue
        best_idx = int(np.argmax(seg))
        peak_val = float(seg[best_idx]) / (e0 + 1e-9)
        if peak_val >= 0.28:
            lag = min_lag + best_idx
            f0s.append(sample_rate / float(lag))
            hnrs.append(peak_val)
    if not f0s:
        return np.array([0.0, 0.0, 0.0, 0.0, 0.0, 0.0], dtype=np.float32)
    arr = np.array(f0s, dtype=np.float32)
    log_f0 = np.log2(np.maximum(arr, 50.0) / 140.0)
    p25, p50, p75 = np.percentile(log_f0, [25, 50, 75])
    return np.array(
        [
            float(p50),
            float(p75 - p25),
            float(np.mean(log_f0)),
            float(np.std(log_f0)),
            float(np.mean(hnrs)),
            float(len(f0s)) / float(max(1, len(frames[::step]))),
        ],
        dtype=np.float32,
    )


def extract_acoustic_v1_embedding(
    samples: np.ndarray,
    sample_rate: int = TARGET_SAMPLE_RATE,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Extract calibrated 96-dim zero-dependency speaker voiceprint vector + quality metrics."""
    quality, voiced = analyze_audio_quality(samples, sample_rate=sample_rate)
    if len(samples) < 400:
        vec = np.zeros(ACOUSTIC_EMBEDDING_DIM, dtype=np.float32)
        return vec, quality

    # Normalize RMS level so loudness differences across microphones don't skew voiceprint
    rms_all = float(np.sqrt(np.mean(samples * samples) + 1e-12))
    norm = (samples / max(rms_all, 1e-4)).astype(np.float32)
    # Pre-emphasis filter to highlight vocal tract formants
    emph = np.empty_like(norm)
    emph[0] = norm[0]
    emph[1:] = norm[1:] - 0.97 * norm[:-1]

    frames = _frame_audio(emph, frame_len=400, hop_len=160)
    raw_frames = _frame_audio(norm, frame_len=400, hop_len=160)
    if len(voiced) == len(frames) and int(np.sum(voiced)) >= 3:
        v_frames = frames[voiced]
        v_raw = raw_frames[voiced]
    else:
        v_frames = frames
        v_raw = raw_frames

    win = np.hanning(v_frames.shape[1]).astype(np.float32)
    spec = np.fft.rfft(v_frames * win[None, :], n=512, axis=1)
    power = (np.abs(spec) ** 2).astype(np.float32)

    fb = _mel_filterbank(512, sample_rate, 24)
    mel_e = np.maximum(power @ fb.T, 1e-9)
    log_mel = np.log(mel_e)
    # Cepstral mean normalization per-utterance removes channel/mic EQ bias while keeping relative timbre
    log_mel_centered = log_mel - np.mean(log_mel, axis=1, keepdims=True)
    mel_mean = np.mean(log_mel_centered, axis=0)  # 24 dims
    mel_std = np.std(log_mel_centered, axis=0)  # 24 dims

    dct = _dct_matrix(16, 24)
    mfcc = log_mel @ dct.T  # (T, 16)
    mfcc_mean = np.mean(mfcc, axis=0)  # 16 dims
    if len(mfcc) >= 3:
        delta = np.diff(mfcc, axis=0)
        mfcc_delta_std = np.std(delta, axis=0)  # 16 dims
    else:
        mfcc_delta_std = np.zeros(16, dtype=np.float32)

    # Pitch + spectral shape (16 dims total)
    f0_feats = _estimate_f0_features(v_raw, sample_rate=sample_rate)  # 6 dims
    freqs = np.linspace(0.0, sample_rate * 0.5, power.shape[1], dtype=np.float32)
    mag = np.sqrt(power + 1e-12)
    mag_sum = np.sum(mag, axis=1) + 1e-9
    centroid = np.sum(mag * freqs[None, :], axis=1) / mag_sum
    bandwidth = np.sqrt(np.sum(mag * ((freqs[None, :] - centroid[:, None]) ** 2), axis=1) / mag_sum)
    flatness = np.exp(np.mean(np.log(power + 1e-12), axis=1)) / (np.mean(power, axis=1) + 1e-12)
    cumsum = np.cumsum(power, axis=1)
    rolloff_idx = np.argmax(cumsum >= 0.85 * cumsum[:, -1:], axis=1)
    rolloff = freqs[rolloff_idx]
    zcr = np.mean(np.abs(np.diff(np.signbit(v_raw).astype(np.float32), axis=1)), axis=1)

    spec_feats = np.array(
        [
            float(np.mean(centroid)) / 4000.0,
            float(np.std(centroid)) / 2000.0,
            float(np.mean(bandwidth)) / 3000.0,
            float(np.std(bandwidth)) / 1500.0,
            float(np.mean(rolloff)) / 6000.0,
            float(np.std(rolloff)) / 3000.0,
            float(np.mean(flatness)),
            float(np.std(flatness)),
            float(np.mean(zcr)) * 5.0,
            float(np.std(zcr)) * 5.0,
        ],
        dtype=np.float32,
    )

    # Balance feature blocks so vocal-tract timbre, cepstrum, and glottal pitch contribute proportionally
    vec = np.concatenate(
        [
            mel_mean * 1.15,
            mel_std * 0.75,
            mfcc_mean * 0.45,
            mfcc_delta_std * 0.65,
            f0_feats * 1.35,
            spec_feats * 0.90,
        ]
    ).astype(np.float32)

    norm_val = float(np.linalg.norm(vec))
    if norm_val > 1e-9:
        vec = vec / norm_val
    return vec, quality


def _compute_fbank80(samples: np.ndarray, sample_rate: int = TARGET_SAMPLE_RATE) -> np.ndarray:
    """Compute standard 80-dim log-mel filterbank features (T, 80) for WeSpeaker / CAM++ / TitaNet ONNX."""
    frames = _frame_audio(samples.astype(np.float32, copy=False), frame_len=400, hop_len=160)
    win = np.hanning(400).astype(np.float32)
    spec = np.fft.rfft(frames * win[None, :], n=512, axis=1)
    power = (np.abs(spec) ** 2).astype(np.float32)
    fb = _mel_filterbank(512, sample_rate, 80, fmin=20.0, fmax=7600.0)
    log_mel = np.log(np.maximum(power @ fb.T, 1e-9))
    log_mel -= np.mean(log_mel, axis=0, keepdims=True)
    return log_mel.astype(np.float32)


def get_onnx_model_path(model_key: str = "wespeaker_resnet34_lm", models_dir: Path | str | None = None) -> Path:
    info = ONNX_MODEL_CATALOG.get(model_key) or ONNX_MODEL_CATALOG["wespeaker_resnet34_lm"]
    return get_models_dir(models_dir) / str(info["filename"])


def is_onnxruntime_available() -> bool:
    try:
        import onnxruntime  # type: ignore  # noqa: F401

        return True
    except Exception:
        return False


def download_onnx_model(
    model_key: str = "wespeaker_resnet34_lm",
    models_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Download a curated local speaker embedding ONNX model into `<service_root>/models/`."""
    if model_key not in ONNX_MODEL_CATALOG:
        raise ValueError(f"Unknown ONNX model '{model_key}'. Choose from: {', '.join(ONNX_MODEL_CATALOG)}")
    info = ONNX_MODEL_CATALOG[model_key]
    target = get_onnx_model_path(model_key, models_dir)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_file() and target.stat().st_size > 1024 * 1024:
        return {
            "status": "already_installed",
            "model_key": model_key,
            "engine_id": info["engine_id"],
            "path": str(target),
            "size_bytes": target.stat().st_size,
        }
    tmp = target.with_suffix(".onnx.tmp")
    req = urllib.request.Request(info["url"], headers={"User-Agent": "roshi-voice-id-mcp/0.1.0"})
    with urllib.request.urlopen(req, timeout=120) as resp, open(tmp, "wb") as out:
        while True:
            chunk = resp.read(131072)
            if not chunk:
                break
            out.write(chunk)
    os.replace(tmp, target)
    return {
        "status": "downloaded",
        "model_key": model_key,
        "engine_id": info["engine_id"],
        "path": str(target),
        "size_bytes": target.stat().st_size,
    }


def _extract_onnx_embedding(
    samples: np.ndarray,
    *,
    model_key: str,
    sample_rate: int = TARGET_SAMPLE_RATE,
    models_dir: Path | str | None = None,
) -> tuple[np.ndarray, str, dict[str, Any]]:
    import onnxruntime as ort  # type: ignore

    info = ONNX_MODEL_CATALOG[model_key]
    model_path = get_onnx_model_path(model_key, models_dir)
    if not model_path.is_file():
        raise FileNotFoundError(f"ONNX model not downloaded yet: {model_path}")

    quality, voiced = analyze_audio_quality(samples, sample_rate=sample_rate)
    sess_key = str(model_path)
    sess = _ONNX_SESSION_CACHE.get(sess_key)
    if sess is None:
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = max(1, min(4, (os.cpu_count() or 4) // 2))
        opts.inter_op_num_threads = 1
        sess = ort.InferenceSession(str(model_path), sess_options=opts, providers=["CPUExecutionProvider"])
        _ONNX_SESSION_CACHE[sess_key] = sess

    feats = _compute_fbank80(samples, sample_rate=sample_rate)
    if len(voiced) == len(feats) and int(np.sum(voiced)) >= 12:
        feats = feats[voiced]
    inp = sess.get_inputs()[0]
    inp_shape = inp.shape
    # Handle (B, T, 80) vs (B, 80, T)
    if len(inp_shape) == 3 and (inp_shape[1] == 80 or (isinstance(inp_shape[2], str) and inp_shape[1] != "T")):
        arr = feats.T[None, :, :]
    else:
        arr = feats[None, :, :]
    feed = {inp.name: arr.astype(np.float32)}
    if len(sess.get_inputs()) >= 2:
        feed[sess.get_inputs()[1].name] = np.array([feats.shape[0]], dtype=np.int64)
    outputs = sess.run(None, feed)
    vec = np.asarray(outputs[0], dtype=np.float32).reshape(-1)
    nrm = float(np.linalg.norm(vec))
    if nrm > 1e-9:
        vec = vec / nrm
    return vec, str(info["engine_id"]), quality


def list_engines(models_dir: Path | str | None = None, state_dir: Path | str | None = None) -> dict[str, Any]:
    """Report all local voiceprint engines, availability, and active default."""
    settings = load_engine_settings(state_dir)
    ort_ok = is_onnxruntime_available()
    onnx_models: list[dict[str, Any]] = []
    ready_onnx_key: str | None = None
    for key, info in ONNX_MODEL_CATALOG.items():
        p = get_onnx_model_path(key, models_dir)
        installed = p.is_file() and p.stat().st_size > 1024 * 1024
        if installed and ready_onnx_key is None:
            ready_onnx_key = key
        onnx_models.append(
            {
                "model_key": key,
                "engine_id": info["engine_id"],
                "display_name": info["display_name"],
                "embedding_dim": info["embedding_dim"],
                "approx_mb": info["approx_mb"],
                "license": info["license"],
                "description": info["description"],
                "installed": installed,
                "ready": bool(installed and ort_ok),
                "path": str(p),
            }
        )

    preferred = str(settings.get("preferred_engine") or "auto")
    active = ACOUSTIC_ENGINE_ID
    if preferred == "auto":
        pref_model = str(settings.get("onnx_model_id") or "wespeaker_resnet34_lm")
        if ort_ok and get_onnx_model_path(pref_model, models_dir).is_file():
            active = ONNX_MODEL_CATALOG[pref_model]["engine_id"]
        elif ort_ok and ready_onnx_key:
            active = ONNX_MODEL_CATALOG[ready_onnx_key]["engine_id"]
    elif preferred in ONNX_MODEL_CATALOG and ort_ok and get_onnx_model_path(preferred, models_dir).is_file():
        active = ONNX_MODEL_CATALOG[preferred]["engine_id"]

    return {
        "active_engine": active,
        "preferred_engine": preferred,
        "onnxruntime_installed": ort_ok,
        "built_in_engine": {
            "engine_id": ACOUSTIC_ENGINE_ID,
            "display_name": "Built-in Calibrated Acoustic Voiceprint (96-dim)",
            "embedding_dim": ACOUSTIC_EMBEDDING_DIM,
            "ready": True,
            "vram_mb": 0,
            "description": "Zero-dependency local vocal timbre, MFCC, pitch F0, and spectral signature engine.",
        },
        "neural_onnx_models": onnx_models,
    }


def extract_voiceprint(
    samples: np.ndarray,
    *,
    sample_rate: int = TARGET_SAMPLE_RATE,
    engine: str = "auto",
    models_dir: Path | str | None = None,
    state_dir: Path | str | None = None,
) -> EmbeddingResult:
    """Extract an L2-normalized speaker embedding using the best available (or requested) local engine."""
    pcm_sha = compute_pcm_sha256(samples)
    settings = load_engine_settings(state_dir)
    req = str(engine or settings.get("preferred_engine") or "auto").strip().lower()

    if req != ACOUSTIC_ENGINE_ID and is_onnxruntime_available():
        candidate_key: str | None = None
        if req in ONNX_MODEL_CATALOG:
            candidate_key = req
        elif req in ("auto", "wespeaker_onnx", "onnx"):
            pref_key = str(settings.get("onnx_model_id") or "wespeaker_resnet34_lm")
            if pref_key in ONNX_MODEL_CATALOG and get_onnx_model_path(pref_key, models_dir).is_file():
                candidate_key = pref_key
            else:
                for k in ONNX_MODEL_CATALOG:
                    if get_onnx_model_path(k, models_dir).is_file():
                        candidate_key = k
                        break
        else:
            # Match by full engine_id
            for k, info in ONNX_MODEL_CATALOG.items():
                if info["engine_id"] == req and get_onnx_model_path(k, models_dir).is_file():
                    candidate_key = k
                    break

        if candidate_key is not None:
            try:
                vec, eid, quality = _extract_onnx_embedding(
                    samples,
                    model_key=candidate_key,
                    sample_rate=sample_rate,
                    models_dir=models_dir,
                )
                return EmbeddingResult(
                    vector=vec,
                    engine_id=eid,
                    embedding_dim=int(len(vec)),
                    quality=quality,
                    pcm_sha256=pcm_sha,
                    acoustic_hash=compute_acoustic_hash(vec),
                )
            except Exception:
                # Fall through gracefully to calibrated acoustic_v1
                pass

    vec, quality = extract_acoustic_v1_embedding(samples, sample_rate=sample_rate)
    return EmbeddingResult(
        vector=vec,
        engine_id=ACOUSTIC_ENGINE_ID,
        embedding_dim=int(len(vec)),
        quality=quality,
        pcm_sha256=pcm_sha,
        acoustic_hash=compute_acoustic_hash(vec),
    )


def cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    if len(a) == 0 or len(a) != len(b):
        return 0.0
    na = float(np.linalg.norm(a))
    nb = float(np.linalg.norm(b))
    if na <= 1e-9 or nb <= 1e-9:
        return 0.0
    return float(np.dot(a, b) / (na * nb))


def auto_segment_speech(
    samples: np.ndarray,
    *,
    sample_rate: int = TARGET_SAMPLE_RATE,
    min_segment_ms: int = 1200,
    max_segment_ms: int = 8000,
    pause_gap_ms: int = 450,
) -> list[dict[str, int]]:
    """Lightweight VAD-based speech segmentation when no external diarization timestamps are provided."""
    _, voiced = analyze_audio_quality(samples, sample_rate=sample_rate)
    if len(voiced) == 0:
        return []
    hop_ms = 10  # 160 samples @ 16 kHz = 10 ms
    gap_frames = max(1, pause_gap_ms // hop_ms)
    raw_spans: list[tuple[int, int]] = []
    in_seg = False
    start_f = 0
    silent_run = 0
    for idx, flag in enumerate(voiced):
        if flag:
            if not in_seg:
                in_seg = True
                start_f = idx
            silent_run = 0
        else:
            if in_seg:
                silent_run += 1
                if silent_run >= gap_frames:
                    end_f = idx - silent_run + 1
                    raw_spans.append((start_f * hop_ms, end_f * hop_ms))
                    in_seg = False
                    silent_run = 0
    if in_seg:
        raw_spans.append((start_f * hop_ms, len(voiced) * hop_ms))

    segments: list[dict[str, int]] = []
    for s_ms, e_ms in raw_spans:
        if e_ms - s_ms < min_segment_ms:
            continue
        cur = s_ms
        while cur < e_ms:
            nxt = min(e_ms, cur + max_segment_ms)
            if nxt - cur >= min_segment_ms or not segments:
                segments.append({"start_ms": int(cur), "end_ms": int(nxt)})
            cur = nxt
    return segments
