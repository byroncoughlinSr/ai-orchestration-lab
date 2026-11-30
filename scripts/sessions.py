"""OpenCode session operations: create (read-only rules), prompt, wait,
read messages, stream events, and reply to permission requests
("once" or "reject" only, never "always").
"""

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from scripts.config import (
    PROJECT_ROOT,
    PROVIDER_ID,
    MODEL_ID,
)
from scripts.gateway import request


def build_session_payload(
    agent: str = "plan",
    provider_id: str = PROVIDER_ID,
    model_id: str = MODEL_ID,
    directory: Path = PROJECT_ROOT,
) -> dict[str, Any]:
    """
    Build an OpenCode v2 session creation request.

    This function does not contact OpenWork.
    """

    if not agent.strip():
        raise ValueError("Agent name cannot be empty.")

    if not provider_id.strip() or not model_id.strip():
        raise ValueError("Provider and model IDs are required.")

    directory = directory.resolve()

    if not directory.is_dir():
        raise ValueError(
            f"Session directory does not exist: {directory}"
        )

    return {
        "agent": agent,
        "model": {
            "id": model_id,
            "providerID": provider_id,
        },
        "location": {
            "directory": str(directory),
        },
    }


def create_session(
    agent: str = "plan",
    provider_id: str = PROVIDER_ID,
    model_id: str = MODEL_ID,
    directory: Path = PROJECT_ROOT,
) -> dict[str, Any]:
    """
    Create an OpenCode v2 session.

    This makes a real API request.

    Note: prompts sent through the v2 routes are recorded but never run
    the agent. Use create_agent_session() / send_prompt() instead.
    """

    payload = build_session_payload(
        agent=agent,
        provider_id=provider_id,
        model_id=model_id,
        directory=directory,
    )

    result = request(
        method="POST",
        path="api/session",
        body=payload,
        timeout=30,
    )

    if not isinstance(result, dict):
        raise RuntimeError(
            "Session creation returned an unexpected response."
        )

    session_data = result.get("data")

    if not isinstance(session_data, dict):
        raise RuntimeError(
            "Session creation response is missing session data."
        )

    session_id = session_data.get("id")

    if not isinstance(session_id, str) or not session_id:
        raise RuntimeError(
            "Session creation response is missing a valid session ID."
        )

    return session_data


def submit_prompt(
    session_id: str,
    text: str,
    delivery: str = "queue",
    resume: bool = True,
) -> dict[str, Any]:
    """
    Submit a prompt to an existing OpenCode v2 session.

    Warning: the v2 prompt route records the prompt but never runs the
    agent (verified live). Use send_prompt() instead.
    """

    if not isinstance(session_id, str) or not session_id.strip():
        raise ValueError("Session ID cannot be empty.")

    if not text.strip():
        raise ValueError("Prompt text cannot be empty.")

    if delivery not in ("queue", "steer"):
        raise ValueError(
            "Delivery must be 'queue' or 'steer'."
        )

    result = request(
        method="POST",
        path=f"api/session/{session_id}/prompt",
        body={
            "prompt": {
                "text": text,
            },
            "delivery": delivery,
            "resume": resume,
        },
        timeout=30,
    )

    if not isinstance(result, dict):
        raise RuntimeError(
            "Prompt submission returned an unexpected response."
        )

    prompt_data = result.get("data")

    if not isinstance(prompt_data, dict):
        raise RuntimeError(
            "Prompt submission response is missing data."
        )

    return prompt_data


def get_pending_permissions(
    session_id: str,
) -> list[dict[str, Any]]:
    """
    Retrieve pending permission requests for a session.
    """

    if not isinstance(session_id, str) or not session_id.strip():
        raise ValueError("Session ID cannot be empty.")

    result = request(
        method="GET",
        path=f"api/session/{session_id}/permission",
        timeout=15,
    )

    if not isinstance(result, dict):
        raise RuntimeError(
            "Permission query returned an unexpected response."
        )

    permissions = result.get("data")

    if not isinstance(permissions, list):
        raise RuntimeError(
            "Permission response is missing a valid data list."
        )

    return permissions


