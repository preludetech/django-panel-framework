"""Every Alpine component a framework template names is registered by a
framework script, and by one only."""

from __future__ import annotations

import re
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parents[2] / "panel_framework"
TEMPLATES_DIR = PACKAGE_DIR / "templates"
SCRIPTS = (
    PACKAGE_DIR / "static" / "panel_framework" / "js" / "alpine-components.js",
    PACKAGE_DIR / "static" / "panel_framework" / "js" / "shell-components.js",
)

X_DATA_NAME = re.compile(r"""x-data=["']([A-Za-z_][\w$]*)["']""")
REGISTRATION = re.compile(r"""Alpine\.data\(\s*["']([\w$]+)["']""")


def _scripts_by_component_name() -> dict[str, list[str]]:
    """Each registered name, with the script of every registration of it."""
    registrations = [
        (name, script.name)
        for script in SCRIPTS
        for name in REGISTRATION.findall(script.read_text())
    ]
    return {
        name: [script for registered, script in registrations if registered == name]
        for name, _ in registrations
    }


def test_every_component_a_framework_template_names_is_registered() -> None:
    registered = _scripts_by_component_name()
    unregistered = [
        f"{template.relative_to(TEMPLATES_DIR)}: {name}"
        for template in sorted(TEMPLATES_DIR.rglob("*.html"))
        for name in X_DATA_NAME.findall(template.read_text())
        if name not in registered
    ]

    assert not unregistered, (
        "x-data names no framework script registers with Alpine.data(): "
        + "; ".join(unregistered)
    )


def test_no_component_name_is_registered_twice() -> None:
    repeated = [
        f"{name}: {', '.join(scripts)}"
        for name, scripts in _scripts_by_component_name().items()
        if len(scripts) > 1
    ]

    assert repeated == []
