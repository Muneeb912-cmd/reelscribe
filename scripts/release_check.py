#!/usr/bin/env python3
"""Release consistency checks, shared by CI and the release workflow.

    python scripts/release_check.py              # versions agree, CHANGELOG has the section
    python scripts/release_check.py --tag v0.2.0 # ...and the tag matches
    python scripts/release_check.py --notes      # print this version's CHANGELOG section
    python scripts/release_check.py --wheel dist/*.whl  # the wheel ships its data files

Stdlib only, Python 3.9+.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WHEEL_MUST_CONTAIN = [
    "reelscribe/prompts/system.md",
    "reelscribe/prompts/general_review.md",
    "reelscribe/prompts/template_review.md",
    "reelscribe/prompts/condense.md",
    "reelscribe/templates/meeting-notes.md",
    "reelscribe/ui/static/index.html",
    "reelscribe/ui/static/app.js",
    "reelscribe/ui/static/style.css",
]


def package_version() -> str:
    text = (ROOT / "src/reelscribe/__init__.py").read_text(encoding="utf-8")
    match = re.search(r'^__version__\s*=\s*"([^"]+)"', text, re.M)
    if not match:
        sys.exit("error: __version__ not found in src/reelscribe/__init__.py")
    return match.group(1)


def changelog_section(version: str) -> str:
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    match = re.search(rf"^## \[{re.escape(version)}\][^\n]*\n(.*?)(?=^## \[|\Z)", text, re.M | re.S)
    return match.group(1).strip() if match else ""


def check_versions(tag: str | None) -> list[str]:
    version = package_version()
    problems = []
    plugin = json.loads((ROOT / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))
    market = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text(encoding="utf-8"))
    if plugin.get("version") != version:
        problems.append(f".claude-plugin/plugin.json version {plugin.get('version')} != {version}")
    for entry in market.get("plugins", []):
        if entry.get("name") == "reelscribe" and entry.get("version") != version:
            problems.append(f".claude-plugin/marketplace.json version {entry.get('version')} != {version}")
    if not changelog_section(version):
        problems.append(f"CHANGELOG.md has no '## [{version}]' section with content")
    if tag is not None and tag != f"v{version}":
        problems.append(f"tag {tag} does not match package version v{version}")
    skill = (ROOT / "skills/video-review/SKILL.md").read_text(encoding="utf-8")
    if not re.match(r"---\nname: [\w-]+\ndescription: .+?\n---\n", skill, re.S):
        problems.append("skills/video-review/SKILL.md is missing name/description front matter")
    return problems


def check_wheel(path: str) -> list[str]:
    names = set(zipfile.ZipFile(path).namelist())
    return [f"{path} is missing {item}" for item in WHEEL_MUST_CONTAIN if item not in names]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tag", help="git tag being released, e.g. v0.2.0")
    parser.add_argument("--notes", action="store_true", help="print the CHANGELOG section")
    parser.add_argument("--wheel", nargs="+", help="wheel files to inspect")
    args = parser.parse_args()

    if args.notes:
        print(changelog_section(package_version()))
        return 0
    problems = check_wheel_all(args.wheel) if args.wheel else check_versions(args.tag)
    for problem in problems:
        print(f"error: {problem}", file=sys.stderr)
    if not problems:
        print(f"ok: reelscribe {package_version()}")
    return 1 if problems else 0


def check_wheel_all(paths: list[str]) -> list[str]:
    return [p for path in paths for p in check_wheel(path)]


if __name__ == "__main__":
    sys.exit(main())
