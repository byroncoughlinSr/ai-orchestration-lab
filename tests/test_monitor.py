"""Offline tests for scripts.monitor.

The event fixtures copy the *shapes* of events captured on 2026-11-30 from
the live `/event` stream (field names and nesting); all IDs and values are
made up. No network access: fetch, listen, sleep and the clock are fakes.
"""

import unittest

from scripts.gateway import GatewayError, StreamClosed
from scripts.monitor import (
    EventMonitor,
    MonitorState,
    Record,
    STANDARD_PATH,
    normalize,
    run_monitor,
)

ROOT = "ses_root"
CHILD = "ses_child"
OTHER = "ses_other"

SECRET_PATH = "/etc/hostname"
SECRET_TEXT = "SECRET-FILE-CONTENTS"


# ---- event builders (shapes as observed on /event, payload under "data")

def ev(etype, data):
    return {"id": "evt_x", "type": etype, "data": data}


def permission_asked(rid, session, ptype="external_directory", call="call_1"):
    return ev("permission.asked", {
        "id": rid, "sessionID": session, "permission": ptype,
        "patterns": ["/etc/*"], "always": ["/etc/*"],
        "metadata": {"filepath": SECRET_PATH, "parentDir": "/etc"},
        "tool": {"messageID": "msg_1", "callID": call},
    })


def permission_replied(rid, session, reply="reject"):
    # Observed: only sessionID, requestID and reply; no permission type.
    return ev("permission.replied", {
        "sessionID": session, "requestID": rid, "reply": reply,
    })


def question_asked(qid, session):
    return ev("question.asked", {
        "id": qid, "sessionID": session,
        "questions": [{"question": SECRET_TEXT, "header": "h",
                       "options": [{"label": "a", "description": "d"}]}],
        "tool": {"messageID": "msg_1", "callID": "call_q"},
    })


def question_done(qid, session, etype="question.replied"):
    return ev(etype, {"sessionID": session, "requestID": qid})


def session_created(sid, parent=None, agent="explore"):
    info = {"id": sid, "title": SECRET_TEXT, "directory": "/x", "agent": agent,
            "permission": [{"permission": "*", "pattern": "*", "action": "allow"}]}
    if parent:
        info["parentID"] = parent
    return ev("session.created", {"sessionID": sid, "info": info})


def tool_part(session, tool="bash", status="running", call="call_1"):
    return ev("message.part.updated", {
        "sessionID": session,
        "part": {"id": "prt_1", "messageID": "msg_1", "sessionID": session,
                 "type": "tool", "tool": tool, "callID": call,
                 "state": {"status": status,
                           "input": {"command": f"cat {SECRET_PATH}"},
                           "output": SECRET_TEXT, "raw": SECRET_TEXT}},
        "time": 1,
    })


def text_delta(session):
    return ev("message.part.delta", {
        "sessionID": session, "messageID": "msg_1", "partID": "prt_2",
        "field": "text", "delta": SECRET_TEXT,
    })


def text_part(session):
    return ev("message.part.updated", {
        "sessionID": session,
        "part": {"id": "prt_2", "type": "text", "text": SECRET_TEXT,
                 "messageID": "msg_1", "sessionID": session},
    })


def make_monitor(root=ROOT, fetch=None, verbose=False):
    logs, records = [], []
    mon = EventMonitor(
        root, log=logs.append, fetch=fetch or (lambda *a, **k: []),
        on_record=records.append, verbose=verbose,
    )
    return mon, logs, records


