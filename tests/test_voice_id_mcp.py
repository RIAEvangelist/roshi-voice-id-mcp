"""Comprehensive test suite for Roshi's Voice ID MCP (`roshi-voice-id-mcp`)."""

from __future__ import annotations

import base64
import json
import threading
import urllib.request
import wave
from pathlib import Path

import numpy as np
import pytest

from voice_id_mcp.audio_io import TARGET_SAMPLE_RATE
from voice_id_mcp.hosting import create_http_server
from voice_id_mcp.person_registry import find_shared_person, upsert_shared_person
from voice_id_mcp.policy import PolicyLockedError, PolicyViolationError, save_policy
from voice_id_mcp.vault import VoiceIDVault


def _synth_voice(
    *,
    f0_hz: float,
    formants: tuple[float, float, float],
    duration_s: float = 2.6,
    seed: int = 1,
    sr: int = TARGET_SAMPLE_RATE,
) -> np.ndarray:
    """Synthesize a clean vowel-like harmonic speech signal with distinct pitch & formant resonance."""
    rng = np.random.default_rng(seed)
    t = np.arange(int(sr * duration_s), dtype=np.float32) / float(sr)
    # Slow pitch contour (natural prosody wobble)
    pitch_mod = 1.0 + 0.04 * np.sin(2.0 * np.pi * 1.3 * t + seed)
    phase = 2.0 * np.pi * np.cumsum(f0_hz * pitch_mod) / float(sr)

    sig = np.zeros_like(t)
    for harmonic in range(1, 22):
        freq = f0_hz * harmonic
        if freq >= sr * 0.45:
            break
        # Spectral envelope shaped by the 3 vocal tract formants
        amp = 0.0
        for fi, bw in zip(formants, (110.0, 170.0, 240.0)):
            amp += np.exp(-0.5 * ((freq - fi) / bw) ** 2)
        amp = (amp + 0.08) / (harmonic ** 0.65)
        sig += amp * np.sin(harmonic * phase + rng.uniform(0, 0.2))

    # Syllable amplitude envelope (voiced bursts + brief micro-pauses)
    env = 0.55 + 0.45 * np.sin(2.0 * np.pi * 3.1 * t + seed * 0.7)
    env = np.clip(env, 0.15, 1.0)
    sig = sig * env + rng.normal(0.0, 0.004, size=len(t)).astype(np.float32)
    peak = float(np.max(np.abs(sig))) + 1e-6
    return (0.65 * sig / peak).astype(np.float32)


def _save_wav(path: Path, samples: np.ndarray, sr: int = TARGET_SAMPLE_RATE) -> Path:
    pcm = np.round(np.clip(samples, -1.0, 1.0) * 32767.0).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return path


def _make_vault(tmp_path: Path) -> VoiceIDVault:
    return VoiceIDVault(
        vault_dir=tmp_path / "vault",
        state_dir=tmp_path / "state",
        models_dir=tmp_path / "models",
        shared_dir=tmp_path / "shared",
    )


def test_deduplication_across_multiple_apps(tmp_path: Path) -> None:
    vault = _make_vault(tmp_path)
    wav_a = _save_wav(tmp_path / "alex_clip.wav", _synth_voice(f0_hz=118.0, formants=(460.0, 1180.0, 2450.0), seed=1))

    r1 = vault.enroll_voice(
        display_name="Alex Rivera",
        audio_path=wav_a,
        app_id="roshi-recorder-mcp",
        role="Host",
        tags=["podcast"],
    )
    assert r1["ok"] is True
    assert r1["status"] == "enrolled"
    assert r1["deduplicated"] is False
    pid = r1["person"]["person_id"]

    # App B submits the EXACT SAME clip (via base64 WAV) — must deduplicate cleanly!
    b64_wav = base64.b64encode(wav_a.read_bytes()).decode("ascii")
    r2 = vault.enroll_voice(
        display_name="Alex Rivera",
        audio_b64=b64_wav,
        app_id="roshi-transcription-mcp",
        external_app_id="spk-trans-01",
    )
    assert r2["ok"] is True
    assert r2["status"] == "deduplicated"
    assert r2["deduplicated"] is True
    assert r2["person"]["person_id"] == pid
    assert r2["person"]["sample_count"] == 1
    assert r2["person"]["app_links"]["roshi-transcription-mcp"] == "spk-trans-01"

    st = vault.stats()
    assert st["unique_audio_blobs"] == 1
    assert st["dedup_hits"] == 1
    assert st["bytes_saved_by_dedup"] > 0
    assert st["connected_app_count"] == 2


