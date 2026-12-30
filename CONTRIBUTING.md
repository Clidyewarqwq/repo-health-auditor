# Contributing

## Setup

```bash
git clone https://github.com/Clidyewarqwq/repo-health-auditor
cd repo-health-auditor
pip install -e .
python -m unittest discover -s tests -v
```

No third-party dependencies: the standard library only, Python >= 3.11.

## Adding a check

1. Add a function in `src/repo_health/checks.py` decorated with
   `@check(id, title, category, weight)`.
2. Return `None` as the score when the snapshot cannot answer the
   question; unknown must never silently count as zero.
3. Add a unit test with a hand-built `Snapshot`.
4. Document the check in `docs/checks.md`.
