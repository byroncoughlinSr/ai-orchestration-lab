"""Reusable OpenWork event monitor.

Watches the older `/event` stream (the standard monitoring endpoint; the v2
`/api/event` stream drops whenever an agent run starts) and keeps track of:

* permission requests  (permission.asked / permission.replied)
* agent questions      (question.asked / question.replied / question.rejected)
* sessions, including subagent sessions (session.created with parentID)
* session status       (session.status / session.idle / session.error)
* tool calls           (message.part.updated with part type "tool")

Privacy: only IDs, type names, statuses, tool names and reply values are
ever output. Tool inputs and outputs, message text, permission patterns and
metadata, question text and error messages are never read into a record.

Read-only: the monitor never replies to permissions or questions, never
sends prompts and never prints the client token.

Observed behavior this module accounts for:

* `permission.replied` carries only sessionID, requestID and reply, not
  the permission type; the type is filled in from the earlier
  `permission.asked` when we saw it, else reported as "unknown".
* Rejecting one request can make OpenWork reject the session's other
  pending requests; each still arrives as its own `permission.replied`.
* Subagents run in child sessions; their events arrive on the same stream.
  When following a root session, children are discovered from
  `session.created` events and, after a reconnect, from
  `GET session/{id}/children`.

Usage:
    python -m scripts.monitor                       # whole workspace
    python -m scripts.monitor --session ses_...     # one session + subagents
    python -m scripts.monitor --verbose             # also tool/status chatter
"""

from __future__ import annotations

import argparse
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Iterator

from scripts.gateway import GatewayError, StreamClosed, listen_events, request

STANDARD_PATH = "event"

# A connection must stay up this long before the backoff resets. Heartbeats
# alone do not count, so a stream that keeps closing keeps backing off.
STABLE_SECONDS = 60
MAX_DELAY_SECONDS = 30
MAX_CHILD_DEPTH = 5

# Records worth showing by default; everything else is shown with --verbose.
IMPORTANT_KINDS = {
    "permission_asked", "permission_replied",
    "question_asked", "question_replied", "question_rejected",
    "session_created", "session_idle", "session_error",
}


# ---------------------------------------------------------------- records

def _str(value: Any, limit: int = 80) -> str | None:
    """A short plain string, or None. Never returns non-string data."""

    if isinstance(value, str) and value:
        return value[:limit]
    return None


@dataclass
class Record:
    """A privacy-safe summary of one event."""

    kind: str
    event_type: str
    session_id: str | None = None
    request_id: str | None = None
    permission: str | None = None      # permission type, e.g. external_directory
    reply: str | None = None           # once / always / reject
    parent_id: str | None = None       # for session_created
    status: str | None = None          # session status or tool status
    tool: str | None = None            # tool name
    call_id: str | None = None         # tool call ID
    agent: str | None = None
    error: str | None = None           # error *name* only
    count: int | None = None           # e.g. number of questions

    def describe(self) -> str:
        parts = [self.kind]
        for label, value in (
            ("request", self.request_id), ("type", self.permission),
            ("reply", self.reply), ("session", self.session_id),
            ("parent", self.parent_id), ("agent", self.agent),
            ("tool", self.tool), ("call", self.call_id),
            ("status", self.status), ("error", self.error),
            ("questions", self.count),
        ):
            if value is not None:
                parts.append(f"{label}={value}")
        return " ".join(parts)


