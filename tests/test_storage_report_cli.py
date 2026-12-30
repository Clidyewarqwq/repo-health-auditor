import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from repo_health import cli
from repo_health.checks import run_checks
from repo_health.config import Config
from repo_health.local_scan import collect_local_snapshot
from repo_health.models import Snapshot
from repo_health.report import to_html, to_json, to_markdown
from repo_health.scoring import aggregate, build_result, grade_for
from repo_health.storage import History, diff_results

ROOT = Path(__file__).resolve().parents[1]


def result_for(name="octo/x", files=None):
    snap = Snapshot(full_name=name, source="local", files=files or [])
    return build_result(snap, run_checks(snap, Config()))


class ScoringTests(unittest.TestCase):
    def test_grades(self):
        self.assertEqual(grade_for(9.5), "A")
        self.assertEqual(grade_for(7.5), "B")
        self.assertEqual(grade_for(0), "F")

    def test_aggregate_ignores_unknown(self):
        result = result_for()
        self.assertGreater(aggregate(result.checks), 0)


class StorageTests(unittest.TestCase):
    def test_history_trend_and_diff(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "h.db"
            with History(db) as history:
                history.record(result_for())
                from repo_health.models import FileEntry
                history.record(result_for(files=[FileEntry("LICENSE")]))
                trend = history.trend("octo/x")
                self.assertEqual(len(trend), 2)
                newest = history.latest("octo/x")
            diff = diff_results(result_for(), newest)
            self.assertEqual(diff["full_name"], "octo/x")
            self.assertIn("changes", diff)


class ReportTests(unittest.TestCase):
    def test_all_formats(self):
        result = result_for()
        self.assertIn("octo/x", to_markdown([result]))
        parsed = json.loads(to_json([result]))
        self.assertEqual(parsed["full_name"], "octo/x")
        page = to_html([result])
        self.assertIn("<!DOCTYPE html>", page)
        self.assertIn("data-filter", page)

    def test_html_escapes_repo_name(self):
        result = result_for(name="<script>alert(1)</script>")
        self.assertNotIn("<script>alert", to_html([result]))


class LocalScanTests(unittest.TestCase):
    def test_scan_this_repo(self):
        snap = collect_local_snapshot(ROOT)
        paths = snap.paths()
        self.assertIn("README.md", paths)
        self.assertIn("pyproject.toml", paths)
        self.assertTrue(snap.workflow_texts)
        self.assertEqual(snap.license_spdx, "MIT")


class CliTests(unittest.TestCase):
    def test_checks_command(self):
        self.assertEqual(cli.main(["checks"]), 0)

    def test_audit_local_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out.json"
            code = cli.main(["audit", "--local", str(ROOT),
                             "--format", "json", "-o", str(out)])
            self.assertEqual(code, 0)
            data = json.loads(out.read_text())
            self.assertIn("overall", data)
            self.assertGreater(data["overall"], 5)

    def test_fail_under_exit_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "README.md").write_text("hi")
            code = cli.main(["audit", "--local", tmp, "--fail-under", "9.9"])
            self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
