"""Tests for the <c-panel-callout /> cotton component."""

from __future__ import annotations

import lxml.html
import pytest

from tests.cotton_helpers import render_framework_default

TONES = ["info", "success", "warning", "error"]


def _default(attrs: str = "", slot: str = "Careful") -> lxml.html.HtmlElement:
    return lxml.html.fromstring(
        render_framework_default(f"<c-panel-callout {attrs}>{slot}</c-panel-callout>")
    )


def _classes(element: lxml.html.HtmlElement) -> list[str]:
    return (element.get("class") or "").split()


def test_the_framework_default_renders_without_a_callout_class() -> None:
    """The first test proves the framework file rendered, not the host wrapper."""
    box = _default()

    assert "callout" not in " ".join(box.xpath("descendant-or-self::*/@class"))
    assert "Careful" in box.text_content()


@pytest.mark.parametrize("tone", TONES)
def test_framework_default_tints_each_tone_from_theme_tokens(tone: str) -> None:
    classes = _classes(_default(f'tone="{tone}"'))

    assert f"bg-{tone}/10" in classes
    assert f"border-{tone}/20" in classes


@pytest.mark.parametrize("tone", TONES)
def test_framework_default_shows_a_decorative_tone_icon(tone: str) -> None:
    icons = _default(f'tone="{tone}"').xpath("//svg")

    assert len(icons) == 1
    assert icons[0].get("aria-hidden") == "true"


@pytest.mark.parametrize(
    ("tone", "role"),
    [("info", None), ("warning", None), ("error", "alert"), ("success", "status")],
)
def test_framework_default_gives_each_tone_its_role(
    tone: str, role: str | None
) -> None:
    assert _default(f'tone="{tone}"').get("role") == role


def test_framework_default_renders_an_unknown_tone_as_info() -> None:
    box = _default('tone="bogus"')

    assert "bg-info/10" in _classes(box)
    assert box.get("role") is None


def test_framework_default_passes_attributes_through() -> None:
    box = _default('data-testid="x" data-error-summary class="mt-4"')

    assert box.get("data-testid") == "x"
    assert box.get("data-error-summary") is not None
    assert "mt-4" in _classes(box)


def test_framework_default_renders_the_title_escaped_once() -> None:
    html = render_framework_default(
        '<c-panel-callout title="We couldn\'t save">x</c-panel-callout>'
    )

    assert "We couldn&#x27;t save" in html or "We couldn't save" in html
    assert "&amp;" not in html


def _slot_container(box: lxml.html.HtmlElement) -> lxml.html.HtmlElement:
    return box.xpath("//strong/.. | //div[contains(@class, 'space-y-3')]")[0]


def test_framework_default_drops_the_marker_of_a_single_item_list() -> None:
    """A one-item list in the slot used to show a disc before its text."""
    box = _default(slot="<ul><li>Check your email.</li></ul>")

    assert "[&_:is(ul,ol):has(>li:only-child)]:list-none" in _classes(
        _slot_container(box)
    )


def test_framework_default_keeps_the_bullets_of_a_longer_list() -> None:
    """Only a one-item list loses its marker: the class is conditional on one child."""
    classes = _classes(_slot_container(_default(slot="<ul><li>a</li><li>b</li></ul>")))

    assert "[&_:is(ul,ol)]:list-none" not in classes
    assert "[&_:is(ul,ol)]:list-inside" in classes