def normalize(event: dict) -> Record | None:
    """Turn a raw stream event into a Record. Returns None for events that
    carry nothing worth tracking (heartbeats, text deltas, ...)."""

    etype = event.get("type")
    data = event.get("data")
    if not isinstance(etype, str):
        return None
    if not isinstance(data, dict):
        data = {}
    session = _str(data.get("sessionID"))

    if etype in ("permission.asked", "permission.v2.asked"):
        tool = data.get("tool") if isinstance(data.get("tool"), dict) else {}
        return Record(
            "permission_asked", etype, session_id=session,
            request_id=_str(data.get("id")),
            permission=_str(data.get("permission")) or _str(data.get("action")),
            call_id=_str(tool.get("callID")),
        )

    if etype in ("permission.replied", "permission.v2.replied"):
        return Record(
            "permission_replied", etype, session_id=session,
            request_id=_str(data.get("requestID")) or _str(data.get("id")),
            reply=_str(data.get("reply")),
        )

    if etype == "question.asked":
        questions = data.get("questions")
        return Record(
            "question_asked", etype, session_id=session,
            request_id=_str(data.get("id")),
            count=len(questions) if isinstance(questions, list) else None,
        )

    if etype in ("question.replied", "question.rejected"):
        return Record(
            etype.replace(".", "_"), etype, session_id=session,
            request_id=_str(data.get("requestID")) or _str(data.get("id")),
        )

    if etype == "session.created":
        info = data.get("info") if isinstance(data.get("info"), dict) else {}
        return Record(
            "session_created", etype,
            session_id=_str(info.get("id")) or session,
            parent_id=_str(info.get("parentID")),
            agent=_str(info.get("agent")),
        )

    if etype == "session.status":
        status = data.get("status")
        return Record(
            "session_status", etype, session_id=session,
            status=_str(status.get("type")) if isinstance(status, dict) else None,
        )

    if etype == "session.idle":
        return Record("session_idle", etype, session_id=session)

    if etype == "session.error":
        error = data.get("error")
        return Record(
            "session_error", etype, session_id=session,
            error=_str(error.get("name")) if isinstance(error, dict) else None,
        )

    if etype == "message.part.updated":
        part = data.get("part")
        if isinstance(part, dict) and part.get("type") == "tool":
            state = part.get("state") if isinstance(part.get("state"), dict) else {}
            return Record(
                "tool", etype,
                session_id=_str(part.get("sessionID")) or session,
                tool=_str(part.get("tool")),
                call_id=_str(part.get("callID")),
                status=_str(state.get("status")),
            )
        return None

    return None


# ------------------------------------------------------------------ state

@dataclass
class MonitorState:
    """What the monitor currently knows.

    With `root` set, only that session and its descendants are tracked;
    with `root` None, every session in the workspace is tracked.
    """

    root: str | None = None
    parents: dict[str, str | None] = field(default_factory=dict)
    pending_permissions: dict[str, dict[str, str | None]] = field(default_factory=dict)
    pending_questions: dict[str, str | None] = field(default_factory=dict)
    permission_types: dict[str, str | None] = field(default_factory=dict)
    statuses: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.root:
            self.parents.setdefault(self.root, None)

    def tracks(self, session_id: str | None) -> bool:
        if self.root is None:
            return True
        return session_id is not None and session_id in self.parents

    def add_session(self, session_id: str, parent_id: str | None) -> bool:
        """Register a session if it belongs to the tracked tree."""

        if session_id in self.parents:
            return False
        if self.root is None or (parent_id is not None and self.tracks(parent_id)):
            self.parents[session_id] = parent_id
            return True
        return False

    def apply(self, rec: Record) -> bool:
        """Update state from a record. Returns True if the record belongs to
        the tracked sessions (and so should be reported)."""

        if rec.kind == "session_created":
            if rec.session_id:
                self.add_session(rec.session_id, rec.parent_id)
            return self.tracks(rec.session_id)

        if not self.tracks(rec.session_id):
            return False

        if rec.kind == "permission_asked" and rec.request_id:
            self.pending_permissions[rec.request_id] = {
                "type": rec.permission, "session": rec.session_id,
            }
            self.permission_types[rec.request_id] = rec.permission

        elif rec.kind == "permission_replied" and rec.request_id:
            # The reply event has no permission type: fill it in from the
            # earlier ask if we saw it.
            rec.permission = self.permission_types.get(rec.request_id) or "unknown"
            self.pending_permissions.pop(rec.request_id, None)

        elif rec.kind == "question_asked" and rec.request_id:
            self.pending_questions[rec.request_id] = rec.session_id

        elif rec.kind in ("question_replied", "question_rejected") and rec.request_id:
            self.pending_questions.pop(rec.request_id, None)

        elif rec.kind == "session_status" and rec.session_id and rec.status:
            self.statuses[rec.session_id] = rec.status

        elif rec.kind == "session_idle" and rec.session_id:
            self.statuses[rec.session_id] = "idle"

        return True


