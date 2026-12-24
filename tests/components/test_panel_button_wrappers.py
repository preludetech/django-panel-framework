"""Tests for the buttons named after the place they sit in:
<c-panel-button-table-cell />, <c-panel-button-footer />,
<c-panel-button-header /> and <c-panel-button-dialog />."""

from __future__ import annotations

import lxml.html
import pytest

from tests.cotton_helpers import render_cotton

SMALL_WRAPPERS = [
    "panel-button-table-cell",
    "panel-button-footer",
    "panel-button-header",
]
WRAPPERS = [*SMALL_WRAPPERS, "panel-button-dialog"]


def _button(tag: str, attrs: str = "", slot: str = "Go") -> lxml.html.HtmlElement:
    html = render_cotton(f"<c-{tag} {attrs}>{slot}</c-{tag}>")
    (root,) = lxml.html.fragments_fromstring(html.strip())
    return root


def _classes(element: lxml.html.HtmlElement) -> list[str]:
    return element.get("class").split()


@pytest.mark.parametrize("tag", SMALL_WRAPPERS)
def test_a_table_cell_footer_or_header_button_is_secondary_and_small(tag: str) -> None:
    button = _button(tag)

    assert button.tag == "button"
    assert button.get("type") == "button"
    assert button.text_content().strip() == "Go"
    assert button.get("data-variant") == "secondary"
    assert {"panel-btn", "panel-btn-secondary", "panel-btn-sm"} <= set(_classes(button))


def test_a_dialog_button_is_primary_and_full_size() -> None:
    button = _button("panel-button-dialog")

    assert button.tag == "button"
    assert button.get("data-variant") == "primary"
    assert "panel-btn-primary" in _classes(button)
    assert "panel-btn-sm" not in _classes(button)


@pytest.mark.parametrize(
    ("tag", "variant"),
    [
        ("panel-button-table-cell", "link"),
        ("panel-button-footer", "primary"),
        ("panel-button-header", "primary"),
        ("panel-button-dialog", "error"),
    ],
)
def test_the_variant_can_be_set_and_the_size_stays_the_places(
    tag: str, variant: str
) -> None:
    button = _button(tag, f'variant="{variant}"')

    assert button.get("data-variant") == variant
    assert f"panel-btn-{variant}" in _classes(button)
    assert ("panel-btn-sm" in _classes(button)) == (tag in SMALL_WRAPPERS)


@pytest.mark.parametrize("tag", WRAPPERS)
def test_extra_attributes_and_classes_reach_the_button(tag: str) -> None:
    button = _button(
        tag, 'type="submit" hx-get="/rows/1" data-x="1" class="ms-auto" name="go"'
    )

    assert button.tag == "button"
    assert button.get("type") == "submit"
    assert button.get("hx-get") == "/rows/1"
    assert button.get("data-x") == "1"
    assert button.get("name") == "go"
    assert "ms-auto" in _classes(button)


@pytest.mark.parametrize("tag", WRAPPERS)
def test_with_an_href_the_button_is_a_link(tag: str) -> None:
    link = _button(tag, 'href="/courses/1"')

    assert link.tag == "a"
    assert link.get("href") == "/courses/1"
    assert link.get("type") is None
    assert "panel-btn" in _classes(link)


@pytest.mark.parametrize("tag", WRAPPERS)
def test_with_a_url_and_label_the_button_opens_that_urls_dialog(tag: str) -> None:
    trigger = _button(tag, 'url="/rows/1/__actions/edit" label="Edit" data-x="1"', "")

    assert trigger.tag == "a"
    assert trigger.text_content().strip() == "Edit"
    assert trigger.get("href") == "/rows/1/__actions/edit"
    assert trigger.get("hx-get") == "/rows/1/__actions/edit"
    assert trigger.get("hx-target") == "#app-modal-body"
    assert trigger.get("aria-haspopup") == "dialog"
    assert trigger.get("data-x") == "1"
    assert ("panel-btn-sm" in _classes(trigger)) == (tag in SMALL_WRAPPERS)
    expected_variant = "primary" if tag == "panel-button-dialog" else "secondary"
    assert trigger.get("data-variant") == expected_variant


@pytest.mark.parametrize("tag", WRAPPERS)
def test_a_dialog_trigger_takes_the_variant_it_is_given(tag: str) -> None:
    trigger = _button(tag, 'url="/x" label="Add" variant="error"', "")

    assert trigger.get("data-variant") == "error"
    assert "panel-btn-error" in _classes(trigger)


def test_a_table_cell_button_with_post_posts_to_its_url() -> None:
    button = _button(
        "panel-button-table-cell",
        'url="/items/__actions/stop" post="true" label="Stop"',
    )

    assert button.tag == "button"
    assert button.text_content().strip() == "Stop"
    assert button.get("hx-post") == "/items/__actions/stop"
    assert button.get("hx-swap") == "none"
    assert button.get("data-variant") == "secondary"


def test_a_table_cell_button_with_post_carries_no_modal_trigger() -> None:
    button = _button(
        "panel-button-table-cell",
        'url="/items/__actions/stop" post="true" label="Stop"',
    )

    assert button.get("hx-get") is None
    assert button.get("hx-target") is None
