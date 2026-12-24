"""Tests for the <c-panel-callout-text /> cotton component."""

from __future__ import annotations

import copy
from pathlib import Path

import lxml.html
import pytest

from django.conf import settings
from django.test import override_settings

from tests.cotton_helpers import render_cotton, render_framework_default

TONES = ["info", "success", "warning", "error"]


def _text_callout(attrs: str = "", slot: str = "Careful") -> lxml.html.HtmlElement:
    return lxml.html.fromstring(
        render_framework_default(
            f"<c-panel-callout-text {attrs}>{slot}</c-panel-callout-text>"
        )
    )


def _icons(callout: lxml.html.HtmlElement) -> list[str]:
    return [svg.get("data-icon") for svg in callout.xpath(".//svg")]


@pytest.mark.parametrize("tone", TONES)
def test_each_tone_draws_its_own_icon(tone: str) -> None:
    callout = _text_callout(f'tone="{tone}"')

    assert callout.get("data-tone") == tone
    assert _icons(callout) == [tone]
    assert callout.text_content().strip() == "Careful"


def test_the_icon_can_be_left_off() -> None:
    callout = _text_callout('tone="error" icon="false"')

    assert _icons(callout) == []
    assert callout.text_content().strip() == "Careful"


@pytest.mark.parametrize("tone", TONES)
def test_no_role_is_set_unless_one_is_given(tone: str) -> None:
    assert _text_callout(f'tone="{tone}"').get("role") is None


def test_a_given_role_is_set() -> None:
    assert _text_callout('tone="error" role="alert"').get("role") == "alert"


def test_an_unknown_tone_renders_as_info_icon_included() -> None:
    callout = _text_callout('tone="bogus"')

    assert callout.get("data-tone") == "info"
    assert _icons(callout) == ["info"]


def test_attributes_reach_the_root() -> None:
    callout = _text_callout('id="note" data-testid="x" hidden')

    assert callout.get("data-tone") == "info"
    assert callout.get("id") == "note"
    assert callout.get("data-testid") == "x"
    assert callout.get("hidden") is not None


def test_a_hosts_boxed_callout_override_does_not_box_the_text_kind(
    tmp_path: Path,
) -> None:
    override = tmp_path / "cotton" / "panel-callout.html"
    override.parent.mkdir()
    override.write_text("<div data-host-box>{{ slot }}</div>")
    templates = copy.deepcopy(settings.TEMPLATES)
    templates[0]["DIRS"] = [str(tmp_path), *templates[0]["DIRS"]]

    with override_settings(TEMPLATES=templates):
        html = render_cotton(
            "<div><c-panel-callout>Boxed</c-panel-callout>"
            "<c-panel-callout-text>Plain</c-panel-callout-text></div>"
        )

    boxes = lxml.html.fromstring(html).xpath(".//*[@data-host-box]")
    assert [box.text_content().strip() for box in boxes] == ["Boxed"]
