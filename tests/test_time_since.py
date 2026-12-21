"""The words `<c-panel-time-since>` shows for an elapsed time."""

from __future__ import annotations

import datetime

import pytest

from panel_framework.time_since import seconds_since, time_since_text

MINUTE = 60
HOUR = 60 * MINUTE
DAY = 24 * HOUR


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [
        pytest.param(0, "0\xa0minutes", id="nothing-elapsed"),
        pytest.param(59, "0\xa0minutes", id="under-a-minute"),
        pytest.param(MINUTE, "1\xa0minute", id="one-minute"),
        pytest.param(2 * MINUTE, "2\xa0minutes", id="minutes"),
        pytest.param(3 * HOUR, "3\xa0hours", id="whole-hours"),
        pytest.param(3 * HOUR + 5 * MINUTE, "3\xa0hours, 5\xa0minutes", id="two-units"),
        pytest.param(
            DAY + 2 * HOUR + 7 * MINUTE, "1\xa0day, 2\xa0hours", id="at-most-two-units"
        ),
        pytest.param(DAY + 7 * MINUTE, "1\xa0day", id="stops-at-a-zero-unit"),
        pytest.param(9 * DAY, "1\xa0week, 2\xa0days", id="weeks"),
        pytest.param(38 * DAY, "1\xa0month, 1\xa0week", id="months-of-thirty-days"),
        pytest.param(400 * DAY, "1\xa0year, 1\xa0month", id="years-of-365-days"),
    ],
)
def test_time_since_text_words_the_largest_two_adjacent_units(
    seconds: int, expected: str
) -> None:
    assert time_since_text(seconds) == expected


def test_seconds_since_counts_whole_seconds_to_now() -> None:
    now = datetime.datetime(2026, 11, 3, 12, 0, tzinfo=datetime.UTC)

    assert seconds_since(now - datetime.timedelta(minutes=2, seconds=30), now) == 150


def test_seconds_since_a_future_moment_is_zero() -> None:
    now = datetime.datetime(2026, 11, 3, 12, 0, tzinfo=datetime.UTC)

    assert seconds_since(now + datetime.timedelta(minutes=5), now) == 0