def test_identify_verify_and_timeline(tmp_path: Path) -> None:
    vault = _make_vault(tmp_path)
    v_alex = _synth_voice(f0_hz=115.0, formants=(420.0, 1100.0, 2350.0), seed=11)
    v_maya = _synth_voice(f0_hz=238.0, formants=(740.0, 2150.0, 3150.0), seed=22)

    w_alex = _save_wav(tmp_path / "alex_enr.wav", v_alex)
    w_maya = _save_wav(tmp_path / "maya_enr.wav", v_maya)

    vault.enroll_voice(display_name="Alex Rivera", role="Host", audio_path=w_alex, app_id="studio")
    vault.enroll_voice(display_name="Maya Chen", role="Engineer", audio_path=w_maya, app_id="studio")

    # Separate test utterances (different seed, same vocal tract & pitch)
    w_alex_test = _save_wav(tmp_path / "alex_test.wav", _synth_voice(f0_hz=116.0, formants=(425.0, 1110.0, 2360.0), seed=101))
    w_maya_test = _save_wav(tmp_path / "maya_test.wav", _synth_voice(f0_hz=236.0, formants=(735.0, 2140.0, 3140.0), seed=202))

    id_alex = vault.identify_speaker(audio_path=w_alex_test, app_id="roshi-live-chat-mcp")
    assert id_alex["ok"] is True
    assert id_alex["matched"] is True
    assert id_alex["display_name"] == "Alex Rivera"
    assert id_alex["confidence"] >= 0.6

    id_maya = vault.identify_speaker(audio_path=w_maya_test, app_id="roshi-live-chat-mcp")
    assert id_maya["matched"] is True
    assert id_maya["display_name"] == "Maya Chen"

    # 1:1 Verification (true positive vs impostor rejection)
    ver_ok = vault.verify_speaker(claimed_person="Alex Rivera", audio_path=w_alex_test, app_id="verify-app")
    assert ver_ok["verified"] is True

    ver_imp = vault.verify_speaker(claimed_person="Alex Rivera", audio_path=w_maya_test, app_id="verify-app")
    assert ver_imp["verified"] is False

    # Multi-speaker timeline cluster mapping
    gap = np.zeros(int(TARGET_SAMPLE_RATE * 0.5), dtype=np.float32)
    meeting = np.concatenate([v_alex, gap, v_maya])
    w_meeting = _save_wav(tmp_path / "meeting.wav", meeting)
    tl = vault.identify_timeline(
        audio_path=w_meeting,
        app_id="roshi-transcription-mcp",
        segments=[
            {"cluster_id": "D0", "start_ms": 0, "end_ms": 2500},
            {"cluster_id": "D1", "start_ms": 3100, "end_ms": 5600},
        ],
    )
    assert tl["ok"] is True
    assert tl["cluster_mapping"]["D0"]["display_name"] == "Alex Rivera"
    assert tl["cluster_mapping"]["D1"]["display_name"] == "Maya Chen"


def test_shared_person_registry_cross_links_face_id(tmp_path: Path) -> None:
    shared_dir = tmp_path / "shared"
    # Simulate sibling roshi-face-id-mcp enrolling Jordan first in shared/person_registry.json
    face_rec = upsert_shared_person(
        display_name="Jordan Ellis",
        role="Researcher",
        shared_dir=shared_dir,
        sync_rosters=False,
    )
    # Manually mark face_id_ref as enrolled (as roshi-face-id-mcp would)
    reg_path = shared_dir / "person_registry.json"
    raw = json.loads(reg_path.read_text(encoding="utf-8"))
    raw["persons"][face_rec["person_id"]]["face_id_ref"] = {"enrolled": True, "sample_count": 2, "engine_ids": ["arcface"]}
    reg_path.write_text(json.dumps(raw), encoding="utf-8")

    vault = _make_vault(tmp_path)
    w = _save_wav(tmp_path / "jordan.wav", _synth_voice(f0_hz=162.0, formants=(560.0, 1650.0, 2720.0), seed=33))
    enr = vault.enroll_voice(display_name="Jordan Ellis", audio_path=w, app_id="roshi-live-chat-mcp")
    assert enr["person"]["person_id"] == face_rec["person_id"]
    assert enr["person"]["face_id_linked"] is True

    # Deleting voiceprint must clear voice_id_ref while preserving the Face ID person entry
    dry = vault.delete_person(face_rec["person_id"], dry_run=True)
    assert dry["status"] == "dry_run"
    deleted = vault.delete_person(face_rec["person_id"], dry_run=False, confirm=True)
    assert deleted["status"] == "deleted"
    still = find_shared_person(face_rec["person_id"], shared_dir=shared_dir)
    assert still is not None
    assert still["face_id_ref"]["enrolled"] is True
    assert still["voice_id_ref"]["enrolled"] is False