def reply_to_permission(
    session_id: str,
    request_id: str,
    reply: str,
    message: str | None = None,
) -> None:
    """
    Respond to a pending permission request.

    Only 'once' and 'reject' are allowed.
    Persistent 'always' approval is prohibited.
    """

    if not isinstance(session_id, str) or not session_id.strip():
        raise ValueError("Session ID cannot be empty.")

    if not request_id.strip():
        raise ValueError("Permission request ID cannot be empty.")

    if reply not in ("once", "reject"):
        raise ValueError(
            "Permission reply must be 'once' or 'reject'."
        )

    body: dict[str, Any] = {
        "reply": reply,
    }

    if message is not None:
        body["message"] = message

    result = request(
        method="POST",
        path=(
            f"api/session/{session_id}/permission/"
            f"{request_id}/reply"
        ),
        body=body,
        timeout=15,
    )

    if result is not None:
        raise RuntimeError(
            "Permission reply returned an unexpected response."
        )


# --- Older OpenCode route ---------------------------------------------------
# Sessions run through `POST session/{id}/prompt_async` raise permission
# requests that only the older routes can see; the v2 routes above do not.


def get_older_pending_permissions(
    session_id: str,
) -> list[dict[str, Any]]:
    """
    Retrieve a session's pending permission requests (older route).

    `GET permission` lists pending requests for every session and has no
    session filter, so the result is filtered locally on `sessionID`.
    Read-only.
    """

    if not isinstance(session_id, str) or not session_id.strip():
        raise ValueError("Session ID cannot be empty.")

    result = request(
        method="GET",
        path="permission",
        timeout=15,
    )

    if not isinstance(result, list):
        raise RuntimeError(
            "Older permission list returned an unexpected response."
        )

    return [
        permission
        for permission in result
        if isinstance(permission, dict)
        and permission.get("sessionID") == session_id
    ]


def reply_to_older_permission(
    request_id: str,
    reply: str,
    message: str | None = None,
) -> None:
    """
    Respond to a pending permission request (older route).

    Only 'once' and 'reject' are allowed. Persistent 'always' approval is
    prohibited and is refused before any request is made. Nothing is
    printed; permission metadata is never read or exposed.
    """

    if not isinstance(request_id, str) or not request_id.strip():
        raise ValueError("Permission request ID cannot be empty.")

    if not request_id.startswith("per"):
        raise ValueError(
            "Permission request ID must start with 'per'."
        )

    if reply not in ("once", "reject"):
        raise ValueError(
            "Permission reply must be 'once' or 'reject'."
        )

    body: dict[str, Any] = {
        "reply": reply,
    }

    if message is not None:
        body["message"] = message

    result = request(
        method="POST",
        path=f"permission/{request_id}/reply",
        body=body,
        timeout=15,
    )

    if result is not True:
        raise RuntimeError(
            "Older permission reply returned an unexpected response."
        )


def summarize_permissions(permissions: list[dict[str, Any]]) -> str:
    """
    Show only whether requests exist, with each one's ID and type.

    The type field differs by route: the older PermissionRequest uses
    `permission`, the v2 PermissionV2Request uses `action`. Arbitrary
    permission payloads (patterns, resources, commands, paths, metadata)
    are never included.
    """

    if not permissions:
        return "none"

    summaries = [
        f"id={p.get('id', '?')} "
        f"type={p.get('permission') or p.get('action') or '?'}"
        for p in permissions
    ]
    return f"{len(permissions)} -> " + "; ".join(summaries)


# --- Agent sessions (older routes; these actually run the agent) ------------

PERMISSION_ACTIONS = ("allow", "deny", "ask")


def _require_id(value: Any, prefix: str, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} cannot be empty.")
    if not value.startswith(prefix):
        raise ValueError(f"{label} must start with '{prefix}'.")
    return value


def _require_text(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} cannot be empty.")
    return value


