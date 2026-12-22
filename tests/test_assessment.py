"""Offline tests for the assessment package. No network and no real
commands: OpenWork, the command runner and the home folder are faked, and
the fake project contains planted secrets that must never reach a report."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from assessment import __main__ as cli
from assessment.context import Context, Settings, discover_url
from assessment.model import AREAS, FAIL, PASS, UNVERIFIED, WARN, Check, Report, worst
from assessment.report import to_json, to_markdown
from assessment.safety import (
    ALLOWED_COMMANDS, CommandResult, SafeHttp, SafetyError, Scrubber, env_names,
    is_allowed, json_keys, run_command,
)

TOKEN = "owt_client_SECRET_9f8e7d6c5b4a"
HOST_TOKEN = "owt_host_SECRET_1a2b3c4d5e6f"
ENV_SECRET = "sk-live-ENVSECRET-0000111122223333"
PROVIDER_KEY = "AIzaPROVIDERSECRET123456789012345678"
SECRETS = (TOKEN, HOST_TOKEN, ENV_SECRET, PROVIDER_KEY)

REQUIRED_PATHS = {
    "/session": {"post": {}}, "/session/{sessionID}/prompt_async": {"post": {}},
    "/session/{sessionID}/message": {"get": {}}, "/session/{sessionID}/abort": {"post": {}},
    "/session/status": {"get": {}}, "/event": {"get": {}}, "/permission": {"get": {}},
    "/permission/{requestID}/reply": {"post": {}}, "/question": {"get": {}},
}


def fake_command(results=None):
    """Command runner stub: name -> CommandResult (default: ok with a version)."""
    calls = []

    def run(name, directory=None, **_):
        calls.append((name, directory))
        if name not in ALLOWED_COMMANDS:
            raise SafetyError(name)
        if results and name in results:
            return results[name]
        return CommandResult(True, {"git-is-repo": "true", "git-branch": "main",
                                    "git-commits": "3", "git-dirty": "",
                                    "git-remote": "", "git-last": "2026-11-30",
                                    "git-tracked": "README.md\n.gitignore",
                                    "docker-daemon": "29.9.2"}.get(name, f"{name} 1.0"))
    run.calls = calls
    return run


class FakeOpenWork:
    """Answers the allowlisted GETs; records every call and its method."""

    def __init__(self, project, home, up=True, connected=("google",)):
        self.project, self.home, self.up = project, home, up
        self.connected = list(connected)
        self.methods = []

    def root(self, method, path, timeout=10, **kw):
        self.methods.append((method, "root", path))
        if not self.up:
            from scripts.gateway import GatewayError
            raise GatewayError("Could not connect to the OpenWork gateway.")
        return {
            "health": {"ok": True, "version": "0.0.0-dev", "opencodeVersion": "1.18.18",
                       "uptimeMs": 600000},
            "whoami": {"ok": True, "actor": {"type": "client", "scope": "client",
                                             "tokenHash": "hash-should-not-matter"}},
            "workspaces": {"workspaces": [
                {"id": "ws_proj1", "name": "proj", "path": str(self.project)},
                {"id": "ws_home1", "name": "home", "path": str(self.home)}]},
            "workspace/ws_proj1/mcp": {"items": [], "engineSync": {"status": "ok"}},
        }[path]

    def opencode(self, method, path, body=None, timeout=10, **kw):
        self.methods.append((method, "opencode", path))
        assert body is None
        return {
            "global/health": {"healthy": True, "version": "1.18.18"},
            "config": {"default_agent": "openwork", "model": None, "plugin": ["a", "b"],
                       "mcp": {}},
            "provider": {"connected": self.connected, "default": {"google": "gemini-2.5-flash"},
                         "all": [{"id": "google", "models": {"gemini-2.5-flash": {}}},
                                 {"id": "anthropic", "models": {"claude-haiku-5-5": {}}}]},
            "agent": [{"name": "openwork", "mode": "primary", "native": False,
                       "permission": [{"permission": "*", "pattern": "*", "action": "ask"},
                                      {"permission": "read", "pattern": "*", "action": "allow"}]},
                      {"name": "plan", "mode": "primary", "native": True, "permission": []}],
            "doc": {"openapi": "3.1.0", "paths": REQUIRED_PATHS},
            "permission": [], "question": [], "session/status": {}, "mcp": {},
        }[path]

    def listen(self, path, timeout, **kw):
        self.methods.append(("GET", "stream", path))
        yield {"type": "server.connected", "data": {}}


class Env(unittest.TestCase):
    """A fake home (OpenWork config, credential store) and a fake project."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.home = base / "home"
        cfg = self.home / ".config/com.differentai.openwork.dev"
        (cfg / "openwork-dev-data/xdg/data/opencode").mkdir(parents=True)
        self.token_file = cfg / "openwork-server-tokens.json"
        self.token_file.write_text(json.dumps({"credentials": {
            "clientToken": TOKEN, "hostToken": HOST_TOKEN, "updatedAt": 1}}))
        os.chmod(self.token_file, 0o664)                       # the real finding
        (cfg / "openwork-server-state.json").write_text(json.dumps(
            {"workspacePorts": {"/x": 40999}, "preferredPort": None}))
        self.auth = cfg / "openwork-dev-data/xdg/data/opencode/auth.json"
        self.auth.write_text(json.dumps({"google": {"type": "api", "key": PROVIDER_KEY}}))
        os.chmod(self.auth, 0o600)

        self.project = base / "proj"
        (self.project / "tests").mkdir(parents=True)
        (self.project / ".git").mkdir()
        (self.project / "README.md").write_text("# proj\n")
        (self.project / "requirements.txt").write_text("requests\n# c\nflask==3\n")
        (self.project / ".env").write_text(f"API_KEY={ENV_SECRET}\nexport DB_URL=postgres://u:{ENV_SECRET}@h/db\n")
        os.chmod(self.project / ".env", 0o644)
        (self.project / ".env.example").write_text("API_KEY=\nDB_URL=\nMISSING_ONE=\n")
        (self.project / ".gitignore").write_text(".env\nlogs/\n")
        (self.project / "tests/test_x.py").write_text("")
        (self.project / "logs").mkdir()

    def run_assessment(self, areas=tuple(AREAS), **kw):
        ow = kw.pop("ow", None) or FakeOpenWork(self.project, self.home)
        command = kw.pop("command", None) or fake_command()
        settings = Settings(project=self.project, areas=areas, home=self.home,
                            usage_url=None, **kw)
        factory = lambda base, ws, tf: SafeHttp(base, ws, tf, send_root=ow.root,  # noqa: E731
                                                send_opencode=ow.opencode, listen=ow.listen)
        report, ctx = cli.run(settings, http_factory=factory, command=command)
        self.ow, self.command_calls = ow, command.calls
        return report, ctx

    def find(self, report, area, component, level=None):
        hits = [c for c in report.checks if c.area == area and c.component == component
                and (level is None or c.level == level)]
        self.assertTrue(hits, f"no check {area}/{component}/{level}")
        return hits[0]


