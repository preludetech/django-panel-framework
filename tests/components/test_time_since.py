"""Tests for the <c-panel-time-since /> cotton component."""

from __future__ import annotations

import datetime

import lxml.html

from django.test import override_settings
from django.utils import timezone

from tests.cotton_helpers import render_cotton


def _render(value: object) -> str:
    return render_cotton('<c-panel-time-since :value="value" />', value=value)


def test_the_time_since_is_a_time_element_holding_the_moment() -> None:
    moment = timezone.now() - datetime.timedelta(hours=3, minutes=5)

    root = lxml.html.fromstring(_render(moment))

    assert root.tag == "time"
    local = timezone.localtime(moment)
    assert root.get("datetime").startswith(local.strftime("%Y-%m-%dT%H:%M"))


def test_the_server_words_the_time_since_and_the_browser_keeps_counting() -> None:
    moment = timezone.now() - datetime.timedelta(hours=3, minutes=5)

    root = lxml.html.fromstring(_render(moment))

    assert root.text_content() == "3\xa0hours, 5\xa0minutes"
    assert root.get("x-data") == "panelTimeSince"
    assert 3 * 3600 + 5 * 60 <= int(root.get("data-seconds")) < 3 * 3600 + 6 * 60


def test_without_a_value_the_time_since_shows_a_dash() -> None:
    assert _render(None).strip() == "-"


def test_the_seconds_stay_a_plain_number_with_thousand_separators_on() -> None:
    moment = timezone.now() - datetime.timedelta(hours=3)

    with override_settings(USE_THOUSAND_SEPARATOR=True):
        root = lxml.html.fromstring(_render(moment))

    assert root.get("data-seconds").isdigit()