def test_cli_locked_privacy_policy_and_bundle_roundtrip(tmp_path: Path) -> None:
    vault = _make_vault(tmp_path)
    save_policy(
        {"ignore_speakers": ["Blocked Person"], "locked": True},
        state_dir=vault.state_dir,
        from_cli=True,
    )
    with pytest.raises(PolicyLockedError):
        save_policy({"locked": False}, state_dir=vault.state_dir, from_cli=False)

    w = _save_wav(tmp_path / "blocked.wav", _synth_voice(f0_hz=140.0, formants=(500.0, 1400.0, 2600.0), seed=44))
    with pytest.raises(PolicyViolationError):
        vault.enroll_voice(display_name="Blocked Person", audio_path=w, app_id="test")

    # Enroll allowed person, export embeddings-only bundle, import into clean vault & recognize!
    vault.enroll_voice(display_name="Samira Patel", role="Lead", audio_path=w, app_id="test")
    exp = vault.export_voiceprint_bundle(output_path=tmp_path / "bundle.json", include_audio_clips=False)
    assert exp["ok"] is True
    assert exp["person_count"] == 1

    vault2 = VoiceIDVault(
        vault_dir=tmp_path / "vault2",
        state_dir=tmp_path / "state2",
        models_dir=tmp_path / "models2",
        shared_dir=tmp_path / "shared2",
    )
    imp = vault2.import_voiceprint_bundle(exp["path"])
    assert imp["imported_persons"] == 1
    assert imp["imported_samples"] == 1

    res = vault2.identify_speaker(audio_path=w, app_id="machine-2")
    assert res["matched"] is True
    assert res["display_name"] == "Samira Patel"


def test_http_daemon_live_chat_drop_in_contract(tmp_path: Path) -> None:
    vault = _make_vault(tmp_path)
    w = _save_wav(tmp_path / "taylor.wav", _synth_voice(f0_hz=190.0, formants=(610.0, 1820.0, 2850.0), seed=77))

    server, port, _v, _mon = create_http_server(vault=vault, state_dir=vault.state_dir, bind_host="127.0.0.1", port=0)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    base = f"http://127.0.0.1:{port}"
    try:
        with opener.open(f"{base}/api/v1/health", timeout=5) as r:
            health = json.loads(r.read().decode("utf-8"))
        assert health["status"] == "ok"
        assert health["service"] == "roshi-voice-id-mcp"

        # Dashboard HTML renders cleanly with Mokugyo loader
        with opener.open(f"{base}/", timeout=5) as r:
            html_body = r.read().decode("utf-8")
        assert "mokugyo.png" in html_body
        assert "Roshi's Voice ID MCP" in html_body

        # Enroll via REST
        req_enr = urllib.request.Request(
            f"{base}/api/v1/enroll",
            data=json.dumps({"display_name": "Taylor Kim", "role": "Participant", "audio_path": str(w), "app_id": "roshi-live-chat-mcp"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with opener.open(req_enr, timeout=5) as r:
            enr = json.loads(r.read().decode("utf-8"))
        assert enr["ok"] is True

        # Exact drop-in contract pre-wired by @roshi-live-chat-mcp
        req_id = urllib.request.Request(
            f"{base}/api/v1/identify",
            data=json.dumps({"audio_path": str(w)}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with opener.open(req_id, timeout=5) as r:
            ident = json.loads(r.read().decode("utf-8"))
        assert ident["ok"] is True
        assert ident["matched"] is True
        assert ident["display_name"] == "Taylor Kim"
        assert ident["role"] == "Participant"
        assert ident["confidence"] >= 0.7
    finally:
        server.shutdown()
        server.server_close()
