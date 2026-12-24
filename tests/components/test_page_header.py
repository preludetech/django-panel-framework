"""Tests for the <c-panel-page-header /> cotton component."""

from __future__ import annotations

import lxml.html
import pytest

from tests.cotton_helpers import render_cotton


def _parse(source: str) -> lxml.html.HtmlElement:
    return lxml.html.fragment_fromstring(render_cotton(source), create_parent="div")


def test_default_heading_level_is_h1() -> None:
    root = _parse('<c-panel-page-header title="Overview" />')

    assert [h.text for h in root.cssselect("h1")] == ["Overview"]


def test_heading_level_3_renders_h3() -> None:
    root = _parse('<c-panel-page-header title="Overview" heading_level="3" />')

    assert [h.text for h in root.cssselect("h3")] == ["Overview"]


@pytest.mark.parametrize("heading_level", ["0", "7", "abc", ""])
def test_an_unknown_heading_level_falls_back_to_h1(heading_level: str) -> None:
    root = _parse(
        f'<c-panel-page-header title="Overview" heading_level="{heading_level}" />'
    )

    assert [h.text for h in root.cssselect("h1")] == ["Overview"]


def test_title_id_lands_on_the_heading_element() -> None:
    root = _parse('<c-panel-page-header title="Overview" title_id="instance-title" />')

    assert [h.text for h in root.cssselect("h1#instance-title")] == ["Overview"]


def test_badge_slot_content_renders_outside_the_heading_element() -> None:
    root = _parse(
        """
        <c-panel-page-header title="Overview">
            <c-slot name="badge"><span data-testid="badge">Active</span></c-slot>
        </c-panel-page-header>
        """
    )

    assert root.cssselect("[data-testid='badge']")
    assert root.cssselect("h1 [data-testid='badge']") == []
    ordered = root.cssselect("h1, [data-testid='badge']")
    assert [element.tag for element in ordered] == ["h1", "span"]


def test_meta_slot_renders_when_given() -> None:
    html = render_cotton(
        """
        <c-panel-page-header title="Overview">
            <c-slot name="meta">learner@example.com</c-slot>
        </c-panel-page-header>
        """
    )

    assert "learner@example.com" in html


def test_actions_slot_content_renders() -> None:
    root = _parse(
        """
        <c-panel-page-header title="Overview">
            <c-slot name="actions"><button>Save</button></c-slot>
        </c-panel-page-header>
        """
    )

    assert [button.text for button in root.cssselect("button")] == ["Save"]


def test_title_is_escaped() -> None:
    html = render_cotton('<c-panel-page-header title="<script>" />')

    assert "<script>" not in html
    assert "&lt;script&gt;" in html


def test_stats_slot_renders_once() -> None:
    html = render_cotton(
        """
        <c-panel-page-header title="Overview">
            <c-slot name="stats">stats-marker</c-slot>
        </c-panel-page-header>
        """
    )

    assert html.count("stats-marker") == 1
