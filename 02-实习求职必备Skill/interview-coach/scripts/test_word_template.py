"""内存回归：提示与口述隔离、导航分页和书签，不生成文件。"""
import unittest

from docx.oxml.ns import qn

from word_template import add_bank, add_blocks, add_section, new_document


class LayoutTests(unittest.TestCase):
    def setUp(self):
        self.doc = new_document(company="测试公司", role="运营实习生", name="测试候选人")

    def test_note_is_separate_from_spoken_answer(self):
        add_blocks(self.doc, [{"note": "对方已介绍评测工作时使用。"}, "我想了解具体参与方式。"])
        note, answer = self.doc.paragraphs[-2:]
        self.assertEqual(note.style.name, "Interview Note")
        self.assertTrue(note.text.startswith("提示（不朗读）："))
        self.assertEqual(answer.style.name, "口述正文")
        self.assertNotIn("对方已介绍", answer.text)

    def test_tail_links_stay_with_previous_body(self):
        add_blocks(self.doc, ["本页答案。", {"links": [["返回", "top"]]}])
        body, nav = self.doc.paragraphs[-2:]
        self.assertTrue(body.paragraph_format.keep_with_next)
        self.assertFalse(nav.paragraph_format.keep_with_next)
        self.assertTrue(nav.paragraph_format.keep_together)

    def test_directory_stays_separate_and_targets_resolve(self):
        add_section(self.doc, 4)
        add_bank(self.doc, [{"title": "项目经历", "questions": [{
            "id": "Q01", "title": "讲讲活动", "answer": ["我负责报名。"],
            "followups": [{"id": "Q01a", "title": "怎么算", "answer": ["按签到记录。"]}]
        }]}])
        paragraphs = self.doc.paragraphs
        start = next(p for p in paragraphs if p.style.name == "Heading 2")
        self.assertTrue(start.paragraph_format.page_break_before)
        index_nav = next(p for p in paragraphs if p._p.xpath('./w:hyperlink[@w:anchor="Q01"]'))
        self.assertFalse(index_nav.paragraph_format.keep_with_next)
        self.assertTrue(paragraphs[-2].paragraph_format.keep_with_next)
        names = [n.get(qn("w:name")) for n in self.doc.element.iter(qn("w:bookmarkStart"))]
        # 封面仍有其他章节入口；本例仅生成题库，故只核对题库内链接。
        targets = [h.get(qn("w:anchor")) for p in paragraphs[paragraphs.index(start):]
                   for h in p._p.iter(qn("w:hyperlink"))]
        self.assertEqual(len(names), len(set(names)))
        self.assertTrue(all(target in names for target in targets))

    def test_missing_followup_answer_rejected(self):
        with self.assertRaises(ValueError):
            add_bank(self.doc, [{"title": "经历", "questions": [{
                "id": "Q01", "title": "项目", "answer": ["主答"],
                "followups": [{"id": "Q01a", "title": "细节", "answer": []}]
            }]}])


if __name__ == "__main__":
    unittest.main()
