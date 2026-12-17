"""Area: development environment of the project folder, plus the
project-level security checks. Reads names, counts and metadata only;
file contents are never reported."""

from __future__ import annotations

import fnmatch
import json
import os
from pathlib import Path

from assessment.context import Context
from assessment.model import (
    CONFIGURED, FAIL, INFO, INSTALLED, NA, PASS, UNVERIFIED, WARN, WORKING,
)
from assessment.safety import env_names, mode_of

SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "env", "__pycache__",
             ".mypy_cache", ".pytest_cache", "dist", "build", ".next", ".nuxt",
             "site-packages"}
MAX_FILES = 20000

STACK_MARKERS = {
    "package.json": "Node.js", "pnpm-lock.yaml": "pnpm", "yarn.lock": "Yarn",
    "requirements.txt": "Python (requirements)", "pyproject.toml": "Python (pyproject)",
    "setup.py": "Python (setup.py)", "Pipfile": "Pipenv",
    "docker-compose.yml": "Docker Compose", "docker-compose.yaml": "Docker Compose",
    "compose.yml": "Docker Compose", "Dockerfile": "Docker",
    "alembic.ini": "Alembic migrations", "Makefile": "Make",
    "build.gradle": "Gradle", "build.gradle.kts": "Gradle (Kotlin)", "pom.xml": "Maven",
    "Cargo.toml": "Rust", "go.mod": "Go", "CMakeLists.txt": "CMake",
    "opencode.json": "OpenCode config", "opencode.jsonc": "OpenCode config",
}
DOC_FILES = ("README.md", "README", "CLAUDE.md", "AGENTS.md", "GEMINI.md")
TEST_PATTERNS = ("test_*.py", "*_test.py", "*.test.js", "*.test.ts", "*.spec.js",
                 "*.spec.ts", "*Test.java", "*Test.kt", "*_test.go")
SECRET_FILE_PATTERNS = (".env", ".env.*", "*.pem", "*.key", "*token*.json",
                        "*credential*", "*secret*", "id_rsa*", "*.p12", "*.pfx")
SAFE_SECRET_NAMES = (".env.example", ".env.sample", ".env.template")
# Frontend build variables with these prefixes are public by design (bundled
# into the browser app), so a tracked file holding only them is not a leak.
PUBLIC_ENV_PREFIXES = ("VITE_", "NEXT_PUBLIC_", "REACT_APP_", "NUXT_PUBLIC_", "EXPO_PUBLIC_")


def walk(root: Path):
    """(dirpath, dirnames, filenames) below root, skipping dependency and
    cache folders, stopping after MAX_FILES files."""
    seen = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        seen += len(filenames)
        yield Path(dirpath), dirnames, filenames
        if seen > MAX_FILES:
            return


def _venvs(root: Path) -> list[tuple[Path, str]]:
    out = []
    for name in (".venv", "venv", "env"):
        cfg = root / name / "pyvenv.cfg"
        for candidate in [cfg, *root.glob(f"*/{name}/pyvenv.cfg")]:
            if candidate.exists():
                version = "?"
                for line in candidate.read_text(errors="replace").splitlines():
                    if line.split("=")[0].strip() in ("version", "version_info"):
                        version = line.split("=", 1)[1].strip()
                out.append((candidate.parent, version))
    return sorted(set(out))


