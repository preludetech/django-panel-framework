"""Tests for the <c-data-table-actions /> cotton component."""

from __future__ import annotations

import lxml.html

from tests.cotton_helpers import render_cotton


def test_the_wrapper_holds_its_buttons_and_takes_the_callers_class() -> None:
    html = render_cotton(
        '<c-data-table-actions class="mt-2"><button>A</button><button>B</button></c-data-table-actions>'
    )

    wrapper = lxml.html.fromstring(html)
    classes = set(wrapper.get("class", "").split())

    assert {"panel-data-table-actions", "mt-2"} <= classes
    assert [button.text for button in wrapper.findall("button")] == ["A", "B"]
