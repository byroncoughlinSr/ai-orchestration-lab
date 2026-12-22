"""Test package. Runs before any test module is imported.

Guard: scripts.usage reads these at import time. Point it at an address
nothing listens on and a throwaway spool folder, so no test can ever send
events to the real AI Usage Monitor or write to its real spool, even if a
mock is missing.

Guard: scripts.config discovers OpenWork's settings from local files at
import time. Point it at a throwaway config folder (a state file with a port
nothing listens on, and no token file) and a fixed workspace ID, so no test
can read the real token, use the real gateway address, or look up the real
workspace.
"""

import json
import os
import tempfile
from pathlib import Path

os.environ["AI_USAGE_URL"] = "http://127.0.0.1:9/ai-usage-tests-must-not-send"
os.environ["AI_USAGE_SPOOL"] = tempfile.mkdtemp(prefix="ai-usage-test-spool-")
os.environ.pop("AI_USAGE_DISABLED", None)

_openwork = Path(tempfile.mkdtemp(prefix="openwork-test-config-"))
(_openwork / "openwork-server-state.json").write_text(
    json.dumps({"workspacePorts": {"/tests": 9}, "preferredPort": None}))
os.environ["OPENWORK_CONFIG_DIR"] = str(_openwork)
os.environ["OPENWORK_WORKSPACE"] = "ws_tests"
for _name in ("OPENWORK_URL", "OPENWORK_TOKEN_FILE"):
    os.environ.pop(_name, None)
