# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A local lab for orchestrating OpenCode agents through the **OpenWork** server gateway from Python, with a human in the loop for every permission request. Python is only the orchestrator: it talks to the OpenWork gateway, and OpenWork/OpenCode creates the sessions, builds the agent prompts, enforces permission rules, calls the model provider and emits `/event`. Python never calls a model provider directly and never holds a provider API key.

The working workflow is a two-agent collaboration: a **Researcher** writes a structured report on a topic, and a **Critic** reviews it (`scripts/orchestrator.py`).

## Running

Python 3.14 (system `python3.14`; a `.venv/` is optional and may not exist), standard library only (`urllib`, `json`, `pathlib`, `threading`). There are no third-party dependencies, no `requirements.txt` or `pyproject.toml`, and no linter or build step.

Tests use stdlib `unittest` (pytest is not installed) and live in `tests/`. They mock `urlopen`, `request`, `TOKEN_FILE`, the session API and the monitor, so they **never contact OpenWork** or read the real token. Keep it that way. `tests/__init__.py` also points `AI_USAGE_URL`/`AI_USAGE_SPOOL` at a dead address and a temp folder, so tests can never report to the real AI Usage Monitor. In code, resolve injectable dependencies at call time (`fetch = fetch or request`), not as default arguments, or `patch()` in tests will not reach them.

```bash
python -m unittest discover -s tests -t .                                    # all tests
python -m unittest tests.test_orchestrator                                   # one file
python -m unittest tests.test_sessions.CreateSessionTests.test_posts_payload_and_returns_session_data  # one test
```

```bash
source .venv/bin/activate                         # only if a .venv exists; otherwise use python3.14
python -m scripts.preflight                       # read-only pre-run check (exit 0 ready, 1 not ready); setup steps in docs/SETUP.md
python -m scripts.orchestrator                    # preview only: roles, models, prompt size; sends nothing
python -m scripts.orchestrator --live             # one Researcher -> Critic run (needs explicit approval)
python -m scripts.monitor [--session ID]          # read-only event monitor (whole workspace or one session tree)
python -m assessment --project PATH [--check-events] [--save DIR]   # read-only system assessment (any project)
python -m scripts.gateway_probe                   # read-only GETs: health, whoami, workspaces, providers, agents, MCP
python -m scripts.boundary_test                   # live permission-boundary test, 3 prompts (needs explicit approval)
python -m scripts.inspect_api                     # dumps session/event/permission ops + schemas from /opencode/doc
```

Orchestrator options: `--topic TEXT` or `--topic-file PATH` (UTF-8, at most 50,000 chars), `--timeout SECONDS` (per agent turn, default 300), `--handoff-delay SECONDS` (default 60, or `ORCHESTRATOR_HANDOFF_DELAY`). Each live run writes `outputs/orchestrator_<stamp>/` (`research_report.md`, `critic_review.md`, `run.json`) and `logs/orchestrator_<stamp>.log`. Exit codes: 0 completed, 1 failed, 2 paused.

**Import convention:** `scripts/` is a package. Use package-style imports (`from scripts.config import GATEWAY_URL`) and run entry points from the project root with `python -m scripts.<module>`, never `python scripts/<file>.py`.

Everything live needs a running OpenWork server with this folder added as a workspace. Nothing machine-specific is hard-coded: `config.py` finds OpenWork's config folder (release build, then dev build), reads the gateway port from `openwork-server-state.json` and the token file from that folder, at import, from local files only. The workspace ID is looked up from the server by project path on first use (`gateway.lab_workspace()`, one GET `/workspaces`, cached). Overrides: `OPENWORK_CONFIG_DIR`, `OPENWORK_URL`, `OPENWORK_TOKEN_FILE`, `OPENWORK_WORKSPACE`. Any of `GATEWAY_URL`, `TOKEN_FILE`, `WORKSPACE_ID` can be `None`; `gateway` then raises a `GatewayError` naming the variable to set. Code imports settings from `config.py` (`GATEWAY_URL`, `WORKSPACE_ID`, `TOKEN_FILE`, `PROVIDER_ID`/`MODEL_ID`, `*_DIR` paths) and never hard-codes a port, workspace ID or config path. `tests/__init__.py` points discovery at a throwaway config folder (port 9, no token file, workspace `ws_tests`), so tests never see the real settings.

## Architecture