def _dependency_counts(root: Path) -> list[str]:
    found = []
    for req in sorted(root.glob("**/requirements*.txt"))[:10]:
        if any(part in SKIP_DIRS for part in req.parts):
            continue
        lines = [l for l in req.read_text(errors="replace").splitlines()
                 if l.strip() and not l.lstrip().startswith(("#", "-"))]
        found.append(f"{req.relative_to(root)}: {len(lines)} packages")
    for pkg in sorted(root.glob("**/package.json"))[:10]:
        if any(part in SKIP_DIRS for part in pkg.parts):
            continue
        try:
            data = json.loads(pkg.read_text())
            deps = len(data.get("dependencies", {})) + len(data.get("devDependencies", {}))
            installed = (pkg.parent / "node_modules").is_dir()
            found.append(f"{pkg.relative_to(root)}: {deps} packages"
                         f" ({'installed' if installed else 'node_modules missing'})")
        except (OSError, ValueError):
            pass
    pyproject = root / "pyproject.toml"
    if pyproject.exists():
        try:
            import tomllib
            deps = tomllib.loads(pyproject.read_text()).get("project", {}).get("dependencies", [])
            found.append(f"pyproject.toml: {len(deps)} dependencies")
        except (OSError, ValueError):
            pass
    return found


def check_project(ctx: Context) -> None:
    a, root = "dev", ctx.s.project
    if not root.is_dir():
        ctx.add(a, "project folder", INSTALLED, FAIL, "does not exist", str(root))
        return
    ctx.add(a, "project folder", INSTALLED, PASS, str(root), "filesystem")

    # git
    res = ctx.command("git-is-repo", root)
    if res.missing:
        ctx.add(a, "version control", INSTALLED, NA, "git not installed")
    elif not res.ok:
        ctx.add(a, "version control", CONFIGURED, WARN, "not a git repository", "git rev-parse")
    else:
        branch = ctx.command("git-branch", root).out or "?"
        commits = ctx.command("git-commits", root)
        dirty = ctx.command("git-dirty", root).out
        remote = ctx.command("git-remote", root).out
        last = ctx.command("git-last", root).out
        n_dirty = len([l for l in dirty.splitlines() if l.strip()])
        ctx.add(a, "version control", CONFIGURED, PASS,
                f"branch {branch}, {commits.out if commits.ok else 0} commits, last {last or 'none'}, "
                f"{n_dirty} uncommitted change(s)", "git")
        ctx.add(a, "git remote", CONFIGURED, PASS if remote else WARN,
                f"remotes: {', '.join(remote.split())}" if remote
                else "no remote: no off-machine copy", "git remote")

    # stack, docs, structure
    markers = sorted({STACK_MARKERS[f.name] for f in root.iterdir()
                      if f.is_file() and f.name in STACK_MARKERS})
    def subdirs(folder: Path) -> list[Path]:
        return [d for d in folder.iterdir() if d.is_dir() and d.name not in SKIP_DIRS
                and not d.name.startswith(".")]
    level1 = subdirs(root)
    level2 = [d2 for d in level1 for d2 in subdirs(d)]
    sub = sorted({f"{d.relative_to(root)}/: {STACK_MARKERS[f.name]}" for d in level1 + level2
                  for f in d.iterdir() if f.is_file() and f.name in STACK_MARKERS})
    ctx.add(a, "technology stack", INFO, PASS if markers or sub else NA,
            "; ".join(markers + sub[:12]) or
            "no build or dependency files (script-only or standard-library project?)",
            "marker files")
    docs = [d for d in DOC_FILES if (root / d).exists()]
    ctx.add(a, "documentation", CONFIGURED, PASS if docs else WARN,
            ", ".join(docs) or "no README or CLAUDE.md", "top-level files")
    top = sorted(p.name + ("/" if p.is_dir() else "") for p in root.iterdir()
                 if not p.name.startswith(".") and p.name not in SKIP_DIRS)
    ctx.add(a, "top-level structure", INFO, PASS, ", ".join(top[:30]) +
            (f" (+{len(top) - 30} more)" if len(top) > 30 else ""), "directory listing")

    # environments and dependencies
    venvs = _venvs(root)
    ctx.add(a, "virtual environments", INSTALLED, PASS if venvs else NA,
            "; ".join(f"{p.relative_to(root)} (Python {v})" for p, v in venvs) or "none found",
            "pyvenv.cfg")
    deps = _dependency_counts(root)
    ctx.add(a, "dependencies", CONFIGURED, PASS if deps else NA,
            "; ".join(deps) or "no dependency files", "requirements / package.json / pyproject")

    # configuration and environment variable NAMES
    env_files, tests, scripts_count = [], 0, 0
    for dirpath, _, files in walk(root):
        for name in files:
            rel = (dirpath / name).relative_to(root)
            if name == ".env" or name.startswith(".env."):
                env_files.append(dirpath / name)
            if any(fnmatch.fnmatch(name, p) for p in TEST_PATTERNS):
                tests += 1
            if name.endswith((".sh",)) or "scripts" in rel.parts[:-1]:
                scripts_count += 1
    if env_files:
        for f in sorted(env_files)[:10]:
            names = env_names(f)
            ctx.add(a, f"env file {f.relative_to(root)}", CONFIGURED, PASS,
                    f"{len(names)} variables: {', '.join(names)}" if names else "no variables",
                    "variable names only; values never read into the report")
        examples = [f for f in env_files if f.name in SAFE_SECRET_NAMES]
        for ex in examples:
            real = ex.parent / ".env"
            if real.exists():
                missing = sorted(set(env_names(ex)) - set(env_names(real)))
                ctx.add(a, f"env completeness {real.relative_to(root)}", CONFIGURED,
                        WARN if missing else PASS,
                        f"missing from .env: {', '.join(missing)}" if missing
                        else f"all variables in {ex.name} are set", "name comparison")
    else:
        ctx.add(a, "env files", CONFIGURED, NA, "no .env files", "filesystem")
    ctx.add(a, "tests", INSTALLED, PASS if tests else WARN,
            f"{tests} test files" if tests else "no test files found", "file name patterns")
    ctx.add(a, "tests run", WORKING, UNVERIFIED,
            "not run by the assessment (running tests can have side effects); run the "
            "project's own test command", "")
    ctx.add(a, "scripts", INFO, PASS, f"{scripts_count} script files", "scripts/ and *.sh")


