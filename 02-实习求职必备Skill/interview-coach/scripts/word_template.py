"""从正式 Word 基底排版七章面试稿，管理题库书签并检查导航。"""
import argparse
import json
import re
from collections import Counter
from copy import deepcopy
from pathlib import Path
from zipfile import BadZipFile
from docx.opc.exceptions import PackageNotFoundError
from lxml.etree import XMLSyntaxError
from tempfile import NamedTemporaryFile

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.shared import Pt

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "assets/interview-template.docx"
EXAMPLE = ROOT / "assets/排版样张.docx"
SECTIONS = ["公司与岗位理解", "本场准备重点", "自我介绍", "分类题库", "反问面试官", "面试前 30 分钟速查", "补充事项与资料来源"]
FIELDS = ("company", "role", "name", "round", "format", "time")
TOKENS = {"company":"〔公司名称〕", "role":"〔应聘岗位〕", "name":"〔候选人姓名〕",
          "round":"〔面试轮次〕", "meeting":"〔面试轮次与形式〕", "time":"〔面试时间〕"}


def add_bookmark(paragraph, name):
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,39}", name):
        raise ValueError("书签需为 1～40 位字母、数字或下划线，且以字母开头")
    root = paragraph._p.getroottree().getroot()
    starts = list(root.iter(qn("w:bookmarkStart")))
    if any(node.get(qn("w:name")) == name for node in starts):
        raise ValueError("书签名称重复：" + name)
    next_id = max((int(n.get(qn("w:id"))) for n in starts), default=-1) + 1
    start, end = OxmlElement("w:bookmarkStart"), OxmlElement("w:bookmarkEnd")
    start.set(qn("w:id"), str(next_id))
    start.set(qn("w:name"), name)
    end.set(qn("w:id"), str(next_id))
    paragraph._p.insert(1 if paragraph._p.pPr is not None else 0, start)
    paragraph._p.append(end)


def add_heading(doc, text, level, anchor):
    p = doc.add_paragraph(text, "Title" if level == 0 else f"Heading {level}")
    add_bookmark(p, anchor)
    return p


def add_body(doc, text):
    return doc.add_paragraph(text, "口述正文")


def add_nav(doc, entries, attach_previous=False):
    if attach_previous and doc.paragraphs:
        previous = doc.paragraphs[-1]
        if previous.style.name in ("口述正文", "Interview Note"):
            # 页尾返回链接跟随上一段；目录导航仍独立排版。
            previous.paragraph_format.keep_with_next = True
    p = doc.add_paragraph(style="Interview Nav")
    p.paragraph_format.keep_with_next = False
    p.paragraph_format.keep_together = True
    for index, (label, target) in enumerate(entries):
        if index:
            p.add_run("   ")
        link = OxmlElement("w:hyperlink")
        link.set(qn("w:anchor"), target)
        link.set(qn("w:history"), "1")
        run, rpr, style = OxmlElement("w:r"), OxmlElement("w:rPr"), OxmlElement("w:rStyle")
        style.set(qn("w:val"), "Hyperlink")
        rpr.append(style)
        run.append(rpr)
        text = OxmlElement("w:t")
        text.text = label
        run.append(text)
        link.append(run)
        p._p.append(link)
    return p


def style_from_paragraph(doc, name, paragraph):
    """Promote the approved direct formatting to a reusable Word style."""
    styles = doc.styles
    style = styles[name] if name in styles else styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
    source_style = paragraph.style
    for prop in ("pPr", "rPr"):
        old = style.element.find(qn("w:" + prop))
        base = deepcopy(source_style.element.find(qn("w:" + prop)))
        if base is None:
            base = OxmlElement("w:" + prop)
        override = paragraph._p.pPr if prop == "pPr" else paragraph.runs[0]._r.rPr
        if override is not None:
            for child in override:
                if child.tag in (qn("w:pStyle"), qn("w:rStyle")):
                    continue
                for prior in base.findall(child.tag):
                    base.remove(prior)
                base.append(deepcopy(child))
        if old is not None:
            style.element.replace(old, base)
        else:
            style.element.append(base)
    return style


def trim_body(doc, keep_cover):
    remove = not keep_cover
    for p in list(doc.paragraphs):
        if p.style.name == "Heading 1":
            remove = True
        if remove:
            p._p.getparent().remove(p._p)


def substitute(doc, pairs):
    parts = [doc.element, doc.sections[0].header._element, doc.sections[0].footer._element]
    pattern = "|".join(re.escape(key) for key in pairs)
    for part in parts:
        for t in part.iter(qn("w:t")):
            original = t.text or ""
            t.text = re.sub(pattern, lambda m: pairs[m.group()], original)