class TestNormalize(unittest.TestCase):

    def test_permission_asked_keeps_ids_and_type_only(self):
        rec = normalize(permission_asked("per_1", ROOT))
        self.assertEqual(rec.kind, "permission_asked")
        self.assertEqual(rec.request_id, "per_1")
        self.assertEqual(rec.session_id, ROOT)
        self.assertEqual(rec.permission, "external_directory")
        self.assertEqual(rec.call_id, "call_1")
        self.assertNotIn("/etc", rec.describe())

    def test_permission_replied_uses_request_id(self):
        rec = normalize(permission_replied("per_1", ROOT))
        self.assertEqual(rec.kind, "permission_replied")
        self.assertEqual(rec.request_id, "per_1")
        self.assertEqual(rec.reply, "reject")
        self.assertIsNone(rec.permission)  # not in the event

    def test_v2_permission_names_are_recognized(self):
        rec = normalize(ev("permission.v2.asked",
                           {"id": "per_2", "sessionID": ROOT, "action": "read"}))
        self.assertEqual((rec.kind, rec.permission), ("permission_asked", "read"))

    def test_question_events(self):
        asked = normalize(question_asked("que_1", ROOT))
        self.assertEqual((asked.kind, asked.request_id, asked.count),
                         ("question_asked", "que_1", 1))
        self.assertEqual(normalize(question_done("que_1", ROOT)).kind,
                         "question_replied")
        self.assertEqual(
            normalize(question_done("que_1", ROOT, "question.rejected")).kind,
            "question_rejected")

    def test_session_created_reads_parent(self):
        rec = normalize(session_created(CHILD, parent=ROOT))
        self.assertEqual((rec.session_id, rec.parent_id, rec.agent),
                         (CHILD, ROOT, "explore"))

    def test_session_status_idle_error(self):
        self.assertEqual(normalize(ev("session.status", {
            "sessionID": ROOT, "status": {"type": "busy"}})).status, "busy")
        self.assertEqual(normalize(ev("session.idle", {"sessionID": ROOT})).kind,
                         "session_idle")
        err = normalize(ev("session.error", {"sessionID": ROOT, "error": {
            "name": "MessageAbortedError", "data": {"message": SECRET_TEXT}}}))
        self.assertEqual(err.error, "MessageAbortedError")
        self.assertNotIn(SECRET_TEXT, err.describe())

    def test_tool_part_keeps_name_and_status_not_input_or_output(self):
        rec = normalize(tool_part(ROOT))
        self.assertEqual((rec.kind, rec.tool, rec.status, rec.call_id),
                         ("tool", "bash", "running", "call_1"))
        text = rec.describe()
        self.assertNotIn(SECRET_PATH, text)
        self.assertNotIn(SECRET_TEXT, text)

    def test_noise_is_dropped(self):
        for event in (text_delta(ROOT), text_part(ROOT),
                      ev("server.heartbeat", None), ev("server.connected", {}),
                      ev("plugin.added", {}), {"type": None}):
            self.assertIsNone(normalize(event), event.get("type"))

    def test_malformed_payloads_do_not_crash(self):
        for etype in ("permission.asked", "permission.replied", "question.asked",
                      "session.created", "session.status", "session.error",
                      "message.part.updated"):
            for data in (None, [], "x", {"info": "x", "part": 3, "tool": "x"}):
                normalize({"type": etype, "data": data})

    def test_non_string_fields_are_ignored(self):
        rec = normalize(ev("permission.asked", {
            "id": {"nested": SECRET_TEXT}, "sessionID": 5, "permission": ["x"]}))
        self.assertIsNone(rec.request_id)
        self.assertIsNone(rec.session_id)
        self.assertIsNone(rec.permission)


