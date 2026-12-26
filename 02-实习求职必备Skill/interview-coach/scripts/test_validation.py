"""Regression coverage for input validation and safe regeneration."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from word_template import add_bank, audit, new_document, render


def payload():
    follow = {"id": "Q1a", "title": "怎样确认？", "answer": ["我重新核对了原始记录。"]}
    question = {"id": "Q1", "title": "做了什么？", "answer": ["我整理了活动报名数据。"], "followups": [follow]}
    return {
        "cover": {"company": "测试公司", "role": "测试岗位", "name": "示例用户"},
        "sections": [["段落一"], ["段落二"], ["介绍"], [{"title":"项目", "questions":[question]}],
                     ["反问"], ["速查"], ["来源"]],
    }


class ValidationTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.target = Path(tmp.name) / "test.docx"

    def test_reject_incomplete_cover(self):
        for change in ({}, {"name": None}, {"name": ["李"]}, {"role": "  "}):
            data = payload()
            if change:
                data["cover"].update(change)
            else:
                data["cover"] = {}
            with self.subTest(fields=change), self.assertRaises(ValueError):
                render(data, self.target)
        self.assertFalse(self.target.exists())

    def test_blank_section_leaves_deliverable_unchanged(self):
        data = payload()
        render(data, self.target)
        self.assertEqual(audit(self.target)["errors"], [])
        before = self.target.read_bytes()
        data["sections"][2] = ["  ", ""]
        with self.assertRaisesRegex(ValueError, "第 3 章"):
            render(data, self.target)
        self.assertEqual(before, self.target.read_bytes())

    def test_hint_only_and_empty_questions_rejected_before_writing(self):
        doc = new_document()
        start = len(doc.paragraphs)
        for bad in (None, [], ["  "], [{"note":"只写了提示"}], [{"heading":"标题"}]):
            data = payload()["sections"][3]
            data[0]["questions"][0]["followups"][0]["answer"] = bad
            with self.subTest(answer=bad), self.assertRaisesRegex(ValueError, "Q1a"):
                add_bank(doc, data)
        with self.assertRaisesRegex(ValueError, "缺少主问题"):
            add_bank(doc, [{"title":"空分组","questions":[]}])
        self.assertEqual(len(doc.paragraphs), start)

    def test_bad_nav_never_overwrites_existing_output(self):
        data = payload()
        data["sections"][0] = [{"links":[["错位","missing"]]}]
        self.target.write_bytes(b"old-file")
        with self.assertRaisesRegex(ValueError, "内部链接无目标"):
            render(data, self.target)
        self.assertEqual(self.target.read_bytes(), b"old-file")

    def test_invalid_section_content(self):
        for bad in ({"note":"不得丢失"}, [{"heading":" "}], [{"links":[]}], [{"url":"u"}]):
            data = payload()
            data["sections"][1] = bad
            with self.subTest(value=bad), self.assertRaisesRegex(ValueError, "第 2 章"):
                render(data,self.target)

    def test_protected_non_docx_and_invalid_files(self):
        from docx import Document
        note = self.target.with_suffix(".md")
        note.write_text("保留原件",encoding="utf-8")
        with self.assertRaisesRegex(ValueError, ".docx"):
            render(payload(),note)
        self.assertEqual(note.read_text(encoding="utf-8"),"保留原件")
        self.assertTrue(audit(note)["errors"])
        Document().save(self.target)
        self.assertTrue(audit(self.target)["errors"])
