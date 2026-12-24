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


def test_every_component_a_framework_template_names_is_registered() -> None:
    registered = {
        name for script in SCRIPTS for name in REGISTRATION.findall(script.read_text())
    }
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
    scripts_by_name: dict[str, list[str]] = {}
    for script in SCRIPTS:
        for name in REGISTRATION.findall(script.read_text()):
            scripts_by_name.setdefault(name, []).append(script.name)

    repeated = [
        f"{name}: {', '.join(scripts)}"
        for name, scripts in scripts_by_name.items()
        if len(scripts) > 1
    ]

    assert repeated == []
