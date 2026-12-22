"""Researcher -> Critic orchestration through OpenWork.

Python only talks to the OpenWork gateway. OpenWork/OpenCode runs the
agents, calls the model provider and emits `/event`, which one background
monitor observes for the whole run.

Sequence:
  1. start one monitor (whole workspace) and wait until it is connected,
     so no early event of either session can be missed
  2. Researcher: create session, send the prompt once, wait for the turn,
     read, validate and save the report
  3. build the handoff (full report between markers), then wait the
     handoff delay (default 60 s) so the provider's per-minute limit can
     reset. The monitor keeps running and the wait ends early on a
     permission request, question or error in the Researcher session.
  4. Critic: create session, send the prompt once, wait, read, validate
     and save the review
  5. stop the monitor (always, also on failure or exception)
  6. report each session's token usage to the AI Usage Monitor
     (scripts.usage; read-only GET of the messages, never raises)

Safeguards:
  - permission request or question in one of our sessions: the run pauses
    (stops) and reports the request ID and type. It never replies, so the
    request stays pending in OpenWork for a human.
  - session error: the run fails. No prompt is ever sent twice.
  - provider retry status or timeout: the run fails and the still-running
    session is aborted so it does not keep running unattended. On a retry
    the provider's reason is first read (GET session/status, read-only,
    redacted) and recorded in run.json and the log.

Preview (no network):  python -m scripts.orchestrator
Live run:              python -m scripts.orchestrator --live
Topic from a file:     --topic-file PATH (a document the first agent works on;
                       its text is sent to the model provider)
Handoff delay:         --handoff-delay SECONDS, or ORCHESTRATOR_HANDOFF_DELAY
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Protocol

from scripts import gateway, sessions, usage
from scripts.agents import CRITIC, RESEARCHER, AgentSpec, critique_task, research_task
from scripts.config import LOGS_DIR, OUTPUTS_DIR
from scripts.monitor import BackgroundMonitor, EventMonitor, MonitorState, Record

DEFAULT_TOPIC = ("The advantages, disadvantages, and future implications of "
                 "artificial intelligence in education")
TURN_TIMEOUT_SECONDS = 300
CONNECT_TIMEOUT_SECONDS = 20
MIN_OUTPUT_CHARS = 200
HANDOFF_DELAY_SECONDS = 60
HANDOFF_DELAY_ENV = "ORCHESTRATOR_HANDOFF_DELAY"
MAX_TOPIC_FILE_CHARS = 50_000   # keeps one run within free-tier limits

COMPLETED, PAUSED, FAILED = "completed", "paused", "failed"
EXIT_CODES = {COMPLETED: 0, FAILED: 1, PAUSED: 2}


# ------------------------------------------------------------ interfaces

class SessionApi(Protocol):
    """The OpenWork operations the orchestrator uses (scripts.sessions)."""

    def create_agent_session(self, title: str, *, agent: str, provider_id: str,
                             model_id: str, permission_rules: Any) -> str: ...
    def send_prompt(self, session_id: str, text: str, *, agent: str,
                    provider_id: str, model_id: str) -> None: ...
    def get_final_response(self, session_id: str) -> sessions.AgentResponse: ...
    def get_session_status(self, session_id: str) -> dict[str, Any] | None: ...
    def abort_session(self, session_id: str) -> None: ...


class Monitor(Protocol):
    """What the orchestrator needs from BackgroundMonitor."""

    monitor: Any  # has .state: MonitorState

    def start(self) -> Any: ...
    def wait_connected(self, timeout: float = ...) -> bool: ...
    def stop(self, timeout: float = ...) -> bool: ...


MonitorFactory = Callable[[Callable[[Record], None], Callable[[str], None]], Monitor]


def default_monitor_factory(on_record, log) -> BackgroundMonitor:
    # root_session=None: every session in the workspace is tracked, so the
    # two unrelated (non parent/child) sessions are both seen, including
    # events that arrive before their IDs are known. The orchestrator
    # filters to its own sessions.
    return BackgroundMonitor(EventMonitor(None, log=log, on_record=on_record))


# ---------------------------------------------------------------- result

@dataclass
class RunResult:
    status: str = FAILED
    stage: str = "setup"                 # setup / researcher / critic / done
    reason: str = ""
    sessions: dict[str, str] = field(default_factory=dict)  # role -> session ID
    pending: dict[str, str | None] | None = None  # kind, id, type, session
    aborted: list[str] = field(default_factory=list)
    # role -> provider status read before an abort (redacted), or the
    # reason it could not be read
    diagnostics: dict[str, dict[str, Any]] = field(default_factory=dict)
    handoff_delay_seconds: float = 0
    usage: dict[str, Any] = field(default_factory=dict)  # AI Usage Monitor report
    outputs: dict[str, str] = field(default_factory=dict)   # name -> path
    monitor_stopped: bool = False

    @property
    def exit_code(self) -> int:
        return EXIT_CODES[self.status]


class RunStop(Exception):
    """Ends the run with a given status (paused or failed)."""

    def __init__(self, status: str, reason: str,
                 pending: dict[str, str | None] | None = None,
                 cause: str | None = None) -> None:
        super().__init__(reason)
        self.status, self.reason, self.pending = status, reason, pending
        self.cause = cause    # "retry" / "timeout" / "error" / ...


def validate_output(spec: AgentSpec, response: sessions.AgentResponse) -> str:
    """The response text if it is a usable output of this role; raises
    RunStop(FAILED) otherwise."""

    if response.error:
        raise RunStop(FAILED, f"{spec.name} response error {response.error}")
    if response.finish != "stop":
        raise RunStop(FAILED, f"{spec.name} response unfinished "
                              f"(finish={response.finish})")
    text = response.text.strip()
    if len(text) < MIN_OUTPUT_CHARS:
        raise RunStop(FAILED, f"{spec.name} output too short ({len(text)} chars)")
    lower = text.lower()
    missing = [s for s in spec.required_sections if s.lower() not in lower]
    if missing:
        raise RunStop(FAILED, f"{spec.name} output missing sections: "
                              f"{', '.join(missing)}")
    return text


def validate_delay(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("Handoff delay must be a number of seconds.")
    if not 0 <= value <= 3600:
        raise ValueError("Handoff delay must be between 0 and 3600 seconds.")
    return float(value)


def delay_from_env(environ: dict[str, str] = os.environ) -> float:
    """The handoff delay from ORCHESTRATOR_HANDOFF_DELAY, else the default."""
    raw = environ.get(HANDOFF_DELAY_ENV)
    if raw is None or not raw.strip():
        return HANDOFF_DELAY_SECONDS
    try:
        return validate_delay(float(raw))
    except ValueError:
        raise ValueError(f"{HANDOFF_DELAY_ENV} must be a number of seconds "
                         f"between 0 and 3600.") from None


# ----------------------------------------------------------- orchestrator

class Orchestrator:

    def __init__(
        self,
        topic: str = DEFAULT_TOPIC,
        *,
        api: SessionApi = sessions,
        monitor_factory: MonitorFactory = default_monitor_factory,
        output_dir: Path | None = None,
        log: Callable[[str], None] = print,
        turn_timeout: float = TURN_TIMEOUT_SECONDS,
        connect_timeout: float = CONNECT_TIMEOUT_SECONDS,
        clock: Callable[[], float] = time.monotonic,
        researcher: AgentSpec = RESEARCHER,
        critic: AgentSpec = CRITIC,
        handoff_delay: float = HANDOFF_DELAY_SECONDS,
        usage_reporter: Callable[..., dict[str, Any]] | None = usage.report_sessions,
    ) -> None:
        if not isinstance(topic, str) or not topic.strip():
            raise ValueError("Topic cannot be empty.")
        self.topic = topic.strip()
        self.api = api
        self.monitor_factory = monitor_factory
        self.output_dir = output_dir or (
            OUTPUTS_DIR / f"orchestrator_{datetime.now():%Y%m%d_%H%M%S}")
        self.log = log
        self.turn_timeout = turn_timeout
        self.connect_timeout = connect_timeout
        self.clock = clock
        self.researcher, self.critic = researcher, critic
        self.handoff_delay = validate_delay(handoff_delay)
        self.usage_reporter = usage_reporter

        self._cond = threading.Condition()
        self._records: list[Record] = []
        self._parents: dict[str, str | None] = {}   # from session_created
        self._ours: set[str] = set()                # our root sessions
        self.monitor: Monitor | None = None

    # -- monitor callback (runs on the monitor thread)

    def on_record(self, rec: Record) -> None:
        with self._cond:
            if rec.kind == "session_created" and rec.session_id:
                self._parents.setdefault(rec.session_id, rec.parent_id)
            self._records.append(rec)
            self._cond.notify_all()

    def _belongs(self, session_id: str | None, root: str) -> bool:
        """session_id is `root` or one of its subagent descendants."""
        seen = set()
        while session_id and session_id not in seen:
            if session_id == root:
                return True
            seen.add(session_id)
            session_id = self._parents.get(session_id)
        return False

    def _state(self) -> MonitorState | None:
        mon = getattr(self.monitor, "monitor", None)
        return getattr(mon, "state", None)

    # -- watching one session

    def _pending_in_state(self, role: str, session_id: str) -> None:
        """Requests found by a resync after a reconnect do not come through
        on_record: check the monitor's state as well."""
        state = self._state()
        if state is None:
            return
        for rid, info in list(state.pending_permissions.items()):
            if self._belongs(info.get("session"), session_id):
                raise RunStop(PAUSED, f"{role}: permission request", {
                    "kind": "permission", "id": rid,
                    "type": info.get("type"), "session": info.get("session")})
        for qid, sid in list(state.pending_questions.items()):
            if self._belongs(sid, session_id):
                raise RunStop(PAUSED, f"{role}: question", {
                    "kind": "question", "id": qid,
                    "type": "question", "session": sid})

    def _watch(self, role: str, session_id: str, index: int,
               seconds: float, *, until_idle: bool) -> int:
        """Follow the session's events from record `index`.

        until_idle=True (an agent turn): return when the turn finished
        (busy, then idle); running out of time is a failure.
        until_idle=False (the handoff delay): idle/busy are ignored and
        reaching the end of `seconds` is the normal outcome.

        Both modes raise RunStop at once on a permission request or
        question (paused), a session error or a provider retry (failed).
        Waiting uses the condition variable, so a monitor event wakes the
        loop immediately; there is no blocking sleep. Returns the index of
        the next unread record."""

        deadline = self.clock() + seconds
        seen_busy = False
        with self._cond:
            while True:
                for rec in self._records[index:]:
                    index += 1
                    if not self._belongs(rec.session_id, session_id):
                        continue
                    if rec.kind == "permission_asked":
                        raise RunStop(PAUSED, f"{role}: permission request", {
                            "kind": "permission", "id": rec.request_id,
                            "type": rec.permission, "session": rec.session_id})
                    if rec.kind == "question_asked":
                        raise RunStop(PAUSED, f"{role}: question", {
                            "kind": "question", "id": rec.request_id,
                            "type": "question", "session": rec.session_id})
                    if rec.session_id != session_id:
                        continue      # subagent: only its requests matter here
                    if rec.kind == "session_error":
                        raise RunStop(FAILED, f"{role}: session error "
                                              f"{rec.error or 'unknown'}",
                                      cause="error")
                    if rec.kind == "session_status" and rec.status == "retry":
                        raise RunStop(FAILED, f"{role}: provider retry "
                                              f"(model unavailable or rate limited)",
                                      cause="retry")
                    if rec.kind == "session_status" and rec.status == "busy":
                        seen_busy = True
                    if until_idle and seen_busy and (
                            rec.kind == "session_idle" or (
                                rec.kind == "session_status"
                                and rec.status == "idle")):
                        return index

                self._pending_in_state(role, session_id)
                state = self._state()
                if (until_idle and seen_busy and state is not None
                        and state.statuses.get(session_id) == "idle"):
                    return index

                remaining = deadline - self.clock()
                if remaining <= 0:
                    if not until_idle:
                        return index
                    raise RunStop(FAILED, f"{role}: timed out after "
                                          f"{seconds:g}s", cause="timeout")
                self._cond.wait(min(remaining, 1.0))

    def _on_stop(self, result: RunResult, role: str, session_id: str,
                 stop: RunStop) -> None:
        """Diagnostics and abort for a failed session; the RunStop itself
        (and its reason) is re-raised unchanged by the caller."""
        if stop.cause == "retry":
            self._retry_diagnostics(result, role, session_id)
        if stop.cause in ("retry", "timeout"):
            self._abort(result, session_id)

    def _retry_diagnostics(self, result: RunResult, role: str,
                           session_id: str) -> None:
        """Read the provider's retry reason before the abort. Read-only;
        a failure here is recorded but never replaces the original
        retry reason."""
        try:
            status = self.api.get_session_status(session_id)
        except Exception as exc:  # noqa: BLE001
            result.diagnostics[role] = {
                "error": f"status read failed ({type(exc).__name__})"}
            self.log(f"{role}: provider status unavailable "
                     f"({type(exc).__name__}); keeping the retry reason.")
            return
        if not status:
            result.diagnostics[role] = {
                "error": "session not listed in status (no retry details)"}
            self.log(f"{role}: provider status: not listed")
            return
        result.diagnostics[role] = status
        details = ", ".join(f"{k}={v}" for k, v in status.items())
        self.log(f"{role}: provider status: {details}")

    def _handoff_delay(self, result: RunResult, session_id: str,
                       index: int) -> None:
        result.stage = "handoff_delay"
        result.handoff_delay_seconds = self.handoff_delay
        if self.handoff_delay <= 0:
            return
        self.log(f"Handoff delay: waiting {self.handoff_delay:g}s before the "
                 f"Critic (monitor running; stops early on a request or error).")
        try:
            self._watch(self.researcher.name, session_id, index,
                        self.handoff_delay, until_idle=False)
        except RunStop as stop:
            self._on_stop(result, self.researcher.name, session_id, stop)
            raise
        self.log("Handoff delay finished.")

    # -- one agent turn

    def _run_role(self, result: RunResult, spec: AgentSpec,
                  task: str) -> tuple[str, str, int]:
        """Run one turn. Returns (text, session ID, next record index)."""
        result.stage = spec.name
        prompt = spec.build_prompt(task)
        session_id = self.api.create_agent_session(
            spec.title, agent=spec.agent, provider_id=spec.provider_id,
            model_id=spec.model_id, permission_rules=spec.permission_rules)
        with self._cond:
            self._ours.add(session_id)
            self._parents.setdefault(session_id, None)
            start_index = len(self._records)
        result.sessions[spec.name] = session_id
        self.log(f"{spec.name}: session {session_id} created "
                 f"(model {spec.model_label}, deny-all tools)")

        self.api.send_prompt(session_id, prompt, agent=spec.agent,
                             provider_id=spec.provider_id, model_id=spec.model_id)
        self.log(f"{spec.name}: prompt sent ({len(prompt)} chars); waiting "
                 f"up to {self.turn_timeout:g}s")
        try:
            index = self._watch(spec.name, session_id, start_index,
                                self.turn_timeout, until_idle=True)
        except RunStop as stop:
            self._on_stop(result, spec.name, session_id, stop)
            raise

        response = self.api.get_final_response(session_id)
        text = validate_output(spec, response)
        self.log(f"{spec.name}: turn finished, output valid ({len(text)} chars)")
        return text, session_id, index

    def _abort(self, result: RunResult, session_id: str) -> None:
        try:
            self.api.abort_session(session_id)
            result.aborted.append(session_id)
            self.log(f"Session {session_id} aborted.")
        except Exception as exc:  # noqa: BLE001
            self.log(f"Abort of {session_id} failed ({type(exc).__name__}).")

    def _save(self, result: RunResult, name: str, text: str) -> Path:
        self.output_dir.mkdir(parents=True, exist_ok=True)
        path = self.output_dir / name
        path.write_text(text.rstrip() + "\n", encoding="utf-8")
        result.outputs[name] = str(path)
        self.log(f"Saved {path}")
        return path

    # -- the run

    def run(self) -> RunResult:
        result = RunResult()
        self.monitor = self.monitor_factory(self.on_record, self.log)
        try:
            # Find the lab workspace first (read-only GET /workspaces), so a
            # missing workspace or gateway fails with its real reason.
            try:
                self.log(f"Workspace: {gateway.lab_workspace()}")
            except gateway.GatewayError as exc:
                raise RunStop(FAILED, f"{exc} Nothing was sent.") from None
            self.monitor.start()
            if not self.monitor.wait_connected(self.connect_timeout):
                raise RunStop(FAILED, "monitor did not connect; nothing was sent")
            self.log("Monitor connected; starting Researcher -> Critic run.")

            report, researcher_sid, index = self._run_role(
                result, self.researcher, research_task(self.topic))
            self._save(result, "research_report.md", report)

            try:
                handoff = critique_task(self.topic, report)
            except ValueError as exc:
                raise RunStop(FAILED, f"handoff refused: {exc}") from None

            self._handoff_delay(result, researcher_sid, index)

            review, _, _ = self._run_role(result, self.critic, handoff)
            self._save(result, "critic_review.md", review)

            result.status, result.stage, result.reason = COMPLETED, "done", "ok"
        except RunStop as stop:
            result.status, result.reason, result.pending = (
                stop.status, stop.reason, stop.pending)
        except Exception as exc:  # noqa: BLE001
            # Unexpected error (gateway, bad response): fail, never retry.
            result.status = FAILED
            result.reason = f"{type(exc).__name__}: {exc}"
        finally:
            result.monitor_stopped = bool(self.monitor.stop())

        self._report_usage(result)
        self._report(result)
        return result

    def _report_usage(self, result: RunResult) -> None:
        """Token usage of every session this run created, whatever the
        outcome (failed turns can still have spent tokens)."""
        if not result.sessions or self.usage_reporter is None:
            return
        try:
            result.usage = self.usage_reporter(dict(result.sessions),
                                               run=self.output_dir.name)
        except Exception as exc:  # noqa: BLE001
            result.usage = {"status": "failed", "error": type(exc).__name__}
        self.log(f"Usage report: {result.usage.get('status')} "
                 f"({result.usage.get('events', 0)} event(s))")

    def _report(self, result: RunResult) -> None:
        if result.status == PAUSED and result.pending:
            p = result.pending
            self.log(f"PAUSED at {result.stage}: {p['kind']} request "
                     f"id={p['id']} type={p['type']} session={p['session']}. "
                     f"Nothing was approved or rejected; it is still pending "
                     f"in OpenWork for a human decision.")
        elif result.status == FAILED:
            self.log(f"FAILED at {result.stage}: {result.reason}. "
                     f"No automatic retry.")
        else:
            self.log("COMPLETED: report and review saved.")
        self.log(f"Monitor stopped: {result.monitor_stopped}")
        try:
            self._save(result, "run.json", json.dumps(
                {"topic": self.topic, **asdict(result)}, indent=2))
        except OSError as exc:
            self.log(f"Could not save run.json ({type(exc).__name__}).")


