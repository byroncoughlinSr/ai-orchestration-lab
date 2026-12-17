"""Check results and the report they make up."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

# Result of one check
PASS, WARN, FAIL, UNVERIFIED, SKIPPED, NA = (
    "PASS", "WARN", "FAIL", "UNVERIFIED", "SKIPPED", "N/A")
STATUSES = (FAIL, WARN, UNVERIFIED, PASS, SKIPPED, NA)   # worst first

# What a check establishes about a component
INSTALLED, CONFIGURED, WORKING, INFO = "installed", "configured", "working", "info"
LEVELS = (INSTALLED, CONFIGURED, WORKING)

AREAS = {
    "os": "Operating environment",
    "dev": "Development environment",
    "openwork": "OpenWork environment",
    "providers": "AI providers and models",
    "agents": "Agent environment",
    "comms": "Communication and integration",
    "monitoring": "Monitoring and reliability",
    "security": "Security",
}


@dataclass
class Check:
    area: str            # key of AREAS
    component: str       # e.g. "docker", "gateway", "provider google"
    level: str           # installed / configured / working / info
    status: str          # PASS / WARN / FAIL / UNVERIFIED / SKIPPED / N/A
    detail: str = ""     # short, redacted finding
    evidence: str = ""   # command, route or file it came from

    def __post_init__(self) -> None:
        if self.area not in AREAS:
            raise ValueError(f"unknown area {self.area!r}")
        if self.status not in STATUSES:
            raise ValueError(f"unknown status {self.status!r}")
        if self.level not in (*LEVELS, INFO):
            raise ValueError(f"unknown level {self.level!r}")


def worst(statuses: list[str]) -> str | None:
    """The most serious status in the list (FAIL > WARN > UNVERIFIED > PASS
    > SKIPPED > N/A), or None when empty."""
    for s in STATUSES:
        if s in statuses:
            return s
    return None


@dataclass
class Report:
    meta: dict[str, Any] = field(default_factory=dict)
    checks: list[Check] = field(default_factory=list)

    def add(self, *args: Any, **kwargs: Any) -> Check:
        check = Check(*args, **kwargs)
        self.checks.append(check)
        return check

    def by_area(self, area: str) -> list[Check]:
        return [c for c in self.checks if c.area == area]

    def summary(self) -> dict[str, dict[str, str | None]]:
        """Area -> level -> worst status at that level."""
        out = {}
        for area in AREAS:
            checks = self.by_area(area)
            if not checks:
                continue
            out[area] = {lvl: worst([c.status for c in checks if c.level == lvl])
                         for lvl in LEVELS}
        return out

    def count(self, status: str) -> int:
        return sum(1 for c in self.checks if c.status == status)

    def to_dict(self) -> dict[str, Any]:
        return {"meta": self.meta, "summary": self.summary(),
                "checks": [asdict(c) for c in self.checks]}
