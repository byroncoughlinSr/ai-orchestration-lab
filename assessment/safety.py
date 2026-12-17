"""The only ways the assessment touches the outside world.

  SafeHttp    GET requests to an allowlist of OpenWork paths; there is no
              way to send any other method
  run_command a fixed allowlist of read-only commands, no shell, timeout
  scrub       redaction applied to every string that reaches the report
  env_names   variable NAMES from a .env file; values are never kept
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Callable, Iterable

from scripts import gateway
from scripts.sessions import redact_secrets


class SafetyError(Exception):
    """A request or command outside the allowlist was attempted."""


# ------------------------------------------------------------------ redaction

_SECRET_NAME = re.compile(
    r"token|secret|password|passwd|api[_-]?key|apikey|authorization|cookie|"
    r"credential|bearer|private|hash", re.I)


class Scrubber:
    """Redacts known secret values (e.g. the client token, once loaded)
    and anything that looks like a credential."""

    def __init__(self) -> None:
        self._known: set[str] = set()

    def remember(self, secret: str | None) -> None:
        if isinstance(secret, str) and len(secret) >= 6:
            self._known.add(secret)

    def __call__(self, value: Any) -> str:
        text = value if isinstance(value, str) else str(value)
        for secret in self._known:
            text = text.replace(secret, "<redacted>")
        return redact_secrets(text)

    def data(self, value: Any) -> Any:
        """Redact a JSON-like structure: secret-named keys lose their
        values, strings are scrubbed."""
        if isinstance(value, dict):
            return {k: ("<redacted>" if _SECRET_NAME.search(str(k))
                        and not isinstance(v, (dict, list, bool)) and v not in (None, "")
                        else self.data(v)) for k, v in value.items()}
        if isinstance(value, list):
            return [self.data(v) for v in value]
        if isinstance(value, str):
            return self(value)
        return value


# ------------------------------------------------------------------ network

# (scope, pattern). Scope "root" = server-level gateway endpoints,
# "opencode" = /w/<workspace>/opencode/<path>. All GET.
ALLOWED_PATHS: tuple[tuple[str, re.Pattern], ...] = tuple(
    (scope, re.compile(p)) for scope, p in (
        ("root", r"health"),
        ("root", r"whoami"),
        ("root", r"workspaces"),
        ("root", r"workspace/ws_[A-Za-z0-9]+/mcp"),
        ("opencode", r"global/health"),
        ("opencode", r"provider"),
        ("opencode", r"agent"),
        ("opencode", r"config"),
        ("opencode", r"mcp"),
        ("opencode", r"doc"),
        ("opencode", r"permission"),
        ("opencode", r"question"),
        ("opencode", r"session/status"),
        ("opencode", r"session/ses_[A-Za-z0-9]+/children"),
    ))


def is_allowed(scope: str, path: str) -> bool:
    path = path.strip("/")
    return any(s == scope and p.fullmatch(path) for s, p in ALLOWED_PATHS)


class SafeHttp:
    """GET-only access to OpenWork. Every call is checked against
    ALLOWED_PATHS before anything is sent; the method is fixed to GET."""

    def __init__(self, base_url: str, workspace: str | None,
                 token_file: Path, *, timeout: int = 10,
                 send_root: Callable[..., Any] | None = None,
                 send_opencode: Callable[..., Any] | None = None,
                 listen: Callable[..., Any] | None = None) -> None:
        self.base_url = base_url
        self.workspace = workspace
        self.token_file = token_file
        self.timeout = timeout
        self._root = send_root or gateway.request_root
        self._opencode = send_opencode or gateway.request
        self._listen = listen or gateway.listen_events
        self.calls: list[tuple[str, str]] = []

    def get(self, scope: str, path: str) -> Any:
        path = path.strip("/")
        if not is_allowed(scope, path):
            raise SafetyError(f"not on the read-only allowlist: {scope} {path}")
        if scope == "opencode" and not self.workspace:
            raise SafetyError("no workspace selected for an OpenCode request")
        self.calls.append((scope, path))
        if scope == "root":
            return self._root("GET", path, self.timeout, base_url=self.base_url,
                              token_file=self.token_file)
        return self._opencode("GET", path, None, self.timeout,
                              base_url=self.base_url, workspace=self.workspace,
                              token_file=self.token_file)

    def fetch(self, method: str, path: str, *_: Any, **__: Any) -> Any:
        """Adapter for monitor.EventMonitor(fetch=...): GET only."""
        if method.upper() != "GET":
            raise SafetyError(f"{method} is not allowed")
        return self.get("opencode", path)

    def event_frame(self, seconds: int = 5) -> str:
        """Open the event stream read-only, wait for the first frame (the
        server sends one on connect and a heartbeat about every 10 s), then
        close it. Returns the frame's type."""
        if not self.workspace:
            raise SafetyError("no workspace selected")
        self.calls.append(("opencode", "event (stream, read-only)"))
        stream = self._listen("event", seconds, base_url=self.base_url,
                              workspace=self.workspace, token_file=self.token_file)
        try:
            frame = next(iter(stream))
        finally:
            close = getattr(stream, "close", None)
            if close:
                close()
        return str(frame.get("type") or "unknown")


