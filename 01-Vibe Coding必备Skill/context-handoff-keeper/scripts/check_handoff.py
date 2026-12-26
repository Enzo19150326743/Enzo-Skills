"""Offline handoff preflight. Only follows links to files under an explicit repository root."""
import argparse
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import unquote, urlsplit

LINK = re.compile(r"(?<!!)\[[^\]\n]*\]\((?:<([^>]+)>|([^\s)]+))(?:\s+[\"'][^\"']*[\"'])?\)")
SHA = re.compile(r"[a-fA-F0-9]{7,40}")
BASE = re.compile(r"<!--\s*handoff-base:\s*([A-Fa-f0-9]{7,40})\s*-->")


def git(root, *args):
    try:
        result = subprocess.run(
            ["git", "--no-optional-locks", "-C", str(root), *args],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=8, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout if result.returncode == 0 else None


def check(entry, root, base=None):
    root = root.resolve()
    entry = entry.resolve()
    if not root.is_dir() or not entry.is_relative_to(root) or not entry.is_file():
        raise ValueError("指定入口必须是项目目录中的现有文件")
    issues = []
    refs = {}
    revisions = set()
    fence = None
    for number, line in enumerate(entry.read_text(encoding="utf-8-sig").splitlines(), 1):
        match = re.match(r"^\s*(`{3,}|~{3,})", line)
        if match:
            marker = match[1]
            if not fence:
                fence = marker
            elif marker.startswith(fence):
                fence = None
            continue
        if fence:
            continue
        marker = line.strip()
        if marker.startswith("<!--") and "handoff-base" in marker:
            baseline = BASE.fullmatch(marker)
            if not baseline:
                raise ValueError(f"第 {number} 行的基线格式有误，提交号须为 7 至 40 位十六进制")
            revisions.add(baseline[1])
            continue
        for link in LINK.finditer(re.sub(r"`[^`]*`", "", line)):
            raw = link[1] or link[2]
            try:
                url = urlsplit(raw)
            except ValueError:
                issues.append({"line": number, "issue": "链接格式无效"})
                continue
            if url.scheme or url.netloc or not url.path:
                continue
            try:
                path = (entry.parent / unquote(url.path)).resolve()
                if not path.is_relative_to(root):
                    issues.append({"line": number, "issue": "跨项目链接未检查"})
                    continue
                name = path.relative_to(root).as_posix()
                if not path.exists():
                    issues.append({"line": number, "path": name, "issue": "路径不存在"})
                else:
                    refs.setdefault(name, number)
            except (OSError, RuntimeError, ValueError):
                issues.append({"line": number, "issue": "无法解析本地路径"})
    if base is None:
        if len(revisions) > 1:
            raise ValueError("交接中存在多个基线，请用 --base 指定")
        base = next(iter(revisions), None)
    if base:
        if not SHA.fullmatch(base):
            raise ValueError("请提供 7 至 40 位十六进制提交号")
        top = git(root, "rev-parse", "--show-toplevel")
        if not top or Path(top.decode().strip()).resolve() != root:
            raise ValueError("比较提交时请指定当前 Git 仓库根目录")
        changes = git(root, "diff", "--no-ext-diff", "--no-textconv", "--no-renames",
                      "--name-only", "-z", base + "^{commit}", "--")
        if changes is None:
            raise ValueError("无法读取指定基线，请检查本地提交历史")
        for raw in changes.split(b"\0"):
            changed = raw.decode("utf-8", errors="replace")
            if changed in refs:
                issues.append({"line": refs[changed], "path": changed, "issue": "引用文件与基线不同，需复核"})
    return {"entry": entry.relative_to(root).as_posix(), "base": base,
            "existing_paths": len(refs), "issues": issues}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("entry", type=Path, help="相对于 --root 的交接文件")
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--base", help="可选，本地 Git 提交号")
    args = parser.parse_args()
    try:
        report = check(args.root / args.entry, args.root, args.base)
    except (OSError, UnicodeError, ValueError, RuntimeError) as error:
        parser.error(str(error))
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if report["issues"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
