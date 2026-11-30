"""Settings for the lab: OpenWork address, workspace, model, file paths.

The client token is read from OpenWork's token file at run time.
Never hard-code it here or print it.
"""

from pathlib import Path

# Project directories
PROJECT_ROOT = Path(__file__).resolve().parent.parent
INBOX_DIR = PROJECT_ROOT / "inbox"
SHARED_DIR = PROJECT_ROOT / "shared"
OUTPUTS_DIR = PROJECT_ROOT / "outputs"
LOGS_DIR = PROJECT_ROOT / "logs"

# OpenWork connection
GATEWAY_URL = "http://127.0.0.1:40943"
WORKSPACE_ID = "ws_33e5179fd174"  # lab (/development/ai-orchestration-lab)

# OpenWork authentication
TOKEN_FILE = (
    Path.home()
    / ".config"
    / "com.differentai.openwork.dev"
    / "openwork-server-tokens.json"
)

# Initial model configuration
PROVIDER_ID = "opencode"
MODEL_ID = "iceman-free"  # tested with the older prompt_async route
