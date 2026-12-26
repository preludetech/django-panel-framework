"""Every name a public module lists in `__all__` exists."""

from __future__ import annotations

import importlib

FRAMEWORK = "panel_framework"
PUBLIC_MODULES = [
    "actions",
    "bulk_actions",
    "bulk_runs",
    "config",
    "context",
    "errors",
    "events",
    "filters",
    "forms",
    "housekeeping",
    "lazy_panels",
    "models",
    "panels",
    "quick_view",
    "reference",
    "return_url",
    "run_records",
    "scoping",
    "tables",
    "testing",
    "testing.action_rules",
    "testing.template_rules",
    "tiles",
    "views",
    "widgets",
]


def test_every_public_name_exists() -> None:
    modules = [
        importlib.import_module(f"{FRAMEWORK}.{module}") for module in PUBLIC_MODULES
    ]

    missing = [
        f"{module.__file__}: {name}"
        for module in modules
        for name in module.__all__
        if not hasattr(module, name)
    ]

    assert missing == []
