"""Tests for the <c-panel-status-badge /> cotton component."""

from __future__ import annotations

import lxml.html
import pytest

from tests.cotton_helpers import render_cotton


def _chip(source: str, **context: object) -> lxml.html.HtmlElement:
    html = render_cotton(source, **context)
    root = lxml.html.fragment_fromstring(html, create_parent="div")
    (chip,) = root.cssselect("[data-tone]")
    return chip


@pytest.mark.parametrize("tone", ["success", "warning", "error", "info", "muted"])
def test_known_tone_is_the_chips_tone(tone: str) -> None:
    chip = _chip(f'<c-panel-status-badge tone="{tone}" label="Active" />')

    assert chip.get("data-tone") == tone


@pytest.mark.parametrize("tone", ["primary", "secondary", "unknown", ""])
def test_unmapped_tone_falls_back_to_muted(tone: str) -> None:
    chip = _chip(f'<c-panel-status-badge tone="{tone}" label="Active" />')

    assert chip.get("data-tone") == "muted"


def test_label_is_escaped() -> None:
    html = render_cotton('<c-panel-status-badge tone="success" label="<script>" />')

    assert "<script>" not in html
    assert "&lt;script&gt;" in html


def test_caller_attribute_lands_on_the_chip() -> None:
    html = render_cotton(
        '<c-panel-status-badge tone="success" label="Active" data-testid="status" />'
    )

    assert 'data-testid="status"' in html


class _Badge:
    tone = "warning"
    label = "Pending"


def test_a_badge_object_supplies_the_tone_and_the_label() -> None:
    source = "<c-panel-status-badge :badge='badge' />"

    chip = _chip(source, badge=_Badge())

    assert chip.get("data-tone") == "warning"
    assert "Pending" in chip.text_content()


def test_a_badge_object_wins_over_separate_attributes() -> None:
    source = '<c-panel-status-badge :badge="badge" tone="success" label="Active" />'

    chip = _chip(source, badge=_Badge())

    assert chip.get("data-tone") == "warning"
    assert "Active" not in chip.text_content()
