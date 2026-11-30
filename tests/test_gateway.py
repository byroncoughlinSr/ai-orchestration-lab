"""Unit tests for scripts.gateway. No network access, no real token."""

import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from scripts import gateway
from scripts.config import GATEWAY_URL, WORKSPACE_ID

FAKE_TOKEN = "fake-client-token-123"


class FakeResponse:
    """Minimal stand-in for the object urlopen() returns."""

    def __init__(self, body: bytes, content_type: str = "application/json"):
        self._body = body
        self.headers = {"Content-Type": content_type}

    def read(self) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class LoadClientTokenTests(unittest.TestCase):
    def _with_token_file(self, content: str):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "tokens.json"
        path.write_text(content)
        patcher = mock.patch.object(gateway, "TOKEN_FILE", path)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_reads_client_token(self):
        self._with_token_file(
            json.dumps({"credentials": {"clientToken": FAKE_TOKEN}})
        )
        self.assertEqual(gateway.load_client_token(), FAKE_TOKEN)

    def test_missing_file(self):
        with mock.patch.object(
            gateway, "TOKEN_FILE", Path("/nonexistent/tokens.json")
        ):
            with self.assertRaises(gateway.GatewayError):
                gateway.load_client_token()

    def test_invalid_json(self):
        self._with_token_file("not json")
        with self.assertRaises(gateway.GatewayError):
            gateway.load_client_token()

    def test_missing_key(self):
        self._with_token_file(json.dumps({"credentials": {}}))
        with self.assertRaises(gateway.GatewayError):
            gateway.load_client_token()

    def test_blank_token(self):
        self._with_token_file(
            json.dumps({"credentials": {"clientToken": "   "}})
        )
        with self.assertRaises(gateway.GatewayError):
            gateway.load_client_token()


class BuildUrlTests(unittest.TestCase):
    def test_prefixes_workspace_path(self):
        self.assertEqual(
            gateway.build_url("api/session"),
            f"{GATEWAY_URL}/w/{WORKSPACE_ID}/opencode/api/session",
        )

    def test_strips_leading_slash(self):
        self.assertEqual(
            gateway.build_url("/global/health"),
            gateway.build_url("global/health"),
        )


class RequestTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(
            gateway, "load_client_token", return_value=FAKE_TOKEN
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def _urlopen(self, **kwargs):
        return mock.patch.object(
            gateway.urllib.request, "urlopen", **kwargs
        )

    def test_get_returns_parsed_json(self):
        with self._urlopen(return_value=FakeResponse(b'{"ok": true}')) as m:
            self.assertEqual(gateway.request("GET", "agent"), {"ok": True})

        sent = m.call_args.args[0]
        self.assertEqual(sent.get_method(), "GET")
        self.assertEqual(sent.full_url, gateway.build_url("agent"))
        self.assertEqual(
            sent.get_header("Authorization"), f"Bearer {FAKE_TOKEN}"
        )
        self.assertIsNone(sent.data)

    def test_post_sends_json_body(self):
        with self._urlopen(return_value=FakeResponse(b"{}")) as m:
            gateway.request("post", "api/session", body={"agent": "plan"})

        sent = m.call_args.args[0]
        self.assertEqual(sent.get_method(), "POST")
        self.assertEqual(sent.get_header("Content-type"), "application/json")
        self.assertEqual(json.loads(sent.data), {"agent": "plan"})

    def test_empty_body_returns_none(self):
        with self._urlopen(return_value=FakeResponse(b"")):
            self.assertIsNone(gateway.request("POST", "x"))

    def test_html_response_rejected(self):
        # The gateway serves its web UI (HTTP 200) for unknown paths.
        html = FakeResponse(b"<!doctype html>", "text/html")
        with self._urlopen(return_value=html):
            with self.assertRaisesRegex(gateway.GatewayError, "text/html"):
                gateway.request("GET", "health")

    def test_invalid_json_rejected(self):
        with self._urlopen(return_value=FakeResponse(b"{broken")):
            with self.assertRaisesRegex(gateway.GatewayError, "invalid JSON"):
                gateway.request("GET", "agent")

    def test_http_error_hides_token(self):
        err = urllib.error.HTTPError(
            "http://x", 401, "Unauthorized", {}, io.BytesIO(b"")
        )
        with self._urlopen(side_effect=err):
            with self.assertRaises(gateway.GatewayError) as ctx:
                gateway.request("GET", "agent")

        self.assertIn("401", str(ctx.exception))
        self.assertEqual(ctx.exception.status_code, 401)
        self.assertNotIn(FAKE_TOKEN, str(ctx.exception))
        self.assertIsNone(ctx.exception.__cause__)

    def test_non_http_errors_have_no_status_code(self):
        with self._urlopen(side_effect=urllib.error.URLError("refused")):
            with self.assertRaises(gateway.GatewayError) as ctx:
                gateway.request("GET", "agent")
        self.assertIsNone(ctx.exception.status_code)

    def test_connection_error(self):
        err = urllib.error.URLError("refused")
        with self._urlopen(side_effect=err):
            with self.assertRaisesRegex(gateway.GatewayError, "connect"):
                gateway.request("GET", "agent")

    def test_timeout(self):
        with self._urlopen(side_effect=TimeoutError()):
            with self.assertRaisesRegex(gateway.GatewayError, "timed out"):
                gateway.request("GET", "agent")


class HealthCheckTests(unittest.TestCase):
    def test_uses_global_health(self):
        with mock.patch.object(
            gateway, "request", return_value={"healthy": True}
        ) as m:
            self.assertEqual(gateway.health_check(), {"healthy": True})
        m.assert_called_once_with("GET", "global/health")


if __name__ == "__main__":
    unittest.main()