# -------------------------------------------------------------------- CLI

def tee_logger(path: Path) -> Callable[[str], None]:
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()

    def log(message: str) -> None:
        line = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {message}"
        with lock:
            print(line, flush=True)
            with path.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")
    return log


def read_topic_file(path: Path) -> str:
    """The text of a topic file (UTF-8), checked for size and content."""
    try:
        text = path.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        raise ValueError(f"topic file not found: {path}") from None
    except (OSError, UnicodeDecodeError) as exc:
        raise ValueError(f"cannot read topic file {path}: {type(exc).__name__}") from None
    if not text:
        raise ValueError(f"topic file is empty: {path}")
    if len(text) > MAX_TOPIC_FILE_CHARS:
        raise ValueError(f"topic file has {len(text)} characters; the limit is "
                         f"{MAX_TOPIC_FILE_CHARS}")
    return text


def preview(topic: str, delay: float = HANDOFF_DELAY_SECONDS,
            timeout: float = TURN_TIMEOUT_SECONDS) -> None:
    """Show what a live run would do. No network."""
    print("Dry run: nothing is sent to OpenWork. Use --live to run.\n")
    first_line = topic.splitlines()[0]
    print(f"Topic: {first_line}" + (
        f"  [... {len(topic)} characters in all]" if "\n" in topic or len(topic) > 200 else ""))
    for spec in (RESEARCHER, CRITIC):
        print(f"  {spec.name}: agent={spec.agent} model={spec.model_label} "
              f"rules={list(spec.permission_rules)}")
    prompt = RESEARCHER.build_prompt(research_task(topic))
    print(f"\nResearcher prompt: {len(prompt)} chars; the Critic prompt is "
          f"built from the full report after the Researcher finishes.")
    print(f"Turn timeout: {timeout:g}s per agent; handoff delay: {delay:g}s; "
          f"one prompt per agent; no retries; no permission replies.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    topic = parser.add_mutually_exclusive_group()
    topic.add_argument("--topic", default=DEFAULT_TOPIC)
    topic.add_argument("--topic-file", type=Path, metavar="PATH",
                       help="Read the topic or input document from a text file "
                            "(its text is sent to the model provider).")
    parser.add_argument("--live", action="store_true",
                        help="Run against OpenWork (default: preview only).")
    parser.add_argument("--timeout", type=float, default=TURN_TIMEOUT_SECONDS,
                        help="Seconds to wait for each agent turn.")
    parser.add_argument("--handoff-delay", type=float, default=None,
                        help=f"Seconds to wait between Researcher and Critic "
                             f"(default: ${HANDOFF_DELAY_ENV} or "
                             f"{HANDOFF_DELAY_SECONDS}).")
    args = parser.parse_args(argv)
    try:
        delay = (validate_delay(args.handoff_delay)
                 if args.handoff_delay is not None else delay_from_env())
    except ValueError as exc:
        parser.error(str(exc))
    if args.topic_file is not None:
        try:
            args.topic = read_topic_file(args.topic_file)
        except ValueError as exc:
            parser.error(str(exc))

    if not args.live:
        preview(args.topic, delay, args.timeout)
        return 0

    stamp = f"{datetime.now():%Y%m%d_%H%M%S}"
    log = tee_logger(LOGS_DIR / f"orchestrator_{stamp}.log")
    result = Orchestrator(
        args.topic, log=log, turn_timeout=args.timeout, handoff_delay=delay,
        output_dir=OUTPUTS_DIR / f"orchestrator_{stamp}",
    ).run()
    return result.exit_code


if __name__ == "__main__":
    sys.exit(main())