class TestMonitorState(unittest.TestCase):

    def test_reply_type_is_filled_from_earlier_ask(self):
        mon, logs, records = make_monitor()
        mon.handle_event(permission_asked("per_1", ROOT))
        mon.handle_event(permission_replied("per_1", ROOT))
        self.assertEqual(records[-1].permission, "external_directory")
        self.assertIn("permission_replied request=per_1 type=external_directory "
                      "reply=reject", logs[-1])
        self.assertEqual(mon.state.pending_permissions, {})

    def test_reply_without_earlier_ask_reports_unknown_type(self):
        mon, logs, records = make_monitor()
        mon.handle_event(permission_replied("per_9", ROOT))
        self.assertEqual(records[-1].permission, "unknown")

    def test_one_reject_resolving_all_siblings(self):
        """Observed: rejecting one request rejected the session's other
        pending requests; each arrives as its own permission.replied."""
        mon, logs, _ = make_monitor()
        ids = [f"per_{n}" for n in range(5)]
        for n, rid in enumerate(ids):
            mon.handle_event(permission_asked(rid, ROOT, call=f"call_{n}"))
        self.assertEqual(len(mon.state.pending_permissions), 5)
        for rid in ids:
            mon.handle_event(permission_replied(rid, ROOT))
        self.assertEqual(mon.state.pending_permissions, {})
        self.assertEqual(sum("permission_replied" in line for line in logs), 5)

    def test_subagent_events_are_tracked_via_parent(self):
        mon, logs, records = make_monitor()
        mon.handle_event(session_created(CHILD, parent=ROOT))
        mon.handle_event(permission_asked("per_c", CHILD))
        self.assertIn("per_c", mon.state.pending_permissions)
        self.assertIn(f"session_created session={CHILD} parent={ROOT}", logs[0])
        # grandchild of the root is tracked too
        mon.handle_event(session_created("ses_grand", parent=CHILD))
        mon.handle_event(permission_asked("per_g", "ses_grand"))
        self.assertIn("per_g", mon.state.pending_permissions)

    def test_unrelated_sessions_are_ignored_when_following_a_root(self):
        mon, logs, records = make_monitor()
        mon.handle_event(session_created(OTHER))           # no parent
        mon.handle_event(permission_asked("per_o", OTHER))
        mon.handle_event(session_created("ses_oc", parent=OTHER))
        self.assertEqual(mon.state.pending_permissions, {})
        self.assertEqual(records, [])
        self.assertEqual(logs, [])

    def test_without_root_everything_is_tracked(self):
        mon, _, _ = make_monitor(root=None)
        mon.handle_event(permission_asked("per_o", OTHER))
        self.assertIn("per_o", mon.state.pending_permissions)

    def test_questions_are_tracked_and_resolved(self):
        mon, logs, _ = make_monitor()
        mon.handle_event(question_asked("que_1", ROOT))
        self.assertEqual(mon.state.pending_questions, {"que_1": ROOT})
        self.assertNotIn(SECRET_TEXT, logs[-1])
        mon.handle_event(question_done("que_1", ROOT, "question.rejected"))
        self.assertEqual(mon.state.pending_questions, {})

    def test_idle_and_status(self):
        mon, _, _ = make_monitor()
        mon.handle_event(ev("session.status",
                            {"sessionID": ROOT, "status": {"type": "busy"}}))
        self.assertEqual(mon.state.statuses[ROOT], "busy")
        mon.handle_event(ev("session.idle", {"sessionID": ROOT}))
        self.assertEqual(mon.state.statuses[ROOT], "idle")

    def test_tool_and_status_lines_only_when_verbose(self):
        quiet, quiet_logs, quiet_records = make_monitor()
        quiet.handle_event(tool_part(ROOT))
        self.assertEqual(quiet_logs, [])
        self.assertEqual(len(quiet_records), 1)   # callers still get it
        loud, loud_logs, _ = make_monitor(verbose=True)
        loud.handle_event(tool_part(ROOT))
        self.assertEqual(loud_logs, ["tool session=ses_root tool=bash "
                                     "call=call_1 status=running"])

    def test_nothing_sensitive_is_ever_logged(self):
        mon, logs, records = make_monitor(verbose=True)
        for event in (session_created(CHILD, parent=ROOT),
                      permission_asked("per_1", CHILD), tool_part(CHILD),
                      text_delta(CHILD), text_part(CHILD),
                      question_asked("que_1", CHILD),
                      permission_replied("per_1", CHILD)):
            mon.handle_event(event)
        joined = "\n".join(logs + [r.describe() for r in records])
        for secret in (SECRET_PATH, SECRET_TEXT, "/etc", "cat ", "patterns",
                       "metadata"):
            self.assertNotIn(secret, joined)

    def test_empty_root_session_rejected(self):
        for bad in ("", "  ", 5):
            with self.assertRaises(ValueError):
                EventMonitor(bad)


class FakeServer:
    """Answers the monitor's GET requests; records every call."""

    def __init__(self, permissions=(), questions=(), status=None, children=None):
        self.permissions = list(permissions)
        self.questions = list(questions)
        self.status = status or {}
        self.children = children or {}
        self.calls = []
        self.fail = set()

    def __call__(self, method, path, *args, **kwargs):
        self.calls.append((method, path))
        if path in self.fail:
            raise GatewayError(f"OpenWork returned HTTP 500 for {method} {path}.")
        if path == "permission":
            return self.permissions
        if path == "question":
            return self.questions
        if path == "session/status":
            return self.status
        if path.startswith("session/") and path.endswith("/children"):
            return self.children.get(path.split("/")[1], [])
        raise AssertionError(f"unexpected request {method} {path}")


def perm(rid, session, ptype="external_directory"):
    return {"id": rid, "sessionID": session, "permission": ptype,
            "patterns": ["/etc/*"], "metadata": {"filepath": SECRET_PATH}}


