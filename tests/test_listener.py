"""Offline tests for the event stream and reconnecting listener.

No network access: urlopen, the stream, sleep, the clock and resync are
all replaced with fakes.
"""

import io
import socket
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from scripts import gateway
from scripts.event_handler import classify_event, handle_event
from scripts.gateway import GatewayError, StreamClosed, listen_events
from scripts import test_events
from scripts.test_events import backoff_delay, run_listener


class FakeResponse:
    """Minimal stand-in for an urllib streaming response."""

    def __init__(self, lines, error=None, content_type="text/event-stream"):
        self._lines = [line.encode() for line in lines]
        self._error = error
        self.headers = {"Content-Type": content_type}

    def __iter__(self):
        yield from self._lines
        if self._error is not None:
            raise self._error

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def stream_of(*lines, error=None, content_type="text/event-stream"):
    return patch.object(
        gateway.urllib.request, "urlopen",
        return_value=FakeResponse(list(lines), error, content_type),
    )


@patch.object(gateway, "load_client_token", return_value="not-a-real-token")
class TestListenEvents(unittest.TestCase):

    def test_yields_events_then_raises_stream_closed_at_eof(self, _tok):
        with stream_of(
            'data: {"id":"evt_1","type":"server.connected","data":{}}\n', "\n",
            'data: {"type":"server.heartbeat"}\n', "\n",
        ):
            gen = listen_events(path="event")
            self.assertEqual(next(gen)["type"], "server.connected")
            self.assertEqual(next(gen)["type"], "server.heartbeat")
            with self.assertRaises(StreamClosed):
                next(gen)

    def test_empty_stream_raises_stream_closed(self, _tok):
        with stream_of():
            with self.assertRaises(StreamClosed):
                next(listen_events(path="event"))

    def test_parses_id_type_data_from_json_payload(self, _tok):
        with stream_of(
            'data: {"id":"evt_9","type":"session.updated","data":{"a":1}}\n',
            "\n",
        ):
            event = next(listen_events())
        self.assertEqual(
            event, {"id": "evt_9", "type": "session.updated", "data": {"a": 1}}
        )

    def test_older_stream_properties_become_data(self, _tok):
        with stream_of(
            'data: {"id":"evt_2","type":"permission.asked",'
            '"properties":{"id":"per_1","permission":"read"}}\n', "\n",
        ):
            event = next(listen_events(path="event"))
        self.assertEqual(event["type"], "permission.asked")
        self.assertEqual(event["data"], {"id": "per_1", "permission": "read"})

    def test_v2_data_key_takes_precedence(self, _tok):
        with stream_of(
            'data: {"type":"x","data":{"a":1},"properties":{"b":2}}\n', "\n",
        ):
            self.assertEqual(next(listen_events())["data"], {"a": 1})

    def test_comment_lines_are_ignored(self, _tok):
        with stream_of(": heartbeat\n", "\n",
                       'data: {"type":"server.heartbeat"}\n', "\n"):
            gen = listen_events()
            self.assertEqual(next(gen)["type"], "server.heartbeat")

    def test_mid_stream_timeout_raises_gateway_error(self, _tok):
        with stream_of('data: {"type":"x"}\n', "\n", error=socket.timeout()):
            gen = listen_events()
            next(gen)
            with self.assertRaises(GatewayError) as ctx:
                next(gen)
        self.assertIn("timed out", str(ctx.exception))
        self.assertNotIsInstance(ctx.exception, StreamClosed)

    def test_mid_stream_reset_raises_gateway_error(self, _tok):
        with stream_of(error=ConnectionResetError()):
            with self.assertRaises(GatewayError) as ctx:
                next(listen_events())
        self.assertIn("ConnectionResetError", str(ctx.exception))

    def test_error_messages_never_contain_token(self, _tok):
        for err in (socket.timeout(), ConnectionResetError(), None):
            with stream_of(error=err):
                try:
                    next(listen_events())
                except (GatewayError, StreamClosed) as exc:
                    self.assertNotIn("not-a-real-token", str(exc))

    def test_wrong_content_type_raises(self, _tok):
        with stream_of(content_type="application/json"):
            with self.assertRaises(GatewayError):
                next(listen_events())

    def test_default_path_is_older_event_stream(self, _tok):
        with stream_of() as mock_open:
            with self.assertRaises(StreamClosed):
                next(listen_events())
        url = mock_open.call_args.args[0].full_url
        self.assertTrue(url.endswith("/opencode/event"), url)


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def scripted_listen(clock, scripts):
    """Each call to listen() plays the next script.

    A script is a list of steps: ("event", type), ("advance", seconds),
    ("close",), ("error", message) or ("interrupt",).
    """
    calls = iter(scripts)

    def listen(path, timeout):
        for step in next(calls):
            kind = step[0]
            if kind == "event":
                yield {"id": None, "type": step[1], "data": {}}
            elif kind == "advance":
                clock.now += step[1]
            elif kind == "close":
                raise StreamClosed("closed")
            elif kind == "error":
                raise GatewayError(step[1])
            elif kind == "interrupt":
                raise KeyboardInterrupt
        raise StreamClosed("closed")

    return listen


