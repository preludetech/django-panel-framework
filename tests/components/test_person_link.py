"""Tests for the <c-panel-person-link /> cotton component."""

from __future__ import annotations

import lxml.html
import pytest

from tests.cotton_helpers import render_cotton


@pytest.mark.parametrize("href", ["", ' href="/people/42"'])
def test_picture_url_reaches_the_avatar_chip(href: str) -> None:
    html = render_cotton(
        f'<c-panel-person-link name="Thandi Mokoena" user_id="42"{href} '
        'picture_url="/media/me.webp" />'
    )

    (image,) = lxml.html.fromstring(html).cssselect("img[data-profile-picture]")

    assert image.get("src") == "/media/me.webp"


def test_without_a_picture_url_the_chip_has_no_image() -> None:
    html = render_cotton('<c-panel-person-link name="Thandi Mokoena" user_id="42" />')

    assert not lxml.html.fromstring(html).cssselect("img")


def test_with_an_href_the_chip_and_name_are_one_row_style_link() -> None:
    html = render_cotton(
        '<c-panel-person-link name="Thandi Mokoena" user_id="42" href="/people/42" />'
    )

    root = lxml.html.fromstring(html)
    links = root.findall(".//a")

    assert len(links) == 1
    classes = set(links[0].get("class", "").split())
    assert {"no-underline", "text-on-surface", "font-bold"} <= classes
    assert "underline" not in classes
    assert "text-primary" not in classes
    assert "Thandi Mokoena" in links[0].text_content()


def test_without_an_href_nothing_is_a_link() -> None:
    html = render_cotton('<c-panel-person-link name="Thandi Mokoena" user_id="42" />')

    root = lxml.html.fromstring(html)

    assert root.findall(".//a") == []
    assert "Thandi Mokoena" in root.text_content()


def test_a_quick_view_url_adds_one_labelled_drawer_trigger() -> None:
    html = render_cotton(
        '<c-panel-person-link name="Thandi Mokoena" user_id="42" '
        'href="/people/42" quick_view_url="/people/42/__quick-view" />'
    )

    root = lxml.html.fromstring(html)
    triggers = root.xpath('.//a[@aria-controls="quick-view"]')

    assert len(triggers) == 1
    assert triggers[0].get("aria-label") == "Quick view: Thandi Mokoena"
    assert triggers[0].get("hx-get") == "/people/42/__quick-view"


def test_hx_nav_makes_the_link_swap_into_main_content() -> None:
    html = render_cotton(
        '<c-panel-person-link name="Thandi Mokoena" user_id="42" href="/people/42" hx_nav="true" />'
    )

    link = lxml.html.fromstring(html).findall(".//a")[0]

    assert link.get("hx-get") == "/people/42"
    assert link.get("hx-target") == "#main-content"
    assert link.get("hx-push-url") == "true"
    assert link.get("hx-swap") == "outerHTML"


def test_badges_sit_under_the_name_outside_the_link() -> None:
    html = render_cotton(
        '<c-panel-person-link name="Thandi Mokoena" user_id="42" href="/people/42">'
        '<c-slot name="badges"><span class="badge">Also a learner</span></c-slot>'
        "</c-panel-person-link>"
    )

    root = lxml.html.fromstring(html)
    link = root.findall(".//a")[0]
    badge = root.xpath('.//span[@class="badge"]')[0]
    badge_line = badge.getparent()

    assert "Also a learner" not in link.text_content()
    assert badge_line.getprevious() is link
    assert "pl-11" in badge_line.get("class", "").split()


def test_without_badges_no_badge_line_renders() -> None:
    html = render_cotton('<c-panel-person-link name="Thandi Mokoena" user_id="42" />')

    assert "pl-11" not in html


class _User:
    first_name = "Thandi"
    last_name = "Mokoena"
    email = "thandi@example.com"
    pk = 42
    display_name = "Thandi Mokoena"


def test_a_user_gives_the_name_the_email_and_the_trigger_label() -> None:
    html = render_cotton(
        '<c-panel-person-link :user="user" href="/people/42" '
        'quick_view_url="/people/42/__quick-view" />',
        user=_User(),
    )

    root = lxml.html.fromstring(html)

    assert "Thandi Mokoena" in root.text_content()
    assert "thandi@example.com" in root.text_content()
    trigger = root.xpath('.//a[@aria-controls="quick-view"]')[0]
    assert trigger.get("aria-label") == "Quick view: Thandi Mokoena"


def test_the_small_size_sets_the_link_text_small() -> None:
    html = render_cotton(
        '<c-panel-person-link name="Thandi Mokoena" user_id="42" href="/people/42" size="sm" />'
    )

    link = lxml.html.fromstring(html).findall(".//a")[0]

    assert "text-sm" in link.get("class", "")


@pytest.mark.parametrize("href", ["", ' href="/people/42"'])
def test_initials_come_from_the_real_name_not_its_escaped_form(href: str) -> None:
    """A name whose word starts with `<` gave the initial "&", the first
    character of the `&lt;` entity, because the name reached the chip already
    HTML-escaped."""
    name = '=HYPERLINK("x") <b>bold</b>'
    html = render_cotton(
        f'<c-panel-person-link :name="name" user_id="42"{href} />', name=name
    )

    root = lxml.html.fromstring(html)
    (circle,) = root.cssselect("[aria-hidden='true']")

    assert circle.text_content().strip() == "=<"
    assert "=&lt;" in html
    assert "&amp;lt;" not in html
    assert not root.cssselect("b")
    assert name in root.text_content()


def test_a_person_with_a_second_line_has_a_width_floor_in_a_table_cell() -> None:
    html = render_cotton(
        '<c-panel-person-link name="Thandi Mokoena" user_id="42" '
        'secondary="thandi.mokoena@mylearners.co.za" />'
    )

    root = lxml.html.fromstring(html)

    assert "[td_&]:min-w-84" in root.get("class", "").split()


def test_a_name_alone_has_a_smaller_width_floor_in_a_table_cell() -> None:
    """A name with no second line used to take no floor, so an auto-layout table
    squeezed it to an ellipsis beside wider sibling columns."""
    html = render_cotton('<c-panel-person-link name="Thandi Mokoena" user_id="42" />')

    root = lxml.html.fromstring(html)
    classes = root.get("class", "").split()

    assert "[td_&]:min-w-56" in classes
    assert "[td_&]:min-w-84" not in classes


def test_a_person_with_a_second_line_keeps_only_the_larger_floor() -> None:
    html = render_cotton(
        '<c-panel-person-link name="Thandi Mokoena" user_id="42" '
        'secondary="thandi.mokoena@mylearners.co.za" />'
    )

    classes = lxml.html.fromstring(html).get("class", "").split()

    assert "[td_&]:min-w-84" in classes
    assert "[td_&]:min-w-56" not in classes


def test_name_wrap_reaches_the_avatar_chip() -> None:
    html = render_cotton(
        '<c-panel-person-link name="Thandi Mokoena" user_id="42" href="/people/42" '
        'name_wrap="True" />'
    )

    (name,) = lxml.html.fromstring(html).cssselect("span.block")

    assert "truncate" not in name.get("class").split()
    assert "wrap-break-word" in name.get("class").split()


def test_the_name_truncates_in_a_person_link_by_default() -> None:
    html = render_cotton('<c-panel-person-link name="Thandi Mokoena" user_id="42" />')

    (name,) = lxml.html.fromstring(html).cssselect("span.block")

    assert "truncate" in name.get("class").split()
