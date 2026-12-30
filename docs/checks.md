# Check catalogue

Modelled on OpenSSF Scorecard and Repolinter, trimmed to what repository
metadata plus the file tree can answer, and extended with documentation
and discoverability checks. Every check scores 0-10; `n/a` means the
snapshot cannot answer (for example branch protection without admin
access) and is excluded from the weighted average.

| Category | Checks |
| --- | --- |
| documentation | license, readme, contributing, changelog, discoverability |
| maintenance | maintained, issue_backlog, contributors, releases |
| ci | ci_present, ci_green, tests_present |
| security | security_policy, dependency_updates, dangerous_workflow, token_permissions, pinned_actions, binary_artifacts, branch_protection, gitignore, no_committed_secrets |

Run `repo-health checks` for weights. Override weights or disable checks
in a TOML config (see `examples/config.toml`).

## Known gaps vs Scorecard

- No OSV vulnerability lookup, signed-release verification, code-review
  approval analysis or fuzzing enrolment detection.
- Branch protection is only a yes/no answer, not tiered rules.
- Workflow analysis is pattern-based, not a full YAML/semantic audit.
