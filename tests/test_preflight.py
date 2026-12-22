"""Unit tests for scripts.preflight. Fake files and mocked gateway calls
only; never contacts OpenWork or reads the real token."""

import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from scripts import preflight
from scripts.agents import CRITIC, RESEARCHER
from scripts.gateway import GatewayError

PROVIDERS = {
    "connected": [RESEARCHER.provider_id, CRITIC.provider_id],
    "all": [
        {"id": RESEARCHER.provider_id, "models": {RESEARCHER.model_id: {}}},
        {"id": CRITIC.provider_id, "models": {CRITIC.model_id: {}}},
    ],
}


def statuses(items):
    return {i.name: i.status for i in items}


class Base(unittest.TestCase):
    """A fake OpenWork folder with a private token file, a reachable
    gateway, the project workspace and both role providers connected."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.token = self.folder / "openwork-server-tokens.json"
        self.token.write_text("{}")
        os.chmod(self.token, 0o600)
        self.root_answers = {"health": {"ok": True, "version": "9.9"}, "whoami": {"ok": True}}
        self.providers = PROVIDERS
        self.workspace = mock.Mock(return_value="ws_lab")

        def root(method, path, timeout=15, **kw):
            self.assertEqual(method, "GET")
            answer = self.root_answers[path]
            if isinstance(answer, Exception):
                raise answer
            return answer

        def request(method, path, body=None, timeout=15, **kw):
            self.assertEqual((method, path, body), ("GET", "provider", None))
            return self.providers

        patches = [
            mock.patch.object(preflight.config, "OPENWORK_CONFIG_DIR", self.folder),
            mock.patch.object(preflight.config, "TOKEN_FILE", self.token),
            mock.patch.object(preflight.config, "GATEWAY_URL", "http://127.0.0.1:9"),
            mock.patch.object(preflight.gateway, "request_root", side_effect=root),
            mock.patch.object(preflight.gateway, "request", side_effect=request),
            mock.patch.object(preflight.gateway, "lab_workspace", self.workspace),
            mock.patch.object(preflight, "check_usage_monitor",
                              return_value=preflight.Item(preflight.WARN, "usage")),
        ]
        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)


class ReadyTests(Base):
    def test_all_pass_exit_zero(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = preflight.main([])
        self.assertEqual(code, 0)
        self.assertIn("READY for a live run", out.getvalue())
        self.assertIn("ws_lab", out.getvalue())

    def test_optional_warning_does_not_block(self):
        items = preflight.run_checks()
        self.assertEqual(statuses(items)["usage"], preflight.WARN)
        self.assertFalse(any(i.status == preflight.FAIL for i in items))


class NotReadyTests(Base):
    def assert_not_ready(self, name, fix_part):
        items = preflight.run_checks()
        item = next(i for i in items if i.name == name)
        self.assertEqual(item.status, preflight.FAIL)
        self.assertIn(fix_part, item.fix)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(preflight.main([]), 1)
        return items

    def test_openwork_not_installed(self):
        with mock.patch.object(preflight.config, "OPENWORK_CONFIG_DIR", None), \
                mock.patch.object(preflight.config, "TOKEN_FILE", None):
            items = self.assert_not_ready("OpenWork installed", "Install the OpenWork")
        self.assertEqual(statuses(items)["OpenWork checks"], preflight.SKIP)
        preflight.gateway.request_root.assert_not_called()

    def test_token_file_readable_by_others(self):
        os.chmod(self.token, 0o664)
        self.assert_not_ready("Token file private", f"chmod 600 {self.token}")

    def test_openwork_not_running(self):
        self.root_answers["health"] = GatewayError("Could not connect to the OpenWork gateway.")
        items = self.assert_not_ready("OpenWork running", "Start the OpenWork desktop app")
        self.assertEqual(statuses(items)["Workspace and models"], preflight.SKIP)
        self.workspace.assert_not_called()

    def test_no_gateway_address(self):
        with mock.patch.object(preflight.config, "GATEWAY_URL", None):
            self.assert_not_ready("OpenWork running", "OPENWORK_URL")

    def test_token_rejected(self):
        self.root_answers["whoami"] = GatewayError("OpenWork returned HTTP 401 for GET whoami.")
        self.assert_not_ready("Token accepted", "fresh token")

    def test_no_project_workspace(self):
        self.workspace.side_effect = GatewayError("OpenWork has no workspace for /x.")
        items = self.assert_not_ready("Project workspace", "add the folder")
        self.assertEqual(statuses(items)["Role models"], preflight.SKIP)

    def test_provider_not_connected(self):
        self.providers = dict(PROVIDERS, connected=[RESEARCHER.provider_id])
        items = self.assert_not_ready("Critic model", f"API key for the {CRITIC.provider_id}")
        self.assertEqual(statuses(items)["Researcher model"], preflight.PASS)

    def test_model_not_offered(self):
        self.providers = dict(PROVIDERS, all=[
            {"id": RESEARCHER.provider_id, "models": {}},
            {"id": CRITIC.provider_id, "models": {CRITIC.model_id: {}}}])
        self.assert_not_ready("Researcher model", "scripts/agents.py")


class SmallChecksTests(unittest.TestCase):
    def test_python_version(self):
        self.assertEqual(preflight.check_python((3, 14, 4)).status, preflight.PASS)
        self.assertEqual(preflight.check_python((3, 12, 1)).status, preflight.WARN)

    def test_usage_monitor_down_is_a_warning(self):
        # tests/__init__.py points the usage URL at a dead port
        os.environ.pop("AI_USAGE_DISABLED", None)
        self.assertEqual(preflight.check_usage_monitor(timeout=0.5).status, preflight.WARN)

    def test_usage_monitor_disabled_is_skipped(self):
        with mock.patch.dict(os.environ, {"AI_USAGE_DISABLED": "1"}):
            self.assertEqual(preflight.check_usage_monitor().status, preflight.SKIP)


if __name__ == "__main__":
    unittest.main()