class TestRunListener(unittest.TestCase):

    def run_scripted(self, scripts, sleep_side_effect=None):
        clock = FakeClock()
        logs, sleeps, resyncs, events = [], [], [], []

        def sleep(seconds):
            sleeps.append(seconds)
            if sleep_side_effect:
                sleep_side_effect(len(sleeps))

        run_listener(
            "event",
            listen=scripted_listen(clock, scripts),
            sleep=sleep,
            clock=clock,
            resync_fn=lambda log: resyncs.append(True),
            log=logs.append,
            on_event=lambda event, prefix: events.append(event["type"]),
        )
        return logs, sleeps, resyncs, events

    def test_backoff_schedule(self):
        self.assertEqual(
            [backoff_delay(n) for n in range(1, 8)], [2, 4, 8, 16, 30, 30, 30]
        )

    def test_reconnects_after_server_close_and_stops_on_ctrl_c(self):
        logs, sleeps, resyncs, events = self.run_scripted([
            [("event", "server.connected"), ("close",)],
            [("event", "server.connected"), ("interrupt",)],
        ])
        self.assertEqual(sleeps, [2])
        self.assertEqual(len(resyncs), 2)
        self.assertEqual(events, ["server.connected", "server.connected"])
        self.assertIn("Disconnected: server closed the stream.", logs)
        self.assertEqual(logs[-1], "Event listener stopped.")

    def test_gateway_error_is_logged_and_retried(self):
        logs, sleeps, resyncs, _ = self.run_scripted([
            [("error", "Could not connect to the OpenWork event stream.")],
            [("interrupt",)],
        ])
        self.assertEqual(sleeps, [2])
        self.assertEqual(resyncs, [])  # never connected, so no resync
        self.assertIn(
            "Disconnected: Could not connect to the OpenWork event stream.",
            logs,
        )

    def test_heartbeats_alone_do_not_reset_backoff(self):
        flapping = [("event", "server.connected"),
                    ("event", "server.heartbeat"), ("advance", 15),
                    ("event", "server.heartbeat"), ("advance", 15),
                    ("close",)]
        _, sleeps, _, _ = self.run_scripted(
            [flapping, flapping, flapping, flapping, [("interrupt",)]]
        )
        self.assertEqual(sleeps, [2, 4, 8, 16])

    def test_stable_connection_resets_backoff(self):
        short = [("event", "server.connected"), ("advance", 5), ("close",)]
        stable = [("event", "server.connected"), ("advance", 61), ("close",)]
        logs, sleeps, _, _ = self.run_scripted(
            [short, short, stable, short, [("interrupt",)]]
        )
        self.assertEqual(sleeps, [2, 4, 2, 4])
        self.assertTrue(any("backoff reset" in line for line in logs))

    def test_ctrl_c_during_backoff_sleep_exits_cleanly(self):
        def interrupt(_n):
            raise KeyboardInterrupt

        logs, sleeps, _, _ = self.run_scripted(
            [[("close",)]], sleep_side_effect=interrupt,
        )
        self.assertEqual(sleeps, [2])
        self.assertEqual(logs[-1], "Event listener stopped.")

    def test_resync_runs_once_per_connection(self):
        _, _, resyncs, _ = self.run_scripted([
            [("event", "a"), ("event", "b"), ("event", "c"), ("close",)],
            [("event", "a"), ("interrupt",)],
        ])
        self.assertEqual(len(resyncs), 2)


class TestLoggerAndResync(unittest.TestCase):

    def test_every_log_line_has_timestamp_and_endpoint(self):
        from datetime import datetime
        log = test_events.make_logger(
            "api/event", now=lambda: datetime(2026, 11, 29, 9, 30, 0)
        )
        buf = io.StringIO()
        with redirect_stdout(buf):
            log("Connected.")
            handle_event({"id": "e", "type": "x", "data": {}}, log.prefix())
        for line in buf.getvalue().splitlines():
            self.assertTrue(
                line.startswith("[2026-11-29 09:30:00] [api/event] "), line
            )

    @patch.object(test_events, "request", return_value={})
    @patch.object(test_events, "get_older_pending_permissions", return_value=[
        {"id": "per_1", "sessionID": "ses_x", "permission": "external_directory",
         "patterns": ["/etc/*"], "metadata": {"filepath": "/etc/hostname"}},
    ])
    def test_resync_is_read_only_and_prints_only_id_and_type(self, mock_list, mock_req):
        logs = []
        test_events.resync(logs.append, session_id="ses_x")
        joined = "\n".join(logs)
        self.assertIn("id=per_1 type=external_directory", joined)
        self.assertNotIn("/etc", joined)
        self.assertIn("session status: idle", joined)
        mock_req.assert_called_once_with("GET", "session/status")

    @patch.object(test_events, "request", side_effect=GatewayError("down"))
    @patch.object(test_events, "get_older_pending_permissions",
                  side_effect=GatewayError("down"))
    def test_resync_failures_are_logged_not_raised(self, *_):
        logs = []
        test_events.resync(logs.append)
        self.assertEqual(len(logs), 2)
        self.assertTrue(all("failed" in line for line in logs))


class TestEventHandlerPermissions(unittest.TestCase):

    def test_older_and_v2_permission_types_are_classified(self):
        for t in ("permission.asked", "permission.replied",
                  "permission.v2.asked", "permission.v2.replied"):
            self.assertEqual(classify_event({"type": t}), "permission", t)
        self.assertEqual(classify_event({"type": "session.updated"}), "other")

    def test_permission_payload_is_reduced(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            handle_event({"id": "evt_1", "type": "permission.asked", "data": {
                "id": "per_1", "sessionID": "ses_x",
                "permission": "external_directory",
                "patterns": ["/etc/*"], "metadata": {"filepath": "/etc/hostname"},
            }})
        out = buf.getvalue()
        self.assertIn("request_id=per_1 type=external_directory session=ses_x", out)
        self.assertNotIn("/etc", out)
        self.assertNotIn("metadata", out)


if __name__ == "__main__":
    unittest.main()