# ----------------------------------------------------------------- monitor

Fetch = Callable[..., Any]


class EventMonitor:
    """Tracks permissions, questions and sessions from `/event`.

    `on_record(record)` is called for every tracked record, so callers (an
    orchestrator, a UI) can react to e.g. permission_asked. The monitor
    itself never replies to anything.
    """

    def __init__(
        self,
        root_session: str | None = None,
        *,
        log: Callable[[str], None] = print,
        fetch: Fetch = request,
        on_record: Callable[[Record], None] | None = None,
        verbose: bool = False,
    ) -> None:
        if root_session is not None and (
            not isinstance(root_session, str) or not root_session.strip()
        ):
            raise ValueError("Session ID cannot be empty.")
        self.state = MonitorState(root=root_session)
        self.log = log
        self.fetch = fetch
        self.on_record = on_record
        self.verbose = verbose

    # -- events

    def handle_event(self, event: dict) -> Record | None:
        rec = normalize(event)
        if rec is None or not self.state.apply(rec):
            return None
        if self.verbose or rec.kind in IMPORTANT_KINDS:
            self.log(rec.describe())
        if self.on_record is not None:
            # A failing callback must not stop the monitor. Only the error
            # type is logged: the message could contain content.
            try:
                self.on_record(rec)
            except Exception as exc:  # noqa: BLE001
                self.log(f"Callback error ({type(exc).__name__}) on "
                         f"{rec.kind}; monitoring continues.")
        return rec

    # -- resync (read-only)

    def _discover_children(self, session_id: str, depth: int = 0) -> None:
        if depth >= MAX_CHILD_DEPTH:
            return
        children = self.fetch("GET", f"session/{session_id}/children")
        if not isinstance(children, list):
            return
        for child in children:
            if not isinstance(child, dict):
                continue
            child_id = _str(child.get("id"))
            if child_id and self.state.add_session(child_id, session_id):
                self.log(f"Resync: found subagent session {child_id} "
                         f"(parent {session_id})")
            if child_id:
                self._discover_children(child_id, depth + 1)

    def resync(self) -> None:
        """Reconcile state with the server after (re)connecting.

        Reports permission requests and questions that appeared or were
        resolved while disconnected. GET requests only; failures are
        logged, never raised.
        """

        state = self.state

        if state.root:
            try:
                self._discover_children(state.root)
            except GatewayError as exc:
                self.log(f"Resync: subagent lookup failed: {exc}")

        try:
            listed = self.fetch("GET", "permission")
            if not isinstance(listed, list):
                raise GatewayError("unexpected permission list response")
            current = {}
            for item in listed:
                if not isinstance(item, dict):
                    continue
                rid, sid = _str(item.get("id")), _str(item.get("sessionID"))
                if rid and state.tracks(sid):
                    current[rid] = {
                        "type": _str(item.get("permission")) or _str(item.get("action")),
                        "session": sid,
                    }
            for rid, info in current.items():
                if rid not in state.pending_permissions:
                    self.log(f"Resync: pending permission request={rid} "
                             f"type={info['type']} session={info['session']}")
                state.permission_types.setdefault(rid, info["type"])
            for rid in set(state.pending_permissions) - set(current):
                self.log(f"Resync: permission request={rid} was resolved "
                         f"while disconnected")
            state.pending_permissions = current
        except GatewayError as exc:
            self.log(f"Resync: permission check failed: {exc}")

        try:
            listed = self.fetch("GET", "question")
            if not isinstance(listed, list):
                raise GatewayError("unexpected question list response")
            current_q = {}
            for item in listed:
                if not isinstance(item, dict):
                    continue
                qid, sid = _str(item.get("id")), _str(item.get("sessionID"))
                if qid and state.tracks(sid):
                    current_q[qid] = sid
            for qid, sid in current_q.items():
                if qid not in state.pending_questions:
                    self.log(f"Resync: pending question request={qid} session={sid}")
            for qid in set(state.pending_questions) - set(current_q):
                self.log(f"Resync: question request={qid} was resolved "
                         f"while disconnected")
            state.pending_questions = current_q
        except GatewayError as exc:
            self.log(f"Resync: question check failed: {exc}")

        try:
            listed = self.fetch("GET", "session/status")
            busy = {}
            if isinstance(listed, dict):
                for sid, info in listed.items():
                    kind = info.get("type") if isinstance(info, dict) else None
                    if state.tracks(sid) and isinstance(kind, str):
                        busy[sid] = kind
            # Sessions missing from the status map are idle.
            for sid in list(state.statuses):
                if sid not in busy:
                    state.statuses[sid] = "idle"
            state.statuses.update(busy)
            summary = ", ".join(f"{s}={k}" for s, k in sorted(busy.items()))
            self.log(f"Resync: session status: {summary or 'all idle'}")
        except GatewayError as exc:
            self.log(f"Resync: status check failed: {exc}")

        self.log(f"Resync: {len(state.pending_permissions)} pending "
                 f"permission(s), {len(state.pending_questions)} pending "
                 f"question(s)")


