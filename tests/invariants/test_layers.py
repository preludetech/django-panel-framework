"""Every module of the package imports only the modules below it."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.check_layers import check

REPO_ROOT = Path(__file__).resolve().parents[2]

# The session-wide stub-table fixture needs a test database, and pytest-django
# only builds one when a collected test asks for it. Without this mark, running
# this module on its own errors in that fixture.
pytestmark = pytest.mark.django_db


def test_every_module_uses_only_the_modules_below_it() -> None:
    assert check(REPO_ROOT) == []
