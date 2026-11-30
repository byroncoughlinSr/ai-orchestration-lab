"""Reconnecting OpenWork event listener.

Listens to one event stream and reconnects with exponential backoff when it
closes or fails. Every line is stamped with the time and the endpoint, so
two listeners in separate terminals can be compared:

    python -m scripts.test_events                    # older /event (default)
    python -m scripts.test_events --path api/event   # v2 stream

After each (re)connect it resynchronizes once, read-only: the lab session's
pending older-route permission requests (ID and type only) and its status.
It never replies to permissions, never sends prompts, and never prints the
client token. Ctrl+C stops it cleanly, including during a backoff wait.

This contacts the live server. Run with: python -m scripts.test_events

For ongoing monitoring use scripts.monitor, which also tracks
questions, subagent sessions and reply types.
"""

import argparse
from typing import Callable

from scripts.event_handler import handle_event
from scripts.gateway import GatewayError, request
from scripts.sessions import get_older_pending_permissions, summarize_permissions
# The reconnect loop lives in scripts.monitor; re-exported here.
from scripts.monitor import (  # noqa: F401
    MAX_DELAY_SECONDS, STABLE_SECONDS, backoff_delay, make_logger, run_listener,
)

LAB_SESSION_ID = "ses_dec9a9b59ffejcEz9GcjnVfv16"

PATHS = ("event", "api/event")


def resync(log: Callable[[str], None], session_id: str = LAB_SESSION_ID) -> None:
    """Read-only state snapshot after (re)connecting. Never replies."""

    try:
        pending = get_older_pending_permissions(session_id)
        log(f"Resync: pending permissions (older route): "
            f"{summarize_permissions(pending)}")
    except (GatewayError, RuntimeError, ValueError) as exc:
        log(f"Resync: permission check failed: {exc}")

    try:
        status = request("GET", "session/status")
        state = status.get(session_id) if isinstance(status, dict) else None
        label = state.get("type") if isinstance(state, dict) else "idle"
        log(f"Resync: session status: {label}")
    except GatewayError as exc:
        log(f"Resync: status check failed: {exc}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Reconnecting OpenWork event listener.")
    parser.add_argument("--path", choices=PATHS, default="event",
                        help="Event stream to listen to (default: event).")
    parser.add_argument("--timeout", type=int, default=600,
                        help="Socket read timeout in seconds (default: 600).")
    parser.add_argument("--session", default=LAB_SESSION_ID,
                        help="Session watched by the resync check "
                             f"(default: {LAB_SESSION_ID}).")
    args = parser.parse_args()

    log = make_logger(args.path)
    log(f"Listening for OpenWork events (resync session {args.session}). "
        f"Press Ctrl+C to stop.")
    run_listener(args.path, args.timeout, log=log,
                 resync_fn=lambda lg: resync(lg, args.session),
                 on_event=handle_event)


if __name__ == "__main__":
    main()
