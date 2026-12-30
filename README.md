# repo-health-auditor

Score a GitHub repository on maintenance, documentation, CI and security
hygiene — 21 weighted checks, one 0–10 grade, and a concrete fix list.
Think a small, dependency-free cousin of OpenSSF Scorecard and Repolinter
that also audits a local checkout offline and tracks scores over time.

## Install

Requires Python ≥ 3.11. No third-party dependencies.

```bash
git clone https://github.com/Clidyewarqwq/repo-health-auditor
cd repo-health-auditor
pip install -e .
```

## Usage

```bash
# Audit a public repository (set GITHUB_TOKEN to raise the rate limit
# and to read branch protection on repos you administer)
repo-health audit octocat/Hello-World

# Audit a local checkout, no network needed
repo-health audit --local . --format html -o report.html

# Audit every repository of a user/org, keep history in SQLite
repo-health audit-owner Clidyewarqwq --db history.db -o summary.md
repo-health history Clidyewarqwq/crypto-price-alert --db history.db
repo-health diff Clidyewarqwq/crypto-price-alert --db history.db

# Use as a CI gate
repo-health audit --local . --fail-under 7

# List the checks and their weights
repo-health checks
```

Output formats: `md` (default), `json`, `html` (self-contained, with
pass/warn/fail filtering). `web/viewer.html` renders a saved JSON report
in the browser. Weights, thresholds and ignored checks are configurable
via TOML — see `examples/config.toml`.

## Example

Auditing this repository itself, locally:

```text
$ repo-health audit --local . --name repo-health-auditor
## repo-health-auditor — 9.52 / 10 (grade A)

| Category | Score |
| --- | ---: |
| documentation | 9.33 |
| maintenance | 10.00 |
| ci | 9.00 |
| security | 9.70 |

| | Check | Score | Detail |
| --- | --- | ---: | --- |
| ✅ | License declared | 10.0 | MIT in LICENSE |
| ✅ | README quality | 9.0 | has install/usage section; has code example; has headings |
| ✅ | CI configured | 10.0 | 1 GitHub Actions workflow(s) |
| ⚠️ | Actions pinned | 6.0 | 0 SHA-pinned, 2 version-tagged, 0 floating |
| ... | (21 checks total, trimmed) | | |

### Suggested fixes

- **Actions pinned** (6.0/10): Pin third-party actions to a full commit SHA.
```

## How it works

1. **Collect** a snapshot: GitHub REST API (metadata, file tree, README,
   workflow contents, latest runs, releases, contributors, issue backlog),
   a local directory walk, or a previously saved snapshot JSON.
2. **Check**: 21 pure functions over the snapshot, grouped into
   documentation / maintenance / CI / security. A check that cannot be
   answered from the snapshot reports `n/a` and is excluded from the
   average instead of scoring zero. Full catalogue: `docs/checks.md`.
3. **Score**: weighted average → 0–10 plus a letter grade, per-category
   sub-scores, and remediation hints sorted worst-first.
4. **Track**: optionally record each audit in SQLite and diff the two
   newest runs to see exactly which checks moved.

## Known limitations

- No OSV vulnerability lookup, signed-release verification or code-review
  approval analysis (unlike full OpenSSF Scorecard).
- Branch protection is yes/no and needs a token with admin access;
  otherwise it reports `n/a`.
- Workflow analysis is pattern-based (dangerous triggers, script
  injection, `curl | sh`, token permissions, action pinning), not a
  semantic YAML audit.
- Unauthenticated GitHub API use is rate-limited to 60 requests/hour;
  `audit-owner` on a large account needs `GITHUB_TOKEN`.

## Development

```bash
python -m unittest discover -s tests -v
```

## Support

If this tool is useful to you, tips are welcome (TRC20 / USDT-TRON):

`TTdkQmdTAsDrD5cFfNEP3iV3W8T7P7sphG`

## License

MIT
