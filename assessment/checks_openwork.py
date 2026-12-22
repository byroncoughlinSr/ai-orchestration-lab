"""Areas: OpenWork, providers and models, agents, communication,
monitoring, and OpenWork-level security. GET requests only, through
ctx.get (SafeHttp allowlist)."""

from __future__ import annotations

from pathlib import Path

from assessment.context import Context, credential_stores
from assessment.model import (
    CONFIGURED, FAIL, INFO, INSTALLED, NA, PASS, SKIPPED, UNVERIFIED, WARN, WORKING,
)
from assessment.safety import SafetyError, http_get_json, json_keys, mode_of

# Routes an OpenWork orchestration relies on (method, spec path). The older
# routes run agents; the v2 /api/session prompt route does not.
REQUIRED_ROUTES = (
    ("post", "/session", "create session"),
    ("post", "/session/{sessionID}/prompt_async", "submit prompt (runs the agent)"),
    ("get", "/session/{sessionID}/message", "read messages"),
    ("post", "/session/{sessionID}/abort", "abort session"),
    ("get", "/session/status", "session status"),
    ("get", "/event", "event stream"),
    ("get", "/permission", "pending permissions"),
    ("post", "/permission/{requestID}/reply", "permission reply"),
    ("get", "/question", "pending questions"),
)


def _same_path(a: str | None, b: Path) -> bool:
    try:
        return a is not None and Path(a).resolve() == b.resolve()
    except OSError:
        return False


# ------------------------------------------------------------------ OpenWork

def check_openwork(ctx: Context) -> None:
    a = "openwork"
    if ctx.config_dir:
        ctx.add(a, "OpenWork desktop", INSTALLED, PASS,
                f"config folder {ctx.config_dir.name}", str(ctx.config_dir))
    else:
        ctx.add(a, "OpenWork desktop", INSTALLED, WARN,
                "no OpenWork config folder found under ~/.config", "~/.config/com.differentai.openwork*")
    if ctx.token_file and ctx.token_file.exists():
        ctx.add(a, "client token", CONFIGURED, PASS,
                "token file present (contents never read into the report)", str(ctx.token_file))
    else:
        ctx.add(a, "client token", CONFIGURED, FAIL, "token file not found",
                str(ctx.token_file or "none"))
    if not ctx.base_url:
        ctx.add(a, "gateway address", CONFIGURED, FAIL,
                "not found (start OpenWork, or pass --openwork-url / set OPENWORK_URL)",
                "openwork-server-state.json")
        return
    ctx.add(a, "gateway address", CONFIGURED, PASS, ctx.base_url, f"from {ctx.url_source}")

    ok, health = ctx.get("root", "health")
    if not ok:
        ctx.add(a, "gateway", WORKING, FAIL, f"not reachable: {health}", "GET /health")
        return
    ctx.gateway_up = True
    ctx.add(a, "gateway", WORKING, PASS if health.get("ok") else FAIL,
            f"OpenWork server {health.get('version', '?')}, "
            f"up {int(health.get('uptimeMs', 0)) // 60000} min", "GET /health")
    ok, who = ctx.get("root", "whoami")
    ctx.add(a, "authentication", WORKING, PASS if ok and who.get("ok") else FAIL,
            f"token accepted, scope {who.get('actor', {}).get('scope', '?')}" if ok
            else f"token rejected: {who}", "GET /whoami")

    ok, data = ctx.get("root", "workspaces")
    items = data.get("workspaces", data) if ok and isinstance(data, dict) else data
    ctx.workspaces = items if ok and isinstance(items, list) else []
    if not ctx.workspaces:
        ctx.add(a, "workspaces", CONFIGURED, FAIL, f"none listed ({data if not ok else 'empty'})",
                "GET /workspaces")
        return
    ctx.add(a, "workspaces", CONFIGURED, PASS,
            "; ".join(f"{w.get('id')} {w.get('name')} -> {w.get('path')}" for w in ctx.workspaces),
            "GET /workspaces")

    wanted = ctx.s.workspace if ctx.s.workspace not in (None, "auto") else None
    chosen = next((w for w in ctx.workspaces if w.get("id") == wanted), None) if wanted else \
        next((w for w in ctx.workspaces if _same_path(w.get("path"), ctx.s.project)), None)
    if chosen is None:
        ctx.add(a, "project workspace", CONFIGURED, WARN if not wanted else FAIL,
                f"workspace {wanted} not found" if wanted else
                f"no workspace for {ctx.s.project}; OpenCode checks skipped "
                "(add the folder as a workspace in OpenWork, or pass --workspace)",
                "GET /workspaces")
        return
    ctx.set_workspace(chosen["id"])
    ctx.add(a, "project workspace", CONFIGURED, PASS,
            f"{chosen['id']} ({chosen.get('name')})", "matched by --workspace" if wanted
            else "matched by project path")

    ok, oc = ctx.get("opencode", "global/health")
    ctx.add(a, "OpenCode engine", WORKING, PASS if ok and oc.get("healthy") else FAIL,
            f"healthy, version {oc.get('version')}" if ok else f"not healthy: {oc}",
            "GET opencode/global/health")
    ok, cfg = ctx.get("opencode", "config")
    if ok and isinstance(cfg, dict):
        plugins = cfg.get("plugin") or []
        ctx.add(a, "OpenCode configuration", CONFIGURED, PASS,
                f"default agent {cfg.get('default_agent') or '-'}, default model "
                f"{cfg.get('model') or 'not set'}, {len(plugins)} plugins, "
                f"{len(cfg.get('mcp') or {})} MCP servers configured", "GET opencode/config")


