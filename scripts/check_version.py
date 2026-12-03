"""Check that every file names the same version, and print that version's changelog text.

python scripts/check_version.py              # used by CI
python scripts/check_version.py v1.2.3       # also compares with a git tag
python scripts/check_version.py --notes      # prints the changelog section
"""

import json
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def versions() -> dict[str, str]:
    init = (ROOT / "app" / "__init__.py").read_text(encoding="utf-8")
    found = re.search(r'__version__ = "([^"]+)"', init)
    return {
        "pyproject.toml": tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))[
            "project"
        ]["version"],
        "app/__init__.py": found.group(1) if found else "missing",
        "web/package.json": json.loads((ROOT / "web/package.json").read_text(encoding="utf-8"))[
            "version"
        ],
    }


def notes(version: str) -> str:
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    match = re.search(rf"^## {re.escape(version)}\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    return match.group(1).strip() if match else ""


def main() -> int:
    found = versions()
    for arg in sys.argv[1:]:
        if not arg.startswith("--"):
            found["git tag"] = arg.removeprefix("v")
    version = found["pyproject.toml"]
    if len(set(found.values())) != 1:
        print(f"Versions differ: {found}", file=sys.stderr)
        return 1
    if not notes(version):
        print(f"CHANGELOG.md has no text for {version}", file=sys.stderr)
        return 1
    print(notes(version) if "--notes" in sys.argv else version)
    return 0


if __name__ == "__main__":
    sys.exit(main())
