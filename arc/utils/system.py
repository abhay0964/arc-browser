"""System and hardware inspection utilities for CPU-only VPS."""

from __future__ import annotations

import os
import platform
import shutil
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


@dataclass
class SystemInfo:
    os_name: str
    os_version: str
    distro: str
    kernel: str
    architecture: str
    cpu_model: str
    cpu_cores: int
    ram_total_gb: float
    ram_available_gb: float
    swap_total_gb: float
    disk_total_gb: float
    disk_free_gb: float
    python_version: str
    gpu_detected: bool
    recommended_threads: int
    recommended_ctx: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _read_os_release() -> str:
    os_release = Path("/etc/os-release")
    if os_release.exists():
        for line in os_release.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.startswith("PRETTY_NAME="):
                return line.split("=", 1)[1].strip().strip('"')
    return f"{platform.system()} {platform.release()}"


def _read_cpu_model() -> str:
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.exists():
        for line in cpuinfo.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.lower().startswith("model name"):
                return line.split(":", 1)[1].strip()
    return platform.processor() or platform.machine()


def _read_meminfo() -> tuple[float, float, float]:
    """Return (ram_total_gb, ram_available_gb, swap_total_gb)."""
    meminfo = Path("/proc/meminfo")
    if not meminfo.exists():
        return (0.0, 0.0, 0.0)
    values: dict[str, int] = {}
    for line in meminfo.read_text(encoding="utf-8", errors="ignore").splitlines():
        parts = line.split(":")
        if len(parts) == 2:
            key = parts[0].strip()
            val_parts = parts[1].strip().split()
            if val_parts and val_parts[0].isdigit():
                values[key] = int(val_parts[0])  # kB
    kb_to_gb = 1024.0 * 1024.0
    ram_total = round(values.get("MemTotal", 0) / kb_to_gb, 2)
    ram_avail = round(values.get("MemAvailable", values.get("MemFree", 0)) / kb_to_gb, 2)
    swap_total = round(values.get("SwapTotal", 0) / kb_to_gb, 2)
    return (ram_total, ram_avail, swap_total)


def inspect_system(target_path: Path | str = "/") -> SystemInfo:
    """Inspect actual VPS hardware, OS, memory, disk, and Python environment."""
    cpu_cores = os.cpu_count() or 1
    ram_total, ram_avail, swap_total = _read_meminfo()
    disk = shutil.disk_usage(str(target_path))
    gb = 1024.0 ** 3
    disk_total = round(disk.total / gb, 2)
    disk_free = round(disk.free / gb, 2)

    # Conservative CPU-only defaults so Chromium + OS are never starved
    rec_threads = max(1, min(4, cpu_cores // 2 if cpu_cores > 2 else cpu_cores))
    rec_ctx = 2048 if ram_total >= 4.0 else 1024

    return SystemInfo(
        os_name=platform.system(),
        os_version=platform.version(),
        distro=_read_os_release(),
        kernel=platform.release(),
        architecture=platform.machine(),
        cpu_model=_read_cpu_model(),
        cpu_cores=cpu_cores,
        ram_total_gb=ram_total,
        ram_available_gb=ram_avail,
        swap_total_gb=swap_total,
        disk_total_gb=disk_total,
        disk_free_gb=disk_free,
        python_version=platform.python_version(),
        gpu_detected=False,  # Arc Browser strictly enforces CPU-only mode
        recommended_threads=rec_threads,
        recommended_ctx=rec_ctx,
    )