def validate_permission_rules(
    rules: Iterable[dict[str, str]],
) -> list[dict[str, str]]:
    """Check a session permission ruleset; return it as a list of plain
    dicts. Each rule is {permission, pattern, action}; the server applies
    the last matching rule. At least one rule is required."""

    checked = []
    for rule in rules:
        if not isinstance(rule, dict) or set(rule) != {
            "permission", "pattern", "action"
        }:
            raise ValueError(
                "Each permission rule needs exactly permission, pattern "
                "and action."
            )
        if rule["action"] not in PERMISSION_ACTIONS:
            raise ValueError(
                "Permission action must be 'allow', 'deny' or 'ask'."
            )
        for key in ("permission", "pattern"):
            _require_text(rule[key], f"Permission rule {key}")
        checked.append(dict(rule))
    if not checked:
        raise ValueError("At least one permission rule is required.")
    return checked


def build_agent_session_body(
    title: str,
    *,
    agent: str,
    provider_id: str,
    model_id: str,
    permission_rules: Iterable[dict[str, str]],
) -> dict[str, Any]:
    """Body for `POST session`. Does not contact OpenWork."""

    return {
        "title": _require_text(title, "Session title"),
        "agent": _require_text(agent, "Agent name"),
        # Session create uses {id, providerID}; the prompt body uses
        # {providerID, modelID}. The server rejects the other spelling (400).
        "model": {
            "id": _require_text(model_id, "Model ID"),
            "providerID": _require_text(provider_id, "Provider ID"),
        },
        "permission": validate_permission_rules(permission_rules),
    }


def create_agent_session(
    title: str,
    *,
    agent: str,
    provider_id: str = PROVIDER_ID,
    model_id: str = MODEL_ID,
    permission_rules: Iterable[dict[str, str]],
) -> str:
    """Create a session on the older route, with its own permission rules.
    Returns the new session ID. Makes a real API request."""

    body = build_agent_session_body(
        title, agent=agent, provider_id=provider_id, model_id=model_id,
        permission_rules=permission_rules,
    )
    result = request(method="POST", path="session", body=body, timeout=30)
    session_id = result.get("id") if isinstance(result, dict) else None
    if not isinstance(session_id, str) or not session_id.startswith("ses"):
        raise RuntimeError(
            "Session creation returned an unexpected response."
        )
    return session_id


def build_prompt_body(
    text: str,
    *,
    agent: str,
    provider_id: str = PROVIDER_ID,
    model_id: str = MODEL_ID,
) -> dict[str, Any]:
    """Body for `POST session/{id}/prompt_async`. Agent and model are
    always explicit: without `agent` the server uses its default and saves
    it on the session. Does not contact OpenWork."""

    return {
        "agent": _require_text(agent, "Agent name"),
        "model": {
            "providerID": _require_text(provider_id, "Provider ID"),
            "modelID": _require_text(model_id, "Model ID"),
        },
        "parts": [{"type": "text", "text": _require_text(text, "Prompt text")}],
    }


def send_prompt(
    session_id: str,
    text: str,
    *,
    agent: str,
    provider_id: str = PROVIDER_ID,
    model_id: str = MODEL_ID,
) -> None:
    """Start the agent on a prompt (`prompt_async`, returns immediately;
    watch the event monitor for completion). Makes a real API request."""

    _require_id(session_id, "ses", "Session ID")
    body = build_prompt_body(
        text, agent=agent, provider_id=provider_id, model_id=model_id,
    )
    request(
        method="POST",
        path=f"session/{session_id}/prompt_async",
        body=body,
        timeout=30,
    )


@dataclass(frozen=True)
class AgentResponse:
    """The final assistant message of a session."""

    message_id: str
    text: str
    finish: str | None      # e.g. "stop"; None if unfinished
    error: str | None       # error name only, e.g. "MessageAbortedError"
    agent: str | None
    model_id: str | None

    @property
    def ok(self) -> bool:
        return self.error is None and self.finish == "stop" and bool(self.text.strip())


