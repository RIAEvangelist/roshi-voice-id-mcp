"""Standalone cross-platform CLI for Roshi's Voice ID MCP (`roshi-voice-id-cli`).

Works identically with Antigravity, Hermes, OpenClaw, Codex, Claude Code, shell scripts,
or standalone local workflows with zero vendor lock-in.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from . import CANONICAL_URL, SERVICE_ID, SERVICE_NAME, __version__
from .desktop_app import install_local_desktop_app, open_dashboard_window
from .engines import download_onnx_model, list_engines
from .hosting import (
    get_hosting_status,
    manage_hosting_action,
    run_daemon_forever,
    start_daemon_background,
)
from .policy import load_policy, save_policy
from .process_identity import apply_current_process_identity
from .roshi_ecosystem import ecosystem_status
from .vault import VoiceIDVault


def _print_json(data: Any) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False))


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="roshi-voice-id-cli",
        description=f"{SERVICE_NAME} v{__version__} — Shared local voice recognition & deduplicated voiceprint registry ({CANONICAL_URL})",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("doctor", help="Inspect health, engines, deduplication stats & ecosystem")

    p_enr = sub.add_parser("enroll", help="Enroll a voice sample with automatic SHA-256 deduplication")
    p_enr.add_argument("--name", required=True, help="Person display name")
    p_enr.add_argument("--audio", required=True, help="Path to WAV/MP3/M4A/FLAC/MP4 audio file")
    p_enr.add_argument("--person-id", default="", help="Optional existing person_id")
    p_enr.add_argument("--role", default="", help="Role or title")
    p_enr.add_argument("--app-id", default="cli", help="Source app identifier")
    p_enr.add_argument("--start-ms", type=int, default=None)
    p_enr.add_argument("--end-ms", type=int, default=None)
    p_enr.add_argument("--label", default="")

    p_id = sub.add_parser("identify", help="Identify who is speaking (1:N)")
    p_id.add_argument("--audio", required=True, help="Path to audio file")
    p_id.add_argument("--app-id", default="cli")
    p_id.add_argument("--start-ms", type=int, default=None)
    p_id.add_argument("--end-ms", type=int, default=None)
    p_id.add_argument("--threshold", type=float, default=None)
    p_id.add_argument("--top-k", type=int, default=5)

    p_ver = sub.add_parser("verify", help="Verify (1:1) audio against a claimed speaker")
    p_ver.add_argument("--person", required=True, help="Claimed person_id, slug, or display name")
    p_ver.add_argument("--audio", required=True, help="Path to audio file")
    p_ver.add_argument("--app-id", default="cli")
    p_ver.add_argument("--threshold", type=float, default=None)

    p_tl = sub.add_parser("timeline", help="Identify speakers across a multi-speaker recording")
    p_tl.add_argument("--audio", required=True, help="Path to audio file")
    p_tl.add_argument("--app-id", default="cli")

    p_ls = sub.add_parser("list", help="List enrolled speakers")
    p_ls.add_argument("--query", default="")
    p_ls.add_argument("--tag", default="")

    p_eng = sub.add_parser("engines", help="Inspect, download ONNX model, or re-embed vault")
    eng_sub = p_eng.add_subparsers(dest="eng_cmd", required=True)
    eng_sub.add_parser("status")
    p_dl = eng_sub.add_parser("download")
    p_dl.add_argument("--model", default="wespeaker_resnet34_lm")
    p_re = eng_sub.add_parser("reembed")
    p_re.add_argument("--engine", default="auto")

    p_pol = sub.add_parser("policy", help="Inspect, lock, or unlock biometric privacy policy")
    pol_sub = p_pol.add_subparsers(dest="pol_cmd", required=True)
    pol_sub.add_parser("show")
    pol_sub.add_parser("lock")
    pol_sub.add_parser("unlock")

    p_bun = sub.add_parser("bundle", help="Export or import portable SHA-256 voiceprint bundles")
    bun_sub = p_bun.add_subparsers(dest="bun_cmd", required=True)
    p_exp = bun_sub.add_parser("export")
    p_exp.add_argument("--out", default="")
    p_exp.add_argument("--include-audio", action="store_true")
    p_imp = bun_sub.add_parser("import")
    p_imp.add_argument("--path", required=True)

    p_host = sub.add_parser("hosting", help="Manage HTTP/SSE daemon & Local-Only / Intranet hosting")
    h_sub = p_host.add_subparsers(dest="host_cmd", required=True)
    h_sub.add_parser("status")
    h_sub.add_parser("start")
    h_sub.add_parser("stop")
    p_run = h_sub.add_parser("run")
    p_run.add_argument("--port", type=int, default=None)
    h_sub.add_parser("enable-intranet")
    h_sub.add_parser("disable-intranet")
    h_sub.add_parser("rotate-token")
    h_sub.add_parser("open-dashboard")
    h_sub.add_parser("install-app")

    return p


def main(argv: list[str] | None = None) -> int:
    apply_current_process_identity(plugin_id=SERVICE_ID, display_name=SERVICE_NAME)
    args = build_parser().parse_args(argv)
    vault = VoiceIDVault()

    if args.cmd == "doctor":
        _print_json(
            {
                "ok": True,
                "service_id": SERVICE_ID,
                "version": __version__,
                "canonical_url": CANONICAL_URL,
                "stats": vault.stats(),
                "engines": list_engines(models_dir=vault.models_dir, state_dir=vault.state_dir),
                "hosting": get_hosting_status(vault.state_dir),
                "ecosystem": ecosystem_status(),
            }
        )
        return 0

    if args.cmd == "enroll":
        _print_json(
            vault.enroll_voice(
                display_name=args.name,
                person_id=args.person_id or None,
                audio_path=args.audio,
                role=args.role or None,
                app_id=args.app_id,
                start_ms=args.start_ms,
                end_ms=args.end_ms,
                label=args.label,
            )
        )
        return 0

    if args.cmd == "identify":
        _print_json(
            vault.identify_speaker(
                audio_path=args.audio,
                app_id=args.app_id,
                start_ms=args.start_ms,
                end_ms=args.end_ms,
                threshold=args.threshold,
                top_k=args.top_k,
            )
        )
        return 0

    if args.cmd == "verify":
        _print_json(
            vault.verify_speaker(
                claimed_person=args.person,
                audio_path=args.audio,
                app_id=args.app_id,
                threshold=args.threshold,
            )
        )
        return 0

    if args.cmd == "timeline":
        _print_json(vault.identify_timeline(audio_path=args.audio, app_id=args.app_id))
        return 0

    if args.cmd == "list":
        _print_json({"ok": True, "persons": vault.list_persons(query=args.query, tag=args.tag, include_unlinked_shared=True)})
        return 0

    if args.cmd == "engines":
        if args.eng_cmd == "status":
            _print_json(list_engines(models_dir=vault.models_dir, state_dir=vault.state_dir))
        elif args.eng_cmd == "download":
            _print_json(download_onnx_model(args.model, models_dir=vault.models_dir))
        elif args.eng_cmd == "reembed":
            _print_json(vault.reembed_all(engine=args.engine))
        return 0

    if args.cmd == "policy":
        if args.pol_cmd == "show":
            _print_json(load_policy(vault.state_dir))
        elif args.pol_cmd == "lock":
            _print_json(save_policy({"locked": True}, state_dir=vault.state_dir, from_cli=True))
        elif args.pol_cmd == "unlock":
            _print_json(save_policy({"locked": False}, state_dir=vault.state_dir, from_cli=True))
        return 0

    if args.cmd == "bundle":
        if args.bun_cmd == "export":
            _print_json(vault.export_voiceprint_bundle(output_path=args.out or None, include_audio_clips=args.include_audio))
        elif args.bun_cmd == "import":
            _print_json(vault.import_voiceprint_bundle(args.path))
        return 0

    if args.cmd == "hosting":
        hc = args.host_cmd
        if hc == "run":
            run_daemon_forever(port=args.port)
            return 0
        if hc == "open-dashboard":
            start_daemon_background()
            _print_json(open_dashboard_window())
            return 0
        if hc == "install-app":
            _print_json(install_local_desktop_app())
            return 0
        _print_json(manage_hosting_action(hc))
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
