"""Build a snapshot from a local checkout (no network, no token)."""
from __future__ import annotations

import subprocess
from datetime import datetime, timezone
from pathlib import Path

from .models import FileEntry, Snapshot

_SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv", "dist", "build"}
_MAX_README = 200_000


def _git(root: Path, *args: str) -> str | None:
    try:
        out = subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True, text=True, timeout=15,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return out.stdout.strip() if out.returncode == 0 else None


def collect_local_snapshot(root: str | Path, name: str | None = None) -> Snapshot:
    root = Path(root).expanduser().resolve()
    if not root.is_dir():
        raise NotADirectoryError(str(root))
    snap = Snapshot(full_name=name or root.name, source="local")

    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if any(part in _SKIP_DIRS for part in rel.parts):
            continue
        if path.is_file():
            snap.files.append(FileEntry(rel.as_posix(), path.stat().st_size))

    for candidate in ("README.md", "README.rst", "README.txt", "README"):
        readme = root / candidate
        if readme.is_file():
            snap.readme_text = readme.read_text(encoding="utf-8", errors="replace")[:_MAX_README]
            break

    workflows = root / ".github" / "workflows"
    if workflows.is_dir():
        for wf in sorted(workflows.iterdir()):
            if wf.suffix in (".yml", ".yaml") and wf.is_file():
                snap.workflow_texts[f".github/workflows/{wf.name}"] = wf.read_text(
                    encoding="utf-8", errors="replace"
                )

    license_path = snap.has_path("LICENSE", "LICENSE.md", "LICENSE.txt")
    if license_path:
        head = (root / license_path).read_text(
            encoding="utf-8", errors="replace"
        )[:2000].lower()
        for spdx, needle in (
            ("MIT", "mit license"), ("Apache-2.0", "apache license"),
            ("GPL-3.0", "gnu general public license"),
            ("BSD-3-Clause", "redistribution and use"),
        ):
            if needle in head:
                snap.license_spdx = spdx
                break

    # Timestamps from git when available; fall back to newest file mtime.
    last_commit = _git(root, "log", "-1", "--format=%cI")
    first_commit = _git(root, "log", "--reverse", "--format=%cI")
    if last_commit:
        snap.pushed_at = last_commit
    elif snap.files:
        newest = max((root / f.path).stat().st_mtime for f in snap.files)
        snap.pushed_at = datetime.fromtimestamp(newest, timezone.utc).isoformat()
        snap.warnings.append("Not a git checkout; activity judged by file mtimes.")
    if first_commit:
        snap.created_at = first_commit.splitlines()[0]
    branch = _git(root, "rev-parse", "--abbrev-ref", "HEAD")
    if branch and branch != "HEAD":
        snap.default_branch = branch
    authors = _git(root, "shortlog", "-sn", "HEAD")
    if authors:
        snap.contributors = len([ln for ln in authors.splitlines() if ln.strip()])
    return snap