def _workspace_ready(ctx: Context, area: str) -> bool:
    if ctx.http.workspace:
        return True
    ctx.add(area, "workspace checks", INFO, SKIPPED,
            "no reachable OpenWork workspace for this project", "")
    return False


# ------------------------------------------------------------------ providers

def check_providers(ctx: Context) -> None:
    a = "providers"
    stores = credential_stores(ctx.config_dir, ctx.s.home)
    for store in stores:
        names = json_keys(store) or []
        ctx.add(a, "credential store", CONFIGURED, PASS if names else WARN,
                f"{store.name}: keys stored for {', '.join(names) or 'no providers'} "
                "(names only)", str(store))
    if not stores:
        ctx.add(a, "credential store", CONFIGURED, WARN, "no auth.json found", "")
    if not _workspace_ready(ctx, a):
        return
    ok, prov = ctx.get("opencode", "provider")
    if not ok or not isinstance(prov, dict):
        ctx.add(a, "providers", CONFIGURED, FAIL, f"could not list: {prov}", "GET opencode/provider")
        return
    connected = prov.get("connected") or []
    catalog = {p.get("id"): p for p in prov.get("all") or [] if isinstance(p, dict)}
    ctx.add(a, "provider catalog", INFO, PASS, f"{len(catalog)} providers known",
            "GET opencode/provider")
    for pid in connected:
        models = (catalog.get(pid) or {}).get("models") or {}
        default = (prov.get("default") or {}).get(pid)
        ctx.add(a, f"provider {pid}", CONFIGURED, PASS,
                f"connected, {len(models)} models" + (f", default {default}" if default else ""),
                "GET opencode/provider")
        ctx.add(a, f"provider {pid}", WORKING, UNVERIFIED,
                "a key can only be proven by a model call, which the assessment never makes",
                "")
    if not connected:
        ctx.add(a, "providers", CONFIGURED, FAIL, "no provider connected", "GET opencode/provider")
    for ref in ctx.s.require_models:
        pid, _, model = ref.partition("/")
        present = model in ((catalog.get(pid) or {}).get("models") or {})
        status = PASS if pid in connected and present else FAIL
        why = ("connected and in catalog" if status == PASS else
               "provider not connected" if pid not in connected else "model not in catalog")
        ctx.add(a, f"required model {ref}", CONFIGURED, status, why, "--require-model")


# ------------------------------------------------------------------ agents

