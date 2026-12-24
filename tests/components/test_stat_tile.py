"""Tests for the <c-panel-stat-tile /> and <c-panel-stat-row /> cotton components."""

from __future__ import annotations

import lxml.html
import pytest

from tests.cotton_helpers import render_cotton


def test_label_precedes_value_in_source() -> None:
    """The label is a <dt> before the value's <dd>, so the definition list is
    valid even though CSS reorders them so the value shows on top."""
    root = _parse('<c-panel-stat-tile label="Learners" value="42" />')

    assert [part.tag for part in root.cssselect("dt, dd")] == ["dt", "dd"]


def test_label_and_value_render() -> None:
    html = render_cotton('<c-panel-stat-tile label="Learners" value="42" />')

    assert "Learners" in html
    assert "42" in html


def _parse(source: str) -> lxml.html.HtmlElement:
    return lxml.html.fragment_fromstring(render_cotton(source), create_parent="div")


def _decorative_icons(html: str) -> list[str | None]:
    root = lxml.html.fragment_fromstring(html, create_parent="div")
    return [
        icon.get("data-icon")
        for icon in root.cssselect("[aria-hidden='true'] > svg[data-icon]")
    ]


def test_direction_up_renders_the_decorative_trend_up_icon() -> None:
    html = render_cotton(
        '<c-panel-stat-tile label="Progress" value="80%" delta="Up 4 points" direction="up" />'
    )

    assert _decorative_icons(html) == ["trend_up"]
    assert "Up 4 points" in html


def test_direction_down_renders_the_decorative_trend_down_icon() -> None:
    html = render_cotton(
        '<c-panel-stat-tile label="Progress" value="60%" delta="Down 2 points" direction="down" />'
    )

    assert _decorative_icons(html) == ["trend_down"]
    assert "Down 2 points" in html


def test_direction_flat_renders_no_trend_icon() -> None:
    html = render_cotton(
        '<c-panel-stat-tile label="Progress" value="60%" delta="No change" direction="flat" />'
    )

    assert "<svg" not in html
    assert "No change" in html


@pytest.mark.parametrize("tone", ["success", "warning", "error", "info", "muted"])
def test_tone_does_not_change_which_icon_renders(tone: str) -> None:
    """The delta's icon is picked from `direction` alone; `tone` only colours
    the text, so every tone renders the same trend_up icon."""
    html = render_cotton(
        f'<c-panel-stat-tile label="Progress" value="80%" delta="Up 4 points" '
        f'direction="up" tone="{tone}" />'
    )

    assert _decorative_icons(html) == ["trend_up"]


def test_no_delta_dd_when_delta_is_empty() -> None:
    html = render_cotton('<c-panel-stat-tile label="Learners" value="42" />')

    assert "<svg" not in html
    assert len(lxml.html.fromstring(html).cssselect("dd")) == 1


def test_default_slot_renders_after_the_value() -> None:
    html = render_cotton(
        '<c-panel-stat-tile label="Average progress" value="72%">'
        '<progress value="72" max="100"></progress>'
        "</c-panel-stat-tile>"
    )

    value_index = html.index("72%")
    progress_index = html.index("<progress")

    assert value_index < progress_index


def test_sub_line_renders() -> None:
    html = render_cotton(
        '<c-panel-stat-tile label="Learners" value="42" sub="Across 3 cohorts" />'
    )

    assert "Across 3 cohorts" in html


def test_unknown_variant_renders_the_boxed_default() -> None:
    html = render_cotton(
        '<c-panel-stat-tile label="Learners" value="42" variant="unexpected" />'
    )

    assert "Learners" in html
    assert "42" in html


def test_label_is_escaped() -> None:
    html = render_cotton(
        '<c-panel-stat-tile label="<script>alert(1)</script>" value="42" />'
    )

    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html


@pytest.mark.parametrize("variant", ["boxed", "inline"])
def test_stat_row_renders_the_slot_inside_one_root_element(variant: str) -> None:
    html = render_cotton(
        f'<c-panel-stat-row variant="{variant}">'
        '<c-panel-stat-tile label="Learners" value="42" />'
        '<c-panel-stat-tile label="Cohorts" value="3" />'
        "</c-panel-stat-row>"
    )

    (row,) = lxml.html.fragments_fromstring(html.strip())
    assert [term.text_content().strip() for term in row.cssselect("dt")] == [
        "Learners",
        "Cohorts",
    ]


def test_value_content_slot_replaces_the_value_text() -> None:
    root = _parse(
        '<c-panel-stat-tile label="Cohorts" value="3">'
        '<c-slot name="value_content"><a href="/cohorts">3 cohorts</a></c-slot>'
        "</c-panel-stat-tile>"
    )

    (link,) = root.cssselect("dd a")
    assert link.get("href") == "/cohorts"
    assert link.text == "3 cohorts"
    assert [value.text_content().strip() for value in root.cssselect("dd")] == [
        "3 cohorts"
    ]


def test_href_makes_the_whole_tile_one_link() -> None:
    document = lxml.html.fromstring(
        "<div>"
        + render_cotton(
            '<c-panel-stat-tile label="Cohorts" value="3" href="/cohorts" aria-label="3 cohorts" />'
        )
        + "</div>"
    )

    (link,) = document.cssselect("a")
    assert link.get("href") == "/cohorts"
    assert link.get("aria-label") == "3 cohorts"
    assert link.cssselect("dl dt")[0].text_content() == "Cohorts"
    assert link.get("aria-current") is None


def test_selected_marks_the_linked_tile_as_current() -> None:
    document = lxml.html.fromstring(
        "<div>"
        + render_cotton(
            '<c-panel-stat-tile label="Errors" value="2" href="/x" selected="true" />'
        )
        + "</div>"
    )

    (link,) = document.cssselect("a")
    assert link.get("aria-current") == "true"


def test_a_tile_without_href_renders_no_link() -> None:
    html = render_cotton(
        '<c-panel-stat-tile label="Learners" value="42" selected="true" />'
    )

    assert "<a " not in html
    assert "aria-current" not in html
