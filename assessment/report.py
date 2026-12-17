"""Readable Markdown and JSON reports."""

from __future__ import annotations

import json

from assessment.model import (
    AREAS, FAIL, LEVELS, UNVERIFIED, WARN, Report,
)

ICON = {"PASS": "PASS", "WARN": "WARN", "FAIL": "**FAIL**", "UNVERIFIED": "unverified",
        "SKIPPED": "skipped", "N/A": "n/a", None: "–"}


def _cell(text: str) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def to_markdown(report: Report) -> str:
    m = report.meta
    out = [
        f"# System Assessment: {m.get('project')}",
        "",
        f"- **Host:** {m.get('host')}  ",
        f"- **Date:** {m.get('date')}  ",
        f"- **OpenWork gateway:** {m.get('openwork_url')} ({m.get('url_source')})  ",
        f"- **Workspace:** {m.get('workspace') or 'none'}  ",
        f"- **Areas:** {', '.join(m.get('areas', []))}",
        "",
        "Read-only: GET requests to an allowlist only, a fixed list of version/status "
        "commands, no sessions, prompts, permission replies or configuration changes. "
        "Secret values are never read into this report.",
        "",
        f"**Result:** {report.count(FAIL)} failed, {report.count(WARN)} warnings, "
        f"{report.count(UNVERIFIED)} unverified, {report.count('PASS')} passed.",
        "",
        "## Summary",
        "",
        "| Area | Installed | Configured | Working |",
        "| --- | --- | --- | --- |",
    ]
    for area, levels in report.summary().items():
        out.append(f"| {AREAS[area]} | " + " | ".join(ICON[levels[l]] for l in LEVELS) + " |")

    attention = [c for c in report.checks if c.status in (FAIL, WARN)]
    out += ["", "## Needs attention", ""]
    out += [f"- **{c.status}** {AREAS[c.area]} / {c.component}: {c.detail}" for c in attention] \
        or ["- Nothing failed or needs attention."]

    unverified = [c for c in report.checks if c.status == UNVERIFIED]
    out += ["", "## Not verified automatically", ""]
    out += [f"- {AREAS[c.area]} / {c.component}: {c.detail}" for c in unverified] or ["- None."]

    for area in AREAS:
        checks = report.by_area(area)
        if not checks:
            continue
        out += ["", f"## {AREAS[area]}", "", "| Component | Level | Status | Finding | Evidence |",
                "| --- | --- | --- | --- | --- |"]
        out += [f"| {_cell(c.component)} | {c.level} | {ICON[c.status]} | {_cell(c.detail)} | "
                f"{_cell(c.evidence)} |" for c in checks]
    return "\n".join(out) + "\n"


def to_json(report: Report) -> str:
    return json.dumps(report.to_dict(), indent=2) + "\n"
