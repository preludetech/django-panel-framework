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


def test_the_framework_default_renders_without_a_callout_class() -> None:
    """The first test proves the framework file rendered, not the host wrapper."""
    callout = _default()

    assert "callout" not in " ".join(callout.xpath("descendant-or-self::*/@class"))
    assert "Careful" in callout.text_content()


@pytest.mark.parametrize("tone", TONES)
def test_each_tone_names_itself_on_the_root(tone: str) -> None:
    assert _default(f'tone="{tone}"').get("data-tone") == tone


@pytest.mark.parametrize("tone", TONES)
def test_no_tone_draws_an_icon(tone: str) -> None:
    assert _default(f'tone="{tone}"').xpath("descendant-or-self::svg") == []


@pytest.mark.parametrize(
    ("tone", "role"),
    [("info", None), ("warning", None), ("error", "alert"), ("success", "status")],
)
def test_each_tone_implies_its_role(tone: str, role: str | None) -> None:
    assert _default(f'tone="{tone}"').get("role") == role


@pytest.mark.parametrize("tone", TONES)
def test_the_role_attribute_overrides_the_tones_role(tone: str) -> None:
    assert _default(f'tone="{tone}" role="note"').get("role") == "note"


def test_an_unknown_tone_renders_as_info() -> None:
    callout = _default('tone="bogus"')

    assert callout.get("data-tone") == "info"
    assert callout.get("role") is None


def test_attributes_and_class_reach_the_root() -> None:
    callout = _default('data-testid="x" data-error-summary class="mt-4"')

    assert callout.get("data-testid") == "x"
    assert callout.get("data-error-summary") is not None
    assert "mt-4" in (callout.get("class") or "").split()


def test_the_title_leads_the_slot() -> None:
    callout = _default('title="Heads up"')

    assert [strong.text_content() for strong in callout.xpath("./strong")] == [
        "Heads up"
    ]
    assert callout.text_content().split() == ["Heads", "up", "Careful"]


def test_without_a_title_there_is_no_title_element() -> None:
    assert _default().xpath(".//strong") == []


@pytest.mark.parametrize(
    "items",
    [["Check your email."], ["The name is taken.", "The date is past."]],
    ids=["one-item", "two-items"],
)
def test_a_list_in_the_slot_keeps_its_items(items: list[str]) -> None:
    slot = "<ul>" + "".join(f"<li>{item}</li>" for item in items) + "</ul>"

    callout = _default(slot=slot)

    assert [li.text_content() for li in callout.xpath("./ul/li")] == items


def test_the_title_is_escaped_once() -> None:
    html = render_framework_default(
        '<c-panel-callout title="We couldn\'t save">x</c-panel-callout>'
    )

    assert "We couldn&#x27;t save" in html or "We couldn't save" in html
    assert "&amp;" not in html
