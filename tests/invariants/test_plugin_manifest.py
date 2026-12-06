"""The Claude Code plugin ships a valid marketplace entry, manifest and skills."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
MARKETPLACE = REPO_ROOT / ".claude-plugin" / "marketplace.json"
PLUGIN_DIR = REPO_ROOT / "claude_plugins" / "panel-framework"
PLUGIN_NAME = "panel-framework"
# Claude Code truncates a skill's listing past this many characters.
LISTING_LIMIT = 1536
SKILL_LINE_LIMIT = 500

CONFIG_KEYS = [
    "Manage command",
    "Test command",
    "Tailwind build command",
    "Testing skill",
    "Icon skill",
    "File storage skill",
    "Vocabulary skill",
    "Host panel skill",
]
CONFIG_BULLET = re.compile(r"^- ([^:\n]+):[ \t]*(.*)$", re.MULTILINE)

FRONTMATTER = re.compile(r"\A---\n(.*?)\n---\n", re.DOTALL)
FRONTMATTER_LINE = re.compile(r"^([A-Za-z_-]+):[ \t]*(.*)$", re.MULTILINE)


def read_frontmatter(text: str) -> dict[str, str]:
    block = FRONTMATTER.match(text)
    if block is None:
        return {}
    return {
        key: value.strip().strip('"')
        for key, value in FRONTMATTER_LINE.findall(block.group(1))
    }


def marketplace_problems(marketplace: dict[str, object], repo_root: Path) -> list[str]:
    plugins = marketplace.get("plugins")
    if not isinstance(plugins, list) or len(plugins) != 1:
        return ["the marketplace must list exactly one plugin"]
    entry = plugins[0]
    if not isinstance(entry, dict):
        return ["the plugin entry must be an object"]
    problems: list[str] = []
    if entry.get("name") != PLUGIN_NAME:
        problems.append(f"the plugin entry is named {entry.get('name')!r}")
    if "version" in entry:
        problems.append("the plugin entry sets a version; plugin.json owns it")
    source = entry.get("source")
    if not isinstance(source, str):
        problems.append("the plugin entry has no source path")
    elif ".." in Path(source).parts:
        problems.append(f"the source {source!r} contains '..'")
    elif not (repo_root / source).is_dir():
        problems.append(f"the source {source!r} is not a directory")
    return problems


def skill_problems(skill_dir: Path) -> list[str]:
    skill_file = skill_dir / "SKILL.md"
    if not skill_file.is_file():
        return [f"{skill_dir.name}: SKILL.md is missing"]
    text = skill_file.read_text()
    front = read_frontmatter(text)
    problems: list[str] = []
    if front.get("name") != skill_dir.name:
        problems.append(
            f"{skill_dir.name}: name is {front.get('name')!r}, not the directory name"
        )
    if not front.get("description"):
        problems.append(f"{skill_dir.name}: description is missing")
    listing = front.get("description", "") + front.get("when_to_use", "")
    if len(listing) >= LISTING_LIMIT:
        problems.append(
            f"{skill_dir.name}: listing is {len(listing)} characters, "
            f"limit {LISTING_LIMIT}"
        )
    if len(text.splitlines()) >= SKILL_LINE_LIMIT:
        problems.append(
            f"{skill_dir.name}: SKILL.md has {SKILL_LINE_LIMIT} lines or more"
        )
    resources = skill_dir / "resources"
    if resources.is_dir():
        for resource in sorted(path for path in resources.rglob("*") if path.is_file()):
            relative = resource.relative_to(skill_dir).as_posix()
            if relative not in text:
                problems.append(
                    f"{skill_dir.name}: {relative} is not named in SKILL.md"
                )
    return problems


def settings_template_problems(template: dict[str, object]) -> list[str]:
    problems: list[str] = []
    if "enabledPlugins" in template:
        problems.append("the settings template sets enabledPlugins")
    permissions = template.get("permissions")
    allowed = permissions.get("allow") if isinstance(permissions, dict) else None
    if not isinstance(allowed, list) or f"Skill({PLUGIN_NAME}:*)" not in allowed:
        problems.append(f"the settings template does not allow Skill({PLUGIN_NAME}:*)")
    return problems


def config_template_problems(text: str) -> list[str]:
    bullets = CONFIG_BULLET.findall(text)
    keys = [key for key, _ in bullets]
    problems: list[str] = []
    if keys != CONFIG_KEYS:
        problems.append(f"the config template keys are {keys}, not {CONFIG_KEYS}")
    problems.extend(
        f"the config template gives {key} the value {value!r}"
        for key, value in bullets
        if value.strip()
    )
    return problems


def unread_config_key_problems(plugin_dir: Path) -> list[str]:
    """A key is read when its name sits in backticks in a skill, command or resource."""
    sources = "\n".join(
        path.read_text()
        for folder in ("skills", "commands", "resources")
        for path in sorted((plugin_dir / folder).rglob("*.md"))
    )
    return [
        f"the config key {key!r} is read by no skill, command or resource"
        for key in CONFIG_KEYS
        if f"`{key}`" not in sources
    ]


def checklist_problems(text: str) -> list[str]:
    if not re.search(r"^## Visual checklist$", text, re.MULTILINE):
        return ["the visual checklist has no '## Visual checklist' heading"]
    return []


def _write_skill(
    root: Path,
    *,
    name: str = "demo",
    description: str | None = "A demo skill.",
    body_lines: int = 3,
    resource: str | None = None,
) -> Path:
    skill_dir = root / "demo"
    skill_dir.mkdir()
    front = f"---\nname: {name}\n"
    if description is not None:
        front += f"description: {description}\n"
    front += "---\n"
    (skill_dir / "SKILL.md").write_text(front + "line\n" * body_lines)
    if resource is not None:
        (skill_dir / "resources").mkdir()
        (skill_dir / "resources" / resource).write_text("text\n")
    return skill_dir


def test_marketplace_entry_and_manifest_both_name_the_plugin() -> None:
    marketplace = json.loads(MARKETPLACE.read_text())
    manifest = json.loads((PLUGIN_DIR / ".claude-plugin" / "plugin.json").read_text())

    assert marketplace["plugins"][0]["name"] == PLUGIN_NAME
    assert manifest["name"] == PLUGIN_NAME


def test_the_manifest_version_matches_the_package_version() -> None:
    manifest = json.loads((PLUGIN_DIR / ".claude-plugin" / "plugin.json").read_text())
    pyproject = (REPO_ROOT / "pyproject.toml").read_text()
    package_version = re.search(r'^version = "([^"]+)"', pyproject, re.MULTILINE)

    assert package_version is not None
    assert manifest["version"] == package_version.group(1)


def test_the_real_marketplace_has_no_problems() -> None:
    marketplace = json.loads(MARKETPLACE.read_text())

    assert marketplace_problems(marketplace, REPO_ROOT) == []


@pytest.mark.parametrize(
    ("entry_overrides", "expected"),
    [
        ({"version": "1.0.0"}, "sets a version"),
        ({"source": "./claude_plugins/../claude_plugins/panel-framework"}, "'..'"),
    ],
)
def test_marketplace_problems_reports_a_planted_bad_entry(
    entry_overrides: dict[str, str], expected: str
) -> None:
    entry = {
        "name": PLUGIN_NAME,
        "source": "./claude_plugins/panel-framework",
        **entry_overrides,
    }

    problems = marketplace_problems({"plugins": [entry]}, REPO_ROOT)

    assert any(expected in problem for problem in problems)


def test_every_skill_directory_has_no_problems() -> None:
    skill_dirs = sorted(
        path for path in (PLUGIN_DIR / "skills").iterdir() if path.is_dir()
    )

    assert skill_dirs, "no skill directories found"
    problems = [
        problem for skill_dir in skill_dirs for problem in skill_problems(skill_dir)
    ]
    assert problems == []


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({"name": "other"}, "not the directory name"),
        ({"description": None}, "description is missing"),
        ({"description": "x" * LISTING_LIMIT}, "listing is"),
        ({"body_lines": SKILL_LINE_LIMIT}, "lines or more"),
        ({"resource": "extra.md"}, "resources/extra.md is not named"),
    ],
)
def test_skill_problems_reports_a_planted_bad_skill(
    tmp_path: Path, overrides: dict[str, object], expected: str
) -> None:
    skill_dir = _write_skill(tmp_path, **overrides)

    problems = skill_problems(skill_dir)

    assert any(expected in problem for problem in problems)


def test_no_skill_file_sits_outside_a_skill_directory() -> None:
    skills_root = PLUGIN_DIR / "skills"
    stray = [
        path.relative_to(REPO_ROOT).as_posix()
        for path in PLUGIN_DIR.rglob("SKILL.md")
        if path.parent.parent != skills_root
    ]

    assert stray == []


def test_the_settings_template_has_no_problems() -> None:
    template = json.loads((PLUGIN_DIR / "templates" / "settings.json").read_text())

    assert settings_template_problems(template) == []


@pytest.mark.parametrize(
    ("template", "expected"),
    [
        (
            {
                "enabledPlugins": {},
                "permissions": {"allow": ["Skill(panel-framework:*)"]},
            },
            "enabledPlugins",
        ),
        ({"permissions": {"allow": []}}, "does not allow"),
    ],
)
def test_settings_template_problems_reports_a_planted_bad_template(
    template: dict[str, object], expected: str
) -> None:
    assert any(expected in problem for problem in settings_template_problems(template))


def test_the_config_template_has_no_problems() -> None:
    text = (PLUGIN_DIR / "templates" / "config.md").read_text()

    assert config_template_problems(text) == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("# T\n- Manage command: uv run manage.py\n", "the value"),
        ("# T\n- Manage command:\n", "keys are"),
    ],
)
def test_config_template_problems_reports_a_planted_bad_template(
    text: str, expected: str
) -> None:
    assert any(expected in problem for problem in config_template_problems(text))


def test_the_visual_checklist_has_no_problems() -> None:
    text = (PLUGIN_DIR / "resources" / "visual_checklist.md").read_text()

    assert checklist_problems(text) == []


def test_checklist_problems_reports_a_planted_checklist_without_the_heading() -> None:
    problems = checklist_problems("# Checklist\n\n- A bullet.\n")

    assert any("## Visual checklist" in problem for problem in problems)


def test_every_config_key_is_read_by_something() -> None:
    assert unread_config_key_problems(PLUGIN_DIR) == []


def test_unread_config_key_problems_reports_a_planted_plugin(tmp_path: Path) -> None:
    (tmp_path / "skills").mkdir()
    (tmp_path / "commands").mkdir()
    (tmp_path / "resources").mkdir()
    (tmp_path / "commands" / "x.md").write_text("Uses `Manage command` only.\n")

    problems = unread_config_key_problems(tmp_path)

    assert any("'Test command'" in problem for problem in problems)
    assert not any("'Manage command'" in problem for problem in problems)
