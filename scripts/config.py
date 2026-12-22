"""Settings for the lab: OpenWork address, workspace, model, file paths.

OpenWork settings are found automatically, so the project runs on any
machine without edits:

- config folder: the OpenWork desktop app's folder (release build first,
  then the dev build), or OPENWORK_CONFIG_DIR
- gateway URL: the port OpenWork records in openwork-server-state.json,
  or OPENWORK_URL
- token file: openwork-server-tokens.json in the config folder, or
  OPENWORK_TOKEN_FILE
- workspace: OPENWORK_WORKSPACE, or else looked up from the server by this
  project's folder the first time a request needs it
  (scripts.gateway.lab_workspace)

This module only reads local files; it never contacts OpenWork. The client
token is read from the token file at run time by scripts.gateway. Never
hard-code it here or print it.
"""

import json
import os
import sys
from pathlib import Path

# Project directories
PROJECT_ROOT = Path(__file__).resolve().parent.parent
INBOX_DIR = PROJECT_ROOT / "inbox"
SHARED_DIR = PROJECT_ROOT / "shared"
OUTPUTS_DIR = PROJECT_ROOT / "outputs"
LOGS_DIR = PROJECT_ROOT / "logs"

# OpenWork desktop app folders: release build first, then the dev build.
OPENWORK_APP_FOLDERS = ("com.differentai.openwork", "com.differentai.openwork.dev")
TOKEN_FILE_NAME = "openwork-server-tokens.json"
STATE_FILE_NAME = "openwork-server-state.json"


def openwork_config_candidates(home: Path | None = None) -> list[Path]:
    """Where the OpenWork desktop app may keep its settings on this OS.
    Linux uses ~/.config; macOS and Windows locations follow the usual
    desktop-app conventions (not yet tested on those systems)."""

    home = home or Path.home()
    bases = [home / ".config"]
    if sys.platform == "darwin":
        bases.insert(0, home / "Library" / "Application Support")
    elif os.name == "nt" and os.environ.get("APPDATA"):
        bases.insert(0, Path(os.environ["APPDATA"]))
    return [base / app for base in bases for app in OPENWORK_APP_FOLDERS]


def find_openwork_config_dir(home: Path | None = None) -> Path | None:
    """OpenWork's config folder: OPENWORK_CONFIG_DIR, else the first
    candidate that holds a token file, else the first that exists."""

    if os.environ.get("OPENWORK_CONFIG_DIR"):
        return Path(os.environ["OPENWORK_CONFIG_DIR"]).expanduser()
    existing = [p for p in openwork_config_candidates(home) if p.is_dir()]
    with_token = [p for p in existing if (p / TOKEN_FILE_NAME).is_file()]
    return (with_token or existing or [None])[0]


def gateway_url_from_state(config_dir: Path | None) -> str | None:
    """The gateway URL from the port OpenWork records in its state file
    (preferredPort, else the first workspace port), or None."""

    if config_dir is None:
        return None
    try:
        state = json.loads((config_dir / STATE_FILE_NAME).read_text())
        ports = [p for p in (state.get("workspacePorts") or {}).values()
                 if isinstance(p, int)]
        if isinstance(state.get("preferredPort"), int):
            ports.insert(0, state["preferredPort"])
    except (OSError, ValueError, AttributeError):
        return None
    return f"http://127.0.0.1:{ports[0]}" if ports else None


# OpenWork connection (None when not found: scripts.gateway then raises a
# GatewayError that says what to set).
OPENWORK_CONFIG_DIR = find_openwork_config_dir()
GATEWAY_URL = os.environ.get("OPENWORK_URL") or gateway_url_from_state(OPENWORK_CONFIG_DIR)
WORKSPACE_ID = os.environ.get("OPENWORK_WORKSPACE") or None

# OpenWork authentication
TOKEN_FILE = (
    Path(os.environ["OPENWORK_TOKEN_FILE"]).expanduser()
    if os.environ.get("OPENWORK_TOKEN_FILE")
    else OPENWORK_CONFIG_DIR / TOKEN_FILE_NAME if OPENWORK_CONFIG_DIR
    else None
)

# Initial model configuration
PROVIDER_ID = "opencode"
MODEL_ID = "iceman-free"  # tested with the older prompt_async route
