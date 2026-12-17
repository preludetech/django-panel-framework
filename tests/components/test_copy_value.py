"""Tests for the <c-panel-copy-value /> cotton component."""

from __future__ import annotations

import lxml.html

from tests.cotton_helpers import render_cotton


def _render(source: str) -> lxml.html.HtmlElement:
    return lxml.html.fromstring(render_cotton(source))


def test_the_value_is_held_in_a_read_only_input() -> None:
    root = _render('<c-panel-copy-value value="abc123" label="API key" />')

    (field,) = root.cssselect("input")
    assert field.get("value") == "abc123"
    assert field.get("readonly") is not None


def test_the_input_is_named_by_the_label() -> None:
    root = _render('<c-panel-copy-value value="abc123" label="API key" />')

    assert root.cssselect("input")[0].get("aria-label") == "API key"


def test_the_copy_button_is_named_after_the_label() -> None:
    root = _render('<c-panel-copy-value value="abc123" label="API key" />')

    (button,) = root.cssselect("button")
    assert button.get("aria-label") == "Copy API key"
    assert button.get("type") == "button"


def test_the_copy_button_calls_the_components_copy_method() -> None:
    root = _render('<c-panel-copy-value value="abc123" label="API key" />')

    assert root.cssselect("button")[0].get("x-on:click") == "copy"


def test_the_announcement_sits_in_a_polite_live_region() -> None:
    root = _render('<c-panel-copy-value value="abc123" label="API key" />')

    (region,) = root.cssselect("[role=status]")
    assert region.get("aria-live") == "polite"


def test_a_value_with_markup_is_escaped_in_the_input() -> None:
    html = render_cotton(
        '<c-panel-copy-value :value="value" label="API key" />',
        value='"><script>x</script>',
    )

    (field,) = lxml.html.fromstring(html).cssselect("input")
    assert field.get("value") == '"><script>x</script>'
    assert "<script>" not in html
