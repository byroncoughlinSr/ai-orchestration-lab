"""Unit tests for scripts.config discovery. Fake folders only; never reads
the real OpenWork settings."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts import config


class ConfigDiscoveryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.env = mock.patch.dict(os.environ, {}, clear=False)
        self.env.start()
        self.addCleanup(self.env.stop)
        os.environ.pop("OPENWORK_CONFIG_DIR", None)

    def _app(self, name: str, token: bool = False) -> Path:
        folder = self.home / ".config" / name
        folder.mkdir(parents=True)
        if token:
            (folder / config.TOKEN_FILE_NAME).write_text("{}")
        return folder

    def test_prefers_release_build(self):
        release = self._app("com.differentai.openwork")
        self._app("com.differentai.openwork.dev")
        self.assertEqual(config.find_openwork_config_dir(self.home), release)

    def test_prefers_folder_with_token_file(self):
        self._app("com.differentai.openwork")
        dev = self._app("com.differentai.openwork.dev", token=True)
        self.assertEqual(config.find_openwork_config_dir(self.home), dev)

    def test_none_when_not_installed(self):
        self.assertIsNone(config.find_openwork_config_dir(self.home))

    def test_env_override(self):
        os.environ["OPENWORK_CONFIG_DIR"] = "/somewhere/else"
        self.assertEqual(config.find_openwork_config_dir(self.home), Path("/somewhere/else"))

    def test_gateway_url_from_state(self):
        folder = self._app("com.differentai.openwork")
        state = folder / config.STATE_FILE_NAME
        state.write_text(json.dumps({"workspacePorts": {"/x": 42249}, "preferredPort": None}))
        self.assertEqual(config.gateway_url_from_state(folder), "http://127.0.0.1:42249")
        state.write_text(json.dumps({"workspacePorts": {"/x": 42249}, "preferredPort": 5000}))
        self.assertEqual(config.gateway_url_from_state(folder), "http://127.0.0.1:5000")

    def test_gateway_url_missing_or_bad_state(self):
        folder = self._app("com.differentai.openwork")
        self.assertIsNone(config.gateway_url_from_state(None))
        self.assertIsNone(config.gateway_url_from_state(folder))
        (folder / config.STATE_FILE_NAME).write_text("not json")
        self.assertIsNone(config.gateway_url_from_state(folder))
        (folder / config.STATE_FILE_NAME).write_text(json.dumps({"workspacePorts": {}}))
        self.assertIsNone(config.gateway_url_from_state(folder))

    def test_tests_never_see_real_settings(self):
        self.assertTrue(str(config.OPENWORK_CONFIG_DIR).startswith(tempfile.gettempdir()))
        self.assertEqual(config.GATEWAY_URL, "http://127.0.0.1:9")
        self.assertEqual(config.WORKSPACE_ID, "ws_tests")
        self.assertFalse(config.TOKEN_FILE.exists())


if __name__ == "__main__":
    unittest.main()
