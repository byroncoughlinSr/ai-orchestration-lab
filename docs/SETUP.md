# Setup and pre-run check

Do these steps once on each machine before the first live run. Then run the pre-run check
(`python3 -m scripts.preflight`) before every live run. It tells you whether the machine is ready, and for
each problem it finds it tells you how to fix it.

## What you need

| Item | Needed for | Notes |
| --- | --- | --- |
| Linux | everything | Developed and tested on Ubuntu. macOS and Windows should work but have not been tested. |
| Python 3.14 | everything | Standard library only: nothing to install with pip. |
| git | getting the project | |
| OpenWork desktop app | live runs | Runs the agents. The project talks only to OpenWork, never to a model provider. |
| Google AI (Gemini) API key | live runs | The Researcher uses `google/gemini-2.5-flash`. |
| Anthropic API key | live runs | The Critic uses `anthropic/claude-haiku-5-5`. |
| AI Usage Monitor | optional | Records token usage. Without it, runs still work. |

The tests and the orchestrator's preview mode need only Python.

## 1. Get the project

```bash
git clone <repository URL> ai-orchestration-lab
cd ai-orchestration-lab
```

Run every command in this guide from the project folder.

## 2. Check Python

```bash
python3 --version        # needs 3.14 or later
```

If `python3` is older but `python3.14` is installed, use `python3.14` in place of `python3` in every
command. A virtual environment is optional because there are no packages to install. If you want one:

```bash
python3.14 -m venv .venv && source .venv/bin/activate
```

Confirm the code works on its own. The tests never contact OpenWork:

```bash
python3 -m unittest discover -s tests -t .
```

## 3. Install and start OpenWork

1. Install the [OpenWork](https://github.com/different-ai/openwork) desktop app.
2. Start it, and keep it running whenever you use the project.

When OpenWork starts, it creates its config folder (`~/.config/com.differentai.openwork` on Linux). The
folder holds the client token file (`openwork-server-tokens.json`) and the gateway's current port
(`openwork-server-state.json`). The project finds both automatically. You don't need to copy a token or
port anywhere.

## 4. Make the token file private

The token file gives full access to your OpenWork server, so only your user account should be able to read
it:

```bash
chmod 600 ~/.config/com.differentai.openwork/openwork-server-tokens.json
```

OpenWork may rewrite the file with looser permissions, for example when it issues a new token. The pre-run
check catches that.

## 5. Add this project as a workspace

In OpenWork, add the project folder (the folder you cloned into) as a workspace. Choose the exact folder:
not a parent folder, and not a link to it. The project finds its workspace by matching this folder, so
the workspace ID does not need to go into any file.

## 6. Connect the model providers

In OpenWork's provider settings, add an API key for each provider the roles use:

- **Google** (`google`), for the Researcher. Get a key from Google AI Studio.
- **Anthropic** (`anthropic`), for the Critic. Get a key from the Anthropic Console.

OpenWork keeps the keys in its own credential store, shared by all of its workspaces. Never put API keys
in this project: no `.env` file, no settings file. To use different models, change the constants at the
top of `scripts/agents.py`. The pre-run check then checks those models instead.

## 7. Optional: start the AI Usage Monitor

After each run, the orchestrator reports token usage to the AI Usage Monitor at `http://127.0.0.1:3099`.
If the monitor isn't running, the usage is saved to its spool folder and the run is not affected. To turn
reporting off, set `AI_USAGE_DISABLED=1`.

## Pre-run check

```bash
python3 -m scripts.preflight
```

It only reads. It sends GET requests only, creates no sessions, sends no prompts, changes no settings and
never prints the token. It exits 0 when the machine is ready and 1 when something needs fixing.

| Check | What it confirms | If it fails |
| --- | --- | --- |
| Python | version 3.14 or later (a warning only) | Use `python3.14`. |
| OpenWork installed | OpenWork's config folder exists | Install OpenWork and start it once (step 3). |
| Token file | the client token file exists | Start OpenWork once (step 3). |
| Token file private | only your account can read the token file | `chmod 600` it (step 4). |
| OpenWork running | the gateway answers `GET /health` | Start OpenWork and wait until it has loaded. |
| Token accepted | the gateway accepts the token (`GET /whoami`) | Restart OpenWork so it writes a fresh token. |
| Project workspace | OpenWork has a workspace for this exact folder | Add the folder as a workspace (step 5). |
| Researcher model, Critic model | each role's provider is connected and offers its model | Add the provider's key in OpenWork (step 6), or fix the model in `scripts/agents.py`. |
| AI Usage Monitor | the usage monitor answers (optional, a warning only) | Start it, or ignore the warning (step 7). |

When one check fails, the checks that depend on it are skipped. Fix the first failure, then run the check
again.

A connected provider still doesn't prove its key works. Only a real model call can prove that, and the
check never makes one. A wrong or expired key shows up in the first live run as a session error.

Example of a machine that still needs its provider keys:

```
  PASS  Python                       3.14.4
  PASS  OpenWork installed           /home/you/.config/com.differentai.openwork
  PASS  Token file                   /home/you/.config/com.differentai.openwork/openwork-server-tokens.json
  PASS  Token file private           mode 600
  PASS  OpenWork running             http://127.0.0.1:42249, server 0.18.81
  PASS  Token accepted
  PASS  Project workspace            ws_33e5179fd174
  FAIL  Researcher model             google/gemini-2.5-flash: provider google not connected
                                     Fix: In OpenWork, add an API key for the google provider. ...
  ...
Result: NOT READY, 2 problem(s) to fix (see Fix lines above).
```

## First run

When the check says **READY**:

```bash
python3 -m scripts.orchestrator                          # preview: roles, models, prompt size; sends nothing
python3 -m scripts.orchestrator --live --topic "..."     # a real run: sends prompts to both models (costs tokens)
```

The results go to `outputs/orchestrator_<timestamp>/` and the log to `logs/`. If an agent asks for a
permission, the run pauses (exit code 2) and leaves the request for you to approve or reject. It never
answers on its own.

## When OpenWork isn't found automatically

Set any of these environment variables to override what the project finds:

| Variable | Sets | Example |
| --- | --- | --- |
| `OPENWORK_CONFIG_DIR` | OpenWork's config folder | `~/Library/Application Support/com.differentai.openwork` |
| `OPENWORK_URL` | the gateway address | `http://127.0.0.1:42249` |
| `OPENWORK_TOKEN_FILE` | the client token file | `/path/to/openwork-server-tokens.json` |
| `OPENWORK_WORKSPACE` | the workspace ID | `ws_...` |

## Troubleshooting

- **"OpenWork running" fails although the app is open:** OpenWork may still be starting. Wait, then run
  the check again. The gateway's port can change between OpenWork restarts. The project reads it fresh
  on every run, so you don't need to change anything.
- **"Project workspace" fails although you added it:** the workspace must point at this exact folder.
  If you opened the project through a symbolic link, or added a parent folder, add the real project
  folder instead. If you have both the regular and the dev build of OpenWork, check that the workspace is
  in the one that is running.
- **A model fails with "does not offer this model":** the provider has renamed or retired that model.
  Choose a current one and update `scripts/agents.py`.
- **More detail:** `python3 -m assessment --project .` runs the full read-only system assessment
  (operating system, tools, OpenWork, agents, API routes, monitoring and security), with evidence for
  each finding.
