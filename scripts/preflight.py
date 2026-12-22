"""Pre-run check: is this machine ready for a live orchestrator run?

Checks, in order, everything a live run needs and says how to fix what is
missing: Python, the OpenWork desktop app and its token file, the gateway,
the token, this project's workspace, the provider and model of each role
(from scripts/agents.py), and the optional AI Usage Monitor.

Read-only: GET requests only (/health, /whoami, /workspaces, provider list,
usage-monitor health). It creates no sessions, sends no prompts, changes no
configuration and never prints the token. A provider key is only proven by a
real model call, which this check never makes.

Usage: python -m scripts.preflight      (exit 0 ready, 1 not ready)
"""

from __future__ import annotations

import argparse
import os
import stat
import sys
import urllib.request
from dataclasses import dataclass
from typing import Any

from scripts import config, gateway, usage
from scripts.agents import CRITIC, RESEARCHER, AgentSpec

PASS, WARN, FAIL, SKIP = "PASS", "WARN", "FAIL", "SKIP"
MIN_PYTHON = (3, 14)


@dataclass
class Item:
    status: str
    name: str
    detail: str = ""
    fix: str = ""


def check_python(version: Any = None) -> Item:
    v = version or sys.version_info
    found = f"{v[0]}.{v[1]}.{v[2]}"
    if tuple(v[:2]) >= MIN_PYTHON:
        return Item(PASS, "Python", found)
    return Item(WARN, "Python", f"{found}; the project is developed and tested on 3.14",
                "Install Python 3.14 and run the commands with it (python3.14 -m ...).")


def check_openwork_files() -> list[Item]:
    """OpenWork's config folder, token file and its permissions (local files)."""
    folder, token = config.OPENWORK_CONFIG_DIR, config.TOKEN_FILE
    items = []
    if folder and folder.is_dir():
        items.append(Item(PASS, "OpenWork installed", str(folder)))
    else:
        items.append(Item(FAIL, "OpenWork installed", "no OpenWork config folder found",
                          "Install the OpenWork desktop app and start it once. If it keeps "
                          "its settings somewhere else, set OPENWORK_CONFIG_DIR."))
    if token and token.is_file():
        items.append(Item(PASS, "Token file", str(token)))
        mode = stat.S_IMODE(token.stat().st_mode)
        if mode & 0o077:
            items.append(Item(FAIL, "Token file private", f"mode {mode:o}: other users can read it",
                              f"chmod 600 {token}"))
        else:
            items.append(Item(PASS, "Token file private", f"mode {mode:o}"))
    else:
        items.append(Item(FAIL, "Token file", f"not found ({token or 'no config folder'})",
                          "Start the OpenWork desktop app once so it creates "
                          "openwork-server-tokens.json, or set OPENWORK_TOKEN_FILE."))
    return items


def check_gateway() -> list[Item]:
    """OpenWork running and the token accepted (GET /health, GET /whoami)."""
    if not config.GATEWAY_URL:
        return [Item(FAIL, "OpenWork running", "gateway address not found",
                     "Start the OpenWork desktop app (it records its port in "
                     "openwork-server-state.json), or set OPENWORK_URL.")]
    try:
        health = gateway.request_root("GET", "health", timeout=5)
    except gateway.GatewayError as exc:
        return [Item(FAIL, "OpenWork running", f"{config.GATEWAY_URL}: {exc}",
                     "Start the OpenWork desktop app and wait until it has loaded, "
                     "then run this check again.")]
    if not (isinstance(health, dict) and health.get("ok")):
        return [Item(FAIL, "OpenWork running", f"{config.GATEWAY_URL}: health check not ok",
                     "Restart the OpenWork desktop app.")]
    items = [Item(PASS, "OpenWork running",
                  f"{config.GATEWAY_URL}, server {health.get('version', '?')}")]
    try:
        who = gateway.request_root("GET", "whoami", timeout=5)
        ok = isinstance(who, dict) and who.get("ok")
    except gateway.GatewayError as exc:
        ok, who = False, str(exc)
    items.append(Item(PASS, "Token accepted") if ok else
                 Item(FAIL, "Token accepted", f"rejected: {who if isinstance(who, str) else 'not ok'}",
                      "Restart the OpenWork desktop app so it writes a fresh token file."))
    return items


