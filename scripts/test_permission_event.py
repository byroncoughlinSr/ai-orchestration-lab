"""Controlled permission-event test (older prompt_async route).

Sends one harmless prompt (read /etc/hostname with the read tool, which is
outside the workspace) to the lab test session through the
older OpenCode route, `POST session/{id}/prompt_async`, with the agent and
model set explicitly (plan / opencode iceman-free), then polls for pending
permission requests on both routes (v2 `api/session/{id}/permission` and the
older `permission`, filtered locally to this session). It never replies to a
permission request: any request is left pending for inspection.

By default this is a dry run: it builds the request and prints a preview
(method, URL path, body) without contacting OpenWork. The client token is
never printed. Pass --send to submit the prompt for real; run
`python -m scripts.test_events` in another terminal first so the listener
captures the events.

Preview: python -m scripts.test_permission_event
Send:    python -m scripts.test_permission_event --send
"""

import argparse
import json
import time
from typing import Any

from scripts.config import WORKSPACE_ID
from scripts.gateway import request
from scripts.sessions import build_prompt_body as sessions_build_prompt_body
from scripts.sessions import (
    get_older_pending_permissions,
    get_pending_permissions,
    summarize_permissions,
)

SESSION_ID = "ses_dec9a9b59ffejcEz9GcjnVfv16"

AGENT = "openwork"  # the workspace default agent (was "plan")
PROVIDER_ID = "opencode"
MODEL_ID = "iceman-free"

# Reading a file outside the workspace should match the plan agent's
# external_directory -> ask rule and raise a permission request.
PROMPT_TEXT = (
    "Use the read tool to read exactly this file: /etc/hostname.\n"
    "\n"
    "Do not use Bash or any other tool.\n"
    "Do not read any other files.\n"
    "Do not modify anything."
)

POLL_SECONDS = 5
POLL_COUNT = 12


def build_prompt_body() -> dict[str, Any]:
    """Build the older-route prompt_async body. Does not contact OpenWork."""

    return sessions_build_prompt_body(
        PROMPT_TEXT, agent=AGENT, provider_id=PROVIDER_ID, model_id=MODEL_ID,
    )


def prompt_path(session_id: str) -> str:
    return f"session/{session_id}/prompt_async"


def print_preview(session_id: str, body: dict[str, Any]) -> None:
    """Print the request that would be sent. No token, no network."""

    print("Request preview (not sent):")
    print("  Method:    POST")
    workspace = WORKSPACE_ID or "<lab workspace, looked up when sent>"
    print(f"  Workspace: {workspace}")
    print(f"  Path:      /w/{workspace}/opencode/{prompt_path(session_id)}")
    print("  Auth:      Bearer <redacted>")
    print("  Body:")
    print(json.dumps(body, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--send",
        action="store_true",
        help="Submit the prompt for real (default: preview only).",
    )
    parser.add_argument(
        "--session",
        default=SESSION_ID,
        help=f"Session ID to prompt (default: {SESSION_ID}).",
    )
    parser.add_argument(
        "--agent",
        choices=("openwork", "plan"),
        default=AGENT,
        help=f"Agent to run the prompt (default: {AGENT}).",
    )
    args = parser.parse_args()

    session_id = args.session
    body = build_prompt_body()
    body["agent"] = args.agent

    print("Session ID:", session_id)
    print_preview(session_id, body)

    if not args.send:
        print("\nDry run: nothing was sent. Use --send to submit.")
        return

    result = request(
        method="POST",
        path=prompt_path(session_id),
        body=body,
        timeout=30,
    )
    print("\nPrompt submission result:", result)

    # Read-only checks. No permission replies are ever sent.
    for i in range(POLL_COUNT):
        time.sleep(POLL_SECONDS)
        v2_permissions = get_pending_permissions(session_id)
        older_permissions = get_older_pending_permissions(session_id)
        print(
            f"[{(i + 1) * POLL_SECONDS:>3}s] "
            f"v2: {summarize_permissions(v2_permissions)} | "
            f"older: {summarize_permissions(older_permissions)}"
        )
        if v2_permissions or older_permissions:
            break


if __name__ == "__main__":
    main()
