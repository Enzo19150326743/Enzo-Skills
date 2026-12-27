"""Audit every exact pin in the Skills lock using PyPI release-specific advisories."""
from datetime import datetime
import json
from pathlib import Path
import re
import subprocess
import time
from urllib.error import HTTPError
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parents[1]
LOCK = "tools/requirements.txt"
OTHER_MANIFESTS = {
    "pyproject.toml", "setup.cfg", "setup.py", "pipfile", "pipfile.lock",
    "uv.lock", "pdm.lock", "poetry.lock", "pylock.toml", "package.json",
    "package-lock.json", "pnpm-lock.yaml", "yarn.lock",
}


def check_manifests(tracked):
    for path in tracked:
        name = Path(path).name.lower()
        requirements = re.search(r"(requirements|constraints).*\.(txt|in|lock)$", path.lower())
        if path != LOCK and (name in OTHER_MANIFESTS or requirements):
            raise ValueError(f"{path} is not covered. Extend the dependency audit before adding this manifest.")


def canonical(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def pins(text):
    result = {}
    for number, line in enumerate(text.splitlines(), start=1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        match = re.fullmatch(r"([a-zA-Z0-9](?:[a-zA-Z0-9._-]*[a-zA-Z0-9])?)==([0-9]+(?:\.[0-9]+)*)", line)
        if not match or canonical(match[1]) in result:
            raise ValueError(f"{LOCK}:{number} expected one unique name==version per line")
        result[canonical(match[1])] = match[2]
    if not result:
        raise ValueError(f"Empty dependency lock: {LOCK}")
    return result


def release_data(name, version):
    url = f"https://pypi.org/pypi/{name}/{version}/json"
    for delay in (1, 2, None):
        try:
            with urlopen(url, timeout=15) as response:
                return json.load(response)
        except OSError as exc:
            if delay is None or (isinstance(exc, HTTPError) and exc.code not in (429, 500, 502, 503, 504)):
                raise
            time.sleep(delay)


def audit(locked):
    failures = []
    for name, version in locked.items():
        label = f"{name}=={version}"
        try:
            data = release_data(name, version)
            info = data["info"]
            if canonical(info["name"]) != name or info["version"] != version:
                raise ValueError("PyPI returned a different package or version")
            if info["yanked"] is not False:
                raise ValueError("release yanked or status unknown")
            if not isinstance(data["vulnerabilities"], list):
                raise ValueError("invalid PyPI vulnerabilities field")
            ids = []
            for item in data["vulnerabilities"]:
                if item.get("withdrawn") is None:
                    ids.append(item["id"])
                else:
                    # Only a withdrawal timestamp can remove an advisory.
                    datetime.fromisoformat(item["withdrawn"])
            if ids:
                failures.append(f"{label}: {', '.join(ids)}")
            else:
                print(f"OK {label}")
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            failures.append(f"{label}: audit incomplete ({exc})")
    if failures:
        raise SystemExit("\n".join(failures))
    print(f"Checked {len(locked)} pinned packages against PyPI.")


if __name__ == "__main__":
    tracked = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode().split("\0")
    check_manifests(tracked)
    audit(pins((ROOT / LOCK).read_text(encoding="utf-8")))
