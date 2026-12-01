"""Offline tests for scripts.usage. Never contacts OpenWork or the AI Usage
Monitor: `request` and `_post` are mocked and spooling goes to a temp dir."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import usage
from scripts.usage import report_sessions, send_events, usage_events

SECRET_TEXT = "PROMPT TEXT THAT MUST NOT LEAVE"

GEMINI_MSG = {"info": {
    "id": "msg_g", "role": "assistant", "providerID": "google",
    "modelID": "gemini-2.5-flash", "cost": 0.004602, "finish": "stop",
    "tokens": {"total": 6100, "input": 4840, "output": 1078, "reasoning": 182,
               "cache": {"read": 0, "write": 0}},
    "time": {"created": 1796083087577, "completed": 1796083096822}},
    "parts": [{"type": "text", "text": SECRET_TEXT}]}

CLAUDE_MSG = {"info": {
    "id": "msg_c", "role": "assistant", "providerID": "anthropic",
    "modelID": "claude-haiku-5-5", "cost": 0.002285025, "finish": "stop",
    "tokens": {"total": 11669, "input": 4, "output": 2204, "reasoning": 0,
               "cache": {"read": 120, "write": 9461}},
    "time": {"created": 1796083156926, "completed": 1796083168874}},
    "parts": [{"type": "text", "text": SECRET_TEXT}]}

USER_MSG = {"info": {"id": "msg_u", "role": "user"},
            "parts": [{"type": "text", "text": SECRET_TEXT}]}


class TestGuard(unittest.TestCase):

    def test_tests_never_target_the_real_monitor_or_spool(self):
        real_spool = Path("~/.local/share/ai-usage/spool").expanduser()
        self.assertNotIn(":3099", usage.URL)
        self.assertNotEqual(usage.SPOOL_DIR.resolve(), real_spool.resolve())
        self.assertIn("ai-usage-test-spool-", str(usage.SPOOL_DIR))

class TestUsageEvents(unittest.TestCase):

    def test_gemini_message(self):
        [e] = usage_events([USER_MSG, GEMINI_MSG], session_id="ses_r",
                           feature="orchestrator/researcher", run="run_1")
        self.assertEqual(e, {
            "event_uid": "openwork:msg_g",
            "ts": "2026-11-30T23:58:16.822000+00:00",  # 15:58 PST
            "project": "ai-orchestration-lab",
            "feature": "orchestrator/researcher",
            "provider": "google", "model": "gemini-2.5-flash",
            "input_tokens": 4840, "cached_input_tokens": 0,
            "output_tokens": 1078 + 182, "reasoning_tokens": 182,
            "requests": 1, "ok": True,
            "meta": {"session_id": "ses_r", "message_id": "msg_g",
                     "source": "openwork", "run": "run_1",
                     "openwork_cost_usd": 0.004602},
        })

    def test_claude_message_counts_cache_in_whole_prompt(self):
        [e] = usage_events([CLAUDE_MSG], session_id="ses_c",
                           feature="orchestrator/critic")
        self.assertEqual((e["provider"], e["model"]),
                         ("anthropic", "claude-haiku-5-5"))
        self.assertEqual(e["input_tokens"], 4 + 120 + 9461)
        self.assertEqual(e["cached_input_tokens"], 120)
        self.assertEqual(e["output_tokens"], 2204)
        self.assertEqual(e["meta"]["cache_write_tokens"], 9461)
        self.assertNotIn("run", e["meta"])

    def test_never_includes_message_text(self):
        events = usage_events([USER_MSG, GEMINI_MSG, CLAUDE_MSG],
                              session_id="s", feature="f")
        self.assertNotIn(SECRET_TEXT, json.dumps(events))

    def test_skips_what_cannot_be_reported(self):
        zero = {"info": {"id": "m0", "role": "assistant", "tokens": {
            "input": 0, "output": 0, "cache": {"read": 0, "write": 0}}}}
        no_id = {"info": {"role": "assistant", "tokens": {"input": 5}}}
        junk = [None, "x", {"info": "bad"}, {"info": {"role": "assistant",
                                                      "tokens": "bad", "id": "m"}}]
        self.assertEqual(usage_events([USER_MSG, zero, no_id, *junk],
                                      session_id="s", feature="f"), [])
        self.assertEqual(usage_events({"not": "a list"}, session_id="s",
                                      feature="f"), [])

    def test_bad_numbers_count_as_zero(self):
        msg = {"info": {"id": "m", "role": "assistant", "tokens": {
            "input": True, "output": -5, "reasoning": "9",
            "cache": {"read": None, "write": 3}}}}
        [e] = usage_events([msg], session_id="s", feature="f")
        self.assertEqual((e["input_tokens"], e["output_tokens"],
                          e["reasoning_tokens"]), (3, 0, 0))

    def test_errored_message_is_not_ok_and_unknown_provider_is_other(self):
        msg = {"info": {**GEMINI_MSG["info"], "providerID": "mystery",
                        "error": {"name": "APIError"}}}
        [e] = usage_events([msg], session_id="s", feature="f")
        self.assertFalse(e["ok"])
        self.assertEqual(e["provider"], "other")


class TestSendEvents(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.spool = Path(self.tmp.name) / "spool"
        self.events = usage_events([GEMINI_MSG], session_id="s", feature="f")

    def test_sent(self):
        seen = []
        status = send_events(self.events, url="http://test/api/events",
                             spool_dir=self.spool,
                             post=lambda ev, url: seen.append((ev, url)) or True)
        self.assertEqual(status, "sent")
        self.assertEqual(seen, [(self.events, "http://test/api/events")])
        self.assertFalse(self.spool.exists())

    def test_spooled_when_monitor_is_down(self):
        status = send_events(self.events, spool_dir=self.spool,
                             post=lambda ev, url: False)
        self.assertEqual(status, "spooled")
        [f] = list(self.spool.glob("py-*.jsonl"))
        lines = [json.loads(l) for l in f.read_text().splitlines()]
        self.assertEqual(lines, self.events)

    def test_never_raises(self):
        def boom(ev, url):
            raise OSError("down")
        bad_spool = Path(self.tmp.name) / "file"
        bad_spool.write_text("not a dir")
        self.assertEqual(send_events(self.events, spool_dir=bad_spool / "x",
                                     post=boom), "failed")
        self.assertEqual(send_events(self.events, spool_dir=bad_spool / "x",
                                     post=lambda e, u: False), "failed")

    def test_nothing_to_send_and_disabled(self):
        self.assertEqual(send_events([], post=lambda e, u: 1 / 0), "none")
        with patch.object(usage, "DISABLED", True):
            self.assertEqual(send_events(self.events, post=lambda e, u: 1 / 0),
                             "disabled")

    def test_real_post_failure_is_contained(self):
        with patch("urllib.request.urlopen", side_effect=OSError("refused")):
            self.assertFalse(usage._post(self.events, "http://127.0.0.1:1/x"))


class TestReportSessions(unittest.TestCase):

    def test_reads_messages_with_get_only_and_aggregates(self):
        calls, sent = [], []
        data = {"ses_r": [USER_MSG, GEMINI_MSG], "ses_c": [CLAUDE_MSG]}

        def fetch(*, method, path, timeout):
            calls.append((method, path))
            return data[path.split("/")[1]]

        summary = report_sessions({"researcher": "ses_r", "critic": "ses_c"},
                                  run="run_1", fetch=fetch,
                                  send=lambda ev: sent.extend(ev) or "sent")
        self.assertEqual(calls, [("GET", "session/ses_r/message"),
                                 ("GET", "session/ses_c/message")])
        self.assertEqual([e["feature"] for e in sent],
                         ["orchestrator/researcher", "orchestrator/critic"])
        self.assertEqual(summary, {"events": 2, "status": "sent", "by_model": {
            "google/gemini-2.5-flash": {"input": 4840, "output": 1260},
            "anthropic/claude-haiku-5-5": {"input": 9585, "output": 2204}}})

    def test_read_error_is_recorded_and_others_still_reported(self):
        def fetch(*, method, path, timeout):
            if "ses_bad" in path:
                raise RuntimeError("gateway down")
            return [GEMINI_MSG]

        summary = report_sessions({"researcher": "ses_ok", "critic": "ses_bad"},
                                  fetch=fetch, send=lambda ev: "sent")
        self.assertEqual(summary["events"], 1)
        self.assertEqual(summary["read_errors"], {"critic": "RuntimeError"})

    def test_backfill_cli_reads_run_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "orchestrator_x"
            run_dir.mkdir()
            (run_dir / "run.json").write_text(json.dumps(
                {"sessions": {"researcher": "ses_r"}}))
            posted = []
            with patch("scripts.usage.request", return_value=[GEMINI_MSG]) as req, \
                 patch("scripts.usage._post",
                       side_effect=lambda ev, url: posted.extend(ev) or True), \
                 patch("builtins.print"):
                self.assertEqual(usage.main([str(run_dir / "run.json")]), 0)
            self.assertEqual(req.call_args.kwargs["method"], "GET")
            self.assertEqual(posted[0]["meta"]["run"], "orchestrator_x")
        with patch("builtins.print"):
            self.assertEqual(usage.main([]), 2)


if __name__ == "__main__":
    unittest.main()