def http_get_json(url: str, timeout: int = 3) -> Any:
    """Unauthenticated GET for local health endpoints (e.g. a usage
    tracker). Only http://127.0.0.1 or localhost URLs are allowed."""
    import json
    import urllib.request
    if not re.match(r"http://(127\.0\.0\.1|localhost)(:\d+)?/", url):
        raise SafetyError(f"only local health URLs are allowed: {url}")
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return json.loads(resp.read() or b"null")


# ------------------------------------------------------------------ commands

# name -> argv template. "{dir}" is replaced by a validated directory.
ALLOWED_COMMANDS: dict[str, tuple[str, ...]] = {
    "python3": ("python3", "--version"),
    "git": ("git", "--version"),
    "docker": ("docker", "--version"),
    "docker-compose": ("docker", "compose", "version", "--short"),
    "docker-daemon": ("docker", "info", "--format", "{{.ServerVersion}}"),
    "node": ("node", "--version"),
    "npm": ("npm", "--version"),
    "pnpm": ("pnpm", "--version"),
    "git-is-repo": ("git", "-C", "{dir}", "rev-parse", "--is-inside-work-tree"),
    "git-branch": ("git", "-C", "{dir}", "rev-parse", "--abbrev-ref", "HEAD"),
    "git-dirty": ("git", "-C", "{dir}", "status", "--porcelain"),
    "git-remote": ("git", "-C", "{dir}", "remote"),
    "git-commits": ("git", "-C", "{dir}", "rev-list", "--count", "HEAD"),
    "git-last": ("git", "-C", "{dir}", "log", "-1", "--format=%cs"),
    "git-tracked": ("git", "-C", "{dir}", "ls-files"),
}


class CommandResult:
    def __init__(self, ok: bool, out: str, missing: bool = False) -> None:
        self.ok, self.out, self.missing = ok, out, missing


def run_command(name: str, directory: Path | None = None, *,
                timeout: int = 10,
                runner: Callable[..., Any] = subprocess.run,
                which: Callable[[str], str | None] = shutil.which) -> CommandResult:
    """Run an allowlisted command. Never uses a shell; output is returned
    raw for the caller to parse and must be scrubbed before reporting."""
    if name not in ALLOWED_COMMANDS:
        raise SafetyError(f"command not on the allowlist: {name}")
    argv = list(ALLOWED_COMMANDS[name])
    if "{dir}" in argv:
        if directory is None or not Path(directory).is_dir():
            raise SafetyError("a valid directory is required")
        argv = [str(directory) if a == "{dir}" else a for a in argv]
    if which(argv[0]) is None:
        return CommandResult(False, "", missing=True)
    try:
        proc = runner(argv, capture_output=True, text=True, timeout=timeout,
                      shell=False, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as exc:
        return CommandResult(False, type(exc).__name__)
    out = (proc.stdout or "").strip() or (proc.stderr or "").strip()
    return CommandResult(proc.returncode == 0, out)


# ------------------------------------------------------------------ files

_ENV_LINE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=")


def env_names(path: Path) -> list[str]:
    """Variable names defined in a .env-style file. Each line is matched
    for its name only; the value is never stored."""
    names = []
    try:
        with path.open(encoding="utf-8", errors="replace") as fh:
            for line in fh:
                m = _ENV_LINE.match(line)
                if m:
                    names.append(m.group(1))
    except OSError:
        return []
    return sorted(set(names))


def json_keys(path: Path) -> list[str] | None:
    """Top-level keys of a JSON file (e.g. provider names in a credential
    store); values are discarded immediately."""
    import json
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    keys = sorted(data) if isinstance(data, dict) else None
    del data
    return keys


def mode_of(path: Path) -> int | None:
    try:
        return path.stat().st_mode & 0o777
    except OSError:
        return None


def first_existing(paths: Iterable[Path]) -> Path | None:
    for p in paths:
        if p.exists():
            return p
    return None
