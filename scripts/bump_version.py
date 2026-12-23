#!/usr/bin/env python3
"""Set a new version everywhere and open its CHANGELOG section.

    python scripts/bump_version.py 0.2.0

Updates src/reelscribe/__init__.py, both Claude plugin manifests, and turns
CHANGELOG.md's "## [Unreleased]" into "## [0.2.0] - <today>" with a fresh
empty Unreleased section above it. Review the diff, then follow docs/RELEASING.md.
"""

from __future__ import annotations

import datetime
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    if len(sys.argv) != 2 or not re.fullmatch(r"\d+\.\d+\.\d+(?:(?:a|b|rc)\d+)?", sys.argv[1]):
        print("usage: python scripts/bump_version.py X.Y.Z", file=sys.stderr)
        return 2
    version = sys.argv[1]

    init = ROOT / "src/reelscribe/__init__.py"
    init.write_text(re.sub(r'^__version__\s*=\s*"[^"]+"', f'__version__ = "{version}"',
                           init.read_text(encoding="utf-8"), count=1, flags=re.M), encoding="utf-8")

    for rel in (".claude-plugin/plugin.json", ".claude-plugin/marketplace.json"):
        path = ROOT / rel
        data = json.loads(path.read_text(encoding="utf-8"))
        if "version" in data:
            data["version"] = version
        for entry in data.get("plugins", []):
            if entry.get("name") == "reelscribe":
                entry["version"] = version
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    changelog = ROOT / "CHANGELOG.md"
    text = changelog.read_text(encoding="utf-8")
    if f"## [{version}]" not in text:
        today = datetime.date.today().isoformat()
        if "## [Unreleased]" not in text:
            print("error: CHANGELOG.md has no '## [Unreleased]' section", file=sys.stderr)
            return 1
        text = text.replace("## [Unreleased]", f"## [Unreleased]\n\n## [{version}] - {today}", 1)
        changelog.write_text(text, encoding="utf-8")
    print(f"Bumped to {version}. Review `git diff`, then see docs/RELEASING.md.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
