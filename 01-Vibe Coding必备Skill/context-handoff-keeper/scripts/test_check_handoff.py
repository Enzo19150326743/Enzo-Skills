from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
import subprocess

from check_handoff import check


class HandoffTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        (self.root / "docs").mkdir()
        self.note = self.root / "docs" / "继续.md"
        (self.root / "旧 文件").write_text("kept", encoding="utf8")

    def scan(self, text, base=None):
        self.note.write_text(text, encoding="utf8")
        return check(self.note, self.root, base)

    def test_local_paths_and_ignored_examples(self):
        result = self.scan("[a](../旧%20文件#s) [b](<../旧 文件>) [文](#intro) [网](https://example.net)\n"
                           "```md\n[示例](no.txt)\n```\n`[示例](no.txt)`\n[错](bad.txt)")
        self.assertEqual(result["existing_paths"], 1)
        self.assertEqual(result["issues"], [{"line": 6, "issue": "路径不存在", "path": "docs/bad.txt"}])

    def test_no_outside_traversal(self):
        result = self.scan("[外部](../../未核实)")
        self.assertEqual(result["issues"], [{"line": 1,"issue": "跨项目链接未检查"}])
        with self.assertRaises(ValueError):
            check(Path(__file__), self.root)

    def test_inline_example_is_not_a_baseline(self):
        result = self.scan("示例 `<!-- handoff-base: 12ab345 -->`")
        self.assertIsNone(result["base"])
        with self.assertRaisesRegex(ValueError, "第 1 行"):
            self.scan("<!-- handoff-base: xyz -->")

    def test_invalid_revision(self):
        with self.assertRaises(ValueError):
            self.scan("ok", "--help")
        with self.assertRaises(ValueError):
            self.scan("<!-- handoff-base: abcdef0 -->\n<!-- handoff-base: abcdef1 -->")

    def test_git_baseline_and_worktree(self):
        def run(*args):
            return subprocess.check_output(["git", "-C", str(self.root), *args], text=True).strip()
        run("init", "-q")
        run("add", "旧 文件")
        run("-c", "user.name=Local Test", "-c", "user.email=local@example.org",
            "-c", "commit.gpgsign=false", "commit", "-qm", "fixture")
        sha = run("rev-parse", "--short", "HEAD")
        text = f"<!-- handoff-base: {sha} -->\n[a](<../旧 文件>)"
        self.assertFalse(self.scan(text)["issues"])
        (self.root / "旧 文件").write_text("changed", encoding="utf8")
        self.assertEqual(self.scan(text)["issues"][0]["path"], "旧 文件")
        self.assertEqual(run("diff", "--cached", "--name-only"), "")