# ---------------------------------------------------------------- safety

class TestAllowlist(unittest.TestCase):

    def test_allowed_paths(self):
        for scope, path in (("root", "health"), ("root", "/workspaces"),
                            ("root", "workspace/ws_abc123/mcp"), ("opencode", "provider"),
                            ("opencode", "doc"), ("opencode", "session/status"),
                            ("opencode", "session/ses_abc/children")):
            self.assertTrue(is_allowed(scope, path), (scope, path))

    def test_state_changing_or_content_paths_refused(self):
        for scope, path in (("opencode", "session"), ("opencode", "session/ses_a/prompt_async"),
                            ("opencode", "session/ses_a/message"), ("opencode", "session/ses_a/abort"),
                            ("opencode", "permission/per_1/reply"), ("opencode", "auth/google"),
                            ("opencode", "instance/dispose"), ("opencode", "event"),
                            ("root", "provider"), ("opencode", "health"),
                            ("opencode", "provider/../auth/google"), ("root", "workspace/x/mcp")):
            self.assertFalse(is_allowed(scope, path), (scope, path))

    def test_safehttp_refuses_before_sending_and_only_sends_get(self):
        sent = []
        http = SafeHttp("http://x", "ws_1", Path("/t"),
                        send_root=lambda *a, **k: sent.append(a),
                        send_opencode=lambda *a, **k: sent.append(a))
        with self.assertRaises(SafetyError):
            http.get("opencode", "session/ses_a/prompt_async")
        self.assertEqual(sent, [])
        http.get("opencode", "provider")
        http.get("root", "health")
        self.assertEqual([a[0] for a in sent], ["GET", "GET"])
        with self.assertRaises(SafetyError):
            http.fetch("POST", "permission")
        self.assertFalse(hasattr(http, "post"))

    def test_opencode_needs_a_workspace(self):
        http = SafeHttp("http://x", None, Path("/t"), send_opencode=lambda *a, **k: 1/0)
        with self.assertRaises(SafetyError):
            http.get("opencode", "provider")