def check_agents(ctx: Context) -> None:
    a = "agents"
    root = ctx.s.project
    local = sorted(str(p.relative_to(root)) for pattern in
                   (".opencode/agent/*.md", ".opencode/agents/*.md", "AGENTS.md")
                   for p in root.glob(pattern))
    ctx.add(a, "project agent files", CONFIGURED, PASS if local else NA,
            ", ".join(local) or "none (.opencode/agent/*.md, AGENTS.md)", "project folder")
    if not _workspace_ready(ctx, a):
        return
    ok, agents = ctx.get("opencode", "agent")
    if not ok or not isinstance(agents, list):
        ctx.add(a, "agents", CONFIGURED, FAIL, f"could not list: {agents}", "GET opencode/agent")
        return
    ok_cfg, cfg = ctx.get("opencode", "config")
    default = cfg.get("default_agent") if ok_cfg and isinstance(cfg, dict) else None
    for ag in agents:
        model = ag.get("model") or {}
        perms = ag.get("permission")
        n = len(perms) if isinstance(perms, list) else 0
        actions = {}
        for rule in perms if isinstance(perms, list) else []:
            if isinstance(rule, dict):
                actions[rule.get("action")] = actions.get(rule.get("action"), 0) + 1
        ctx.add(a, f"agent {ag.get('name')}", CONFIGURED, PASS,
                f"{ag.get('mode')}{' (default)' if ag.get('name') == default else ''}"
                f"{', built-in' if ag.get('native') else ''}, model "
                f"{model.get('providerID', '-')}/{model.get('modelID', '-')}, "
                f"{n} permission rules ({', '.join(f'{k} {v}' for k, v in sorted(actions.items(), key=str))})",
                "GET opencode/agent")
    ctx.add(a, "agent behaviour", WORKING, UNVERIFIED,
            "how agents act at the permission boundary needs a controlled live test", "")


# ------------------------------------------------------------------ communication

def check_comms(ctx: Context) -> None:
    a = "comms"
    if not _workspace_ready(ctx, a):
        return
    ok, doc = ctx.get("opencode", "doc")
    paths = doc.get("paths", {}) if ok and isinstance(doc, dict) else {}
    if not paths:
        ctx.add(a, "API specification", CONFIGURED, FAIL, f"not available: {doc}", "GET opencode/doc")
    else:
        ctx.add(a, "API specification", CONFIGURED, PASS,
                f"{len(paths)} routes, OpenAPI {doc.get('openapi')}", "GET opencode/doc")
        for method, path, label in REQUIRED_ROUTES:
            present = method in (paths.get(path) or {})
            ctx.add(a, f"{method.upper()} {path}", CONFIGURED, PASS if present else FAIL,
                    label + ("" if present else ": missing from the spec"), "API spec")
    for path, label in (("session/status", "session status"), ("permission", "pending permissions"),
                        ("question", "pending questions")):
        ok, data = ctx.get("opencode", path)
        ctx.add(a, f"GET /{path}", WORKING, PASS if ok else FAIL,
                f"{label} readable" if ok else str(data), f"GET opencode/{path}")
    ctx.add(a, "session creation and prompts", WORKING, UNVERIFIED,
            "not exercised: creating sessions or sending prompts changes state", "")
    if ctx.s.check_events:
        try:
            frame = ctx.http.event_frame(5)
            ctx.add(a, "event stream", WORKING, PASS, f"connected, first frame {frame}",
                    "GET opencode/event (read for one frame, then closed)")
        except (SafetyError, Exception) as exc:  # noqa: BLE001
            ctx.add(a, "event stream", WORKING, FAIL, ctx.scrub(str(exc)) or type(exc).__name__,
                    "GET opencode/event")
    else:
        ctx.add(a, "event stream", WORKING, SKIPPED, "use --check-events to test it", "")
    ok, mcp = ctx.get("opencode", "mcp")
    if ok and isinstance(mcp, dict):
        ctx.add(a, "MCP servers (OpenCode)", CONFIGURED, PASS if mcp else NA,
                ", ".join(f"{k}: {v.get('status') if isinstance(v, dict) else v}"
                          for k, v in mcp.items()) or "none", "GET opencode/mcp")
    ok, wmcp = ctx.get("root", f"workspace/{ctx.http.workspace}/mcp")
    if ok and isinstance(wmcp, dict):
        items = wmcp.get("items") or []
        sync = (wmcp.get("engineSync") or {}).get("status")
        ctx.add(a, "MCP servers (workspace)", CONFIGURED, PASS if items else NA,
                f"{len(items)} servers; engine sync {sync}", "GET /workspace/<id>/mcp")


