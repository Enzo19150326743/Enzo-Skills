# Enzo 的 Skills

- [Context Handoff Keeper](<01-Vibe Coding必备Skill/context-handoff-keeper>) 整理开发交接，检查项目内的文件链接，并对照 Git 基线找出需要复核的引用。
- [Interview Coach](02-实习求职必备Skill/interview-coach) 结合岗位和简历准备面试，支持自我介绍、项目深挖、模拟问答和带导航的 Word 手册。

## 下载和安装

从 [GitHub Releases](https://github.com/Enzo19150326743/Enzo-Skills/releases) 下载一个 ZIP。下表中的 `<版本>` 指文件名里不含 v 的版本号。

| 下载文件 | 解压后得到 |
| --- | --- |
| `context-handoff-keeper-<版本>.zip` | `context-handoff-keeper/`，含交接模板、检查脚本和许可文件 |
| `interview-coach-<版本>.zip` | `interview-coach/`，含面试参考资料、Word 模板、中文样张及排版脚本 |
| `enzo-skills-<版本>.zip` | 上述两个文件夹并列，可一次安装 |

1. 先解压到空目录。需要替换旧版时，先备份自己的修改。
2. 把需要的技能文件夹放到目标项目的 `.agents/skills/` 下。安装后应能直接看到 `.agents/skills/interview-coach/SKILL.md` 或 `.agents/skills/context-handoff-keeper/SKILL.md`。如果解压工具创建了同名外层文件夹，只移动里面有 `SKILL.md` 的那一层。
3. 在支持这些技能的客户端重新打开项目。例如，发出 `$context-handoff-keeper 请整理当前开发交接`，或 `$interview-coach 请根据这份 JD 和简历做一次模拟面试`。

安装包不会自动安装 Python 或运行脚本。交接检查需要 Python 3.9 或以上版本，对比提交时还需 Git。面试手册的 Word 功能需在运行脚本的 Python 环境里安装 `python-docx`，建议在独立的 Python 3.12 环境使用已测试的版本组合 `python3 -m pip install python-docx==1.2.0 lxml==6.1.1 typing_extensions==4.16.0`。用例、模板和样张均不包含你的面试材料。

[交接检查说明](<01-Vibe Coding必备Skill/context-handoff-keeper/references/checks.md>)包含文件链接和基线复核示例。[Word 模板接口](02-实习求职必备Skill/interview-coach/references/word-layout.md)说明输入格式、文档生成和回读检查。同名 Word 输出会覆盖已有文件，建议另存。书签和链接校验通过后，仍应在目标软件中检查分页。

## 开发者自检与打包

在仓库根目录使用 Python 3.12 和 Git。建议先创建虚拟环境并激活。Windows 已激活的环境可将 `python3` 换成 `python`。

```sh
python3 -B tools/audit_dependencies.py
python3 -m pip install --no-deps --only-binary=:all: -r tools/requirements.txt
python3 -m pip check
python3 -B tools/package_skills.py 0.1.0
```

依赖审计需联网查询 [PyPI 各版本的已知漏洞](https://docs.pypi.org/api/json/#known-vulnerabilities)。`tools/requirements.txt` 固定 Word 功能的三项依赖和打包时使用的 PyYAML。新增 Python 依赖时，在此清单逐行固定直接和间接依赖，每行使用 `包名==版本号`。安装时关闭自动补装，`pip check` 会检查缺失或不兼容的依赖。

版本号可换成待发布版本。脚本运行两个技能的全部单元测试，按文件清单生成三个 ZIP，再分别解压到临时目录，检查技能头信息、代理配置、引用路径和文件内容，运行交接检查与 Word 样张、模板校验。检查通过后将文件写入 `dist/`。发布包不含测试代码、临时文件或 Python 缓存。

只跑某组测试时可以执行以下命令。

```sh
python3 -B -m unittest discover -s "01-Vibe Coding必备Skill/context-handoff-keeper/scripts" -v
python3 -B -m unittest discover -s "02-实习求职必备Skill/interview-coach/scripts" -v
```

工作流调用方式和发布步骤见[自动发布](.github/RELEASE.md)。