class TestCommands(unittest.TestCase):

    def test_unknown_command_refused(self):
        with self.assertRaises(SafetyError):
            run_command("rm")

    def test_runs_argv_without_shell(self):
        seen = {}

        def runner(argv, **kw):
            seen.update(argv=argv, **kw)
            return subprocess.CompletedProcess(argv, 0, "git version 2.53\n", "")

        res = run_command("git", runner=runner, which=lambda n: "/usr/bin/" + n)
        self.assertTrue(res.ok)
        self.assertEqual(res.out, "git version 2.53")
        self.assertEqual(seen["argv"], ["git", "--version"])
        self.assertIs(seen["shell"], False)

    def test_directory_commands_validate_the_folder(self):
        with self.assertRaises(SafetyError):
            run_command("git-dirty", Path("/no/such/dir"), which=lambda n: "/x")
        with tempfile.TemporaryDirectory() as d:
            argv = []
            run_command("git-dirty", Path(d), which=lambda n: "/x",
                        runner=lambda a, **k: argv.extend(a) or subprocess.CompletedProcess(a, 0, "", ""))
            self.assertEqual(argv, ["git", "-C", d, "status", "--porcelain"])

    def test_missing_binary(self):
        self.assertTrue(run_command("node", which=lambda n: None).missing)

    def test_every_allowed_command_is_read_only(self):
        for name, argv in ALLOWED_COMMANDS.items():
            joined = " ".join(argv)
            for verb in (" rm", " push", " commit", " add ", " reset", " checkout", " run ",
                         " stop", " kill", " install", " pull", " fetch"):
                self.assertNotIn(verb, f" {joined} ", name)


