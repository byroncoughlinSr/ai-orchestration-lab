"""Report model usage to the AI Usage Monitor (ai_usage DB, port 3099).

OpenWork makes the model calls, so no SDK is patched here. Instead the
token counts OpenWork records on each assistant message
(`GET session/{id}/message`: info.tokens, info.cost) are sent as usage
events. Only provider, model, token counts and IDs are sent: never prompts,
replies or keys.

Event mapping (monitor field <- OpenWork message):
  input_tokens        <- tokens.input + tokens.cache.read + tokens.cache.write
                         (the whole prompt, as the monitor expects)
  cached_input_tokens <- tokens.cache.read
  output_tokens       <- tokens.output + tokens.reasoning (thinking included)
  reasoning_tokens    <- tokens.reasoning
  event_uid           <- "openwork:<message id>", so re-reporting a session
                         never double-counts
  meta                <- session/message IDs, run, OpenWork's own cost and
                         cache-write tokens (for reference; the monitor
                         prices calls from its own price table)

Sending never raises: if the monitor is down the events are appended to the
monitor's spool (~/.local/share/ai-usage/spool), which it imports when it
runs again.

Backfill finished runs:  python -m scripts.usage outputs/orchestrator_*/run.json
"""

from __future__ import annotations

import json
import os
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from scripts.gateway import request

PROJECT = "ai-orchestration-lab"
URL = os.environ.get("AI_USAGE_URL", "http://127.0.0.1:3099/api/events")
SPOOL_DIR = Path(os.environ.get(
    "AI_USAGE_SPOOL", os.path.expanduser("~/.local/share/ai-usage/spool")))
DISABLED = os.environ.get("AI_USAGE_DISABLED") == "1"

# OpenWork provider IDs -> monitor provider IDs (anything else: "other").
PROVIDERS = {"google": "google", "anthropic": "anthropic", "groq": "groq",
             "opencode": "opencode", "openai": "openai", "xai": "xai",
             "ollama": "ollama"}


def _n(value: Any) -> int:
    return int(value) if isinstance(value, (int, float)) and not isinstance(
        value, bool) and value > 0 else 0


def usage_events(messages: Any, *, session_id: str, feature: str,
                 run: str | None = None) -> list[dict[str, Any]]:
    """One usage event per assistant message that used tokens."""

    events = []
    for message in messages if isinstance(messages, list) else []:
        info = message.get("info") if isinstance(message, dict) else None
        if not isinstance(info, dict) or info.get("role") != "assistant":
            continue
        tokens = info.get("tokens") if isinstance(info.get("tokens"), dict) else {}
        cache = tokens.get("cache") if isinstance(tokens.get("cache"), dict) else {}
        inp, out, rea = _n(tokens.get("input")), _n(tokens.get("output")), _n(tokens.get("reasoning"))
        c_read, c_write = _n(cache.get("read")), _n(cache.get("write"))
        if not (inp or out or rea or c_read or c_write):
            continue
        msg_id = info.get("id") if isinstance(info.get("id"), str) else None
        if not msg_id:
            continue
        times = info.get("time") if isinstance(info.get("time"), dict) else {}
        stamp = _n(times.get("completed")) or _n(times.get("created"))
        ts = (datetime.fromtimestamp(stamp / 1000, timezone.utc)
              if stamp else datetime.now(timezone.utc))
        provider = info.get("providerID") if isinstance(info.get("providerID"), str) else ""
        model = info.get("modelID") if isinstance(info.get("modelID"), str) else "unknown"
        meta: dict[str, Any] = {"session_id": session_id, "message_id": msg_id,
                                "source": "openwork"}
        if run:
            meta["run"] = run
        if isinstance(info.get("cost"), (int, float)):
            meta["openwork_cost_usd"] = info["cost"]
        if c_write:
            meta["cache_write_tokens"] = c_write
        events.append({
            "event_uid": f"openwork:{msg_id}",
            "ts": ts.isoformat(),
            "project": PROJECT,
            "feature": feature,
            "provider": PROVIDERS.get(provider, "other"),
            "model": model,
            "input_tokens": inp + c_read + c_write,
            "cached_input_tokens": c_read,
            "output_tokens": out + rea,
            "reasoning_tokens": rea,
            "requests": 1,
            "ok": not info.get("error"),
            "meta": meta,
        })
    return events


def _spool(events: list[dict[str, Any]], spool_dir: Path) -> None:
    spool_dir.mkdir(parents=True, exist_ok=True)
    with (spool_dir / f"py-{os.getpid()}.jsonl").open("a", encoding="utf-8") as fh:
        for event in events:
            fh.write(json.dumps(event) + "\n")


def _post(events: list[dict[str, Any]], url: str) -> bool:
    try:
        req = urllib.request.Request(
            url, data=json.dumps(events).encode(), method="POST",
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=3) as resp:
            return 200 <= resp.status < 300
    except Exception:  # noqa: BLE001
        return False


def send_events(events: list[dict[str, Any]], *, url: str = URL,
                spool_dir: Path = SPOOL_DIR,
                post: Callable[[list, str], bool] | None = None) -> str:
    """Send to the monitor, else spool. Returns "sent", "spooled", "none",
    "disabled" or "failed"; never raises."""

    post = post or _post

    if DISABLED:
        return "disabled"
    if not events:
        return "none"
    try:
        if post(events, url):
            return "sent"
        _spool(events, spool_dir)
        return "spooled"
    except Exception:  # noqa: BLE001
        return "failed"


def report_sessions(sessions: dict[str, str], *, run: str | None = None,
                    fetch: Callable[..., Any] | None = None,
                    send: Callable[[list], str] | None = None) -> dict[str, Any]:
    """Read each session's messages (GET, read-only) and report their usage.
    `sessions` maps role -> session ID. Never raises."""

    fetch = fetch or request
    send = send or send_events
    events, errors = [], {}
    for role, session_id in sessions.items():
        try:
            messages = fetch(method="GET", path=f"session/{session_id}/message",
                             timeout=30)
            events += usage_events(messages, session_id=session_id,
                                   feature=f"orchestrator/{role}", run=run)
        except Exception as exc:  # noqa: BLE001
            errors[role] = type(exc).__name__
    summary: dict[str, Any] = {"events": len(events), "status": send(events)}
    if errors:
        summary["read_errors"] = errors
    summary["by_model"] = {}
    for e in events:
        key = f"{e['provider']}/{e['model']}"
        agg = summary["by_model"].setdefault(key, {"input": 0, "output": 0})
        agg["input"] += e["input_tokens"]
        agg["output"] += e["output_tokens"]
    return summary


def main(argv: list[str] | None = None) -> int:
    """Backfill: report the sessions listed in run.json files."""
    paths = argv if argv is not None else sys.argv[1:]
    if not paths:
        print("usage: python -m scripts.usage outputs/orchestrator_*/run.json")
        return 2
    for p in paths:
        run = json.loads(Path(p).read_text())
        summary = report_sessions(run.get("sessions") or {},
                                  run=Path(p).parent.name)
        print(f"{p}: {summary}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
