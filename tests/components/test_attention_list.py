"""Tests for the <c-panel-attention-list /> and <c-panel-attention-row /> cotton components."""

from __future__ import annotations

import lxml.html

from tests.cotton_helpers import render_cotton


def _parse(source: str) -> lxml.html.HtmlElement:
    return lxml.html.fragment_fromstring(render_cotton(source), create_parent="div")


def _decorative_texts(root: lxml.html.HtmlElement) -> list[str]:
    return [
        span.text_content().strip()
        for span in root.cssselect("span[aria-hidden='true']")
    ]


def test_list_root_is_a_ul_holding_li_rows() -> None:
    root = _parse(
        '<c-panel-attention-list><c-panel-attention-row subject="Thandi Mokoena" '
        'href="/learners/42/" /></c-panel-attention-list>'
    )

    assert root[0].tag == "ul"
    assert root[0].findall("li")


def test_action_accessible_text_contains_the_subject() -> None:
    html = render_cotton(
        '<c-panel-attention-row subject="Thandi Mokoena" href="/learners/42/" '
        'action_label="Message" action_href="/learners/42/message/" />'
    )

    assert "Message" in html
    assert "Thandi Mokoena" in html[html.index("Message") :]


def test_user_id_renders_the_avatar_initials_element() -> None:
    root = _parse(
        '<c-panel-attention-row subject="Thandi Mokoena" href="/learners/42/" user_id="42" />'
    )

    assert "TM" in _decorative_texts(root)


def test_icon_alone_renders_the_severity_icon() -> None:
    root = _parse(
        '<c-panel-attention-row subject="Cohort Alpha" href="/cohorts/1/" icon="warning" />'
    )

    assert root.cssselect("span[aria-hidden='true'] > svg[data-icon='warning']")


def test_row_holds_exactly_one_link_to_href() -> None:
    html = render_cotton(
        '<c-panel-attention-row subject="Thandi Mokoena" href="/learners/42/" '
        'action_label="Message" action_href="/learners/42/message/" />'
    )

    assert html.count('href="/learners/42/"') == 1


def test_no_action_link_without_action_href() -> None:
    html = render_cotton(
        '<c-panel-attention-row subject="Thandi Mokoena" href="/learners/42/" '
        'action_label="Message" />'
    )

    assert "Message" not in html


def test_subject_is_escaped() -> None:
    html = render_cotton(
        '<c-panel-attention-row subject="<script>alert(1)</script>" href="/learners/42/" />'
    )

    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html


def test_a_stringified_none_user_id_falls_back_to_the_severity_icon() -> None:
    root = _parse(
        '<c-panel-attention-row subject="Cohort Alpha" href="/cohorts/1/" '
        'user_id="None" icon="warning" />'
    )

    assert root.cssselect("span[aria-hidden='true'] > svg[data-icon='warning']")
    assert "CA" not in _decorative_texts(root)


def test_default_slot_content_renders_under_the_reason() -> None:
    html = render_cotton(
        '<c-panel-attention-row subject="Thandi Mokoena" href="/learners/42/" '
        'reason="4 days idle"><p>Foundations: 20% complete</p></c-panel-attention-row>'
    )

    assert "Foundations: 20% complete" in html
    assert html.index("4 days idle") < html.index("Foundations: 20% complete")


def test_trigger_slot_renders_its_button_without_a_second_link_to_href() -> None:
    root = _parse(
        '<c-panel-attention-row subject="Thandi Mokoena" href="/learners/42/">'
        '<c-slot name="trigger"><button type="button" '
        'aria-label="Quick view: Thandi Mokoena">Open</button></c-slot>'
        "</c-panel-attention-row>"
    )

    assert root.cssselect("button[aria-label='Quick view: Thandi Mokoena']")
    assert [element.tag for element in root.iter("a", "button")] == ["a", "button"]
    assert len(root.cssselect("a[href='/learners/42/']")) == 1


def test_no_trigger_markup_without_a_trigger_slot() -> None:
    root = _parse(
        '<c-panel-attention-row subject="Thandi Mokoena" href="/learners/42/" />'
    )

    assert root.cssselect("button") == []


def test_a_quick_view_url_adds_one_trigger_beside_the_row() -> None:
    html = render_cotton(
        '<c-panel-attention-row subject="Thandi Mokoena" href="/learners/42/" user_id="42" '
        'quick_view_url="/learners/42/__quick-view" />'
    )

    root = lxml.html.fromstring(html)
    triggers = root.xpath('.//a[@aria-controls="quick-view"]')

    assert len(triggers) == 1
    assert triggers[0].get("hx-get") == "/learners/42/__quick-view"
    assert triggers[0].get("aria-label") == "Quick view: Thandi Mokoena"


def test_the_quick_view_trigger_sits_in_the_subject_block_not_at_the_rows_end() -> None:
    """The trigger used to be the row's last child, at the far right of the
    row, away from the name it opens. It now follows the name inside the
    subject block."""
    html = render_cotton(
        '<c-panel-attention-row subject="Thandi Mokoena" href="/learners/42/" user_id="42" '
        'quick_view_url="/learners/42/__quick-view" />'
    )

    root = lxml.html.fromstring(html)
    (trigger,) = root.xpath('.//a[@aria-controls="quick-view"]')
    (name_block,) = trigger.xpath("preceding-sibling::div")

    assert trigger.getparent().tag == "div"
    assert name_block.xpath('.//a[@href="/learners/42/"]')


def test_a_person_row_links_the_chip_and_name_together_with_the_reason_inside() -> None:
    html = render_cotton(
        '<c-panel-attention-row subject="Thandi Mokoena" href="/learners/42/" '
        'user_id="42" reason="4 days idle" />'
    )

    link = lxml.html.fromstring(html).xpath('.//a[@href="/learners/42/"]')[0]

    assert "Thandi Mokoena" in link.text_content()
    assert "4 days idle" in link.text_content()


def test_user_id_with_picture_url_renders_the_picture() -> None:
    html = render_cotton(
        '<c-panel-attention-row subject="Thandi Mokoena" href="/learners/42/" '
        'user_id="42" picture_url="/media/thandi.webp" />'
    )

    (image,) = lxml.html.fromstring(html).cssselect("img[data-profile-picture]")
    assert image.get("src") == "/media/thandi.webp"


def test_user_id_without_picture_url_renders_no_image() -> None:
    html = render_cotton(
        '<c-panel-attention-row subject="Thandi Mokoena" href="/learners/42/" user_id="42" />'
    )

    assert lxml.html.fromstring(html).cssselect("img") == []
