"""Fail a release when the tag, the project version and the changelog disagree.

Run from the repository root: `python -m tests.check_release_tag <tag>`.
"""

from __future__ import annotations

import json
import re
import sys
import tomllib
from pathlib import Path

PLUGIN_MANIFEST = Path("claude_plugins/panel-framework/.claude-plugin/plugin.json")


def release_mismatches(
    tag: str, pyproject_text: str, changelog_text: str, plugin_json_text: str | None
) -> list[str]:
    """Each way the tag, the project version, the newest changelog entry and the
    plugin manifest version disagree. `plugin_json_text` is None when the manifest
    file does not exist."""
    version = tomllib.loads(pyproject_text)["project"]["version"]
    newest = re.search(r"^## \[([^\]]+)\]", changelog_text, re.MULTILINE)
    changelog_version = newest.group(1) if newest else None
    tagged = tag.removeprefix("v")
    mismatches: list[str] = []
    if version != tagged:
        mismatches.append(f"pyproject.toml version {version} is not tag {tag}")
    if changelog_version != tagged:
        mismatches.append(
            f"newest CHANGELOG.md entry {changelog_version} is not tag {tag}"
        )
    if plugin_json_text is None:
        mismatches.append(f"{PLUGIN_MANIFEST} is missing")
    else:
        plugin_version = json.loads(plugin_json_text).get("version")
        if plugin_version != tagged:
            mismatches.append(
                f"{PLUGIN_MANIFEST} version {plugin_version} is not tag {tag}"
            )
    return mismatches


def main(argv: list[str]) -> int:
    plugin_json_text = PLUGIN_MANIFEST.read_text() if PLUGIN_MANIFEST.exists() else None
    mismatches = release_mismatches(
        argv[1],
        Path("pyproject.toml").read_text(),
        Path("CHANGELOG.md").read_text(),
        plugin_json_text,
    )
    print("\n".join(mismatches))  # noqa: T201
    return 1 if mismatches else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
