"""The Claude Code plugin names no host: no FLS word, app, plugin prefix or home path."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCANNED = [
    REPO_ROOT / "claude_plugins" / "panel-framework",
    REPO_ROOT / "docs" / "reference.md",
]
DENYLIST = (
    # Host words
    "freedom_ls",
    "freedom-ls",
    "FreedomLS",
    "Freedom Learning System",
    "FLS",
    "fls-dev",
    # Host apps
    "educator_interface",
    "learner_management",
    "learner_interface",
    "content_engine",
    "form_engine",
    "site_aware_models",
    "role_based_permissions",
    # Host domain words
    "organisation",
    "organization",
    "cohort",
    "learner",
    "educator",
    # A host's name
    "First-Class",
    "first_class",
    # A host's plugin prefixes
    "ds:",
    "sdd:",
    "xpkg:",
    "concrete:",
    "productivity:",
    "django-stack:",
    # Absolute home paths
    "/home/",
)


def _pattern(term: str) -> re.Pattern[str]:
    # A lookbehind and lookahead rather than \b. A term ending in ":" or "/"
    # is a prefix (`sdd:start`), so it has no lookahead; any other term may
    # end in "s" to catch a plural.
    escaped = re.escape(term)
    if not term[-1].isalnum():
        return re.compile(rf"(?<![A-Za-z0-9_]){escaped}", re.IGNORECASE)
    return re.compile(rf"(?<![A-Za-z0-9_]){escaped}s?(?![A-Za-z0-9_])", re.IGNORECASE)


PATTERNS = [(term, _pattern(term)) for term in DENYLIST]


def denylist_hits(text: str) -> list[tuple[int, str]]:
    """Each (line number, term) where a line holds a denylisted term."""
    return [
        (number, term)
        for number, line in enumerate(text.splitlines(), start=1)
        for term, pattern in PATTERNS
        if pattern.search(line)
    ]


def scanned_files() -> list[Path]:
    return sorted(
        path
        for root in SCANNED
        for path in (root.rglob("*") if root.is_dir() else [root])
        if path.is_file() and "__pycache__" not in path.parts
    )


def test_the_scan_found_files() -> None:
    assert scanned_files()


def test_no_plugin_file_names_a_host() -> None:
    hits = [
        f"{path.relative_to(REPO_ROOT)}:{number}: {term}"
        for path in scanned_files()
        for number, term in denylist_hits(path.read_text())
    ]

    assert hits == []


@pytest.mark.parametrize(
    ("text", "term"),
    [
        ("Cohorts are listed", "cohort"),
        ("a LEARNER row", "learner"),
        ("load fls-dev first", "fls-dev"),
        ("see sdd:start", "sdd:"),
        ("under /home/someone/work", "/home/"),
    ],
)
def test_denylist_hits_catches(text: str, term: str) -> None:
    assert (1, term) in denylist_hits(text)


@pytest.mark.parametrize(
    "text",
    [
        "cohortative",
        "kids: a list",
        "flsx",
        "the Learners_table",
    ],
)
def test_denylist_hits_ignores(text: str) -> None:
    assert denylist_hits(text) == []
