"""The words `<c-panel-time-since>` shows for an elapsed time, such as "3 hours, 5 minutes".

`panelTimeSince` in `alpine-components.js` words the time the same way while the page stays open,
so a change to the units or the wording here is made there too.
"""

from __future__ import annotations

import datetime

from django.utils import timezone

MINUTE = 60
HOUR = 60 * MINUTE
DAY = 24 * HOUR

# Fixed lengths, unlike Django's calendar months and years, so the browser can count on from the
# server's seconds without the dates.
UNITS: tuple[tuple[int, str, str], ...] = (
    (365 * DAY, "year", "years"),
    (30 * DAY, "month", "months"),
    (7 * DAY, "week", "weeks"),
    (DAY, "day", "days"),
    (HOUR, "hour", "hours"),
    (MINUTE, "minute", "minutes"),
)
DEPTH = 2


def seconds_since(
    value: datetime.datetime, now: datetime.datetime | None = None
) -> int:
    """Whole seconds from `value` to `now` (the current time by default); 0 for a later `value`."""
    elapsed = (now or timezone.now()) - value
    return max(0, int(elapsed.total_seconds()))


def time_since_text(seconds: int) -> str:
    """The largest unit with a count, and the next unit down when it has one, as Django's
    `timesince` words them, with a non-breaking space between number and unit."""
    counts = []
    remaining = seconds
    for unit_seconds, _singular, _plural in UNITS:
        count, remaining = divmod(remaining, unit_seconds)
        counts.append(count)
    first = next((index for index, count in enumerate(counts) if count), None)
    if first is None:
        return "0\xa0minutes"
    parts = []
    for index in range(first, min(first + DEPTH, len(UNITS))):
        count = counts[index]
        if not count:
            break
        _unit_seconds, singular, plural = UNITS[index]
        parts.append(f"{count}\xa0{singular if count == 1 else plural}")
    return ", ".join(parts)
