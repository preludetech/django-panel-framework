"""Tests for the <c-panel-progress-bar /> cotton component."""

from __future__ import annotations

import lxml.html
import pytest

from tests.cotton_helpers import render_cotton


def _parse(html: str) -> lxml.html.HtmlElement:
    return lxml.html.fragment_fromstring(html, create_parent="div")


def _text_outside_progress(root: lxml.html.HtmlElement) -> list[str]:
    """Each text shown on its own, leaving out what the progress element holds."""
    return [
        text.strip()
        for text in root.xpath(".//text()[not(ancestor::progress)]")
        if text.strip()
    ]


def test_renders_a_native_progress_element_with_an_aria_label() -> None:
    html = render_cotton(
        '<c-panel-progress-bar percentage="72" label="Course progress" />'
    )

    assert "<progress" in html
    assert 'aria-label="Course progress"' in html


def test_has_no_progressbar_role() -> None:
    html = render_cotton('<c-panel-progress-bar percentage="72" />')

    assert 'role="progressbar"' not in html


def test_percentage_text_appears_outside_the_progress_element() -> None:
    html = render_cotton('<c-panel-progress-bar percentage="72" />')

    root = _parse(html)
    assert "72%" in _text_outside_progress(root)
    (progress,) = root.cssselect("progress")
    assert progress.xpath("following::*[normalize-space() = '72%']")
    assert progress.xpath("preceding::*[normalize-space() = '72%']") == []


@pytest.mark.parametrize(
    ("percentage", "expected_value"), [("-5", "0"), ("150", "100")]
)
def test_percentage_out_of_range_clamps_the_progress_value(
    percentage: str, expected_value: str
) -> None:
    html = render_cotton(f'<c-panel-progress-bar percentage="{percentage}" />')

    assert f'value="{expected_value}"' in html


def test_show_label_renders_the_label_as_visible_text() -> None:
    html = render_cotton(
        '<c-panel-progress-bar percentage="50" label="Reading" show_label="true" />'
    )

    assert ">Reading<" in html


def test_label_is_not_visible_text_without_show_label() -> None:
    html = render_cotton('<c-panel-progress-bar percentage="50" label="Reading" />')

    assert ">Reading<" not in html


def test_show_label_false_string_hides_the_visible_label() -> None:
    html = render_cotton(
        '<c-panel-progress-bar percentage="72" label="Course progress" show_label="False" />'
    )

    assert "Course progress</span>" not in html


def test_empty_percentage_renders_0() -> None:
    html = render_cotton('<c-panel-progress-bar percentage="" />')

    assert 'value="0"' in html
    assert "0%" in _text_outside_progress(_parse(html))


def test_small_size_keeps_the_label_value_and_percentage_text() -> None:
    html = render_cotton(
        '<c-panel-progress-bar size="small" percentage="40" label="Intro progress" />'
    )

    assert 'aria-label="Intro progress"' in html
    assert 'value="40"' in html
    assert "40%" in _text_outside_progress(_parse(html))
