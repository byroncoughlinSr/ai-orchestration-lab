"""Read-only system assessment for AI orchestration projects.

Run before starting a new orchestration project to establish what already
exists: operating system and tools, the project's development environment,
OpenWork and OpenCode, AI providers and models, agents, communication
routes, monitoring and security.

Safety, enforced in code (see assessment.safety):
  - network: GET only, to a fixed allowlist of paths; no sessions, prompts,
    permission replies or configuration changes
  - commands: a fixed list of read-only version/status commands, no shell
  - secrets: tokens, API keys and .env values are never read into the
    report; every line of output is redacted

Usage:  python -m assessment --help
"""
