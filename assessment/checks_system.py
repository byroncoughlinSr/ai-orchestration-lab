"""Area: operating environment."""

from __future__ import annotations

import os
import platform
import shutil
import sys
from pathlib import Path

from assessment.context import Context
from assessment.model import FAIL, INFO, INSTALLED, NA, PASS, WARN, WORKING
from assessment.safety import ALLOWED_COMMANDS

# (component, command name, needed for orchestration work?)
TOOLS = (
    ("python3", "python3", True),
    ("git", "git", True),
    ("docker", "docker", False),
    ("docker compose", "docker-compose", False),
    ("node", "node", False),
    ("npm", "npm", False),
    ("pnpm", "pnpm", False),
)


def _os_release(path: Path = Path("/etc/os-release")) -> str:
    try:
        for line in path.read_text().splitlines():
            if line.startswith("PRETTY_NAME="):
                return line.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    return f"{platform.system()} {platform.release()}"


def _mem_gib(path: Path = Path("/proc/meminfo")) -> float | None:
    try:
        for line in path.read_text().splitlines():
            if line.startswith("MemTotal:"):
                return int(line.split()[1]) / 1024 / 1024
    except (OSError, ValueError, IndexError):
        pass
    return None


def check_os(ctx: Context) -> None:
    a = "os"
    ctx.add(a, "operating system", INFO, PASS, _os_release(), "/etc/os-release")
    ctx.add(a, "kernel / architecture", INFO, PASS,
            f"{platform.release()} / {platform.machine()}", "platform")
    mem = _mem_gib()
    ctx.add(a, "CPU / memory", INFO, PASS,
            f"{os.cpu_count()} CPUs / {mem:.1f} GiB RAM" if mem else f"{os.cpu_count()} CPUs",
            "/proc/meminfo")
    try:
        du = shutil.disk_usage(ctx.s.project)
        free = du.free / du.total
        ctx.add(a, "disk space", INFO, PASS if free >= 0.10 else WARN,
                f"{du.free / 2**30:.0f} GiB free of {du.total / 2**30:.0f} GiB ({free:.0%})",
                f"disk of {ctx.s.project}")
    except OSError as exc:
        ctx.add(a, "disk space", INFO, WARN, type(exc).__name__)
    ctx.add(a, "assessment interpreter", INFO, PASS,
            f"Python {platform.python_version()} ({sys.executable})", "sys")

    for component, name, needed in TOOLS:
        res = ctx.command(name)
        if res.missing:
            ctx.add(a, component, INSTALLED, FAIL if needed else NA,
                    "not installed" + ("" if needed else " (only needed if a project uses it)"),
                    f"{name}: not on PATH")
            continue
        ctx.add(a, component, INSTALLED, PASS, "on PATH", name)
        ctx.add(a, component, WORKING, PASS if res.ok else FAIL,
                res.out.splitlines()[0] if res.out else "no output",
                " ".join(ALLOWED_COMMANDS[name]))

    # Docker client present: is the daemon reachable?
    if not ctx.command("docker").missing:
        res = ctx.command("docker-daemon")
        ctx.add(a, "docker daemon", WORKING, PASS if res.ok else WARN,
                f"server {res.out}" if res.ok else "not reachable (stopped, or no permission)",
                "docker info")