class TestResync(unittest.TestCase):

    def test_resync_is_get_only(self):
        server = FakeServer(children={ROOT: [{"id": CHILD, "parentID": ROOT}]})
        mon, _, _ = make_monitor(fetch=server)
        mon.resync()
        self.assertTrue(server.calls)
        self.assertTrue(all(method == "GET" for method, _ in server.calls))

    def test_resync_finds_subagent_permission_missed_while_disconnected(self):
        """Observed gap: resync filtered to one session ID and missed the
        subagent's request. Children are now discovered first."""
        server = FakeServer(
            permissions=[perm("per_p", ROOT), perm("per_c", CHILD),
                         perm("per_o", OTHER)],
            children={ROOT: [{"id": CHILD, "parentID": ROOT}]},
        )
        mon, logs, _ = make_monitor(fetch=server)
        mon.resync()
        self.assertEqual(set(mon.state.pending_permissions), {"per_p", "per_c"})
        self.assertTrue(any(f"found subagent session {CHILD}" in l for l in logs))
        self.assertTrue(any("pending permission request=per_c" in l for l in logs))
        self.assertFalse(any("per_o" in l for l in logs))
        self.assertFalse(any("/etc" in l for l in logs))

    def test_resync_reports_requests_resolved_while_disconnected(self):
        mon, logs, _ = make_monitor(fetch=FakeServer())
        mon.handle_event(permission_asked("per_1", ROOT))
        mon.handle_event(question_asked("que_1", ROOT))
        logs.clear()
        mon.resync()
        self.assertIn("Resync: permission request=per_1 was resolved while "
                      "disconnected", logs)
        self.assertIn("Resync: question request=que_1 was resolved while "
                      "disconnected", logs)
        self.assertEqual(mon.state.pending_permissions, {})

    def test_resync_does_not_repeat_already_known_requests(self):
        server = FakeServer(permissions=[perm("per_1", ROOT)])
        mon, logs, _ = make_monitor(fetch=server)
        mon.handle_event(permission_asked("per_1", ROOT))
        logs.clear()
        mon.resync()
        self.assertFalse(any("pending permission request=per_1" in l for l in logs))
        self.assertIn("per_1", mon.state.pending_permissions)

    def test_resync_type_is_kept_for_later_reply(self):
        server = FakeServer(permissions=[perm("per_1", ROOT, "read")])
        mon, _, records = make_monitor(fetch=server)
        mon.resync()
        mon.handle_event(permission_replied("per_1", ROOT))
        self.assertEqual(records[-1].permission, "read")

    def test_resync_pending_questions_and_status(self):
        server = FakeServer(
            questions=[{"id": "que_1", "sessionID": ROOT,
                        "questions": [{"question": SECRET_TEXT}]}],
            status={ROOT: {"type": "busy"}, OTHER: {"type": "busy"}},
        )
        mon, logs, _ = make_monitor(fetch=server)
        mon.resync()
        self.assertIn("Resync: pending question request=que_1 session=ses_root",
                      logs)
        self.assertIn("Resync: session status: ses_root=busy", logs)
        self.assertFalse(any(SECRET_TEXT in l for l in logs))

    def test_resync_failures_are_logged_not_raised(self):
        server = FakeServer()
        server.fail = {"permission", "question", "session/status",
                       f"session/{ROOT}/children"}
        mon, logs, _ = make_monitor(fetch=server)
        mon.resync()
        self.assertEqual(sum("failed" in l for l in logs), 4)

    def test_child_discovery_is_depth_limited(self):
        chain = {f"s{n}": [{"id": f"s{n + 1}"}] for n in range(50)}
        server = FakeServer(children=chain)
        mon, _, _ = make_monitor(root="s0", fetch=server)
        mon.resync()
        self.assertLessEqual(len(mon.state.parents), 7)


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class TestRunMonitor(unittest.TestCase):

    def test_standard_path_is_event(self):
        self.assertEqual(STANDARD_PATH, "event")

    def test_reconnect_resyncs_and_keeps_state(self):
        """Disconnect mid-run: the reply arrives while we're away, and a
        subagent request is only visible through resync."""
        server = FakeServer()
        mon, logs, _ = make_monitor(fetch=server)
        clock = FakeClock()
        paths = []

        def listen(path, timeout):
            paths.append(path)
            if len(paths) == 1:
                yield permission_asked("per_1", ROOT)
                # while disconnected: per_1 resolved, subagent asks
                server.children = {ROOT: [{"id": CHILD}]}
                server.permissions = [perm("per_c", CHILD)]
                raise StreamClosed("closed")
            yield ev("server.connected", {})
            raise KeyboardInterrupt

        run_monitor(mon, listen=listen, sleep=lambda s: None, clock=clock)

        self.assertEqual(paths, ["event", "event"])
        self.assertIn("Resync: permission request=per_1 was resolved while "
                      "disconnected", logs)
        self.assertTrue(any("pending permission request=per_c" in l for l in logs))
        self.assertEqual(set(mon.state.pending_permissions), {"per_c"})
        self.assertEqual(logs[-1], "Event listener stopped.")
        self.assertTrue(all(method == "GET" for method, _ in server.calls))

    def test_ctrl_c_exits_cleanly(self):
        mon, logs, _ = make_monitor(fetch=FakeServer())

        def listen(path, timeout):
            raise KeyboardInterrupt
            yield  # pragma: no cover

        run_monitor(mon, listen=listen, sleep=lambda s: None, clock=FakeClock())
        self.assertEqual(logs[-1], "Event listener stopped.")


