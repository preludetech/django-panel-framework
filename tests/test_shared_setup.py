"""The setup in ``conftest.py`` that every test shares."""

import subprocess
import sys
from pathlib import Path

import pytest

from django.contrib.sites.models import Site


def test_the_database_is_blocked_for_a_test_that_does_not_ask_for_it():
    with pytest.raises(RuntimeError, match="Database access not allowed"):
        Site.objects.count()


def test_a_test_that_needs_no_database_passes_when_run_on_its_own():
    # A child run, because this run's other tests ask for the database and so
    # hide a shared fixture that wrongly needs it.
    alone = test_the_database_is_blocked_for_a_test_that_does_not_ask_for_it
    result = subprocess.run(  # noqa: S603
        [
            sys.executable,
            "-m",
            "pytest",
            "-p",
            "no:cacheprovider",
            f"{Path(__file__)}::{alone.__name__}",
        ],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stdout