# ------------------------------------------------------------------ monitoring

def check_monitoring(ctx: Context) -> None:
    a = "monitoring"
    if _workspace_ready(ctx, a):
        from scripts.monitor import EventMonitor
        lines: list[str] = []
        mon = EventMonitor(None, log=lines.append, fetch=ctx.http.fetch)
        mon.resync()                                    # GET-only reconcile
        st = mon.state
        busy = {s: k for s, k in st.statuses.items() if k != "idle"}
        ctx.add(a, "current activity", INFO,
                WARN if st.pending_permissions or st.pending_questions else PASS,
                f"{len(st.pending_permissions)} pending permission(s), "
                f"{len(st.pending_questions)} pending question(s), {len(busy)} busy session(s)",
                "monitor.resync (GET permission, question, session/status)")
    root = ctx.s.project
    logs = [p for p in ("logs", "log") if (root / p).is_dir()]
    ctx.add(a, "log folder", CONFIGURED, PASS if logs else NA,
            ", ".join(logs) or "none", "project folder")
    runs = list(root.glob("outputs/*/run.json"))[:500]
    ctx.add(a, "run records", CONFIGURED, PASS if runs else NA,
            f"{len(runs)} run.json files" if runs else "none", "outputs/*/run.json")
    if ctx.s.usage_url:
        try:
            health = http_get_json(ctx.s.usage_url)
            ctx.add(a, "usage tracker", WORKING, PASS if isinstance(health, dict) and health.get("ok")
                    else WARN, "AI Usage Monitor reachable", f"GET {ctx.s.usage_url}")
        except (SafetyError, Exception):  # noqa: BLE001
            ctx.add(a, "usage tracker", WORKING, WARN,
                    "not reachable (stopped?); usage reporters fall back to their spool",
                    f"GET {ctx.s.usage_url}")
    ctx.add(a, "error, timeout and recovery handling", WORKING, UNVERIFIED,
            "judged from code and tests, not by the assessment", "")


# ------------------------------------------------------------------ security

def check_openwork_security(ctx: Context) -> None:
    a = "security"
    files = []
    if ctx.token_file and ctx.token_file.exists():
        files.append(("OpenWork token file", ctx.token_file))
    files += [("provider credential store", p) for p in credential_stores(ctx.config_dir, ctx.s.home)]
    for label, path in files:
        mode = mode_of(path)
        bad = mode is not None and bool(mode & 0o077)
        ctx.add(a, label, CONFIGURED, FAIL if bad else PASS,
                f"mode {mode:o}" + (": readable by other users; should be 600" if bad else ""),
                str(path))
    home = ctx.s.home.resolve()
    for w in ctx.workspaces:
        try:
            p = Path(w.get("path") or "").resolve()
        except OSError:
            continue
        broad = p in (home, Path("/")) or p == home.parent
        ctx.add(a, f"workspace {w.get('id')} boundary", CONFIGURED, WARN if broad else PASS,
                f"{p}" + (": very wide; agents there can reach the whole folder" if broad else ""),
                "GET /workspaces")
    if len(ctx.workspaces) > 1 and credential_stores(ctx.config_dir, ctx.s.home):
        ctx.add(a, "shared provider keys", CONFIGURED, WARN,
                f"provider keys apply to all {len(ctx.workspaces)} workspaces "
                "(usage and billing are shared)", "credential store is global")
