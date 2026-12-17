# AI Orchestration Lab

A small Python lab for orchestrating [OpenCode](https://opencode.ai) agents through an
[OpenWork](https://github.com/different-ai/openwork) server, with a person in the loop for every
permission request.

This is a **learning project** for teaching AI orchestration concepts through hands-on experiments, not
production software. The [Training Guide](docs/TRAINING_GUIDE.md) explains the goals, the architecture,
what was learned at each stage, and exercises.

Python only orchestrates here. It talks to the OpenWork gateway, and OpenWork/OpenCode creates the
sessions, builds the agent prompts, enforces the permission rules, calls the model provider and emits
events. The Python code never calls a model provider directly and never holds a provider API key.

## What it does

- **Researcher → Critic run** (`scripts/orchestrator.py`): a Researcher agent writes a structured report on
  a topic, then a Critic agent reviews it. Each agent can use its own provider and model. The outputs
  are checked for their required sections and saved.
- **Event monitor** (`scripts/monitor.py`): follows OpenWork's event stream for a whole workspace or one
  session tree. It records only IDs, types, statuses and error names, never message text or tool
  input/output. After a reconnect it catches up using read-only requests.
- **System assessment** (`python -m assessment`): a read-only check to run before starting a new
  orchestration project, on this machine or another one. It covers eight areas (OS, project dev
  environment, OpenWork, providers, agents, communication, monitoring and security), and each check
  reports PASS, WARN, FAIL, UNVERIFIED, SKIPPED or N/A with evidence.
- **Usage reporting** (`scripts/usage.py`): sends each session's token counts to a local usage monitor.
  If the monitor is down, it never fails the run.

## Requirements

- Python 3.14. Only the standard library is used: there are no third-party dependencies and nothing to
  install.
- A running OpenWork server, by default at `http://127.0.0.1:40943`, with a workspace for this project.
- Model providers set up in OpenWork. Their API keys live in OpenWork's own credential store, not in this
  repo.

Settings (gateway address, workspace ID, token file location, default model and folders) are in
`scripts/config.py`. The roles, models and permission rules for each agent are in `scripts/agents.py`.

## Usage

Run everything from the project root as modules:

```bash
python3 -m venv .venv && source .venv/bin/activate

python -m scripts.orchestrator                  # preview only: roles, models, prompt size; sends nothing
python -m scripts.orchestrator --live           # one Researcher -> Critic run
python -m scripts.monitor [--session ID]        # read-only event monitor
python -m assessment --project PATH [--save DIR]  # read-only system assessment
python -m scripts.gateway_probe                 # read-only checks: health, workspaces, providers, agents
python -m scripts.boundary_test                 # live permission-boundary test (three short prompts)
```

Orchestrator options: `--topic TEXT`, `--timeout SECONDS` (per agent turn, default 300) and
`--handoff-delay SECONDS` (default 60). Each live run writes its report, review and `run.json` to
`outputs/orchestrator_<timestamp>/`, and a log to `logs/`. Exit codes: 0 completed, 1 failed,
2 paused for a permission request.

Assessment options include `--areas`, `--workspace`, `--openwork-url`, `--token-file`,
`--require-model PROVIDER/MODEL` and `--format md|json`. It exits with 1 if any check fails.

## Tests

```bash
python -m unittest discover -s tests -t .
```

The tests mock all network access. They never contact OpenWork, read the real token, or report to the
usage monitor.

## Safety rules

- **Credentials:** the OpenWork client token is read from OpenWork's token file at run time. It is never
  hard-coded, printed or logged, and token-like strings are redacted from output.
- **Permission requests are never answered automatically.** When an agent asks for a permission, the
  orchestrator pauses and leaves the request for a person to approve or reject.
- **Agents are text-only:** role sessions are created with rules that deny all tools.
- **No automatic retries:** each prompt is sent once. An error fails the run, and a timeout also aborts
  the still-running session.
- **Probes and the assessment are read-only.** The assessment can send GET requests only, to an allowlist
  of paths. It runs only allowlisted read-only commands, and it reports `.env` files and credential
  stores by name only.
- Raw API captures and the runtime folders (`inbox/`, `outputs/`, `logs/`, `shared/`) are kept out of git.

## Layout

```
scripts/      orchestrator, gateway client, sessions, agents, monitor, usage, probe scripts
assessment/   read-only system assessment package
tests/        unittest suite (offline)
inbox/ outputs/ logs/ shared/   runtime folders (contents ignored by git)
```

## License

MIT. See [LICENSE](LICENSE).
