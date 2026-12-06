"""What the Claude Code plugin says about the code is true of the code."""

from __future__ import annotations

import importlib
import re
from pathlib import Path

import pytest

from django.conf import global_settings

import panel_framework
from panel_framework import config as framework_config

REPO_ROOT = Path(__file__).resolve().parents[2]
PLUGIN_DIR = REPO_ROOT / "claude_plugins" / "panel-framework"
PACKAGE_DIR = Path(panel_framework.__file__).resolve().parent
TEMPLATES_DIR = PACKAGE_DIR / "templates"
COTTON_DIR = TEMPLATES_DIR / "cotton"
STATIC_DIR = PACKAGE_DIR / "static"
CHECKS_FILE = PACKAGE_DIR / "checks.py"
HOST_CONTRACT_DIR = PLUGIN_DIR / "skills" / "host-contract"
REFERENCE_FILE = REPO_ROOT / "docs" / "reference.md"
SCANNED_FILES = sorted([*PLUGIN_DIR.rglob("*.md"), REFERENCE_FILE])

DOTTED_NAME = re.compile(r"(?<![\w.])panel_framework\.[A-Za-z_][\w.]*")
CHECK_ID = re.compile(r"panel_framework\.[EW]\d{3}")
COMPONENT_TAG = re.compile(
    r"(?<![\w-])c-(?:panel|data-table)(?:-[a-z0-9]+|\.[a-z0-9_]+)*"
)
PACKAGE_PATH = re.compile(r"(?<![\w/.-])panel_framework/[\w./-]*[\w/]")
SETTING_TOKEN = re.compile(r"`([A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+)`")
BACKTICKED = re.compile(r"`([^`\s]+)`")
REPO_PATH_PREFIXES = ("docs/", "tests/", "scripts/")
ROOT_FILES = re.compile(r"[A-Z][A-Z_]*\.md|pyproject\.toml|package\.json")
STATIC_PREFIXES = (
    "panel_framework/js/",
    "panel_framework/css/",
    "panel_framework/vendor/",
)


def dotted_names(text: str) -> list[str]:
    """Each `panel_framework.<name>` in `text`, check IDs excluded."""
    names = (match.group(0).rstrip(".") for match in DOTTED_NAME.finditer(text))
    return [name for name in names if not CHECK_ID.fullmatch(name)]


def unresolved_dotted_names(names: list[str]) -> list[str]:
    """The names that do not resolve: import the longest importable module
    prefix, then `getattr` the rest."""
    return [name for name in names if not _resolves(name)]


def _resolves(dotted: str) -> bool:
    parts = dotted.split(".")
    for end in range(len(parts), 0, -1):
        candidate = ".".join(parts[:end])
        try:
            obj: object = importlib.import_module(candidate)
        except ModuleNotFoundError as error:
            if error.name != candidate:
                raise
            continue
        for attribute in parts[end:]:
            if not hasattr(obj, attribute):
                return False
            obj = getattr(obj, attribute)
        return True
    return False


def check_ids(text: str) -> set[str]:
    return set(CHECK_ID.findall(text))


def component_tags(text: str) -> list[str]:
    return COMPONENT_TAG.findall(text)


def tag_has_component(tag: str) -> bool:
    """`c-panel-icon` is `panel-icon.html`; a dot is a folder, so
    `c-data-table-cells.text` is `data-table-cells/text.html`."""
    relative = tag.removeprefix("c-").replace(".", "/")
    return (COTTON_DIR / f"{relative}.html").is_file() or (
        COTTON_DIR / relative
    ).is_dir()


def package_paths(text: str) -> list[str]:
    return PACKAGE_PATH.findall(text)


def package_path_problem(path: str) -> str | None:
    """Why a `panel_framework/...` path does not exist, or None when it does.

    A `.html` file or folder is a template path, under `templates/`. The
    `js`, `css` and `vendor` folders hold static files. Any other path is
    relative to the repository root."""
    if path.startswith(STATIC_PREFIXES):
        found = (STATIC_DIR / path).exists()
    elif path.endswith((".html", "/")) and not path.startswith(
        ("panel_framework/templates/", "panel_framework/static/")
    ):
        found = (TEMPLATES_DIR / path).exists()
    else:
        found = (REPO_ROOT / path).exists()
    return None if found else f"{path} does not exist"


def named_settings(text: str) -> list[str]:
    return SETTING_TOKEN.findall(text)


def undeclared_settings(names: list[str]) -> list[str]:
    declared = framework_config.PanelFrameworkConfig.declared_settings
    return [
        name
        for name in names
        if name not in declared
        and not hasattr(panel_framework_checks(), name)
        and not hasattr(global_settings, name)
    ]


def panel_framework_checks() -> object:
    # A module-level constant such as REQUIRED_ICON_NAMES is looked up in the
    # module that defines it, which the dotted-name rule resolves.
    return importlib.import_module("panel_framework.checks")


def repo_paths(text: str) -> list[str]:
    """Backticked repo-relative paths that are not `panel_framework/` ones."""
    return [
        token
        for token in BACKTICKED.findall(text)
        if token.startswith(REPO_PATH_PREFIXES) or ROOT_FILES.fullmatch(token)
    ]