def parse_final_response(messages: Any) -> AgentResponse:
    """Pick the last assistant message out of `GET session/{id}/message`
    and join its text parts. Tool parts, reasoning and synthetic text are
    ignored. Does not contact OpenWork."""

    if not isinstance(messages, list):
        raise RuntimeError("Message list returned an unexpected response.")

    for message in reversed(messages):
        info = message.get("info") if isinstance(message, dict) else None
        if not isinstance(info, dict) or info.get("role") != "assistant":
            continue
        parts = message.get("parts")
        texts = [
            part["text"]
            for part in (parts if isinstance(parts, list) else [])
            if isinstance(part, dict)
            and part.get("type") == "text"
            and not part.get("synthetic")
            and isinstance(part.get("text"), str)
        ]
        error = info.get("error")
        error_name = error.get("name") if isinstance(error, dict) else None
        finish = info.get("finish")
        return AgentResponse(
            message_id=str(info.get("id", "")),
            text="\n\n".join(t.strip() for t in texts if t.strip()),
            finish=finish if isinstance(finish, str) else None,
            error=error_name if isinstance(error_name, str) else (
                "UnknownError" if error else None
            ),
            agent=info.get("agent") if isinstance(info.get("agent"), str) else None,
            model_id=info.get("modelID") if isinstance(info.get("modelID"), str) else None,
        )

    raise RuntimeError("The session has no assistant response yet.")


def get_final_response(session_id: str) -> AgentResponse:
    """Read the session's last assistant message. Read-only."""

    _require_id(session_id, "ses", "Session ID")
    messages = request(
        method="GET", path=f"session/{session_id}/message", timeout=30,
    )
    return parse_final_response(messages)


def abort_session(session_id: str) -> None:
    """Stop a running session (ends the agent's current turn)."""

    _require_id(session_id, "ses", "Session ID")
    result = request(
        method="POST", path=f"session/{session_id}/abort", timeout=15,
    )
    if result is not True:
        raise RuntimeError("Session abort returned an unexpected response.")


# ------------------------------------------------------ status diagnostics

_SECRET_PATTERNS = (
    re.compile(r"Bearer\s+\S+", re.I),
    re.compile(r"\b(gsk_|xai-|sk-(?:ant-)?|AIza)[A-Za-z0-9_\-]{8,}"),
    re.compile(r"\b(api[_-]?key|key|token|secret|password|authorization)"
               r"(\s*[=:]\s*)\S+", re.I),
    re.compile(r"\b[A-Za-z0-9_\-]{32,}\b"),   # any long opaque token
)
STATUS_TEXT_LIMIT = 300


def redact_secrets(text: str) -> str:
    """Replace anything that looks like a credential with <redacted>."""

    text = _SECRET_PATTERNS[0].sub("Bearer <redacted>", text)
    text = _SECRET_PATTERNS[1].sub("<redacted>", text)
    text = _SECRET_PATTERNS[2].sub(lambda m: f"{m.group(1)}{m.group(2)}<redacted>", text)
    return _SECRET_PATTERNS[3].sub("<redacted>", text)


def _clean_text(value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    return redact_secrets(value.strip())[:STATUS_TEXT_LIMIT]


def summarize_status(status: Any) -> dict[str, Any] | None:
    """The diagnostic fields of one SessionStatus entry, redacted.

    Shape (OpenCode SDK SessionStatus): {type: idle|busy} or
    {type: "retry", attempt, message, next, action?{reason, provider,
    title, message, label, link}}. Only these known fields are kept."""

    if not isinstance(status, dict) or not isinstance(status.get("type"), str):
        return None
    summary: dict[str, Any] = {"type": status["type"]}
    for key in ("attempt", "next"):
        if isinstance(status.get(key), (int, float)) and not isinstance(status.get(key), bool):
            summary[key] = status[key]
    message = _clean_text(status.get("message"))
    if message:
        summary["message"] = message
    action = status.get("action")
    if isinstance(action, dict):
        kept = {k: _clean_text(action.get(k))
                for k in ("reason", "provider", "title", "message")}
        kept = {k: v for k, v in kept.items() if v}
        if kept:
            summary["action"] = kept
    return summary


def get_session_status(session_id: str) -> dict[str, Any] | None:
    """Read-only: this session's entry from `GET session/status`, summarized
    and redacted. None if the session is not listed (it is idle)."""

    _require_id(session_id, "ses", "Session ID")
    statuses = request(method="GET", path="session/status", timeout=15)
    if not isinstance(statuses, dict):
        raise RuntimeError("Session status returned an unexpected response.")
    return summarize_status(statuses.get(session_id))
