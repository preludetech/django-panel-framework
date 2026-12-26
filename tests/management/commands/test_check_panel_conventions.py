"""The `check_panel_conventions` command."""

from __future__ import annotations

import inspect
from io import StringIO
from pathlib import Path

import pytest
from pytest_django.fixtures import SettingsWrapper

from django.core.management import call_command

import panel_framework
from panel_framework import conventions
from panel_framework.conventions import Problem
from tests.stub_panels import StubUndeclaredDestructiveAction

pytestmark = pytest.mark.django_db


def run_command() -> list[str]:
    out = StringIO()
    call_command("check_panel_conventions", stdout=out)
    return out.getvalue().splitlines()


def test_reports_the_hosts_problems_and_none_of_the_frameworks() -> None:
    path = inspect.getfile(StubUndeclaredDestructiveAction)
    line = inspect.getsourcelines(StubUndeclaredDestructiveAction)[1]

    lines = run_command()

    assert any(each.startswith(f"{path}:{line}: ") for each in lines)
    framework = f"{Path(panel_framework.__file__).parent}/"
    assert not [each for each in lines if each.startswith(framework)]


def test_prints_problems_sorted_under_base_dir_with_a_count(
    monkeypatch: pytest.MonkeyPatch, settings: SettingsWrapper, tmp_path: Path
) -> None:
    settings.BASE_DIR = tmp_path
    monkeypatch.setattr(
        conventions,
        "find_problems",
        lambda: [
            Problem(tmp_path / "shop" / "b.py", 3, "second"),
            Problem(tmp_path / "shop" / "a.html", 12, "first"),
        ],
    )

    lines = run_command()

    assert lines[:2] == ["shop/a.html:12: first", "shop/b.py:3: second"]
    assert lines[-1].startswith("2 ")


def test_prints_no_location_when_there_is_nothing_to_report(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(conventions, "find_problems", list)

    lines = run_command()

    assert lines == ["No problems found."]
