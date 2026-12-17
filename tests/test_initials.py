from __future__ import annotations

import pytest

from panel_framework.initials import name_initials


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Acme Corp Ltd", "AL"),
        ("Northside", "N"),
        ("", ""),
        ("   ", ""),
    ],
)
def test_name_initials_takes_the_first_letters_of_the_first_and_last_words(
    name: str, expected: str
) -> None:
    assert name_initials(name) == expected