def new_document(**metadata):
    doc = Document(TEMPLATE)
    trim_body(doc, keep_cover=bool(metadata))
    if metadata:
        for key in FIELDS[:3]:
            if not isinstance(metadata.get(key), str) or not metadata[key].strip():
                raise ValueError("缺少封面字段 " + key)
        optional = [p for p in doc.paragraphs if p.text in (TOKENS["meeting"], TOKENS["time"])]
        values = {key: str(metadata.get(key) or "") for key in FIELDS}
        values["meeting"] = "　／　".join(filter(None, [values["round"], values["format"]]))
        for p in optional:
            if not values["meeting" if p.text == TOKENS["meeting"] else "time"]:
                p._p.getparent().remove(p._p)
        pairs = {"　·　"+TOKENS["round"]: "　·　" + values["round"] if values["round"] else ""}
        pairs.update({token: values[key] for key, token in TOKENS.items()})
        substitute(doc, pairs)
        doc.core_properties.title = values["company"] + values["role"] + "面试准备手册"
    else:
        substitute(doc, {"　·　"+TOKENS["round"]: "", **{token: "" for token in TOKENS.values()}})
    return doc


def add_section(doc, number):
    return add_heading(doc, SECTIONS[number-1], 1, "s"+str(number))


def add_link_to_source(doc, title, url):
    p = add_nav(doc, [(title, "source")])
    h = p._p[-1]
    del h.attrib[qn("w:anchor")]
    h.set(qn("r:id"), doc.part.relate_to(url, RT.HYPERLINK, is_external=True))


def add_blocks(doc, blocks):
    if isinstance(blocks, str):
        blocks = [blocks]
    if not isinstance(blocks, list) or not blocks:
        raise ValueError("正文需要字符串或内容块数组")
    wrote = False
    for block in blocks:
        if isinstance(block, str):
            wrote = wrote or bool(block.strip())
        elif isinstance(block, dict):
            keys = block.keys() & {"note", "heading", "url", "links"}
            if len(keys) != 1:
                raise ValueError("每个内容块需要且只能有一种类型")
            kind = next(iter(keys))
            if kind == "links":
                links = block[kind]
                if not isinstance(links, list) or not links or any(
                    not isinstance(pair, (list, tuple)) or len(pair) != 2 or
                    not all(isinstance(x, str) and x.strip() for x in pair)
                    for pair in links
                ):
                    raise ValueError("每个导航项需要文字和目标书签")
            elif not isinstance(block[kind], str) or not block[kind].strip():
                raise ValueError(f"{kind} 的内容不能为空")
            if kind == "url" and not (isinstance(block.get("title"), str) and block["title"].strip()):
                raise ValueError("资料链接需要标题")
            wrote = True
        else:
            raise ValueError("正文只接受文本和内容块")
    if not wrote:
        raise ValueError("正文不能为空")
    for block in blocks:
        if isinstance(block, str):
            if block.strip():
                add_body(doc, block)
        elif "note" in block:
            doc.add_paragraph("提示（不朗读）：" + block["note"], "Interview Note")
        elif "heading" in block:
            p = doc.add_paragraph(block["heading"], "小节标题")
            if block.get("id"):
                add_bookmark(p, block["id"])
        elif "links" in block:
            add_nav(doc, block["links"], attach_previous=True)
        elif "url" in block:
            add_link_to_source(doc, block["title"], block["url"])
        else:
            raise ValueError("无法识别的正文段落：" + str(block))


def has_spoken(blocks):
    if isinstance(blocks, str):
        return bool(blocks.strip())
    return isinstance(blocks, list) and any(isinstance(b, str) and b.strip() for b in blocks)


def check_bank(groups):
    if not isinstance(groups, list) or not groups:
        raise ValueError("第 4 章需要分类题库")
    for index, group in enumerate(groups, 1):
        questions = group.get("questions") if isinstance(group, dict) else None
        if not isinstance(questions, list) or not questions:
            raise ValueError(f"题库分区 {index} 缺少主问题")
        for q in questions:
            followups = q.get("followups") if isinstance(q, dict) else None
            if not isinstance(followups, list) or not followups:
                raise ValueError(f"题库分区 {index} 的主问题缺少追问")
            for item in [q, *followups]:
                if not isinstance(item, dict) or not all(
                    isinstance(item.get(field), str) and item[field].strip()
                    for field in ("title", "id")
                ):
                    raise ValueError(f"题库分区 {index} 的问题缺少标题或书签 ID")
                if not has_spoken(item.get("answer")):
                    raise ValueError("需要至少一段可朗读的答案，提示不算正文。题号 " + item["id"])


