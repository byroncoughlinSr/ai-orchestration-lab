"""python -m assessment: run a read-only system assessment.

Examples:
  python -m assessment                                  # current folder
  python -m assessment --project /development/vr-ai-construction-project
  python -m assessment --project . --check-events --save reports/
  python -m assessment --areas os,dev --format json
  python -m assessment --require-model google/gemini-2.5-flash \\
                       --require-model anthropic/claude-haiku-5-5
"""

from __future__ import annotations

import argparse
import os
import platform
import sys
from datetime import datetime
from pathlib import Path

from assessment import checks_openwork as ow
from assessment.checks_project import check_project, check_project_security
from assessment.checks_system import check_os
from assessment.context import Context, Settings
from assessment.model import AREAS, FAIL, Report
from assessment.report import to_json, to_markdown

RUNNERS = (   # in order; openwork runs first among the OpenWork areas (discovery)
    ("os", check_os),
    ("dev", check_project),
    ("openwork", ow.check_openwork),
    ("providers", ow.check_providers),
    ("agents", ow.check_agents),
    ("comms", ow.check_comms),
    ("monitoring", ow.check_monitoring),
    ("security", lambda ctx: (check_project_security(ctx), ow.check_openwork_security(ctx))),
)
NEEDS_OPENWORK = {"providers", "agents", "comms", "monitoring", "security"}


def run(settings: Settings, **ctx_kwargs) -> tuple[Report, Context]:
    report = Report(meta={
        "project": str(settings.project),
        "host": platform.node(),
        "date": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "areas": list(settings.areas),
    })
    ctx = Context(settings, report, **ctx_kwargs)
    report.meta.update(openwork_url=ctx.base_url, url_source=ctx.url_source)
    wanted = set(settings.areas)
    for area, fn in RUNNERS:
        # OpenWork discovery also runs (quietly) when only later areas are asked for
        if area == "openwork" and not wanted & ({"openwork"} | NEEDS_OPENWORK):
            continue
        if area != "openwork" and area not in wanted:
            continue
        before = len(report.checks)
        try:
            fn(ctx)
        except Exception as exc:  # noqa: BLE001  - one area must not stop the rest
            ctx.add(area, "assessment error", "info", FAIL,
                    f"{type(exc).__name__}: {exc}", "assessment bug or unexpected data")
        if area == "openwork" and "openwork" not in wanted:
            del report.checks[before:]
    report.meta["workspace"] = ctx.http.workspace
    return report, ctx


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m assessment",
        description="Read-only assessment of a system before an AI orchestration project.")
    parser.add_argument("--project", type=Path, default=Path.cwd(),
                        help="project folder to assess (default: current folder)")
    parser.add_argument("--areas", default=",".join(AREAS),
                        help=f"comma-separated areas (default: all): {', '.join(AREAS)}")
    parser.add_argument("--openwork-url", help="OpenWork gateway URL (default: discovered)")
    parser.add_argument("--workspace", default="auto",
                        help="OpenWork workspace ID (default: the one whose path is the project)")
    parser.add_argument("--token-file", type=Path, help="OpenWork token file (default: discovered)")
    parser.add_argument("--require-model", action="append", default=[], metavar="PROVIDER/MODEL",
                        help="a model the project needs; checked against the catalog (repeatable)")
    parser.add_argument("--check-events", action="store_true",
                        help="open the event stream read-only for up to 5 s")
    parser.add_argument("--usage-url", default="http://127.0.0.1:3099/api/health",
                        help="local usage-tracker health URL ('' to skip)")
    parser.add_argument("--format", choices=("md", "json"), default="md")
    parser.add_argument("--save", type=Path, metavar="DIR",
                        help="also save a timestamped report in DIR")
    args = parser.parse_args(argv)

    areas = tuple(a.strip() for a in args.areas.split(",") if a.strip())
    unknown = [a for a in areas if a not in AREAS]
    if unknown:
        parser.error(f"unknown area(s): {', '.join(unknown)}")
    bad = [m for m in args.require_model if m.count("/") < 1]
    if bad:
        parser.error(f"--require-model needs PROVIDER/MODEL: {', '.join(bad)}")

    settings = Settings(
        project=args.project.expanduser().resolve(), areas=areas,
        openwork_url=args.openwork_url, workspace=args.workspace,
        token_file=args.token_file, check_events=args.check_events,
        require_models=tuple(args.require_model), usage_url=args.usage_url or None)
    report, ctx = run(settings)
    text = to_json(report) if args.format == "json" else to_markdown(report)
    text = ctx.scrub(text)          # final pass; each check was already scrubbed
    print(text, end="")
    if args.save:
        args.save.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        name = f"assessment_{platform.node()}_{settings.project.name}_{stamp}.{args.format}"
        path = args.save / name
        path.write_text(text, encoding="utf-8")
        os.chmod(path, 0o600)
        print(f"\nSaved {path}", file=sys.stderr)
    return 1 if report.count(FAIL) else 0


if __name__ == "__main__":
    sys.exit(main())
