"""Tests for the <c-panel-empty-state /> cotton component."""

from __future__ import annotations

import lxml.html

from tests.cotton_helpers import render_cotton


def _parse(source: str) -> lxml.html.HtmlElement:
    return lxml.html.fragment_fromstring(render_cotton(source), create_parent="div")


def test_icon_is_decorative() -> None:
    root = _parse('<c-panel-empty-state icon="search" message="No results" />')

    assert root.cssselect("[aria-hidden='true'] > svg[data-icon='search']")


def test_no_icon_renders_no_icon_element() -> None:
    html = render_cotton('<c-panel-empty-state message="No results" />')

    assert "<svg" not in html


def test_message_is_inside_a_paragraph_with_no_heading() -> None:
    root = _parse('<c-panel-empty-state message="No results yet" />')

    assert [p.text for p in root.cssselect("p")] == ["No results yet"]
    assert root.cssselect("h1, h2, h3, h4, h5, h6") == []


def test_slot_content_renders() -> None:
    html = render_cotton(
        '<c-panel-empty-state message="No results">'
        '<c-panel-button href="/new/">Create one</c-panel-button>'
        "</c-panel-empty-state>"
    )

    assert "Create one" in html


def test_compact_size_is_a_paragraph_with_no_icon() -> None:
    root = _parse(
        '<c-panel-empty-state size="compact" icon="notes" message="No reports yet." />'
    )

    assert [p.text for p in root.cssselect("p")] == ["No reports yet."]
    assert root.cssselect("svg") == []


def test_compact_size_renders_the_slot() -> None:
    html = render_cotton(
        '<c-panel-empty-state size="compact" message="None">'
        '<c-panel-button href="/new/">Add</c-panel-button></c-panel-empty-state>'
    )

    assert "Add" in html
