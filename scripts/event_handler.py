"""Classify and summarize events from the OpenWork event stream
(gateway.listen_events). Permission events are flagged for the caller.
"""

PERMISSION_EVENT_TYPES = {
    # v2 names
    "permission.v2.asked",
    "permission.v2.replied",
    # older names, expected on the older /event stream
    "permission.asked",
    "permission.replied",
}


def classify_event(event: dict) -> str:
    """Classify an incoming OpenWork event."""

    event_type = event.get("type")

    if event_type in PERMISSION_EVENT_TYPES:
        return "permission"

    return "other"


def summarize_permission_payload(data) -> str:
    """ID, type and session only; patterns, resources and metadata are
    never shown."""

    if not isinstance(data, dict):
        return "<non-object payload withheld>"

    request_id = data.get("requestID") or data.get("id") or "?"
    # permission.replied does not include the type.
    kind = data.get("permission") or data.get("action") or "unknown"
    reply = data.get("reply")
    summary = (
        f"request_id={request_id} type={kind} "
        f"session={data.get('sessionID', '?')}"
    )
    if reply is not None:
        summary += f" reply={reply}"
    return summary


def handle_event(event: dict, prefix: str = "") -> None:
    """Display incoming event details.

    `prefix` (e.g. "[2026-11-29 10:00:00] [event] ") is put in front of
    every printed line so concurrent listeners can be told apart.
    Permission payloads are reduced to ID, type and session.
    """

    category = classify_event(event)

    print(f"{prefix}Event type: {event.get('type')}")
    print(f"{prefix}Category: {category}")
    print(f"{prefix}Event ID: {event.get('id')}")

    if category == "permission":
        print(f"{prefix}Permission: "
              f"{summarize_permission_payload(event.get('data'))}")
    else:
        print(f"{prefix}Payload:")
        print(f"{prefix}{event.get('data')}")

    print(f"{prefix}" + "-" * 50)
