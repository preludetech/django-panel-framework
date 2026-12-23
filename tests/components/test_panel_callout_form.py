"""Tests for the <c-panel-callout-form /> cotton component."""

from __future__ import annotations

import copy
from pathlib import Path

import lxml.html
import pytest

from django.conf import settings
from django.test import override_settings

from tests.cotton_helpers import render_cotton, render_framework_default

TONES = ["info", "success", "warning", "error"]


def _form_callout(attrs: str = "", slot: str = "Careful") -> lxml.html.HtmlElement:
    return lxml.html.fromstring(
        render_framework_default(
            f"<c-panel-callout-form {attrs}>{slot}</c-panel-callout-form>"
        )
    )


@pytest.mark.parametrize(
    ("tone", "role"),
    [("info", None), ("success", "status"), ("warning", None), ("error", "alert")],
)
def test_each_tone_implies_its_role(tone: str, role: str | None) -> None:
    callout = _form_callout(f'tone="{tone}"')

    assert callout.get("data-tone") == tone
    assert callout.get("role") == role
    assert callout.text_content().strip() == "Careful"


def test_a_given_role_overrides_the_tones_role() -> None:
    assert _form_callout('tone="error" role="status"').get("role") == "status"


def test_an_unknown_tone_renders_as_info() -> None:
    assert _form_callout('tone="bogus"').get("data-tone") == "info"


def test_the_title_reaches_the_message() -> None:
    callout = _form_callout('title="Set up first"')

    assert callout.xpath("string(./strong)") == "Set up first"


def test_a_list_reaches_the_message() -> None:
    callout = _form_callout(slot="<ul><li>One</li><li>Two</li></ul>")

    assert [item.text for item in callout.xpath("./ul/li")] == ["One", "Two"]


@pytest.mark.parametrize("tone", TONES)
def test_no_tone_draws_an_icon(tone: str) -> None:
    assert _form_callout(f'tone="{tone}"').xpath(".//svg") == []


def test_the_root_is_marked_as_a_form_callout() -> None:
    assert _form_callout().get("data-panel-callout-form") is not None


def test_attributes_reach_the_root() -> None:
    callout = _form_callout(
        'id="note" data-testid="x" data-note="{{ note }}" tabindex="-1" hidden',
    )

    assert callout.get("id") == "note"
    assert callout.get("data-testid") == "x"
    assert callout.get("tabindex") == "-1"
    assert callout.get("hidden") is not None


def test_an_attribute_value_from_the_context_is_escaped_once() -> None:
    html = render_framework_default(
        '<c-panel-callout-form data-note="{{ note }}">x</c-panel-callout-form>',
        note='Tom & "Jerry"',
    )

    assert lxml.html.fromstring(html).get("data-note") == 'Tom & "Jerry"'


def _through_a_hosts_override(tmp_path: Path, source: str) -> lxml.html.HtmlElement:
    """`source` rendered where the host replaces `panel-callout` with its own box."""
    override = tmp_path / "cotton" / "panel-callout.html"
    override.parent.mkdir()
    override.write_text(
        '<c-vars tone="" title="" role="" />'
        '<div data-host-box data-tone="{{ tone }}" {{ attrs }}>'
        "{{ title }} {{ slot }}</div>"
    )
    templates = copy.deepcopy(settings.TEMPLATES)
    templates[0]["DIRS"] = [str(tmp_path), *templates[0]["DIRS"]]

    with override_settings(TEMPLATES=templates):
        return lxml.html.fromstring(render_cotton(source))


def test_a_hosts_callout_override_keeps_the_form_callout_mark(tmp_path: Path) -> None:
    box = _through_a_hosts_override(
        tmp_path, "<c-panel-callout-form>Try again.</c-panel-callout-form>"
    )

    assert box.get("data-host-box") is not None
    assert box.get("data-panel-callout-form") is not None


def test_the_callers_attributes_reach_a_hosts_callout_override(tmp_path: Path) -> None:
    box = _through_a_hosts_override(
        tmp_path,
        '<c-panel-callout-form tone="error" title="Stopped" id="note" hidden>'
        "Try again.</c-panel-callout-form>",
    )

    assert box.get("data-host-box") is not None
    assert box.get("data-tone") == "error"
    assert box.get("id") == "note"
    assert box.get("hidden") is not None
    assert box.text_content().split() == ["Stopped", "Try", "again."]