def add_bank(doc, groups):
    check_bank(groups)
    number = 0
    for index, group in enumerate(groups, 1):
        heading = doc.add_paragraph(group["title"], "目录分区")
        add_bookmark(heading, f"idx{index}")
        for q in group["questions"]:
            number += 1
            prefix = f'{q["project"]}　' if q.get("project") else ""
            targets = [(f'{number:02d}　{prefix}{q["title"]}', q["id"])]
            targets.extend((f.get("label", f["title"]), f["id"]) for f in q["followups"])
            add_nav(doc, targets)
    number = 0
    for index, group in enumerate(groups, 1):
        last_project = None
        for j, q in enumerate(group["questions"]):
            project = q.get("project")
            if j == 0 or (project and project != last_project):
                p = doc.add_paragraph(group["title"], "Heading 2")
                p.paragraph_format.page_break_before = True
                if project:
                    doc.add_paragraph(project, "项目名称")
            last_project = project
            number += 1
            add_heading(doc, f'{number:02d}　{q["title"]}', 3, q["id"])
            back = [("本题目录", f"idx{index}"), ("总目录", "top")]
            dests = [(f.get("label", f["title"]), f["id"]) for f in q["followups"]]
            add_nav(doc, back + dests).paragraph_format.keep_with_next = True
            add_blocks(doc, q["answer"])
            for f in q["followups"]:
                add_heading(doc, "追问　"+f["title"], 4, f["id"])
                add_blocks(doc, f["answer"])
                add_nav(doc, [("返回主问题", q["id"])] + back, attach_previous=True)


def audit(path):
    try:
        doc = Document(path)
    except (OSError, BadZipFile, PackageNotFoundError, KeyError, ValueError, XMLSyntaxError):
        return {"file": str(path), "bookmarks": 0, "internal_links": 0,
                "errors": ["无法打开 Word 文档，请检查路径和文件格式"]}
    root = doc.element
    errors = []
    if not any(p.text.strip() for p in doc.paragraphs):
        errors.append("未找到非空正文")
    starts = list(root.iter(qn("w:bookmarkStart")))
    names = [s.get(qn("w:name")) for s in starts]
    if len(names) != len(set(names)):
        errors.append("书签名重复")
    ids = [s.get(qn("w:id")) for s in starts]
    ends = [s.get(qn("w:id")) for s in root.iter(qn("w:bookmarkEnd"))]
    if len(set(ids)) != len(ids) or Counter(ids) != Counter(ends):
        errors.append("书签起止不配对")
    targets = [h.get(qn("w:anchor")) for h in root.iter(qn("w:hyperlink")) if h.get(qn("w:anchor"))]
    for target in set(targets) - set(names):
        errors.append("内部链接无目标："+target)
    sizes = {"Heading 1":26, "Heading 3":15, "Heading 4":12, "口述正文":13, "Title":45}
    for p in doc.paragraphs:
        expected = sizes.get(p.style.name)
        if p.style.name == "Heading 2" and p._p.xpath("./w:pPr/w:pageBreakBefore"):
            expected = 21
        if expected:
            for run in p.runs:
                size = run.font.size or p.style.font.size
                if run.text.strip() and size != Pt(expected):
                    errors.append("字号不符：" + p.text[:20])
                    break
        if p.style.name in ("Normal", "口述正文") and p.text:
            ind = p._p.xpath("./w:pPr/w:ind") or p.style.element.xpath("./w:pPr/w:ind")
            if not ind or ind[0].get(qn("w:firstLineChars")) != "200" or p.text.startswith(("  ","　","\t")):
                errors.append("正文缩进异常："+p.text[:16])
    return {"file": str(path), "bookmarks": len(names), "internal_links": len(targets), "errors": errors}


def save_checked(doc, path):
    path = Path(path)
    if path.suffix.lower() != ".docx":
        raise ValueError("输出文件请使用 .docx 扩展名")
    if path.resolve() in {TEMPLATE.resolve(), EXAMPLE.resolve()}:
        raise ValueError("请选择新的交付路径")
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, suffix=".docx", delete=False) as f:
        temp = Path(f.name)
    try:
        doc.save(temp)
        result = audit(temp)
        if result["errors"]:
            raise ValueError(result["errors"])
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def render(data, path):
    if not isinstance(data, dict) or not isinstance(data.get("cover"), dict) or not data["cover"]:
        raise ValueError("请填写封面中的公司、岗位和候选人姓名")
    if not isinstance(data.get("sections"), list) or len(data["sections"]) != 7:
        raise ValueError("完整文档应有七章")
    doc = new_document(**data["cover"])
    for i, content in enumerate(data["sections"], 1):
        add_section(doc, i)
        try:
            if i == 4:
                add_bank(doc, content)
            else:
                add_blocks(doc, content)
        except ValueError as exc:
            raise ValueError(f"第 {i} 章，{exc}") from exc
    save_checked(doc, path)


