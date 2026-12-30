import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from repo_health.checks import REGISTRY, run_checks
from repo_health.config import Config
from repo_health.models import FileEntry, Snapshot, WorkflowRun

NOW = datetime(2026, 12, 30, tzinfo=timezone.utc)


def healthy_snapshot() -> Snapshot:
    return Snapshot(
        full_name="octo/healthy",
        description="A well described project that does useful things",
        homepage="https://example.com",
        topics=["python", "cli", "tooling"],
        license_spdx="MIT",
        created_at=(NOW - timedelta(days=400)).isoformat(),
        pushed_at=(NOW - timedelta(days=2)).isoformat(),
        files=[
            FileEntry("LICENSE"), FileEntry("README.md"),
            FileEntry("CONTRIBUTING.md"), FileEntry("CHANGELOG.md"),
            FileEntry("SECURITY.md"), FileEntry(".gitignore"),
            FileEntry(".github/dependabot.yml"),
            FileEntry(".github/workflows/ci.yml"),
            FileEntry("src/app.py"), FileEntry("tests/test_app.py"),
            FileEntry("tests/test_more.py"),
        ],
        readme_text=("# Healthy\n\n## Install\n\npip install healthy\n\n"
                     "## Usage\n\n```bash\nhealthy run\n```\n" + "x" * 500),
        workflow_texts={
            ".github/workflows/ci.yml":
                "permissions:\n  contents: read\njobs:\n  test:\n"
                "    steps:\n      - uses: actions/checkout@v4\n"
        },
        latest_runs=[WorkflowRun("CI", "completed", "success")],
        releases=3,
        latest_release_at=(NOW - timedelta(days=10)).isoformat(),
        contributors=6,
        branch_protected=True,
    )


def scores(snap, cfg=None):
    return {c.check_id: c.score for c in run_checks(snap, cfg or Config(), NOW)}


class CheckTests(unittest.TestCase):
    def test_registry_is_populated(self):
        self.assertGreaterEqual(len(REGISTRY), 18)

    def test_healthy_repo_scores_high(self):
        result = scores(healthy_snapshot())
        self.assertEqual(result["license"], 10)
        self.assertEqual(result["maintained"], 10)
        self.assertEqual(result["ci_green"], 10)
        self.assertEqual(result["dangerous_workflow"], 10)
        self.assertGreaterEqual(result["readme"], 8)

    def test_empty_repo_scores_low(self):
        result = scores(Snapshot(full_name="octo/empty"))
        self.assertEqual(result["license"], 0)
        self.assertEqual(result["readme"], 0)
        self.assertEqual(result["ci_present"], 0)
        self.assertEqual(result["tests_present"], 0)

    def test_unknown_is_none_not_zero(self):
        result = scores(Snapshot(full_name="octo/x", source="local"))
        self.assertIsNone(result["discoverability"])
        self.assertIsNone(result["branch_protection"])
        self.assertIsNone(result["ci_green"])

    def test_dangerous_workflow_detected(self):
        snap = healthy_snapshot()
        snap.workflow_texts[".github/workflows/ci.yml"] = (
            "on: pull_request_target\njobs:\n  x:\n    steps:\n"
            "      - run: echo ${{ github.event.issue.title }}\n"
            "      - run: curl https://example.com/i.sh | sh\n"
        )
        self.assertLessEqual(scores(snap)["dangerous_workflow"], 2)

    def test_committed_secret_and_binary_flagged(self):
        snap = healthy_snapshot()
        snap.files += [FileEntry(".env"), FileEntry("dist/app.exe"),
                       FileEntry(".env.example")]
        result = scores(snap)
        self.assertEqual(result["no_committed_secrets"], 0)
        self.assertLess(result["binary_artifacts"], 10)

    def test_archived_repo_not_maintained(self):
        snap = healthy_snapshot()
        snap.archived = True
        self.assertEqual(scores(snap)["maintained"], 0)

    def test_failed_ci_lowers_score(self):
        snap = healthy_snapshot()
        snap.latest_runs = [WorkflowRun("CI", "completed", "failure")]
        self.assertEqual(scores(snap)["ci_green"], 6)

    def test_config_ignore_and_weight(self):
        cfg = Config(weights={"license": 0}, ignored={"readme"})
        ids = [c.check_id for c in run_checks(healthy_snapshot(), cfg, NOW)]
        self.assertNotIn("license", ids)
        self.assertNotIn("readme", ids)


if __name__ == "__main__":
    unittest.main()