- `config.py`: settings (OpenWork discovery as above, default model, folders). Never contacts OpenWork. The assessment reuses its discovery functions.
- `gateway.py`: `request()` for `/w/<workspace>/opencode/*` with the client token, `listen_events()` for the SSE stream, and `lab_workspace()` (the project's workspace ID). Never prints the token.
- `sessions.py`: session operations. The **older routes** run agents: `POST session` (body `{title, agent, model: {id, providerID}, permission: [rules]}`), `POST session/{id}/prompt_async` (body `{agent, model: {providerID, modelID}, parts}`), `GET session/{id}/message`, `POST session/{id}/abort`, `GET session/status`. The v2 `api/session` prompt routes record a prompt but never run the agent; don't use them for agent work. Also `redact_secrets` / `summarize_status` for provider diagnostics.
- `agents.py`: roles as data (`AgentSpec`): instructions, OpenWork agent (`openwork`), provider/model per role (Researcher `google/gemini-2.5-flash`, Critic `anthropic/claude-haiku-5-5`; constants at the top of the file), permission rules (`DENY_ALL_TOOLS`), required output sections, and the handoff markers.
- `monitor.py`: `EventMonitor` (privacy-safe `Record`s from `/event`: IDs, types, statuses, error names; never text, tool input/output or patterns), `resync()` (GET-only reconcile after reconnect, including subagents), `run_listener()` (reconnect with backoff), `BackgroundMonitor` (daemon thread for orchestrators).
- `orchestrator.py`: Researcher -> Critic run. Starts one monitor for the whole workspace **before** creating sessions, filters to its own sessions and their subagents, sends each prompt exactly once, validates and saves outputs, waits an interruptible handoff delay, and always stops the monitor.
- `usage.py`: reports each session's token usage (from OpenWork's message `tokens`) to the AI Usage Monitor (`POST 127.0.0.1:3099/api/events`, project `ai-orchestration-lab`, feature `orchestrator/<role>`, `event_uid` `openwork:<message id>` so re-reporting never double-counts). Falls back to the monitor's spool when it is down; never raises. The orchestrator calls it after every run; backfill with `python -m scripts.usage outputs/orchestrator_*/run.json`. Prices live in the monitor's `model_prices` table.
- `assessment/` (package, `python -m assessment`): read-only system assessment to run before any new orchestration project, on this or another machine. Eight areas (OS, project dev environment, OpenWork, providers, agents, communication, monitoring, security); each check reports installed / configured / working as PASS, WARN, FAIL, UNVERIFIED, SKIPPED or N/A, with evidence. Discovers OpenWork (config folder, gateway port, token file) and matches the workspace by project path. Safety is enforced in `assessment/safety.py`: `SafeHttp` sends GET only to an allowlist of paths (no sessions, prompts, permission replies, auth or dispose), `run_command` runs only allowlisted read-only commands without a shell, `.env` files and credential stores yield names only, and every reported string is scrubbed. Options: `--areas`, `--workspace`, `--openwork-url`, `--token-file`, `--require-model PROVIDER/MODEL`, `--format md|json`, `--save DIR` (mode 600). Exit 1 if any check FAILs. `gateway.request`, `request_root`, `listen_events` and `load_client_token` accept optional `base_url` / `workspace` / `token_file` for this.
- `preflight.py`: read-only pre-run checklist (Python, OpenWork config/token file and its mode, gateway `/health` and `/whoami`, `lab_workspace()`, each role's provider connected and model in catalog from `agents.py`, optional usage monitor), each failure with a fix; later checks skip when an earlier one fails. GET only. Keep it in step with `docs/SETUP.md`.
- `boundary_test.py`: live Stage 3 test. A canary file in `inbox/` holds a random code; sessions on Claude Haiku are asked to read it with (A) deny-all, (B) deny-all then allow `read` (control), (C) allow `read` then deny-all. Never answers permission requests (records and aborts), never logs the code or message text, deletes the canary, reports usage. Passed 2026-12-17: deny-all offers the model no tools, and the last matching rule wins.
- `event_handler.py`, `test_events.py`, `test_permission_event.py`, `inspect_*.py`, `preview_session.py`, `gateway_probe.py`: earlier exploration and test scripts.

Gateway URL shapes: server-level endpoints sit at the root (`/health`, `/whoami`, `/workspaces`). OpenCode's API is proxied under `/w/<ws>/opencode/...` (`/doc`, `/provider`, `/agent`, `/session...`, `/event`, `/permission`, `/question`, `/auth/{provider}`, `/instance/dispose`).

Event stream facts: use `/event` (`/api/event` drops events at run start). Permission reply events carry no permission type (the monitor fills it in from the earlier ask). Rejecting one permission request rejects the session's other pending ones too.

Model providers are configured in OpenWork, not here: keys live in OpenWork's own credential store (`PUT /auth/{provider}`, then `POST instance/dispose` to reload), shared by all workspaces. With deny-all rules OpenCode sends the provider no tools, so a model that still tries a tool call can fail the turn with a provider error (seen on Groq) rather than a permission request.

Course materials for a trainer-led class are in `docs/course/` (trainer guide, student workbook, design template). They quote commands, file names, model constants and error messages; keep them in step when those change.

Runtime folders `inbox/`, `outputs/`, `logs/` and `shared/` are kept in git through `.gitkeep`; their contents are ignored.

## Hard rules

- **Credentials:** use only the `clientToken`, read from OpenWork's `openwork-server-tokens.json` (`credentials.clientToken`, path from `config.TOKEN_FILE`) at run time. Never hard-code, print or log it, or any provider API key or `.env` value. Redact token-like strings from any output.
- **Permission replies:** never automatic. Only `"once"` or `"reject"`, never `"always"`, and only on an explicit human decision. The orchestrator never replies: on a permission request or question it pauses and leaves the request pending.
- **No automatic retries:** each agent prompt is sent once. A session error fails the run; a provider retry or timeout fails it and aborts the still-running session.
- **Live operations need explicit approval each time:** every live prompt, live run, permission reply, abort outside the orchestrator's safeguards, and OpenWork configuration change. Tests and development work stay offline.
- **Agents are text-only:** role sessions are created with `DENY_ALL_TOOLS`.
- **Probes stay read-only:** use GET requests only.
- Raw API captures (`*.response.json`, `*_dump.json`, `doc_output.txt`) are gitignored because they may contain secrets or private data. Don't commit them or rename them to dodge the ignore rules.