def build_assets():
    # Preserve the signed-off example byte-for-byte. Rebuild only the working base.
    doc = Document(EXAMPLE)
    pars = doc.paragraphs
    by_text = {p.text: p for p in pars}
    # Copy the note/project/subsection variants before updating built-in headings.
    samples = {"Title": next(p for p in pars if p.style.name=="Title"), "项目名称": by_text["校园闲置市集"], "小节标题": by_text["从一场社区活动理解这门业务"],
               "目录分区": next(p for p in pars if p.text=="简历深挖"),
               "Interview Note": by_text["业务背景取自本册虚构的产品简介。"],
               "Interview Nav": next(p for p in pars if p.style.name=="文内导航" and p.text.startswith("看活动招募场景")),
               "Heading 1": by_text[SECTIONS[0]], "Heading 2": by_text["简历深挖"],
               "Heading 3": next(p for p in pars if p.style.name=="Heading 3"),
               "Heading 4": next(p for p in pars if p.style.name=="Heading 4")}
    for name, p in samples.items():
        # Navigation text is inside a hyperlink, separated by unformatted runs.
        if name == "Interview Nav":
            style = doc.styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
            style.base_style = doc.styles["文内导航"]
            continue
        style_from_paragraph(doc, name, p)
    link_style = doc.styles["Hyperlink"] if "Hyperlink" in doc.styles else doc.styles.add_style("Hyperlink", WD_STYLE_TYPE.CHARACTER)
    seed = next(h for h in doc.element.iter(qn("w:hyperlink")) if h.get(qn("w:anchor"))=="q3")
    link_style.element.replace(link_style.element.get_or_add_rPr(), deepcopy(seed.find(".//"+qn("w:rPr"))))
    # Exact body typography must also work for ordinary Word paragraphs.
    normal = doc.styles["Normal"]
    body = doc.styles["口述正文"]
    for prop in ("pPr","rPr"):
        normal.element.replace(normal.element.find(qn("w:"+prop)),deepcopy(body.element.find(qn("w:"+prop))))
    trim_body(doc, keep_cover=True)
    demo_note = doc.paragraphs[-1]
    demo_note._p.getparent().remove(demo_note._p)
    substitute(doc, {"山序科技":TOKENS["company"],"用户运营实习生":TOKENS["role"],"林悦":TOKENS["name"],
                     "业务一面　／　视频面试":TOKENS["meeting"],"业务一面":TOKENS["round"],
                     "11 月 13 日　周五　14:30":TOKENS["time"],"第一份实习的开场":"本场口述稿"})
    props = doc.core_properties
    props.title = "面试准备手册"; props.subject = ""; props.author = ""; props.last_modified_by = ""
    for key, rel in list(doc.part.rels.items()):
        if rel.reltype == RT.HYPERLINK:
            doc.part.drop_rel(key)
    for field in doc.sections[0].footer._element.iter(qn("w:fldSimple")):
        for t in field.iter(qn("w:t")):
            t.text = "1"
    for i in range(1,8):
        add_section(doc, i)
        if i == 4:
            add_bank(doc,[{"title":"简历深挖","questions":[{"id":"Q01","project":"〔项目名称〕","title":"〔项目全貌题〕","answer":["〔口述回答〕"],"followups":[{"id":"Q01a","title":"〔追问〕","answer":["〔追问答案〕"]}]}]}])
        elif i == 6:
            add_nav(doc,[("自我介绍","s3"),("项目全貌","Q01"),("项目追问","Q01a"),("反问面试官","s5")])
        else:
            add_body(doc, "〔填写本章内容〕")
        add_nav(doc,[("总目录","top")])
    doc.save(TEMPLATE)
    return [TEMPLATE, EXAMPLE]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["init","check","render"])
    parser.add_argument("paths", nargs="*", type=Path)
    args = parser.parse_args()
    if args.command=="render":
        if len(args.paths)!=2:
            parser.error("render 需要内容 JSON 和输出 DOCX")
        if args.paths[0].resolve() == args.paths[1].resolve():
            parser.error("输出路径不能覆盖输入 JSON")
        try:
            render(json.loads(args.paths[0].read_text(encoding="utf-8-sig")), args.paths[1])
        except (ValueError, KeyError, TypeError, OSError) as exc:
            parser.error(str(exc))
        paths=[args.paths[1]]
    elif args.command=="init":
        paths=build_assets()
    else:
        paths=args.paths
        if not paths:
            parser.error("check 需要至少一个 DOCX")
    results=[audit(p) for p in paths]
    print(json.dumps(results, ensure_ascii=False, indent=2))
    if any(r["errors"] for r in results):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
