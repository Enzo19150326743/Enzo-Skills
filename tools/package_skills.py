"""Build installable skill directories. Test both the source and each extracted ZIP."""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import unquote, urlsplit
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import yaml

ROOT = Path(__file__).resolve().parents[1]
COMMON = ("SKILL.md", "agents/openai.yaml")
# Explicit install manifests: never bundle tests, private notes, local edits in
# extra files, temporary Word files, .git, Python caches or generated outputs.
SKILLS = {
    "context-handoff-keeper": COMMON + (
        "LICENSE", "scripts/check_handoff.py",
        "references/checks.md", "references/templates.md",
    ),
    "interview-coach": COMMON + (
        "scripts/word_template.py", "assets/interview-template.docx", "assets/排版样张.docx",
        "references/evidence.md", "references/interviewer-questions.md",
        "references/preparation.md", "references/project-deep-dive.md",
        "references/quick-answer.md", "references/research.md", "references/self-introduction.md",
        "references/voice-examples.md", "references/word-layout.md",
    ),
}


def require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def validate(directory: Path) -> None:
    name = directory.name
    skill = directory / "SKILL.md"
    text = skill.read_text(encoding="utf-8")
    parts = text.split("---\n", 2)
    require(len(parts) == 3 and not parts[0] and bool(parts[2].strip()), f"Missing SKILL.md content: {name}")
    meta = yaml.safe_load(parts[1])
    require(meta["name"] == name and bool(meta["description"].strip()), f"Invalid skill metadata: {name}")
    agent = yaml.safe_load((directory / "agents/openai.yaml").read_text(encoding="utf-8"))
    for field in ("display_name", "short_description"):
        require(bool(agent["interface"][field].strip()), f"Missing {field}: {name}")
    for md in [skill, *(directory / "references").glob("*.md")]:
        raw = md.read_text(encoding="utf-8")
        require(bool(raw.strip()), f"Empty reference: {md.name}")
        for target in re.findall(r"\[[^\]\n]*\]\(([^)\n]+)\)", raw):
            link = urlsplit(target.strip("<>"))
            if link.scheme or link.netloc or not link.path:
                continue
            path = (md.parent / unquote(link.path)).resolve()
            require(path.is_relative_to(directory.resolve()) and path.is_file(), f"Broken link: {md.name} → {target}")


def test_sources(sources: dict[str, Path]) -> None:
    discovered = set(ROOT.glob("*/*/SKILL.md"))
    require(discovered == {directory / "SKILL.md" for directory in sources.values()},
            "Update the release manifest for the current set of skills")
    for name, directory in sources.items():
        tests = unittest.TestLoader().discover(str(directory / "scripts"))
        require(tests.countTestCases() > 0, f"No tests found: {name}")
        require(unittest.TextTestRunner(verbosity=2).run(tests).wasSuccessful(), f"Tests failed: {name}")


def smoke(directory: Path) -> None:
    validate(directory)
    if directory.name == "context-handoff-keeper":
        args = ["scripts/check_handoff.py", "SKILL.md", "--root", "."]
    else:
        args = ["scripts/word_template.py", "check", "assets/interview-template.docx", "assets/排版样张.docx"]
    subprocess.run([sys.executable, "-B", *args], cwd=directory, check=True)


def package(path: Path, items: dict[str, Path]) -> None:
    files = {}
    for name, directory in items.items():
        for relative in SKILLS[name]:
            source = directory / relative
            require(source.is_file() and source.resolve() == source and source.stat().st_size > 0,
                    f"Invalid release file: {name}/{relative}")
            files[f"{name}/{relative}"] = source.read_bytes()
    with ZipFile(path, "w") as archive:
        for key, content in sorted(files.items()):
            entry = ZipInfo(key)  # stable epoch and permissions across build machines
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, content, compress_type=ZIP_DEFLATED)
    with ZipFile(path) as archive, TemporaryDirectory() as temp:
        require(sorted(archive.namelist()) == sorted(files) and archive.testzip() is None,
                f"Invalid ZIP: {path.name}")
        archive.extractall(temp)
        for key, original in files.items():
            require((Path(temp) / key).read_bytes() == original, f"Changed after extraction: {key}")
        for name in items:
            smoke(Path(temp) / name)
    print(f"PASS {path.name} ({len(files)} files)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", help="Release version without v")
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[A-Za-z0-9]+(?:[.-][A-Za-z0-9]+)*)?", args.version):
        parser.error("Expected a version like 0.1.0 or 0.1.0-rc.1")
    sources = {name: next(ROOT.glob(f"*/{name}")) for name in SKILLS}
    test_sources(sources)
    args.output.mkdir(parents=True, exist_ok=True)
    targets = {name: {name: path} for name, path in sources.items()}
    targets["enzo-skills"] = sources
    with TemporaryDirectory(dir=args.output) as staging:
        for name, items in targets.items():
            package(Path(staging) / f"{name}-{args.version}.zip", items)
        for path in Path(staging).glob("*.zip"):
            path.replace(args.output / path.name)


if __name__ == "__main__":
    main()