def check_workspace() -> tuple[Item, str | None]:
    try:
        workspace = gateway.lab_workspace()
    except gateway.GatewayError as exc:
        return Item(FAIL, "Project workspace", str(exc),
                    f"In OpenWork, add the folder {config.PROJECT_ROOT} as a workspace "
                    "(it must be this exact folder), then run this check again."), None
    return Item(PASS, "Project workspace", workspace), workspace


def check_models(workspace: str, roles: tuple[AgentSpec, ...] = (RESEARCHER, CRITIC)) -> list[Item]:
    """Each role's provider is connected in OpenWork and offers its model."""
    try:
        prov = gateway.request("GET", "provider", workspace=workspace)
    except gateway.GatewayError as exc:
        return [Item(FAIL, "Providers", f"could not list providers: {exc}",
                     "Check that OpenWork is running, then run this check again.")]
    prov = prov if isinstance(prov, dict) else {}
    connected = set(prov.get("connected") or [])
    catalog = {p.get("id"): p for p in prov.get("all") or [] if isinstance(p, dict)}
    items = []
    for role in roles:
        name = f"{role.name.capitalize()} model"
        models = (catalog.get(role.provider_id) or {}).get("models") or {}
        if role.provider_id not in connected:
            items.append(Item(
                FAIL, name, f"{role.model_label}: provider {role.provider_id} not connected",
                f"In OpenWork, add an API key for the {role.provider_id} provider. The key "
                "is stored by OpenWork, not in this project."))
        elif role.model_id not in models:
            items.append(Item(
                FAIL, name, f"{role.model_label}: {role.provider_id} does not offer this model",
                f"Choose a model {role.provider_id} offers and set it in scripts/agents.py."))
        else:
            items.append(Item(PASS, name, f"{role.model_label} (key not tested until a live run)"))
    return items


def check_usage_monitor(timeout: float = 3) -> Item:
    name = "AI Usage Monitor (optional)"
    if os.environ.get("AI_USAGE_DISABLED"):
        return Item(SKIP, name, "AI_USAGE_DISABLED is set")
    url = usage.URL.rsplit("/api/", 1)[0] + "/api/health"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            if 200 <= response.status < 300:
                return Item(PASS, name, url)
    except (OSError, ValueError):
        pass
    return Item(WARN, name, f"not reachable at {url}; usage is saved to its spool instead",
                "Optional: start the AI Usage Monitor if you track token usage.")


def run_checks() -> list[Item]:
    items = [check_python()]
    files = check_openwork_files()
    items += files
    if any(i.status == FAIL and i.name in ("OpenWork installed", "Token file") for i in files):
        return items + [Item(SKIP, "OpenWork checks", "need the OpenWork app and token file")] \
            + [check_usage_monitor()]
    net = check_gateway()
    items += net
    if any(i.status == FAIL for i in net):
        return items + [Item(SKIP, "Workspace and models", "need OpenWork running")] \
            + [check_usage_monitor()]
    ws_item, workspace = check_workspace()
    items.append(ws_item)
    if workspace:
        items += check_models(workspace)
    else:
        items.append(Item(SKIP, "Role models", "need the project workspace"))
    items.append(check_usage_monitor())
    return items


def render(items: list[Item]) -> str:
    width = max(len(i.name) for i in items)
    lines = [f"Pre-run check for {config.PROJECT_ROOT}", ""]
    for i in items:
        lines.append(f"  {i.status:<4}  {i.name:<{width}}  {i.detail}".rstrip())
        if i.fix and i.status in (FAIL, WARN):
            lines.append(f"        {'':<{width}}  Fix: {i.fix}")
    failed = sum(i.status == FAIL for i in items)
    lines.append("")
    lines.append("Result: READY for a live run." if not failed else
                 f"Result: NOT READY, {failed} problem(s) to fix (see Fix lines above).")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(
        prog="python -m scripts.preflight",
        description="Read-only check that this machine is ready for a live run.",
    ).parse_args(argv)
    items = run_checks()
    print(render(items))
    return 1 if any(i.status == FAIL for i in items) else 0


if __name__ == "__main__":
    sys.exit(main())
