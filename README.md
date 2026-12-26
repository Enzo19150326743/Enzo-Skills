# Enzo的Skill

我的个人 Skill，按使用场景分类。

- [Vibe Coding 必备 Skill](<01-Vibe Coding必备Skill/context-handoff-keeper>)：开发交接与上下文整理。
- [实习求职必备 Skill](02-实习求职必备Skill/interview-coach)：面试准备、自我介绍、项目深挖与模拟。

## 开发者自检

在当前仓库根目录执行。交接检查只用 Python 3.9 以上标准库和 Git。面试排版另需 python-docx，建议使用虚拟环境。

```sh
python3 -m unittest discover -s "01-Vibe Coding必备Skill/context-handoff-keeper/scripts" -v
python3 -m unittest discover -s "02-实习求职必备Skill/interview-coach/scripts" -v
```

[交接检查说明](<01-Vibe Coding必备Skill/context-handoff-keeper/references/checks.md>)包括文件链接与基线复核。面试工具的[模板接口](02-实习求职必备Skill/interview-coach/references/word-layout.md)说明如何生成与核验文档。
