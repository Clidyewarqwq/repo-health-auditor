"""Weighted aggregate score and letter grade."""
from __future__ import annotations

from .models import AuditResult, CheckResult, Snapshot, utcnow

_GRADES = ((9.0, "A"), (7.5, "B"), (6.0, "C"), (4.5, "D"), (3.0, "E"))


def grade_for(overall: float) -> str:
    for threshold, grade in _GRADES:
        if overall >= threshold:
            return grade
    return "F"


def aggregate(checks: list[CheckResult]) -> float:
    scored = [c for c in checks if c.score is not None and c.weight > 0]
    if not scored:
        return 0.0
    return round(
        sum(c.score * c.weight for c in scored) / sum(c.weight for c in scored), 2
    )


def build_result(snap: Snapshot, checks: list[CheckResult],
                 include_snapshot: bool = False) -> AuditResult:
    overall = aggregate(checks)
    return AuditResult(
        full_name=snap.full_name,
        source=snap.source,
        audited_at=utcnow().isoformat(),
        overall=overall,
        grade=grade_for(overall),
        checks=checks,
        warnings=list(snap.warnings),
        snapshot=snap.to_dict() if include_snapshot else None,
    )
