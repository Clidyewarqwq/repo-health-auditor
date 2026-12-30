"""Command line interface.

Examples::

    repo-health audit octocat/Hello-World
    repo-health audit --local . --format html -o report.html
    repo-health audit-owner someuser --db history.db
    repo-health history octocat/Hello-World --db history.db
    repo-health diff octocat/Hello-World --db history.db
    repo-health checks
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .checks import REGISTRY, run_checks
from .config import Config
from .github_client import GitHubClient, GitHubError, collect_github_snapshot, list_owner_repos
from .local_scan import collect_local_snapshot
from .models import AuditResult, Snapshot
from .report import render
from .scoring import build_result
from .storage import History, diff_results

DEFAULT_DB = "repo-health.db"


def _audit_snapshot(snap: Snapshot, cfg: Config, include_snapshot: bool) -> AuditResult:
    return build_result(snap, run_checks(snap, cfg), include_snapshot)


def _emit(results: list[AuditResult], fmt: str, output: str | None,
          include_snapshot: bool) -> None:
    text = render(results, fmt, include_snapshot)
    if output:
        Path(output).write_text(text, encoding="utf-8")
        print(f"Wrote {output}", file=sys.stderr)
    else:
        print(text)


def _maybe_record(results: list[AuditResult], db: str | None) -> None:
    if not db:
        return
    with History(db) as history:
        for result in results:
            history.record(result)


def cmd_audit(args) -> int:
    cfg = Config.load(args.config)
    snapshots: list[Snapshot] = []
    if args.local:
        snapshots.append(collect_local_snapshot(args.local, args.name))
    if args.snapshot:
        data = json.loads(Path(args.snapshot).read_text(encoding="utf-8"))
        snapshots.append(Snapshot.from_dict(data.get("snapshot", data)))
    client = GitHubClient()
    for target in args.targets:
        if "/" not in target:
            print(f"Expected owner/repo, got {target!r}", file=sys.stderr)
            return 2
        owner, repo = target.split("/", 1)
        snapshots.append(collect_github_snapshot(client, owner, repo, cfg.stale_days))
    if not snapshots:
        print("Nothing to audit: pass owner/repo, --local DIR or --snapshot FILE",
              file=sys.stderr)
        return 2
    results = [_audit_snapshot(s, cfg, args.include_snapshot) for s in snapshots]
    _maybe_record(results, args.db)
    _emit(results, args.format, args.output, args.include_snapshot)
    if args.fail_under is not None and any(r.overall < args.fail_under for r in results):
        return 1
    return 0


def cmd_audit_owner(args) -> int:
    cfg = Config.load(args.config)
    client = GitHubClient()
    names = list_owner_repos(client, args.owner, include_forks=args.include_forks)
    if args.limit:
        names = names[: args.limit]
    results = []
    for full_name in names:
        owner, repo = full_name.split("/", 1)
        try:
            snap = collect_github_snapshot(client, owner, repo, cfg.stale_days)
        except GitHubError as exc:
            print(f"Skipping {full_name}: {exc}", file=sys.stderr)
            continue
        results.append(_audit_snapshot(snap, cfg, False))
        print(f"{full_name}: {results[-1].overall:.2f} ({results[-1].grade})",
              file=sys.stderr)
    _maybe_record(results, args.db)
    _emit(results, args.format, args.output, False)
    return 0


def cmd_history(args) -> int:
    with History(args.db) as history:
        if args.repo:
            print(json.dumps(history.trend(args.repo), indent=2))
        else:
            print(json.dumps(history.repos(), indent=2))
    return 0


def cmd_diff(args) -> int:
    with History(args.db) as history:
        rows = history.trend(args.repo, limit=1000)
        if len(rows) < 2:
            print(f"Need at least two audits of {args.repo} in {args.db}",
                  file=sys.stderr)
            return 1
        # Re-read the two newest full results.
        newest = history.latest(args.repo)
        previous = history.previous(args.repo)
        assert newest is not None and previous is not None
    print(json.dumps(diff_results(previous, newest), indent=2))
    return 0


def cmd_checks(args) -> int:
    for spec in REGISTRY.values():
        print(f"{spec.check_id:<24} {spec.category:<14} weight={spec.default_weight:<4} {spec.title}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="repo-health",
                                     description="Audit GitHub repository health.")
    sub = parser.add_subparsers(dest="command", required=True)

    audit = sub.add_parser("audit", help="Audit one or more repositories")
    audit.add_argument("targets", nargs="*", help="owner/repo")
    audit.add_argument("--local", metavar="DIR", help="Audit a local checkout")
    audit.add_argument("--snapshot", metavar="FILE", help="Re-audit a saved snapshot JSON")
    audit.add_argument("--name", help="Display name for --local")
    audit.add_argument("--config", metavar="FILE", help="TOML config")
    audit.add_argument("--format", choices=("md", "json", "html"), default="md")
    audit.add_argument("-o", "--output", metavar="FILE")
    audit.add_argument("--db", metavar="FILE", help="Record result in SQLite history")
    audit.add_argument("--include-snapshot", action="store_true",
                       help="Embed the raw snapshot in JSON output")
    audit.add_argument("--fail-under", type=float, metavar="SCORE",
                       help="Exit 1 if any overall score is below SCORE")
    audit.set_defaults(func=cmd_audit)

    owner = sub.add_parser("audit-owner", help="Audit every repo of a user/org")
    owner.add_argument("owner")
    owner.add_argument("--include-forks", action="store_true")
    owner.add_argument("--limit", type=int)
    owner.add_argument("--config", metavar="FILE")
    owner.add_argument("--format", choices=("md", "json", "html"), default="md")
    owner.add_argument("-o", "--output", metavar="FILE")
    owner.add_argument("--db", metavar="FILE", default=DEFAULT_DB)
    owner.set_defaults(func=cmd_audit_owner)

    history = sub.add_parser("history", help="Show recorded score trend")
    history.add_argument("repo", nargs="?", help="owner/repo (omit to list repos)")
    history.add_argument("--db", metavar="FILE", default=DEFAULT_DB)
    history.set_defaults(func=cmd_history)

    diff = sub.add_parser("diff", help="Diff the two newest audits of a repo")
    diff.add_argument("repo")
    diff.add_argument("--db", metavar="FILE", default=DEFAULT_DB)
    diff.set_defaults(func=cmd_diff)

    checks = sub.add_parser("checks", help="List all checks")
    checks.set_defaults(func=cmd_checks)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except GitHubError as exc:
        print(str(exc), file=sys.stderr)
        if exc.status == 403:
            print("Hint: set GITHUB_TOKEN to raise the API rate limit.",
                  file=sys.stderr)
        return 1
    except (OSError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
