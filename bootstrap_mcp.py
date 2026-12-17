"""Self-bootstrapping MCP & CLI launcher for Roshi's Voice ID MCP.

Manages an isolated virtual environment outside the repo (`~/.cache/roshi-voice-id-mcp/venv`),
stamps branded OS process identity (`roshi-voice-id-mcp.exe` / symlink with `assets/logo.png`),
and launches `voice_id_mcp.server` or `voice_id_mcp.cli`.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent
PLUGIN_ID = "roshi-voice-id-mcp"
DISPLAY_NAME = "Roshi's Voice ID MCP"
VENV_DIR = Path.home() / ".cache" / PLUGIN_ID / "venv"


def _venv_python() -> Path:
    return (VENV_DIR / "Scripts" / "python.exe") if sys.platform == "win32" else (VENV_DIR / "bin" / "python")


def _ensure_venv() -> Path:
    py = _venv_python()
    marker = VENV_DIR / ".installed_voice_id_0_1_0"
    if py.is_file() and marker.is_file():
        return py

    VENV_DIR.parent.mkdir(parents=True, exist_ok=True)
    if not py.is_file():
        subprocess.run(
            [sys.executable, "-m", "venv", str(VENV_DIR)],
            stdout=sys.stderr,
            stderr=sys.stderr,
            check=True,
        )

    pip_cmd = [
        str(py),
        "-m",
        "pip",
        "install",
        "--quiet",
        "--no-cache-dir",
        "--upgrade",
        "pip",
        "mcp>=1.2.0",
        "numpy>=1.26.0",
        "pillow>=10.0.0",
    ]
    subprocess.run(pip_cmd, stdout=sys.stderr, stderr=sys.stderr, check=True)
    subprocess.run(
        [str(py), "-m", "pip", "install", "--quiet", "--no-cache-dir", "--no-deps", "-e", str(REPO_ROOT)],
        stdout=sys.stderr,
        stderr=sys.stderr,
        check=True,
    )
    marker.write_text("ok\n", encoding="utf-8")
    return py


def _launch_module(mod_name: str, extra_args: list[str]) -> int:
    sys.path.insert(0, str(REPO_ROOT))
    from voice_id_mcp.process_identity import compact_launcher_env, ensure_branded_launcher

    py = _ensure_venv()
    logo_png = REPO_ROOT / "assets" / "logo.png"
    exe, extra_env = ensure_branded_launcher(
        plugin_id=PLUGIN_ID,
        display_name=DISPLAY_NAME,
        venv_dir=VENV_DIR,
        logo_png_path=logo_png if logo_png.is_file() else None,
        version="0.1.0",
    )
    env = os.environ.copy()
    env.update(compact_launcher_env(REPO_ROOT, VENV_DIR))
    env.update(extra_env)
    env["PYTHONPATH"] = f"{REPO_ROOT}{os.pathsep}{env.get('PYTHONPATH', '')}".rstrip(os.pathsep)

    cmd = [str(exe if exe.is_file() else py), "-m", mod_name, *extra_args]
    if sys.platform == "win32":
        return subprocess.run(cmd, env=env).returncode
    os.execvpe(cmd[0], cmd, env)
    return 0


if __name__ == "__main__":
    args = sys.argv[1:]
    if args and args[0] == "--cli":
        raise SystemExit(_launch_module("voice_id_mcp.cli", args[1:]))
    raise SystemExit(_launch_module("voice_id_mcp.server", args))
