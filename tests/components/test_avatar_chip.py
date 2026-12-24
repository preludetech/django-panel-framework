"""Tests for the <c-panel-avatar-chip /> cotton component."""

from __future__ import annotations

import lxml.html
import pytest

from tests.cotton_helpers import render_cotton


def _circle(html: str) -> lxml.html.HtmlElement:
    (circle,) = lxml.html.fromstring(html).cssselect("[aria-hidden='true']")
    return circle


@pytest.mark.parametrize(
    ("size", "pixels"), [("sm", "24"), ("md", "32"), ("lg", "52"), ("xl", "128")]
)
def test_picture_url_puts_a_sized_image_in_the_circle_over_the_initials(
    size: str, pixels: str
) -> None:
    html = render_cotton(
        f'<c-panel-avatar-chip name="Thandi Mokoena" user_id="42" size="{size}" '
        'picture_url="/media/me.webp" />'
    )

    circle = _circle(html)
    (image,) = circle.cssselect("img[data-profile-picture]")

    assert image.get("src") == "/media/me.webp"
    assert image.get("alt") == ""
    assert image.get("loading") == "lazy"
    assert image.get("width") == pixels
    assert image.get("height") == pixels
    assert circle.text_content().strip() == "TM"


@pytest.mark.parametrize(
    "source",
    [
        '<c-panel-avatar-chip name="Thandi Mokoena" user_id="42" picture_url="" />',
        '<c-panel-avatar-chip name="Thandi Mokoena" user_id="42" />',
    ],
)
def test_without_a_picture_url_there_is_no_image(source: str) -> None:
    circle = _circle(render_cotton(source))

    assert not circle.cssselect("img")
    assert circle.text_content().strip() == "TM"


def test_a_none_picture_url_renders_no_image() -> None:
    html = render_cotton(
        '<c-panel-avatar-chip name="Thandi Mokoena" user_id="42" '
        ':picture_url="picture_url" />',
        picture_url=None,
    )

    assert "None" not in html
    assert not _circle(html).cssselect("img")


def test_initials_element_is_aria_hidden_and_holds_the_derived_initials() -> None:
    html = render_cotton('<c-panel-avatar-chip name="Thandi Mokoena" user_id="42" />')

    assert _circle(html).text_content().strip() == "TM"


def test_name_is_visible_text_outside_the_initials_element() -> None:
    html = render_cotton('<c-panel-avatar-chip name="Thandi Mokoena" user_id="42" />')

    circle = _circle(html)
    assert "Thandi Mokoena" not in circle.text_content()
    assert circle.xpath("following::*[normalize-space() = 'Thandi Mokoena']")


def test_initials_attribute_overrides_the_derived_initials() -> None:
    html = render_cotton(
        '<c-panel-avatar-chip name="Thandi Mokoena" user_id="42" initials="ZZ" />'
    )

    assert _circle(html).text_content().strip() == "ZZ"


def test_secondary_renders_when_given() -> None:
    html = render_cotton(
        '<c-panel-avatar-chip name="Thandi Mokoena" user_id="42" secondary="Learner" />'
    )

    assert "Learner" in html


def test_name_hidden_renders_the_initials_and_no_name_text() -> None:
    html = render_cotton(
        '<c-panel-avatar-chip name="Thandi Mokoena" user_id="42" name_hidden="true" />'
    )

    assert "Thandi Mokoena" not in html
    assert _circle(html).text_content().strip() == "TM"


def test_name_is_escaped() -> None:
    html = render_cotton(
        '<c-panel-avatar-chip name="<script>alert(1)</script>" user_id="42" />'
    )

    assert "<script>alert(1)</script>" not in html


def test_name_hidden_false_string_shows_the_name() -> None:
    html = render_cotton(
        '<c-panel-avatar-chip name="Thandi Mokoena" user_id="42" name_hidden="False" />'
    )

    assert "Thandi Mokoena" in lxml.html.fromstring(html).text_content()


def test_avatar_hidden_renders_the_name_and_no_circle() -> None:
    html = render_cotton(
        '<c-panel-avatar-chip name="Thandi Mokoena" user_id="42" '
        'picture_url="/media/me.webp" avatar_hidden="true" />'
    )

    root = lxml.html.fromstring(html)
    assert "Thandi Mokoena" in root.text_content()
    assert root.cssselect("[aria-hidden='true']") == []
    assert root.cssselect("img[data-profile-picture]") == []


def test_avatar_hidden_false_string_shows_the_circle() -> None:
    html = render_cotton(
        '<c-panel-avatar-chip name="Thandi Mokoena" user_id="42" avatar_hidden="False" />'
    )

    assert _circle(html).text_content().strip() == "TM"


def test_badges_render_after_the_second_line() -> None:
    html = render_cotton(
        '<c-panel-avatar-chip name="Thandi Mokoena" user_id="42" secondary="t@example.com">'
        '<c-slot name="badges"><span data-testid="badge">You</span></c-slot>'
        "</c-panel-avatar-chip>"
    )

    (badge,) = lxml.html.fromstring(html).cssselect("[data-testid='badge']")
    assert badge.text_content() == "You"
    assert html.index("t@example.com") < html.index("You")


class _User:
    def __init__(self, first_name: str, last_name: str, email: str, pk: int) -> None:
        self.first_name = first_name
        self.last_name = last_name
        self.email = email
        self.pk = pk

    @property
    def display_name(self) -> str:
        return " ".join(part for part in (self.first_name, self.last_name) if part) or (
            self.email
        )


def test_a_named_user_shows_the_name_and_the_email_beneath() -> None:
    user = _User("Thandi", "Mokoena", "thandi@example.com", 42)

    html = render_cotton('<c-panel-avatar-chip :user="user" />', user=user)

    assert "Thandi Mokoena" in html
    assert "thandi@example.com" in html


def test_an_unnamed_user_shows_the_email_once() -> None:
    user = _User("", "", "thandi@example.com", 42)

    html = render_cotton('<c-panel-avatar-chip :user="user" />', user=user)

    assert html.count("thandi@example.com") == 1


def test_a_chip_from_a_user_equals_the_chip_from_that_users_id() -> None:
    """The colour is picked from the id, so a user and their pk look alike."""
    user = _User("Thandi", "Mokoena", "thandi@example.com", 42)

    by_user = render_cotton('<c-panel-avatar-chip :user="user" />', user=user)
    by_id = render_cotton(
        '<c-panel-avatar-chip name="Thandi Mokoena" user_id="42" '
        'secondary="thandi@example.com" />'
    )

    assert by_user == by_id


def test_with_no_user_and_no_id_the_fallback_icon_replaces_the_initials() -> None:
    html = render_cotton(
        '<c-panel-avatar-chip name="System" fallback_icon="settings" />'
    )

    root = lxml.html.fromstring(html)
    (circle,) = root.cssselect("[aria-hidden='true']:not(svg)")
    assert circle.cssselect("svg[data-icon='settings']")
    assert circle.text_content().strip() == ""
    assert "System" in root.text_content()


def test_a_hidden_name_labels_the_fallback_icon() -> None:
    html = render_cotton(
        '<c-panel-avatar-chip name="Deleted user" fallback_icon="user" name_hidden="true" />'
    )

    assert 'aria-label="Deleted user"' in html


def test_an_id_keeps_the_initials_even_with_a_fallback_icon() -> None:
    html = render_cotton(
        '<c-panel-avatar-chip name="Thandi Mokoena" user_id="42" fallback_icon="user" />'
    )

    assert _circle(html).text_content().strip() == "TM"
    assert lxml.html.fromstring(html).cssselect("[data-icon]") == []
