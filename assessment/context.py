"""Settings, OpenWork discovery and cached read-only requests."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from assessment.model import Report
from assessment.safety import SafeHttp, SafetyError, Scrubber, first_existing
from scripts.config import GATEWAY_URL
from scripts.gateway import GatewayError

HOME = Path.home()


@dataclass
class Settings:
    project: Path
    areas: tuple[str, ...]
    openwork_url: str | None = None      # None: discover
    workspace: str | None = None         # None or "auto": match the project path
    token_file: Path | None = None       # None: discover
    check_events: bool = False
    require_models: tuple[str, ...] = ()  # "provider/model" the project needs
    usage_url: str | None = "http://127.0.0.1:3099/api/health"
    home: Path = HOME


def openwork_config_dirs(home: Path = HOME) -> list[Path]:
    """OpenWork desktop config folders (release and dev builds)."""
    return sorted(p for p in (home / ".config").glob("com.differentai.openwork*")
                  if p.is_dir())


def discover_url(config_dir: Path | None, explicit: str | None) -> tuple[str, str]:
    """Gateway URL and how it was found."""
    if explicit:
        return explicit, "command line"
    if os.environ.get("OPENWORK_URL"):
        return os.environ["OPENWORK_URL"], "OPENWORK_URL"
    if config_dir:
        try:
            state = json.loads((config_dir / "openwork-server-state.json").read_text())
            ports = [p for p in (state.get("workspacePorts") or {}).values()
                     if isinstance(p, int)]
            if state.get("preferredPort"):
                ports.insert(0, state["preferredPort"])
            if ports:
                return f"http://127.0.0.1:{ports[0]}", "openwork-server-state.json"
        except (OSError, ValueError, AttributeError):
            pass
    return GATEWAY_URL, "lab default (scripts/config.py)"


def credential_stores(config_dir: Path | None, home: Path = HOME) -> list[Path]:
    """OpenCode credential files (auth.json): OpenWork's managed engine and
    a standalone OpenCode install."""
    found = []
    if config_dir:
        found += sorted(config_dir.glob("*/xdg/data/opencode/auth.json"))
    standalone = home / ".local/share/opencode/auth.json"
    if standalone.exists():
        found.append(standalone)
    return found


class Context:
    """Shared state for one assessment run."""

    def __init__(self, settings: Settings, report: Report, *,
                 http_factory: Callable[..., SafeHttp] = SafeHttp,
                 command: Callable[..., Any] | None = None) -> None:
        from assessment.safety import run_command
        self.s = settings
        self.report = report
        self.scrub = Scrubber()
        self.command = command or run_command
        self.config_dir = first_existing(openwork_config_dirs(settings.home))
        self.token_file = settings.token_file or (
            self.config_dir / "openwork-server-tokens.json" if self.config_dir else None)
        self.base_url, self.url_source = discover_url(self.config_dir, settings.openwork_url)
        self.http = http_factory(self.base_url, None, self.token_file or Path("/nonexistent"))
        self._cache: dict[tuple[str, str], tuple[bool, Any]] = {}
        self.gateway_up = False
        self.workspaces: list[dict[str, Any]] = []
        self._remember_token()

    def _remember_token(self) -> None:
        """Teach the scrubber every token in the token file, without ever
        reporting them."""
        if not self.token_file:
            return
        try:
            creds = json.loads(self.token_file.read_text()).get("credentials", {})
            for value in creds.values():
                self.scrub.remember(value if isinstance(value, str) else None)
        except (OSError, ValueError, AttributeError):
            pass

    def add(self, area: str, component: str, level: str, status: str,
            detail: str = "", evidence: str = "") -> None:
        self.report.add(area, self.scrub(component), level, status,
                        self.scrub(detail), self.scrub(evidence))

    def set_workspace(self, workspace_id: str) -> None:
        self.http.workspace = workspace_id
        self._cache = {k: v for k, v in self._cache.items() if k[0] == "root"}

    def get(self, scope: str, path: str) -> tuple[bool, Any]:
        """(ok, data) or (False, short error text). Cached; never raises."""
        key = (scope, path)
        if key not in self._cache:
            try:
                self._cache[key] = (True, self.http.get(scope, path))
            except GatewayError as exc:
                self._cache[key] = (False, self.scrub(str(exc)))
            except SafetyError as exc:
                self._cache[key] = (False, f"blocked by safety check: {exc}")
            except Exception as exc:  # noqa: BLE001
                self._cache[key] = (False, type(exc).__name__)
        return self._cache[key]