def missing_repo_paths(paths: list[str]) -> list[str]:
    return [path for path in paths if not (REPO_ROOT / path.rstrip("/")).exists()]


def _label(path: Path) -> str:
    return path.relative_to(REPO_ROOT).as_posix()


def test_the_scan_found_files() -> None:
    assert SCANNED_FILES


def test_the_reference_holds_no_external_link() -> None:
    assert re.findall(r"https?://\S+", REFERENCE_FILE.read_text()) == []


def test_every_dotted_name_resolves() -> None:
    unresolved = [
        f"{_label(path)}: {name}"
        for path in SCANNED_FILES
        for name in unresolved_dotted_names(dotted_names(path.read_text()))
    ]

    assert unresolved == []


def test_the_host_contract_names_exactly_the_registered_checks() -> None:
    named: set[str] = set()
    for path in HOST_CONTRACT_DIR.rglob("*.md"):
        named |= check_ids(path.read_text())

    assert named == check_ids(CHECKS_FILE.read_text())


def test_every_check_id_a_file_names_is_registered() -> None:
    registered = check_ids(CHECKS_FILE.read_text())
    unknown = [
        f"{_label(path)}: {check_id}"
        for path in SCANNED_FILES
        for check_id in sorted(check_ids(path.read_text()) - registered)
    ]

    assert unknown == []


def test_every_component_tag_has_a_component_file() -> None:
    missing = [
        f"{_label(path)}: {tag}"
        for path in SCANNED_FILES
        for tag in component_tags(path.read_text())
        if not tag_has_component(tag)
    ]

    assert missing == []


def test_every_package_path_exists() -> None:
    problems = [
        f"{_label(path)}: {problem}"
        for path in SCANNED_FILES
        for named in package_paths(path.read_text())
        if (problem := package_path_problem(named))
    ]

    assert problems == []


def test_every_setting_named_is_declared() -> None:
    undeclared = [
        f"{_label(path)}: {name}"
        for path in SCANNED_FILES
        for name in undeclared_settings(named_settings(path.read_text()))
    ]

    assert undeclared == []


def test_every_repo_path_named_exists() -> None:
    missing = [
        f"{_label(path)}: {named}"
        for path in SCANNED_FILES
        for named in missing_repo_paths(repo_paths(path.read_text()))
    ]

    assert missing == []


def test_unresolved_dotted_names_reports_a_renamed_symbol() -> None:
    names = dotted_names("Use `panel_framework.views.NoSuchView` here.")

    assert unresolved_dotted_names(names) == ["panel_framework.views.NoSuchView"]


def test_unresolved_dotted_names_accepts_a_real_symbol() -> None:
    names = dotted_names("Use panel_framework.sites.resolve_site. Then stop.")

    assert names == ["panel_framework.sites.resolve_site"]
    assert unresolved_dotted_names(names) == []


def test_dotted_names_leaves_check_ids_to_the_check_id_rule() -> None:
    assert dotted_names("`panel_framework.E001` and panel_framework.W003.") == []


def test_check_ids_reports_an_id_the_code_lacks() -> None:
    named = check_ids("Fires `panel_framework.E099` when a table is odd.")

    assert named - check_ids(CHECKS_FILE.read_text()) == {"panel_framework.E099"}


@pytest.mark.parametrize(
    ("tag", "exists"),
    [
        ("c-panel-icon", True),
        ("c-data-table-cells.text", True),
        ("c-panel-no-such-thing", False),
    ],
)
def test_tag_has_component(tag: str, exists: bool) -> None:
    assert component_tags(f"Use <{tag}> here.") == [tag]
    assert tag_has_component(tag) is exists


@pytest.mark.parametrize(
    ("path", "exists"),
    [
        ("panel_framework/shell/base.html", True),
        ("panel_framework/shell/", True),
        ("panel_framework/js/shell-components.js", True),
        ("panel_framework/CUSTOMISING.md", True),
        ("panel_framework/shell/no_such.html", False),
        ("panel_framework/no_such_module.py", False),
    ],
)
def test_package_path_problem(path: str, exists: bool) -> None:
    assert package_paths(f"Read `{path}`.") == [path]
    assert (package_path_problem(path) is None) is exists


def test_undeclared_settings_reports_a_setting_the_config_lacks() -> None:
    names = named_settings("Set `PANEL_TABLE_PAGE_SIZE` or `PANEL_NO_SUCH_SETTING`.")

    assert undeclared_settings(names) == ["PANEL_NO_SUCH_SETTING"]


def test_undeclared_settings_accepts_a_framework_constant() -> None:
    assert undeclared_settings(named_settings("Draw `REQUIRED_ICON_NAMES`.")) == []


def test_missing_repo_paths_reports_a_missing_file() -> None:
    paths = repo_paths("Read `README.md` and `docs/no_such_page.md`.")

    assert missing_repo_paths(paths) == ["docs/no_such_page.md"]


def test_undeclared_settings_accepts_a_django_setting() -> None:
    assert undeclared_settings(named_settings("Add it to `INSTALLED_APPS`.")) == []


def test_undeclared_settings_still_reports_an_invented_setting() -> None:
    names = named_settings("Set `PANEL_FRAMEWORK_NO_SUCH_SETTING`.")

    assert undeclared_settings(names) == ["PANEL_FRAMEWORK_NO_SUCH_SETTING"]