class TestSecretHandling(unittest.TestCase):

    def test_env_names_never_keep_values(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / ".env"
            f.write_text(f"# x\nA_KEY={ENV_SECRET}\nexport B = 2\nbad line\n")
            names = env_names(f)
        self.assertEqual(names, ["A_KEY", "B"])
        self.assertNotIn(ENV_SECRET, repr(names))

    def test_json_keys_only(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "auth.json"
            f.write_text(json.dumps({"google": {"key": PROVIDER_KEY}}))
            self.assertEqual(json_keys(f), ["google"])

    def test_scrubber(self):
        s = Scrubber()
        s.remember(TOKEN)
        self.assertNotIn(TOKEN, s(f"x {TOKEN} y"))
        self.assertNotIn(PROVIDER_KEY, s(f"key {PROVIDER_KEY}"))
        self.assertEqual(s.data({"apiKey": "abc", "name": "ok", "nested": {"token": "t1"}}),
                         {"apiKey": "<redacted>", "name": "ok", "nested": {"token": "<redacted>"}})


# ---------------------------------------------------------------- model / report

class TestModel(unittest.TestCase):

    def test_worst_and_validation(self):
        self.assertEqual(worst([PASS, UNVERIFIED, WARN]), WARN)
        self.assertEqual(worst([PASS, FAIL]), FAIL)
        self.assertIsNone(worst([]))
        with self.assertRaises(ValueError):
            Check("nope", "x", "info", PASS)
        with self.assertRaises(ValueError):
            Check("os", "x", "info", "GOOD")

    def test_summary_by_level(self):
        r = Report()
        r.add("os", "git", "installed", PASS)
        r.add("os", "git", "working", FAIL)
        r.add("providers", "p", "working", UNVERIFIED)
        self.assertEqual(r.summary()["os"], {"installed": PASS, "configured": None, "working": FAIL})
        md = to_markdown(r)
        self.assertIn("| Operating environment | PASS | – | **FAIL** |", md)
        self.assertIn("## Not verified automatically", md)
        self.assertEqual(json.loads(to_json(r))["summary"]["providers"]["working"], UNVERIFIED)


# ---------------------------------------------------------------- full runs

class TestFullRun(Env):

    def test_no_secret_ever_reaches_the_report(self):
        report, ctx = self.run_assessment(check_events=True,
                                          require_models=("google/gemini-2.5-flash",))
        for text in (to_markdown(report), to_json(report)):
            for secret in SECRETS:
                self.assertNotIn(secret, text)
        self.assertNotIn("hash-should-not-matter", to_markdown(report))

    def test_secrets_inside_server_data_are_scrubbed_per_check(self):
        """Even if OpenWork returned a secret inside ordinary data, it must
        not reach a check's detail (tests Context.add's scrubbing)."""
        ow = FakeOpenWork(self.project, self.home)
        real_root, real_oc = ow.root, ow.opencode

        def root(method, path, *a, **k):
            data = real_root(method, path, *a, **k)
            if path == "workspaces":
                data["workspaces"][1]["name"] = f"leak {TOKEN}"
            return data

        def opencode(method, path, *a, **k):
            data = real_oc(method, path, *a, **k)
            if path == "agent":
                data[1]["name"] = f"agent-{PROVIDER_KEY}"
            return data

        ow.root, ow.opencode = root, opencode
        report, _ = self.run_assessment(ow=ow)
        details = " ".join(c.detail + c.component + c.evidence for c in report.checks)
        self.assertIn("<redacted>", details)
        for secret in (TOKEN, PROVIDER_KEY):
            self.assertNotIn(secret, json.dumps([[c.component, c.detail, c.evidence]
                                                 for c in report.checks]))

    def test_only_get_requests_are_made(self):
        self.run_assessment(check_events=True)
        self.assertTrue(self.ow.methods)
        self.assertEqual({m for m, _, _ in self.ow.methods}, {"GET"})
        for name, _ in self.command_calls:
            self.assertIn(name, ALLOWED_COMMANDS)

    def test_discovery_and_workspace_match(self):
        report, ctx = self.run_assessment()
        self.assertEqual(ctx.base_url, "http://127.0.0.1:40999")
        self.assertEqual(ctx.http.workspace, "ws_proj1")
        self.assertEqual(report.meta["workspace"], "ws_proj1")
        self.assertEqual(self.find(report, "openwork", "gateway").status, PASS)
        self.assertIn("1.18.18", self.find(report, "openwork", "OpenCode engine").detail)

    def test_security_findings(self):
        report, _ = self.run_assessment()
        tok = self.find(report, "security", "OpenWork token file")
        self.assertEqual(tok.status, FAIL)
        self.assertIn("664", tok.detail)
        self.assertEqual(self.find(report, "security", "provider credential store").status, PASS)
        self.assertEqual(self.find(report, "security", "workspace ws_home1 boundary").status, WARN)
        self.assertEqual(self.find(report, "security", "workspace ws_proj1 boundary").status, PASS)
        env = self.find(report, "security", "secret-like file .env")
        self.assertEqual(env.status, WARN)                      # 644, not tracked
        self.assertEqual(self.find(report, "security", "shared provider keys").status, WARN)

    def test_tracked_secret_file_fails(self):
        cmd = fake_command({"git-tracked": CommandResult(True, ".env\nREADME.md")})
        report, _ = self.run_assessment(areas=("security",), command=cmd)
        self.assertEqual(self.find(report, "security", "secret-like file .env").status, FAIL)

    def test_tracked_public_frontend_env_is_only_a_warning(self):
        (self.project / "web").mkdir()
        (self.project / "web/.env.production").write_text("VITE_API_URL=http://x\nVITE_WS=ws://x\n")
        cmd = fake_command({"git-tracked": CommandResult(True, "web/.env.production")})
        report, _ = self.run_assessment(areas=("security",), command=cmd)
        check = self.find(report, "security", "secret-like file web/.env.production")
        self.assertEqual(check.status, WARN)
        self.assertIn("only public frontend variables", check.detail)

    def test_stack_detected_two_levels_down(self):
        (self.project / "backend-core/backend").mkdir(parents=True)
        (self.project / "backend-core/backend/alembic.ini").write_text("")
        report, _ = self.run_assessment(areas=("dev",))
        self.assertIn("backend-core/backend/: Alembic migrations",
                      self.find(report, "dev", "technology stack").detail)

    def test_providers_installed_configured_unverified(self):
        report, _ = self.run_assessment(require_models=("google/gemini-2.5-flash",
                                                        "anthropic/claude-haiku-5-5"))
        self.assertEqual(self.find(report, "providers", "provider google", "configured").status, PASS)
        self.assertEqual(self.find(report, "providers", "provider google", "working").status,
                         UNVERIFIED)
        self.assertEqual(self.find(report, "providers", "required model google/gemini-2.5-flash").status,
                         PASS)
        miss = self.find(report, "providers", "required model anthropic/claude-haiku-5-5")
        self.assertEqual((miss.status, miss.detail), (FAIL, "provider not connected"))
        self.assertIn("google", self.find(report, "providers", "credential store").detail)

    def test_dev_environment_names_only(self):
        report, _ = self.run_assessment(areas=("dev",))
        env = self.find(report, "dev", "env file .env")
        self.assertIn("API_KEY", env.detail)
        self.assertIn("DB_URL", env.detail)
        self.assertIn("MISSING_ONE", self.find(report, "dev", "env completeness .env").detail)
        self.assertIn("1 test files", self.find(report, "dev", "tests").detail)
        self.assertEqual(self.find(report, "dev", "git remote").status, WARN)
        self.assertIn("2 packages", self.find(report, "dev", "dependencies").detail)
        self.assertEqual(self.find(report, "dev", "tests run").status, UNVERIFIED)

    def test_comms_routes_and_events(self):
        report, _ = self.run_assessment(areas=("comms",), check_events=True)
        self.assertEqual(self.find(report, "comms", "POST /session/{sessionID}/prompt_async").status,
                         PASS)
        self.assertEqual(self.find(report, "comms", "session creation and prompts").status, UNVERIFIED)
        self.assertIn("server.connected", self.find(report, "comms", "event stream").detail)
        # openwork discovery ran quietly: no openwork checks reported
        self.assertEqual(report.by_area("openwork"), [])

    def test_monitoring_uses_resync(self):
        report, _ = self.run_assessment(areas=("monitoring",))
        act = self.find(report, "monitoring", "current activity")
        self.assertEqual(act.status, PASS)
        self.assertIn("0 pending permission(s)", act.detail)
        self.assertEqual(self.find(report, "monitoring", "log folder").status, PASS)

    def test_gateway_down_is_reported_and_the_rest_still_runs(self):
        ow = FakeOpenWork(self.project, self.home, up=False)
        report, _ = self.run_assessment(ow=ow)
        self.assertEqual(self.find(report, "openwork", "gateway").status, FAIL)
        self.assertEqual(self.find(report, "providers", "workspace checks").status, "SKIPPED")
        self.assertTrue(report.by_area("os"))
        self.assertTrue(report.by_area("dev"))

    def test_one_failing_area_does_not_stop_the_others(self):
        with patch.object(cli, "RUNNERS", (("os", lambda ctx: 1 / 0),) + cli.RUNNERS[1:2]):
            report, _ = self.run_assessment(areas=("os", "dev"))
        self.assertEqual(self.find(report, "os", "assessment error").status, FAIL)
        self.assertTrue(report.by_area("dev"))

    def test_explicit_workspace_not_found(self):
        report, ctx = self.run_assessment(workspace="ws_nope")
        self.assertEqual(self.find(report, "openwork", "project workspace").status, FAIL)
        self.assertIsNone(ctx.http.workspace)


class TestCli(Env):

    def test_main_saves_report_with_private_mode_and_exit_code(self):
        out_dir = Path(self.tmp.name) / "reports"
        ow = FakeOpenWork(self.project, self.home)
        real_run = cli.run
        factory = lambda base, ws, tf: SafeHttp(base, ws, tf, send_root=ow.root,  # noqa: E731
                                                send_opencode=ow.opencode, listen=ow.listen)
        with patch.object(cli, "run", lambda s: real_run(
                Settings(**{**s.__dict__, "home": self.home}),
                http_factory=factory, command=fake_command())), \
             patch("builtins.print"):
            code = cli.main(["--project", str(self.project), "--save", str(out_dir),
                             "--usage-url", ""])
        self.assertEqual(code, 1)                    # the token-file FAIL
        [saved] = list(out_dir.glob("assessment_*_proj_*.md"))
        self.assertEqual(saved.stat().st_mode & 0o777, 0o600)
        text = saved.read_text()
        self.assertIn("## Summary", text)
        for secret in SECRETS:
            self.assertNotIn(secret, text)

    def test_bad_arguments(self):
        for argv in (["--areas", "os,bogus"], ["--require-model", "nomodel"]):
            with patch("sys.stderr"), self.assertRaises(SystemExit):
                cli.main(argv)

    def test_discover_url_order(self):
        self.assertEqual(discover_url(None, "http://a")[0], "http://a")
        with patch.dict(os.environ, {"OPENWORK_URL": "http://env"}):
            self.assertEqual(discover_url(None, None)[0], "http://env")
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("OPENWORK_URL", None)
            self.assertEqual(discover_url(None, None)[1], "scripts/config.py")
            with patch("assessment.context.GATEWAY_URL", None):
                self.assertEqual(discover_url(None, None), (None, "not found"))


if __name__ == "__main__":
    unittest.main()
