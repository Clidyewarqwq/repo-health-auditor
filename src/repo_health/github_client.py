"""Minimal GitHub REST client (stdlib only) + snapshot collection.

Authentication is optional: set ``GITHUB_TOKEN`` to raise the rate limit
and to read branch protection on repositories you administer.  The token
is read from the environment only and is never logged or stored.
"""
from __future__ import annotations

import base64
import json
import os
import urllib.error
import urllib.request
from datetime import timedelta

from .models import FileEntry, IssueStat, Snapshot, WorkflowRun, parse_time, utcnow

API = "https://api.github.com"


class GitHubError(RuntimeError):
    def __init__(self, status: int, message: str):
        super().__init__(f"GitHub API {status}: {message}")
        self.status = status


class GitHubClient:
    def __init__(self, token: str | None = None, timeout: float = 30.0):
        self.token = token if token is not None else os.environ.get("GITHUB_TOKEN")
        self.timeout = timeout
        self.rate_remaining: int | None = None

    def get(self, path: str, accept: str = "application/vnd.github+json"):
        req = urllib.request.Request(API + path, headers={"Accept": accept})
        if self.token:
            req.add_header("Authorization", f"Bearer {self.token}")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                remaining = resp.headers.get("X-RateLimit-Remaining")
                self.rate_remaining = int(remaining) if remaining else None
                raw = resp.read()
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "replace")
            try:
                message = json.loads(body).get("message", body[:200])
            except json.JSONDecodeError:
                message = body[:200]
            raise GitHubError(exc.code, message) from exc
        if accept.endswith("raw") or accept == "text/plain":
            return raw.decode("utf-8", "replace")
        return json.loads(raw.decode("utf-8")) if raw else None

    def get_optional(self, path: str, default=None):
        try:
            return self.get(path)
        except GitHubError:
            return default


def _decode_content(payload: dict | None) -> str:
    if not payload or payload.get("encoding") != "base64":
        return ""
    try:
        return base64.b64decode(payload["content"]).decode("utf-8", "replace")
    except (KeyError, ValueError):
        return ""


def collect_github_snapshot(client: GitHubClient, owner: str, repo: str,
                            stale_days: int = 90) -> Snapshot:
    meta = client.get(f"/repos/{owner}/{repo}")
    snap = Snapshot(
        full_name=meta["full_name"],
        source="github",
        description=meta.get("description"),
        homepage=meta.get("homepage") or None,
        topics=meta.get("topics", []),
        license_spdx=(meta.get("license") or {}).get("spdx_id"),
        default_branch=meta.get("default_branch", "main"),
        archived=bool(meta.get("archived")),
        fork=bool(meta.get("fork")),
        private=bool(meta.get("private")),
        stars=meta.get("stargazers_count", 0),
        forks=meta.get("forks_count", 0),
        size_kb=meta.get("size", 0),
        created_at=meta.get("created_at"),
        pushed_at=meta.get("pushed_at"),
    )
    if snap.license_spdx == "NOASSERTION":
        snap.license_spdx = None

    # File tree (recursive).  Very large repos truncate; say so.
    tree = client.get_optional(
        f"/repos/{owner}/{repo}/git/trees/{snap.default_branch}?recursive=1", {}
    ) or {}
    for entry in tree.get("tree", []):
        if entry.get("type") == "blob":
            snap.files.append(FileEntry(entry["path"], entry.get("size", 0)))
    if tree.get("truncated"):
        snap.warnings.append("File tree truncated by GitHub; file checks are partial.")

    readme = client.get_optional(f"/repos/{owner}/{repo}/readme")
    snap.readme_text = _decode_content(readme)

    for path in snap.has_prefix(".github/workflows/"):
        if path.endswith((".yml", ".yaml")):
            payload = client.get_optional(f"/repos/{owner}/{repo}/contents/{path}")
            text = _decode_content(payload)
            if text:
                snap.workflow_texts[path] = text

    runs = client.get_optional(
        f"/repos/{owner}/{repo}/actions/runs?per_page=10", {}
    ) or {}
    seen: set[str] = set()
    for run in runs.get("workflow_runs", []):
        name = run.get("name") or "workflow"
        if name in seen:  # keep only the newest run per workflow
            continue
        seen.add(name)
        snap.latest_runs.append(
            WorkflowRun(name, run.get("status", ""), run.get("conclusion"),
                        run.get("created_at"))
        )

    releases = client.get_optional(f"/repos/{owner}/{repo}/releases?per_page=100", []) or []
    snap.releases = len(releases)
    if releases:
        snap.latest_release_at = releases[0].get("published_at")

    contributors = client.get_optional(
        f"/repos/{owner}/{repo}/contributors?per_page=100&anon=1", []
    ) or []
    snap.contributors = len(contributors)

    protection = client.get_optional(
        f"/repos/{owner}/{repo}/branches/{snap.default_branch}/protection"
    )
    # 404 = not protected (or no access); only trust a positive answer
    # unless we hold a token, in which case 404 really means unprotected.
    if protection is not None:
        snap.branch_protected = True
    elif client.token:
        snap.branch_protected = False

    snap.languages = client.get_optional(f"/repos/{owner}/{repo}/languages", {}) or {}
    snap.issues = _issue_stats(client, owner, repo, stale_days)
    return snap


def _issue_stats(client: GitHubClient, owner: str, repo: str,
                 stale_days: int) -> IssueStat:
    items = client.get_optional(
        f"/repos/{owner}/{repo}/issues?state=open&per_page=100", []
    ) or []
    stats = IssueStat()
    now = utcnow()
    oldest: float | None = None
    for item in items:
        if "pull_request" in item:
            stats.open_pull_requests += 1
        else:
            stats.open_issues += 1
        created = parse_time(item.get("created_at"))
        updated = parse_time(item.get("updated_at"))
        if created:
            age = (now - created).total_seconds() / 86400
            oldest = age if oldest is None else max(oldest, age)
        if updated and now - updated > timedelta(days=stale_days):
            stats.stale_open += 1
    stats.oldest_open_days = oldest
    return stats


def list_owner_repos(client: GitHubClient, owner: str,
                     include_forks: bool = False) -> list[str]:
    repos = client.get(f"/users/{owner}/repos?per_page=100&sort=pushed") or []
    return [
        r["full_name"] for r in repos
        if include_forks or not r.get("fork")
    ]
