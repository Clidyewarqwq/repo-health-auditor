"""Data model for a repository snapshot and its audit result.

A *snapshot* is everything the checks are allowed to look at.  Keeping
collection (GitHub API / local directory) separate from checking means
every check is a pure function that can be unit-tested with a hand-built
snapshot, and a snapshot can be saved to JSON and re-audited offline.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def parse_time(value: str | None) -> datetime | None:
    """Parse an ISO-8601 timestamp from the GitHub API (``...Z``)."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


@dataclass
class FileEntry:
    path: str
    size: int = 0


@dataclass
class WorkflowRun:
    name: str
    status: str
    conclusion: str | None
    created_at: str | None = None


@dataclass
class IssueStat:
    open_issues: int = 0
    open_pull_requests: int = 0
    oldest_open_days: float | None = None
    stale_open: int = 0  # open items untouched for > stale_days


@dataclass
class Snapshot:
    """Everything known about one repository at audit time."""

    full_name: str
    source: str = "github"  # "github" | "local"
    description: str | None = None
    homepage: str | None = None
    topics: list[str] = field(default_factory=list)
    license_spdx: str | None = None
    default_branch: str = "main"
    archived: bool = False
    fork: bool = False
    private: bool = False
    stars: int = 0
    forks: int = 0
    size_kb: int = 0
    created_at: str | None = None
    pushed_at: str | None = None
    files: list[FileEntry] = field(default_factory=list)
    readme_text: str = ""
    workflow_texts: dict[str, str] = field(default_factory=dict)
    latest_runs: list[WorkflowRun] = field(default_factory=list)
    releases: int = 0
    latest_release_at: str | None = None
    contributors: int = 0
    branch_protected: bool | None = None  # None = could not determine
    issues: IssueStat = field(default_factory=IssueStat)
    languages: dict[str, int] = field(default_factory=dict)
    collected_at: str = field(default_factory=lambda: utcnow().isoformat())
    warnings: list[str] = field(default_factory=list)

    # -- helpers used by checks -------------------------------------------
    def paths(self) -> list[str]:
        return [f.path for f in self.files]

    def has_path(self, *candidates: str) -> str | None:
        """Return the first candidate path present (case-insensitive)."""
        lower = {p.lower(): p for p in self.paths()}
        for cand in candidates:
            if cand.lower() in lower:
                return lower[cand.lower()]
        return None

    def has_prefix(self, prefix: str) -> list[str]:
        prefix = prefix.lower()
        return [p for p in self.paths() if p.lower().startswith(prefix)]

    def age_days(self, now: datetime | None = None) -> float | None:
        created = parse_time(self.created_at)
        if created is None:
            return None
        return ((now or utcnow()) - created).total_seconds() / 86400

    def days_since_push(self, now: datetime | None = None) -> float | None:
        pushed = parse_time(self.pushed_at)
        if pushed is None:
            return None
        return ((now or utcnow()) - pushed).total_seconds() / 86400

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Snapshot":
        data = dict(data)
        data["files"] = [FileEntry(**f) for f in data.get("files", [])]
        data["latest_runs"] = [WorkflowRun(**r) for r in data.get("latest_runs", [])]
        data["issues"] = IssueStat(**data.get("issues", {}))
        known = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        return cls(**{k: v for k, v in data.items() if k in known})


@dataclass
class CheckResult:
    check_id: str
    title: str
    category: str
    score: float | None  # 0..10, None = not applicable / unknown
    weight: float
    detail: str
    remediation: str = ""

    @property
    def status(self) -> str:
        if self.score is None:
            return "unknown"
        if self.score >= 8:
            return "pass"
        if self.score >= 4:
            return "warn"
        return "fail"

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["status"] = self.status
        return data


@dataclass
class AuditResult:
    full_name: str
    source: str
    audited_at: str
    overall: float  # weighted 0..10
    grade: str
    checks: list[CheckResult] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    snapshot: dict[str, Any] | None = None

    def by_category(self) -> dict[str, float | None]:
        buckets: dict[str, list[CheckResult]] = {}
        for check in self.checks:
            buckets.setdefault(check.category, []).append(check)
        out: dict[str, float | None] = {}
        for category, checks in buckets.items():
            scored = [c for c in checks if c.score is not None]
            if not scored:
                out[category] = None
            else:
                out[category] = round(
                    sum(c.score * c.weight for c in scored)
                    / sum(c.weight for c in scored),
                    2,
                )
        return out

    def to_dict(self, include_snapshot: bool = False) -> dict[str, Any]:
        data: dict[str, Any] = {
            "full_name": self.full_name,
            "source": self.source,
            "audited_at": self.audited_at,
            "overall": self.overall,
            "grade": self.grade,
            "categories": self.by_category(),
            "checks": [c.to_dict() for c in self.checks],
            "warnings": self.warnings,
        }
        if include_snapshot and self.snapshot is not None:
            data["snapshot"] = self.snapshot
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AuditResult":
        checks = [
            CheckResult(
                check_id=c["check_id"],
                title=c["title"],
                category=c["category"],
                score=c["score"],
                weight=c["weight"],
                detail=c["detail"],
                remediation=c.get("remediation", ""),
            )
            for c in data.get("checks", [])
        ]
        return cls(
            full_name=data["full_name"],
            source=data.get("source", "github"),
            audited_at=data["audited_at"],
            overall=data["overall"],
            grade=data["grade"],
            checks=checks,
            warnings=data.get("warnings", []),
            snapshot=data.get("snapshot"),
        )
