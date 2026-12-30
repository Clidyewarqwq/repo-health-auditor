"""Health checks.  Each check is a pure function ``Snapshot -> CheckResult``.

The catalogue is modelled on OpenSSF Scorecard and Repolinter, trimmed to
what can be judged from repository metadata plus the file tree, and
extended with documentation/discoverability checks those tools skip.
Scores are 0..10; ``None`` means "cannot tell from this snapshot" and is
excluded from the weighted average instead of silently scoring zero.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Callable

from .config import Config
from .models import CheckResult, Snapshot, utcnow

CheckFn = Callable[[Snapshot, Config, datetime], CheckResult]


@dataclass(frozen=True)
class CheckSpec:
    check_id: str
    title: str
    category: str
    default_weight: float
    fn: CheckFn


REGISTRY: dict[str, CheckSpec] = {}


def check(check_id: str, title: str, category: str, weight: float):
    def deco(fn: CheckFn) -> CheckFn:
        REGISTRY[check_id] = CheckSpec(check_id, title, category, weight, fn)
        return fn

    return deco


def _result(spec_id: str, score, detail: str, remediation: str = "") -> CheckResult:
    spec = REGISTRY[spec_id]
    return CheckResult(
        check_id=spec.check_id,
        title=spec.title,
        category=spec.category,
        score=None if score is None else round(max(0.0, min(10.0, score)), 1),
        weight=spec.default_weight,
        detail=detail,
        remediation=remediation,
    )


# --------------------------------------------------------------------------
# Documentation
# --------------------------------------------------------------------------
@check("license", "License declared", "documentation", 2.5)
def _license(snap: Snapshot, cfg: Config, now: datetime) -> CheckResult:
    path = snap.has_path("LICENSE", "LICENSE.md", "LICENSE.txt", "COPYING")
    if snap.license_spdx and path:
        return _result("license", 10, f"{snap.license_spdx} in {path}")
    if snap.license_spdx:
        return _result("license", 7, f"{snap.license_spdx} detected, no LICENSE file at root",
                       "Add a LICENSE file so the terms travel with the code.")
    if path:
        return _result("license", 6, f"{path} present but SPDX id not recognised",
                       "Use a standard license text so tooling can identify it.")
    return _result("license", 0, "No license found",
                   "Add a LICENSE file; without one nobody may legally reuse the code.")


@check("readme", "README quality", "documentation", 3.0)
def _readme(snap: Snapshot, cfg: Config, now: datetime) -> CheckResult:
    path = snap.has_path("README.md", "README.rst", "README.txt", "README")
    if not path:
        return _result("readme", 0, "No README at repository root",
                       "Add README.md explaining what the project does.")
    text = snap.readme_text or ""
    score, notes = 3.0, [f"{path}, {len(text)} chars"]
    if len(text) >= cfg.readme_min_chars:
        score += 2
    else:
        notes.append(f"shorter than {cfg.readme_min_chars} chars")
    lowered = text.lower()
    for label, needles in (
        ("install/usage section", ("install", "usage", "getting started", "quick start")),
        ("code example", ("```",)),
        ("headings", ("\n## ",)),
    ):
        if any(n in lowered for n in needles):
            score += 1.5 if label != "headings" else 1.0
            notes.append(f"has {label}")
        else:
            notes.append(f"missing {label}")
    return _result("readme", score, "; ".join(notes),
                   "Cover purpose, installation and a runnable example.")


@check("contributing", "Contribution guide", "documentation", 1.0)
def _contributing(snap, cfg, now):
    path = snap.has_path("CONTRIBUTING.md", ".github/CONTRIBUTING.md", "docs/CONTRIBUTING.md")
    if path:
        return _result("contributing", 10, path)
    return _result("contributing", 0, "No CONTRIBUTING guide",
                   "Add CONTRIBUTING.md with setup and PR expectations.")


@check("changelog", "Changelog or releases", "documentation", 1.0)
def _changelog(snap, cfg, now):
    path = snap.has_path("CHANGELOG.md", "CHANGELOG", "HISTORY.md", "NEWS.md")
    if path and snap.releases:
        return _result("changelog", 10, f"{path} and {snap.releases} release(s)")
    if path:
        return _result("changelog", 8, path)
    if snap.releases:
        return _result("changelog", 8, f"{snap.releases} GitHub release(s), no changelog file")
    return _result("changelog", 0, "No changelog and no releases",
                   "Keep a CHANGELOG.md or publish GitHub releases.")


@check("discoverability", "Description, topics, homepage", "documentation", 1.5)
def _discoverability(snap, cfg, now):
    if snap.source == "local":
        return _result("discoverability", None, "Not available for a local scan")
    score, notes = 0.0, []
    if snap.description and len(snap.description) >= 20:
        score += 4
        notes.append("description set")
    elif snap.description:
        score += 2
        notes.append("description very short")
    else:
        notes.append("no description")
    if len(snap.topics) >= 3:
        score += 4
        notes.append(f"{len(snap.topics)} topics")
    elif snap.topics:
        score += 2
        notes.append(f"{len(snap.topics)} topic(s)")
    else:
        notes.append("no topics")
    if snap.homepage:
        score += 2
        notes.append("homepage set")
    return _result("discoverability", score, "; ".join(notes),
                   "Set a one-line description and 3+ topics in the About panel.")


# --------------------------------------------------------------------------
# Maintenance
# --------------------------------------------------------------------------
@check("maintained", "Recently maintained", "maintenance", 3.0)
def _maintained(snap, cfg, now):
    if snap.archived:
        return _result("maintained", 0, "Repository is archived")
    days = snap.days_since_push(now)
    if days is None:
        return _result("maintained", None, "No push timestamp in snapshot")
    if days <= 30:
        score = 10
    elif days <= cfg.maintained_days:
        score = 8
    elif days <= 180:
        score = 5
    elif days <= 365:
        score = 2
    else:
        score = 0
    return _result("maintained", score, f"Last push {days:.0f} day(s) ago",
                   "Push a commit or archive the repository explicitly.")


@check("issue_backlog", "Issue / PR backlog", "maintenance", 1.5)
def _issue_backlog(snap, cfg, now):
    if snap.source == "local":
        return _result("issue_backlog", None, "Not available for a local scan")
    stats = snap.issues
    total = stats.open_issues + stats.open_pull_requests
    if total == 0:
        return _result("issue_backlog", 10, "No open issues or pull requests")
    score = 10.0
    notes = [f"{stats.open_issues} issue(s), {stats.open_pull_requests} PR(s) open"]
    if stats.stale_open:
        score -= min(5.0, stats.stale_open * 0.5)
        notes.append(f"{stats.stale_open} untouched >{cfg.stale_days}d")
    if stats.oldest_open_days is not None:
        notes.append(f"oldest open {stats.oldest_open_days:.0f}d")
        if stats.oldest_open_days > cfg.max_open_issue_age_days:
            score -= 3
    return _result("issue_backlog", score, "; ".join(notes),
                   "Triage or close stale items; a rotting backlog deters contributors.")


@check("contributors", "Contributor breadth", "maintenance", 1.0)
def _contributors(snap, cfg, now):
    if snap.source == "local" or not snap.contributors:
        return _result("contributors", None, "Contributor count unknown")
    n = snap.contributors
    score = 10 if n >= 10 else 8 if n >= 5 else 6 if n >= 3 else 4 if n == 2 else 2
    return _result("contributors", score, f"{n} contributor(s)",
                   "Bus-factor risk: document setup so a second maintainer can step in.")


@check("releases", "Release cadence", "maintenance", 1.0)
def _releases(snap, cfg, now):
    if snap.source == "local":
        return _result("releases", None, "Not available for a local scan")
    if not snap.releases:
        return _result("releases", 2, "No GitHub releases published",
                       "Tag releases so users can pin a known-good version.")
    from .models import parse_time

    latest = parse_time(snap.latest_release_at)
    if latest is None:
        return _result("releases", 6, f"{snap.releases} release(s)")
    days = (now - latest).days
    score = 10 if days <= 180 else 6 if days <= 365 else 3
    return _result("releases", score, f"{snap.releases} release(s), latest {days}d ago")


# --------------------------------------------------------------------------
# CI / testing
# --------------------------------------------------------------------------
@check("ci_present", "CI configured", "ci", 2.5)
def _ci_present(snap, cfg, now):
    workflows = snap.has_prefix(".github/workflows/")
    others = snap.has_path(".gitlab-ci.yml", ".travis.yml", "azure-pipelines.yml",
                           ".circleci/config.yml", "Jenkinsfile")
    if workflows:
        return _result("ci_present", 10, f"{len(workflows)} GitHub Actions workflow(s)")
    if others:
        return _result("ci_present", 8, others)
    return _result("ci_present", 0, "No CI configuration found",
                   "Add a workflow that runs the test suite on every push.")


@check("ci_green", "Latest CI run green", "ci", 2.5)
def _ci_green(snap, cfg, now):
    if not snap.latest_runs:
        return _result("ci_green", None, "No workflow runs in snapshot")
    completed = [r for r in snap.latest_runs if r.status == "completed"]
    if not completed:
        return _result("ci_green", None, "Latest runs still in progress")
    failed = [r for r in completed if r.conclusion not in ("success", "skipped", "neutral")]
    if not failed:
        return _result("ci_green", 10, f"{len(completed)} recent run(s) succeeded")
    names = ", ".join(sorted({r.name for r in failed}))
    score = max(0.0, 10 - 4 * len(failed))
    return _result("ci_green", score, f"Failing: {names}",
                   "Fix or disable red workflows; permanent red trains everyone to ignore CI.")


@check("tests_present", "Test suite present", "ci", 2.5)
def _tests(snap, cfg, now):
    paths = [p.lower() for p in snap.paths()]
    test_files = [
        p for p in paths
        if re.search(r"(^|/)(tests?|spec|__tests__)/", p)
        or re.search(r"(^|/)(test_[^/]+|[^/]+_test|[^/]+\.test|[^/]+_spec)\.[a-z]+$", p)
    ]
    if not test_files:
        return _result("tests_present", 0, "No test files found",
                       "Add tests and run them in CI.")
    score = 6 + min(4, len(test_files))
    return _result("tests_present", score, f"{len(test_files)} test file(s)")


# --------------------------------------------------------------------------
# Security
# --------------------------------------------------------------------------
@check("security_policy", "Security policy", "security", 1.5)
def _security_policy(snap, cfg, now):
    path = snap.has_path("SECURITY.md", ".github/SECURITY.md", "docs/SECURITY.md")
    if path:
        return _result("security_policy", 10, path)
    return _result("security_policy", 0, "No SECURITY.md",
                   "Add SECURITY.md telling reporters how to disclose privately.")


@check("dependency_updates", "Dependency update tooling", "security", 1.5)
def _dependency_updates(snap, cfg, now):
    path = snap.has_path(".github/dependabot.yml", ".github/dependabot.yaml",
                         "renovate.json", ".renovaterc.json", ".github/renovate.json")
    if path:
        return _result("dependency_updates", 10, path)
    return _result("dependency_updates", 0, "No Dependabot/Renovate config",
                   "Enable Dependabot so vulnerable dependencies get patched PRs.")


_DANGEROUS = (
    (re.compile(r"pull_request_target"), "pull_request_target trigger"),
    (re.compile(r"\$\{\{\s*github\.event\.(issue|pull_request|comment)\.(title|body)"),
     "untrusted event text interpolated into a run script"),
    (re.compile(r"curl[^\n|]*\|\s*(sudo\s+)?(ba)?sh"), "curl | sh in workflow"),
    (re.compile(r"permissions:\s*write-all"), "permissions: write-all"),
)


@check("dangerous_workflow", "No dangerous workflow patterns", "security", 3.0)
def _dangerous(snap, cfg, now):
    if not snap.workflow_texts:
        return _result("dangerous_workflow", None, "No workflow contents in snapshot")
    findings = []
    for path, text in snap.workflow_texts.items():
        for pattern, label in _DANGEROUS:
            if pattern.search(text):
                findings.append(f"{path}: {label}")
    if not findings:
        return _result("dangerous_workflow", 10,
                       f"{len(snap.workflow_texts)} workflow(s) clean")
    return _result("dangerous_workflow", max(0, 10 - 4 * len(findings)),
                   "; ".join(findings),
                   "Avoid pull_request_target with PR checkout and script injection.")


@check("token_permissions", "Workflow token permissions scoped", "security", 1.5)
def _token_permissions(snap, cfg, now):
    if not snap.workflow_texts:
        return _result("token_permissions", None, "No workflow contents in snapshot")
    scoped = [p for p, t in snap.workflow_texts.items()
              if re.search(r"^permissions:", t, re.M)]
    if len(scoped) == len(snap.workflow_texts):
        return _result("token_permissions", 10, "All workflows declare permissions")
    if scoped:
        return _result("token_permissions", 5,
                       f"{len(scoped)}/{len(snap.workflow_texts)} workflows declare permissions",
                       "Add a top-level `permissions: contents: read` to every workflow.")
    return _result("token_permissions", 0, "No workflow declares permissions",
                   "Add a top-level `permissions: contents: read` to every workflow.")


@check("pinned_actions", "Actions pinned", "security", 1.0)
def _pinned(snap, cfg, now):
    if not snap.workflow_texts:
        return _result("pinned_actions", None, "No workflow contents in snapshot")
    uses = []
    for text in snap.workflow_texts.values():
        uses += re.findall(r"uses:\s*([^\s#]+)", text)
    if not uses:
        return _result("pinned_actions", None, "No external actions used")
    sha = [u for u in uses if re.search(r"@[0-9a-f]{40}$", u)]
    tagged = [u for u in uses if re.search(r"@v?\d+(\.\d+)*$", u)]
    floating = [u for u in uses if u not in sha and u not in tagged]
    score = 10 * (len(sha) + 0.6 * len(tagged)) / len(uses)
    detail = f"{len(sha)} SHA-pinned, {len(tagged)} version-tagged, {len(floating)} floating"
    return _result("pinned_actions", score, detail,
                   "Pin third-party actions to a full commit SHA.")


_BINARY_EXT = (".exe", ".dll", ".so", ".dylib", ".class", ".pyc", ".jar", ".bin", ".o")


@check("binary_artifacts", "No checked-in binaries", "security", 1.5)
def _binaries(snap, cfg, now):
    bad = [p for p in snap.paths() if p.lower().endswith(_BINARY_EXT)]
    if not bad:
        return _result("binary_artifacts", 10, "No binary artifacts in tree")
    return _result("binary_artifacts", max(0, 10 - 3 * len(bad)),
                   f"{len(bad)} binary file(s): {', '.join(bad[:5])}",
                   "Build binaries in CI instead of committing them.")


@check("branch_protection", "Default branch protected", "security", 2.0)
def _branch_protection(snap, cfg, now):
    if snap.branch_protected is None:
        return _result("branch_protection", None,
                       "Could not determine (needs admin access or local scan)")
    if snap.branch_protected:
        return _result("branch_protection", 10, f"{snap.default_branch} is protected")
    return _result("branch_protection", 0, f"{snap.default_branch} is not protected",
                   "Protect the default branch: require PRs and passing checks.")


@check("gitignore", ".gitignore present", "security", 0.5)
def _gitignore(snap, cfg, now):
    if snap.has_path(".gitignore"):
        return _result("gitignore", 10, ".gitignore present")
    return _result("gitignore", 0, "No .gitignore",
                   "Add .gitignore so build output and secrets stay out of git.")


_SECRET_HINTS = re.compile(
    r"(^|/)(\.env(\..*)?|id_rsa|.*\.pem|.*\.key|credentials.*\.json)$", re.I
)


@check("no_committed_secrets", "No secret-looking files committed", "security", 3.0)
def _secrets(snap, cfg, now):
    bad = [p for p in snap.paths()
           if _SECRET_HINTS.search(p) and not p.lower().endswith((".example", ".sample"))]
    if not bad:
        return _result("no_committed_secrets", 10, "No secret-looking filenames in tree")
    return _result("no_committed_secrets", 0, f"Suspicious: {', '.join(bad[:5])}",
                   "Remove the file, rotate the credential, and purge it from history.")


def run_checks(snap: Snapshot, cfg: Config, now: datetime | None = None) -> list[CheckResult]:
    now = now or utcnow()
    results = []
    for spec in REGISTRY.values():
        if spec.check_id in cfg.ignored:
            continue
        result = spec.fn(snap, cfg, now)
        result.weight = cfg.weight_for(spec.check_id, spec.default_weight)
        if result.weight <= 0:
            continue
        results.append(result)
    return results