# ----------------------------------------------------- reconnecting loop

def backoff_delay(failures: int) -> int:
    """2, 4, 8, 16, 30, 30, ... seconds for failures 1, 2, 3, ..."""

    return min(MAX_DELAY_SECONDS, 2 ** min(max(failures, 1), 5))


def make_logger(path: str, now: Callable[[], datetime] = datetime.now):
    """Logger that stamps every line with the time and the endpoint."""

    def prefix() -> str:
        return f"[{now().strftime('%Y-%m-%d %H:%M:%S')}] [{path}] "

    def log(message: str) -> None:
        print(f"{prefix()}{message}", flush=True)

    log.prefix = prefix
    return log


def run_listener(
    path: str = STANDARD_PATH,
    timeout: int = 600,
    *,
    listen: Callable[..., Iterator[dict]] = listen_events,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
    resync_fn: Callable[[Callable[[str], None]], None] = lambda log: None,
    log: Callable[[str], None] | None = None,
    on_event: Callable[[dict, str], None] = lambda event, prefix: None,
    stop: threading.Event | None = None,
) -> None:
    """Listen forever, reconnecting with backoff. Returns on Ctrl+C, or
    once `stop` is set (checked after each event, including heartbeats,
    and before each reconnect).

    `resync_fn(log)` runs once per connection, on its first event.
    """

    def stopping() -> bool:
        return stop is not None and stop.is_set()

    log = log or make_logger(path)
    prefix = getattr(log, "prefix", lambda: "")
    failures = 0
    attempt = 0

    try:
        while not stopping():
            attempt += 1
            log(f"Connecting (attempt {attempt}, "
                f"consecutive failures {failures})...")
            connected_at = None

            try:
                for event in listen(path=path, timeout=timeout):
                    if connected_at is None:
                        connected_at = clock()
                        log("Connected.")
                        resync_fn(log)
                    on_event(event, prefix())
                    if stopping():
                        break
            except StreamClosed:
                log("Disconnected: server closed the stream.")
            except GatewayError as exc:  # messages never include the token
                log(f"Disconnected: {exc}")

            if stopping():
                break

            if connected_at is not None:
                uptime = clock() - connected_at
                if uptime >= STABLE_SECONDS:
                    log(f"Connection was stable for {uptime:.0f}s; "
                        f"backoff reset.")
                    failures = 0
                else:
                    log(f"Connection lasted {uptime:.0f}s "
                        f"(< {STABLE_SECONDS}s); backoff continues.")

            failures += 1
            delay = backoff_delay(failures)
            log(f"Reconnecting in {delay}s...")
            sleep(delay)

    except KeyboardInterrupt:
        pass
    log("Event listener stopped.")