def check_project_security(ctx: Context) -> None:
    """Secret-looking files in the project: tracked by git? readable by
    others? and whether .gitignore covers them. Names and modes only."""
    a, root = "security", ctx.s.project
    if not root.is_dir():
        return
    secrets = [dirpath / name for dirpath, _, files in walk(root) for name in files
               if any(fnmatch.fnmatch(name, p) for p in SECRET_FILE_PATTERNS)
               and name not in SAFE_SECRET_NAMES]
    tracked = set()
    res = ctx.command("git-tracked", root)
    if res.ok:
        tracked = set(res.out.splitlines())
    ignore = (root / ".gitignore")
    ignored_rules = ignore.read_text(errors="replace") if ignore.exists() else ""
    for f in sorted(secrets)[:25]:
        rel = str(f.relative_to(root))
        mode = mode_of(f)
        problems = []
        names = env_names(f) if f.name.startswith(".env") else []
        public_only = bool(names) and all(n.startswith(PUBLIC_ENV_PREFIXES) for n in names)
        if rel in tracked:
            problems.append("tracked by git (only public frontend variables: "
                            f"{', '.join(names)})" if public_only else "TRACKED BY GIT")
        if mode is not None and mode & 0o077:
            problems.append(f"readable by others (mode {mode:o})")
        ctx.add(a, f"secret-like file {rel}", CONFIGURED,
                FAIL if "TRACKED BY GIT" in problems else (WARN if problems else PASS),
                "; ".join(problems) or f"not tracked, mode {mode:o}" if mode is not None
                else "; ".join(problems) or "not tracked", "name pattern + git ls-files + stat")
    if (root / ".git").exists():
        covers = [p for p in (".env", "logs", "*.key", "*.pem") if p in ignored_rules]
        ctx.add(a, ".gitignore", CONFIGURED, PASS if ".env" in ignored_rules else WARN,
                f"covers: {', '.join(covers) or 'none of .env, logs, *.key, *.pem'}",
                ".gitignore")
