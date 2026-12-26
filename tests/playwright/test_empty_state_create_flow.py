"""Browser flow for the create button under an empty list's message.

The first record added from it swaps that button out, and focus lands on the
header's trigger of the same action. The list's "?" opens its help by keyboard
and takes focus back.

The stub views have no authentication, so the flow needs no login.
"""

from __future__ import annotations

import re

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Locator, Page, ViewportSize, expect

from django.contrib.sites.models import Site
from django.urls import reverse

from tests.playwright.assertions import assert_canvas_holds_only_boxes
from tests.playwright.helpers import (
    QA_VIEWPORTS,
    HeldRoutes,
    assert_no_horizontal_overflow,
    resize_viewport,
)
from tests.stub_models import StubModel

# transaction=True: the live server reads on its own connection, so it only sees
# committed rows.
pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]


def _check_help_target(page: Page, viewport: ViewportSize) -> None:
    """The "?" is big enough to hit: 24px each way, and 44px high on a phone,
    where the reach above and below it is part of the button."""
    trigger = page.locator("#title-action-help")
    box = trigger.bounding_box()
    assert box is not None
    assert box["width"] >= 24, box
    assert box["height"] >= 24, box
    if viewport["width"] >= 768:
        return
    for offset in (-21, 21):
        assert trigger.evaluate(
            """(link, offset) => {
                const box = link.getBoundingClientRect();
                return link === document.elementFromPoint(
                    box.x + box.width / 2, box.y + box.height / 2 + offset
                );
            }""",
            offset,
        ), f"the target ends within {offset}px of its middle"


def _open_and_close_help_by_keyboard(page: Page) -> None:
    trigger = page.locator("#title-action-help")
    trigger.focus()
    page.keyboard.press("Enter")
    modal = page.locator("#app-modal")
    expect(modal.locator("#stub-help-body")).to_be_visible()
    page.keyboard.press("Escape")
    expect(modal).to_be_hidden()
    expect(trigger).to_be_focused()


def _check_a_slow_dialog_shows_it_is_coming(page: Page) -> None:
    """The "?" and the create button each carry the pending state until their
    dialog opens, or until the request for it fails."""
    pending = page.locator("[data-navigation-pending]")
    spinner = page.locator("[data-navigation-control-spinner]")
    for trigger in (
        page.locator("#title-action-help"),
        page.get_by_role("link", name="Add item").first,
    ):
        held = HeldRoutes(page, "**/__actions/**")
        trigger.click()
        held.wait_for_count(1)
        expect(trigger).to_have_attribute("data-navigation-pending", re.compile("."))
        expect(spinner).to_have_count(1)
        held.drop(0)
        expect(pending).to_have_count(0)
        expect(spinner).to_have_count(0)

        trigger.click()
        held.wait_for_count(2)
        expect(trigger).to_have_attribute("data-navigation-pending", re.compile("."))
        held.release_all_and_stop_holding()
        expect(page.locator("#app-modal")).to_be_visible()
        expect(pending).to_have_count(0)
        expect(spinner).to_have_count(0)
        page.keyboard.press("Escape")
        expect(page.locator("#app-modal")).to_be_hidden()


def _check_layout(page: Page) -> None:
    """The list keeps inside its viewport and its boxes at each width, its
    "?" shown."""
    desktop = page.viewport_size
    assert desktop is not None
    for viewport in QA_VIEWPORTS:
        resize_viewport(page, viewport)
        assert_no_horizontal_overflow(page)
        assert_canvas_holds_only_boxes(page)
        _check_help_target(page, viewport)
    resize_viewport(page, desktop)


def _sort_twice(page: Page) -> None:
    """Sort the empty list both ways. The region's render takes its return URL
    from the address the browser was at when it asked, so only the second sort
    leaves the button under the message with one the header's does not have."""
    for direction in ("descending", "ascending"):
        page.locator("[data-table-region] th a").first.click()
        expect(page.locator(f"th[aria-sort='{direction}']")).to_be_visible()
    header = page.get_by_role("link", name="Add item").first
    under_message = page.locator("[data-table-region] [aria-haspopup='dialog']:visible")
    assert header.get_attribute("href") != under_message.get_attribute("href")


def _open_from_empty_message(page: Page) -> Locator:
    """Press the button under the empty list's message and return the dialog."""
    page.locator("[data-table-region] [aria-haspopup='dialog']:visible").click()
    modal = page.locator("#app-modal")
    expect(modal.get_by_label("Name")).to_be_visible()
    return modal


def _expect_the_row_and_focus_on_the_header(page: Page, name: str) -> None:
    expect(page.locator("#app-modal")).to_be_hidden()
    expect(page.get_by_role("cell", name=name)).to_be_visible()
    expect(page.locator("[data-table-region] [aria-haspopup='dialog']")).to_have_count(
        0
    )
    # The region holds no trigger by now, so this is the header's.
    expect(page.get_by_role("link", name="Add item")).to_be_focused()


def test_focus_survives_the_first_record(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    """The first record, added both ways from the button under the message.

    "Add and add another" refreshes the list behind the open dialog, and the
    close that follows finds the button gone. A plain save closes the dialog
    with focus on the button, which the refresh then swaps out. Sorting first
    makes the button under the message carry a return URL the header's does
    not.
    """
    list_url = live_server.url + reverse(
        "panel_framework_test:creating", kwargs={"path_string": "adding-first"}
    )
    page.goto(list_url)
    _check_layout(page)
    _open_and_close_help_by_keyboard(page)
    _check_a_slow_dialog_shows_it_is_coming(page)
    _sort_twice(page)

    modal = _open_from_empty_message(page)
    modal.get_by_label("Name").fill("First")
    modal.get_by_role("button", name="Add and add another").click()
    expect(modal.get_by_text("Added First.")).to_be_visible()
    expect(page.locator("[data-table-region] [aria-haspopup='dialog']")).to_have_count(
        0
    )
    page.keyboard.press("Escape")

    _expect_the_row_and_focus_on_the_header(page, "First")
    _check_layout(page)

    StubModel.objects.all().delete()
    page.goto(list_url)
    _sort_twice(page)

    modal = _open_from_empty_message(page)
    modal.get_by_label("Name").fill("Again")
    modal.get_by_role("button", name="Add", exact=True).click()

    _expect_the_row_and_focus_on_the_header(page, "Again")
