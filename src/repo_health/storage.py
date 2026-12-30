"""SQLite history so scores can be trended and diffed over time."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from .models import AuditResult

_SCHEMA = """
CREATE TABLE IF NOT EXISTS audits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name TEXT NOT NULL,
    source TEXT NOT NULL,
    audited_at TEXT NOT NULL,
    overall REAL NOT NULL,
    grade TEXT NOT NULL,
    result_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audits_repo_time
    ON audits (full_name, audited_at);
"""


class History:
    def __init__(self, db_path: str | Path):
        self.db_path = str(db_path)
        self._conn = sqlite3.connect(self.db_path)
        self._conn.executescript(_SCHEMA)

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "History":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def record(self, result: AuditResult) -> int:
        cur = self._conn.execute(
            "INSERT INTO audits (full_name, source, audited_at, overall, grade,"
            " result_json) VALUES (?, ?, ?, ?, ?, ?)",
            (
                result.full_name,
                result.source,
                result.audited_at,
                result.overall,
                result.grade,
                json.dumps(result.to_dict()),
            ),
        )
        self._conn.commit()
        return int(cur.lastrowid)

    def latest(self, full_name: str, before_id: int | None = None) -> AuditResult | None:
        query = "SELECT result_json FROM audits WHERE full_name = ?"
        params: list = [full_name]
        if before_id is not None:
            query += " AND id < ?"
            params.append(before_id)
        query += " ORDER BY id DESC LIMIT 1"
        row = self._conn.execute(query, params).fetchone()
        return AuditResult.from_dict(json.loads(row[0])) if row else None

    def previous(self, full_name: str) -> AuditResult | None:
        """Second-newest audit, for diffing against the latest."""
        row = self._conn.execute(
            "SELECT result_json FROM audits WHERE full_name = ?"
            " ORDER BY id DESC LIMIT 1 OFFSET 1",
            (full_name,),
        ).fetchone()
        return AuditResult.from_dict(json.loads(row[0])) if row else None

    def trend(self, full_name: str, limit: int = 20) -> list[dict]:
        rows = self._conn.execute(
            "SELECT audited_at, overall, grade FROM audits WHERE full_name = ?"
            " ORDER BY id DESC LIMIT ?",
            (full_name, limit),
        ).fetchall()
        return [
            {"audited_at": r[0], "overall": r[1], "grade": r[2]}
            for r in reversed(rows)
        ]

    def repos(self) -> list[dict]:
        rows = self._conn.execute(
            "SELECT full_name, COUNT(*), MAX(audited_at) FROM audits"
            " GROUP BY full_name ORDER BY full_name"
        ).fetchall()
        return [
            {"full_name": r[0], "audits": r[1], "last_audited_at": r[2]} for r in rows
        ]


def diff_results(old: AuditResult, new: AuditResult) -> dict:
    """Per-check movement between two audits of the same repository."""
    old_by_id = {c.check_id: c for c in old.checks}
    changes = []
    for check in new.checks:
        prev = old_by_id.get(check.check_id)
        if prev is None or prev.score is None or check.score is None:
            continue
        if prev.score != check.score:
            changes.append(
                {
                    "check_id": check.check_id,
                    "title": check.title,
                    "from": prev.score,
                    "to": check.score,
                    "delta": round(check.score - prev.score, 1),
                }
            )
    changes.sort(key=lambda c: c["delta"])
    return {
        "full_name": new.full_name,
        "from_overall": old.overall,
        "to_overall": new.overall,
        "delta": round(new.overall - old.overall, 2),
        "changes": changes,
    }