def run_monitor(monitor: EventMonitor, path: str = STANDARD_PATH,
                timeout: int = 600, **loop_kwargs: Any) -> None:
    """Run `monitor` on the reconnecting listener."""

    run_listener(
        path, timeout,
        log=monitor.log,
        resync_fn=lambda _log: monitor.resync(),
        on_event=lambda event, _prefix: monitor.handle_event(event),
        **loop_kwargs,
    )


class BackgroundMonitor:
    """Runs an EventMonitor on a daemon thread, for use by an orchestrator.

        with BackgroundMonitor(EventMonitor(on_record=...)) as bg:
            bg.wait_connected(timeout=15)   # before sending any prompt
            ...

    Stopping takes effect at the next event; `/event` sends a heartbeat
    about every 10 s, so `stop()` normally returns within ~15 s.
    """

    def __init__(self, monitor: EventMonitor, path: str = STANDARD_PATH,
                 timeout: int = 600, **loop_kwargs: Any) -> None:
        self.monitor = monitor
        self.path = path
        self.timeout = timeout
        self.loop_kwargs = loop_kwargs
        self.stop_event = threading.Event()
        self.connected = threading.Event()
        self.thread: threading.Thread | None = None

    def _resync(self, _log: Callable[[str], None]) -> None:
        try:
            self.monitor.resync()
        finally:
            self.connected.set()

    def _run(self) -> None:
        kwargs = {"sleep": self.stop_event.wait, **self.loop_kwargs}
        run_listener(
            self.path, self.timeout,
            log=self.monitor.log,
            resync_fn=self._resync,
            on_event=lambda event, _prefix: self.monitor.handle_event(event),
            stop=self.stop_event,
            **kwargs,
        )

    def start(self) -> "BackgroundMonitor":
        if self.thread is not None:
            raise RuntimeError("Monitor already started.")
        self.thread = threading.Thread(
            target=self._run, name="openwork-monitor", daemon=True,
        )
        self.thread.start()
        return self

    def wait_connected(self, timeout: float = 15) -> bool:
        """True once the first connection is up and resynced."""
        return self.connected.wait(timeout)

    def stop(self, timeout: float = 20) -> bool:
        """Ask the loop to stop; True if the thread ended within timeout."""
        self.stop_event.set()
        if self.thread is None:
            return True
        self.thread.join(timeout)
        return not self.thread.is_alive()

    @property
    def running(self) -> bool:
        return self.thread is not None and self.thread.is_alive()

    def __enter__(self) -> "BackgroundMonitor":
        return self.start()

    def __exit__(self, *exc: Any) -> None:
        self.stop()


def main() -> None:
    parser = argparse.ArgumentParser(description="OpenWork event monitor (read-only).")
    parser.add_argument("--session", default=None,
                        help="Follow this session and its subagents "
                             "(default: whole workspace).")
    parser.add_argument("--verbose", action="store_true",
                        help="Also show tool calls and status changes.")
    parser.add_argument("--timeout", type=int, default=600,
                        help="Socket read timeout in seconds (default: 600).")
    args = parser.parse_args()

    log = make_logger(STANDARD_PATH)
    monitor = EventMonitor(args.session, log=log, verbose=args.verbose)
    scope = f"session {args.session} + subagents" if args.session else "whole workspace"
    log(f"Monitoring OpenWork events ({scope}). Read-only. Press Ctrl+C to stop.")
    run_monitor(monitor, STANDARD_PATH, args.timeout)


if __name__ == "__main__":
    main()
