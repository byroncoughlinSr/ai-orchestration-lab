"""Test package. Runs before any test module is imported.

Guard: scripts.usage reads these at import time. Point it at an address
nothing listens on and a throwaway spool folder, so no test can ever send
events to the real AI Usage Monitor or write to its real spool, even if a
mock is missing.
"""

import os
import tempfile

os.environ["AI_USAGE_URL"] = "http://127.0.0.1:9/ai-usage-tests-must-not-send"
os.environ["AI_USAGE_SPOOL"] = tempfile.mkdtemp(prefix="ai-usage-test-spool-")
os.environ.pop("AI_USAGE_DISABLED", None)
