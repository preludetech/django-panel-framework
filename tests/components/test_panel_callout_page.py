"""Tests for the <c-panel-callout-page /> cotton component."""

from __future__ import annotations

import copy
from pathlib import Path

import lxml.html
import pytest

from django.conf import settings
from django.test import override_settings

from tests.cotton_helpers import render_cotton, render_framework_default

TONES = ["info", "success", "warning", "error"]

ACTION = '<c-slot name="action"><a href="/fix">Fix</a></c-slot>'


def _page_callout(attrs: str = "", slot: str = "Careful") -> lxml.html.HtmlElement:
    return lxml.html.fromstring(
        render_framework_default(
            f"<c-panel-callout-page {attrs}>{slot}</c-panel-callout-page>"
        )
    )


def _message(card: lxml.html.HtmlElement) -> lxml.html.HtmlElement:
    """The callout the card draws its text through."""
    (message,) = card.xpath(".//*[@data-tone]")
    return message


@pytest.mark.parametrize("tone", TONES)
def test_each_tone_reaches_the_card_and_its_message(tone: str) -> None:
    card = _page_callout(f'tone="{tone}"')

    assert card.get("data-tone") == tone
    assert _message(card).get("data-tone") == tone
    assert _message(card).text_content().strip() == "Careful"


def test_an_unknown_tone_renders_as_info() -> None:
    card = _page_callout('tone="bogus"')

    assert card.get("data-tone") == "info"
    assert _message(card).get("data-tone") == "info"


def test_the_title_reaches_the_message() -> None:
    card = _page_callout('title="Two things stopped"')

    assert _message(card).xpath("string(./strong)") == "Two things stopped"


def test_a_list_reaches_the_message() -> None:
    card = _page_callout(slot="<ul><li>One</li><li>Two</li></ul>")

    assert [item.text for item in _message(card).xpath("./ul/li")] == ["One", "Two"]


@pytest.mark.parametrize("tone", TONES)
def test_no_tone_draws_an_icon(tone: str) -> None:
    assert _page_callout(f'tone="{tone}"').xpath(".//svg") == []


def test_the_card_is_a_box_on_the_canvas() -> None:
    assert _page_callout().get("data-panel-box") is not None


@pytest.mark.parametrize("tone", TONES)
def test_every_tone_is_announced_as_a_status(tone: str) -> None:
    card = _page_callout(f'tone="{tone}"')

    assert _message(card).get("role") == "status"
    assert card.get("role") is None


def test_a_given_role_reaches_the_message() -> None:
    card = _page_callout('tone="error" role="alert"')

    assert _message(card).get("role") == "alert"


def test_the_action_sits_beside_the_message_not_inside_it() -> None:
    card = _page_callout(slot=f"Careful{ACTION}")

    assert card.xpath(".//a/@href") == ["/fix"]
    assert _message(card).xpath(".//a") == []


def test_without_an_action_the_card_holds_only_the_message() -> None:
    assert len(_page_callout()) == 1


def test_attributes_reach_the_card() -> None:
    card = _page_callout('id="note" data-testid="x" hidden')

    assert card.get("data-panel-box") is not None
    assert card.get("id") == "note"
    assert card.get("data-testid") == "x"
    assert card.get("hidden") is not None
    assert _message(card).get("id") is None


def test_a_hosts_callout_override_keeps_the_text_and_the_action(
    tmp_path: Path,
) -> None:
    override = tmp_path / "cotton" / "panel-callout.html"
    override.parent.mkdir()
    override.write_text(
        '<c-vars tone="" title="" role="" />'
        '<div data-host-box data-tone="{{ tone }}" role="{{ role }}" {{ attrs }}>'
        "{{ title }} {{ slot }}</div>"
    )
    templates = copy.deepcopy(settings.TEMPLATES)
    templates[0]["DIRS"] = [str(tmp_path), *templates[0]["DIRS"]]

    with override_settings(TEMPLATES=templates):
        html = render_cotton(
            '<c-panel-callout-page tone="error" title="Stopped">'
            f"Reconnect it.{ACTION}</c-panel-callout-page>"
        )

    card = lxml.html.fromstring(html)
    (box,) = card.xpath(".//*[@data-host-box]")
    assert box.text_content().split() == ["Stopped", "Reconnect", "it."]
    assert card.xpath(".//a/@href") == ["/fix"]
