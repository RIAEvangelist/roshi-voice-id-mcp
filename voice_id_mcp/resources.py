"""System resource guardrails for audio sentiment analysis, diarization, and neural SER.

Follows Roshi's System Resource Guardrails & Bulk-Work Etiquette:
- Default `balanced` profile caps CPU at <= 50% logical cores and enforces a RAM pause floor.
- Prevents native thread multiplication (`OMP_NUM_THREADS`, `OPENBLAS_NUM_THREADS`, `TORCH_NUM_THREADS`, etc.).
- Supports `gentle` (~25% cores), `balanced` (~50% cores), and opt-in `max` (~80% cores).
"""

from __future__ import annotations

import ctypes
import gc
import os
import re
import sys
import time
from dataclasses import dataclass
from typing import Any

VALID_RESOURCE_PROFILES = ("gentle", "balanced", "max")


@dataclass(frozen=True)
class ResourceBudget:
    profile: str
    logical_cores: int
    allowed_cores: int
    ffmpeg_threads: int
    native_threads: int
    max_workers: int
    min_free_ram_pct: float
    min_free_ram_gb: float
    allowed_core_ids: list[int]
    idle_priority: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "profile": self.profile,
            "logical_cores": self.logical_cores,
            "allowed_cores": self.allowed_cores,
            "ffmpeg_threads": self.ffmpeg_threads,
            "native_threads": self.native_threads,
            "max_workers": self.max_workers,
            "min_free_ram_pct": self.min_free_ram_pct,
            "min_free_ram_gb": self.min_free_ram_gb,
            "allowed_core_ids": list(self.allowed_core_ids),
            "idle_priority": self.idle_priority,
        }


def normalize_resource_profile(profile: str | None) -> str:
    prof = str(profile or "balanced").strip().lower()
    return prof if prof in VALID_RESOURCE_PROFILES else "balanced"