class TestStopAndBackground(unittest.TestCase):

    def test_stop_event_ends_loop_after_current_event(self):
        import threading
        from scripts.monitor import run_listener
        stop = threading.Event()
        logs, seen = [], []

        def listen(path, timeout):
            yield ev("server.connected", {})
            raise AssertionError("listened past stop")

        def on_event(event, prefix):     # e.g. the orchestrator is done
            seen.append(event["type"])
            stop.set()

        run_listener("event", listen=listen, log=logs.append,
                     on_event=on_event,
                     stop=stop, sleep=lambda s: None, clock=FakeClock())
        self.assertEqual(seen, ["server.connected"])
        self.assertEqual(logs[-1], "Event listener stopped.")
        self.assertFalse(any("Reconnecting" in l for l in logs))

    def test_stop_during_backoff_does_not_reconnect(self):
        import threading
        from scripts.monitor import run_listener
        stop = threading.Event()
        calls = []

        def listen(path, timeout):
            calls.append(1)
            raise StreamClosed("closed")
            yield  # pragma: no cover

        run_listener("event", listen=listen, log=lambda m: None,
                     stop=stop, sleep=lambda s: stop.set(), clock=FakeClock())
        self.assertEqual(len(calls), 1)

    def test_callback_errors_do_not_stop_monitoring(self):
        logs = []

        def bad_callback(rec):
            raise RuntimeError("contains " + SECRET_TEXT)

        mon = EventMonitor(ROOT, log=logs.append, fetch=lambda *a: [],
                           on_record=bad_callback)
        mon.handle_event(permission_asked("per_1", ROOT))
        mon.handle_event(permission_asked("per_2", ROOT))
        self.assertEqual(set(mon.state.pending_permissions), {"per_1", "per_2"})
        self.assertTrue(any("Callback error (RuntimeError)" in l for l in logs))
        self.assertFalse(any(SECRET_TEXT in l for l in logs))

    def test_background_monitor_connects_delivers_and_stops(self):
        import threading
        from scripts.monitor import BackgroundMonitor
        records, logs = [], []
        release = threading.Event()

        def listen(path, timeout):
            yield ev("server.connected", {})
            yield ev("session.idle", {"sessionID": ROOT})
            while True:                      # heartbeats until stopped
                release.wait(0.01)
                yield ev("server.heartbeat", None)

        mon = EventMonitor(None, log=logs.append, fetch=FakeServer(),
                           on_record=records.append)
        with BackgroundMonitor(mon, listen=listen, clock=FakeClock()) as bg:
            self.assertTrue(bg.wait_connected(timeout=2))
            for _ in range(200):
                if records:
                    break
                release.wait(0.01)
            self.assertTrue(bg.running)
        self.assertFalse(bg.running)
        self.assertEqual(records[0].kind, "session_idle")
        self.assertEqual(logs[-1], "Event listener stopped.")

    def test_wait_connected_is_set_even_if_resync_fails(self):
        from scripts.monitor import BackgroundMonitor
        server = FakeServer()
        server.fail = {"permission", "question", "session/status"}

        def listen(path, timeout):
            yield ev("server.connected", {})
            raise KeyboardInterrupt

        bg = BackgroundMonitor(EventMonitor(None, log=lambda m: None,
                                            fetch=server),
                               listen=listen, clock=FakeClock())
        bg.start()
        self.assertTrue(bg.wait_connected(timeout=2))
        self.assertTrue(bg.stop(timeout=2))

    def test_cannot_start_twice(self):
        from scripts.monitor import BackgroundMonitor

        def listen(path, timeout):
            raise KeyboardInterrupt
            yield  # pragma: no cover

        bg = BackgroundMonitor(EventMonitor(None, log=lambda m: None),
                               listen=listen, clock=FakeClock()).start()
        with self.assertRaises(RuntimeError):
            bg.start()
        bg.stop(timeout=2)


if __name__ == "__main__":
    unittest.main()
