"""Tests for the <c-panel-card /> cotton component."""

from __future__ import annotations

import lxml.html

from tests.cotton_helpers import render_cotton


def _parse(source: str) -> lxml.html.HtmlElement:
    return lxml.html.fragment_fromstring(render_cotton(source), create_parent="div")


def test_default_root_is_a_div() -> None:
    root = _parse("<c-panel-card>Body content</c-panel-card>")

    assert root[0].tag == "div"
    assert root.cssselect("section") == []
    assert "Body content" in root.text_content()


def test_landmark_renders_a_section_labelled_by_the_heading() -> None:
    root = _parse('<c-panel-card title="Overview" landmark="true" />')

    assert root.cssselect("section[aria-labelledby='overview-title']")
    assert root.cssselect("h2#overview-title")


def test_landmark_uses_the_callers_id_for_the_heading_id() -> None:
    root = _parse('<c-panel-card title="Overview" landmark="true" id="custom" />')

    assert root.cssselect("section[aria-labelledby='custom-title']")
    assert root.cssselect("h2#custom-title")


def test_no_footer_renders_without_actions() -> None:
    root = _parse('<c-panel-card title="Overview">Body</c-panel-card>')

    assert root.cssselect("footer") == []


def test_actions_slot_renders_inside_a_footer() -> None:
    root = _parse(
        """
        <c-panel-card title="Overview">
            Body
            <c-slot name="actions"><button>Save</button></c-slot>
        </c-panel-card>
        """
    )

    assert [button.text for button in root.cssselect("footer button")] == ["Save"]


def test_no_header_renders_without_a_title() -> None:
    root = _parse("<c-panel-card>Body</c-panel-card>")

    assert root.cssselect("header") == []


def test_header_action_slot_renders_inside_the_header() -> None:
    root = _parse(
        """
        <c-panel-card title="Overview">
            <c-slot name="header_action"><a href="#">View all</a></c-slot>
        </c-panel-card>
        """
    )

    assert [link.text for link in root.cssselect("header a")] == ["View all"]


def test_heading_level_3_renders_h3() -> None:
    root = _parse('<c-panel-card title="Overview" heading_level="3" />')

    assert [h.text_content().strip() for h in root.cssselect("h3")] == ["Overview"]


def test_description_renders_under_the_heading() -> None:
    html = render_cotton('<c-panel-card title="Overview" description="A summary" />')

    assert "A summary" in html


def test_landmark_without_a_title_renders_a_div() -> None:
    root = _parse('<c-panel-card landmark="true">Body</c-panel-card>')

    assert root[0].tag == "div"
    assert root.cssselect("section, [aria-labelledby]") == []


def test_landmark_false_string_renders_a_div() -> None:
    root = _parse('<c-panel-card title="Overview" landmark="False" />')

    assert root[0].tag == "div"
    assert root.cssselect("section, #overview-title") == []


def test_flush_card_still_renders_header_body_and_footer() -> None:
    root = _parse(
        """
        <c-panel-card title="Overview" flush="true">
            Body content
            <c-slot name="actions"><button>Save</button></c-slot>
        </c-panel-card>
        """
    )

    (header,) = root.cssselect("header")
    assert "Overview" in header.text_content()
    assert "Body content" in root.text_content()
    assert [button.text for button in root.cssselect("footer button")] == ["Save"]


def test_a_text_callout_in_the_footer_sits_beside_the_button() -> None:
    html = render_cotton(
        """
        <c-panel-card title="Overview">
            <c-slot name="actions">
                <c-panel-callout-text tone="success">It works.</c-panel-callout-text>
                <button>Save</button>
            </c-slot>
        </c-panel-card>
        """
    )

    (callout,) = lxml.html.fromstring(html).xpath(".//footer//*[@data-tone]")
    assert callout.getnext().tag == "button"