def compute_resource_budget(profile: str | None = "balanced") -> ResourceBudget:
    prof = normalize_resource_profile(profile)
    logical = max(1, os.cpu_count() or 4)

    if prof == "gentle":
        reserved = 6 if logical >= 16 else (2 if logical >= 4 else 1)
        allowed = max(1, min(logical - reserved, max(1, logical // 4)))
        ff_threads = max(1, min(2, allowed))
        workers = 1 if allowed <= 2 else 2
        native_threads = max(1, min(2, allowed // workers))
        min_pct, min_gb = 25.0, 4.0
        idle = True
    elif prof == "max":
        reserved = 2 if logical >= 4 else 1
        allowed = max(1, min(logical - reserved, max(1, int(logical * 0.8))))
        ff_threads = max(1, min(4, allowed))
        workers = max(1, min(6, allowed // 2 or 1))
        native_threads = max(1, min(4, allowed // workers))
        min_pct, min_gb = 12.0, 2.0
        idle = False
    else:
        reserved = 4 if logical >= 8 else (2 if logical >= 4 else 1)
        allowed = max(1, min(logical - reserved, max(1, logical // 2)))
        ff_threads = max(1, min(2, allowed))
        workers = max(1, min(3, allowed // 2 or 1))
        native_threads = max(1, min(3, allowed // workers))
        min_pct, min_gb = 20.0, 4.0
        idle = False

    return ResourceBudget(
        profile=prof,
        logical_cores=logical,
        allowed_cores=allowed,
        ffmpeg_threads=ff_threads,
        native_threads=native_threads,
        max_workers=workers,
        min_free_ram_pct=min_pct,
        min_free_ram_gb=min_gb,
        allowed_core_ids=list(range(allowed)),
        idle_priority=idle,
    )


def get_memory_snapshot() -> dict[str, Any]:
    try:
        import psutil  # type: ignore

        vm = psutil.virtual_memory()
        return {
            "total_gb": round(vm.total / (1024**3), 2),
            "avail_gb": round(vm.available / (1024**3), 2),
            "used_pct": float(vm.percent),
            "free_pct": round(100.0 - float(vm.percent), 1),
        }
    except Exception:
        pass

    if sys.platform == "win32":
        try:
            class _MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = _MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                total_gb = round(stat.ullTotalPhys / (1024**3), 2)
                avail_gb = round(stat.ullAvailPhys / (1024**3), 2)
                used_pct = float(stat.dwMemoryLoad)
                return {
                    "total_gb": total_gb,
                    "avail_gb": avail_gb,
                    "used_pct": used_pct,
                    "free_pct": round(100.0 - used_pct, 1),
                }
        except Exception:
            pass
    elif os.path.exists("/proc/meminfo"):
        try:
            kv: dict[str, int] = {}
            with open("/proc/meminfo", encoding="utf-8") as fh:
                for line in fh:
                    if ":" in line:
                        k, v = line.split(":", 1)
                        parts = v.strip().split()
                        if parts and parts[0].isdigit():
                            kv[k.strip()] = int(parts[0])
            tot_kb = kv.get("MemTotal", 0)
            avail_kb = kv.get("MemAvailable", kv.get("MemFree", 0))
            if tot_kb > 0:
                free_pct = (avail_kb / tot_kb) * 100.0
                return {
                    "total_gb": round(tot_kb / (1024**2), 2),
                    "avail_gb": round(avail_kb / (1024**2), 2),
                    "used_pct": round(100.0 - free_pct, 1),
                    "free_pct": round(free_pct, 1),
                }
        except Exception:
            pass
    elif sys.platform == "darwin":
        try:
            import subprocess as _sp

            mem_raw = _sp.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True, timeout=2.0).stdout.strip()
            vm_raw = _sp.run(["vm_stat"], capture_output=True, text=True, timeout=2.0).stdout
            tot_bytes = int(mem_raw) if mem_raw.isdigit() else 0
            ps_m = re.search(r"page size of (\d+) bytes", vm_raw)
            page_sz = int(ps_m.group(1)) if ps_m else 16384
            free_pages = sum(
                int(m.group(1))
                for label in ("Pages free", "Pages inactive", "Pages speculative")
                for m in [re.search(rf"{label}:\s+(\d+)", vm_raw)]
                if m
            )
            if tot_bytes > 0:
                avail_bytes = free_pages * page_sz
                free_pct = max(0.0, min(100.0, (avail_bytes / tot_bytes) * 100.0))
                return {
                    "total_gb": round(tot_bytes / (1024**3), 2),
                    "avail_gb": round(avail_bytes / (1024**3), 2),
                    "used_pct": round(100.0 - free_pct, 1),
                    "free_pct": round(free_pct, 1),
                }
        except Exception:
            pass
    return {"total_gb": None, "avail_gb": None, "used_pct": None, "free_pct": None}


def apply_in_process_thread_caps(profile: str = "balanced") -> ResourceBudget:
    """Apply thread caps in-process before running native/PyTorch/ONNX inference."""
    budget = compute_resource_budget(profile)
    t_str = str(max(1, budget.native_threads))
    for var in (
        "OMP_NUM_THREADS",
        "OPENBLAS_NUM_THREADS",
        "MKL_NUM_THREADS",
        "VECLIB_MAXIMUM_THREADS",
        "NUMEXPR_NUM_THREADS",
        "TORCH_NUM_THREADS",
        "RAYON_NUM_THREADS",
    ):
        os.environ[var] = t_str
    os.environ["OMP_WAIT_POLICY"] = "PASSIVE"
    try:
        import torch  # type: ignore

        torch.set_num_threads(max(1, budget.native_threads))
    except Exception:
        pass
    return budget


def apply_subprocess_limits(env: dict[str, str] | None = None, budget: ResourceBudget | None = None) -> tuple[dict[str, str], dict[str, Any]]:
    b = budget or compute_resource_budget("balanced")
    child_env = dict(env or os.environ)
    t_str = str(max(1, b.ffmpeg_threads))
    for var in (
        "OMP_NUM_THREADS",
        "OPENBLAS_NUM_THREADS",
        "MKL_NUM_THREADS",
        "VECLIB_MAXIMUM_THREADS",
        "NUMEXPR_NUM_THREADS",
        "TORCH_NUM_THREADS",
        "RAYON_NUM_THREADS",
    ):
        child_env[var] = t_str
    child_env["OMP_WAIT_POLICY"] = "PASSIVE"

    popen_kwargs: dict[str, Any] = {}
    if sys.platform == "win32":
        prio = 0x00000040 if b.idle_priority else 0x00004000
        no_win = 0x08000000
        popen_kwargs["creationflags"] = prio | no_win
    else:
        nice_inc = 15 if b.idle_priority else 10
        core_ids = list(b.allowed_core_ids)

        def _posix_limits() -> None:
            try:
                os.nice(nice_inc)
            except OSError:
                pass
            if hasattr(os, "sched_setaffinity") and core_ids:
                try:
                    os.sched_setaffinity(0, set(core_ids))
                except OSError:
                    pass

        popen_kwargs["preexec_fn"] = _posix_limits
    return child_env, popen_kwargs


def check_ram_headroom_and_pace(resource_profile: str = "balanced", *, max_wait_s: float = 4.0) -> dict[str, Any]:
    budget = compute_resource_budget(resource_profile)
    gc.collect()
    deadline = time.monotonic() + max(0.2, float(max_wait_s))
    paused = False
    snap = get_memory_snapshot()
    while time.monotonic() < deadline:
        avail_gb = snap.get("avail_gb")
        free_pct = snap.get("free_pct")
        if avail_gb is None or free_pct is None:
            break
        total_gb = snap.get("total_gb") or 16.0
        eff_min_gb = budget.min_free_ram_gb if total_gb >= 12.0 else min(budget.min_free_ram_gb, total_gb * 0.2)
        if free_pct >= budget.min_free_ram_pct and avail_gb >= eff_min_gb:
            break
        paused = True
        gc.collect()
        time.sleep(0.4)
        snap = get_memory_snapshot()
    return {
        "resource_profile": budget.profile,
        "budget": budget.to_dict(),
        "memory": snap,
        "backpressure_paused": paused,
    }
