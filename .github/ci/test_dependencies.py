"""Offline checks for the dependency policy and the weekly verification path."""
from contextlib import redirect_stdout
import io
import re
import unittest
from unittest.mock import patch

import release
from tools import audit_dependencies as deps


def response(name, version, alerts=None):
    return {"info": {"name": name, "version": version, "yanked": False},
            "vulnerabilities": alerts or []}


class DependencyTests(unittest.TestCase):
    def test_readme_word_install_matches_approved_versions(self):
        readme = (deps.ROOT / "README.md").read_text(encoding="utf-8")
        command, = re.findall(r"`python3 -m pip install (python-docx==[^`]+)`", readme)
        locked = deps.pins((deps.ROOT / deps.LOCK).read_text(encoding="utf-8"))
        runtime = deps.pins("\n".join(command.split()))
        self.assertEqual(set(runtime), {"python-docx", "lxml", "typing-extensions"})
        self.assertEqual(runtime, {name: locked[name] for name in runtime})
        self.assertIn("pyyaml", locked)

    def test_no_skipping_unpinned_duplicate_or_recursive_requirements(self):
        for text in ("# blank", "a>=1", "a==1.*", "a==1; os_name == 'posix'", "a-b==1\na_b==2",
                     "-r dev.txt", "--index-url https://example.invalid", "file:///tmp/x"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                deps.pins(text)

    def test_new_manifest_requires_coverage(self):
        deps.check_manifests([deps.LOCK, "skill/SKILL.md"])
        for path in ("other/requirements-dev.txt", "requirements/dev.in", "skill/pyproject.toml", "package.json", "uv.lock"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                deps.check_manifests([deps.LOCK, path])

    @patch.object(deps, "release_data")
    def test_new_pin_is_audited_and_withdrawn_findings_are_skipped(self, fetch):
        fetch.side_effect = [response("one", "1.2.3"), response("Two_New", "3", [
            {"id": "OLD", "withdrawn": "2025-02-01T00:00:00Z"}])]
        with redirect_stdout(io.StringIO()):
            deps.audit(deps.pins("one==1.2.3\nTwo_New==3"))
        self.assertEqual(fetch.call_count, 2)
        fetch.assert_called_with("two-new", "3")

    @patch.object(deps, "release_data")
    def test_fail_closed_and_report_all_affected_packages(self, fetch):
        bad = response("bad", "1")
        bad["info"]["yanked"] = True
        fetch.side_effect = [
            response("affected", "1", [{"id": "TEST-001", "withdrawn": None}]),
            response("other", "2"), TimeoutError(), {"info": bad["info"]}, bad,
            {"info": response("missing", "1")["info"]},
            response("invalid", "1", [{"id": "TEST-002", "withdrawn": "unknown"}]),
        ]
        names = ["affected", "other", "offline", "wrong", "bad", "missing", "invalid"]
        with self.assertRaises(SystemExit) as error:
            deps.audit(dict.fromkeys(names, "1"))
        self.assertIn("TEST-001", str(error.exception))
        for name in names:
            self.assertIn(name + "==1", str(error.exception))

    def test_scheduled_run_cannot_publish(self):
        self.assertEqual(release.plan("schedule", "refs/heads/main", "4.0.0", "publish", "1.2.3"),
                         ("1.2.3", "verify"))
