"""A group's rows are fetched when its chevron is pressed."""

from __future__ import annotations

import re

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Locator, Page, expect

from django.contrib.sites.models import Site

from tests.helpers import make_stub
from tests.playwright.assertions import assert_canvas_holds_only_boxes
from tests.playwright.helpers import (
    QA_VIEWPORTS,
    HeldRoutes,
    assert_no_horizontal_overflow,
    resize_viewport,
    sign_in_as_staff,
)

pytestmark = [
    pytest.mark.playwright,
    pytest.mark.django_db(transaction=True),
]

_FRAMEWORK_PATH = "/test-panel/framework"
_REGION = "#onopen-table"


def _controlled_ids_exist(page: Page, toggle: Locator) -> None:
    controlled = (toggle.get_attribute("aria-controls") or "").split()
    assert controlled
    for element_id in controlled:
        expect(page.locator(f"[id='{element_id}']")).to_have_count(1)


def test_a_group_is_fetched_when_it_is_opened_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    stub = make_stub()
    sign_in_as_staff(page, live_server)
    requests: list[str] = []
    page.on(
        "request",
        lambda request: (
            requests.append(request.url)
            if "onopen-children=" in request.url
            else None
        ),
    )
    tablet, desktop = QA_VIEWPORTS[1], QA_VIEWPORTS[2]
    page.set_viewport_size(desktop)
    page.goto(f"{live_server.url}{_FRAMEWORK_PATH}/stubs/{stub.pk}/__tabs/onopen")

    table = page.locator(f"{_REGION} table")
    toggle = table.get_by_role("button", name="alpha", exact=True)
    loading = table.locator("[data-child-rows-loading]")
    child = table.get_by_text("alpha-one", exact=True)
    held = HeldRoutes(page, re.compile(r"onopen-children="))

    toggle.focus()
    page.keyboard.press("Enter")
    held.wait_for_count(1)
    expect(toggle).to_have_attribute("aria-expanded", "true")
    expect(loading).to_be_visible()
    expect(page.locator(f"{_REGION} [role='status']").last).not_to_be_empty()

    # Closing hides the loading row, and opening again sends nothing more.
    page.keyboard.press("Enter")
    expect(loading).to_be_hidden()
    page.keyboard.press("Enter")
    expect(loading).to_be_visible()
    assert len(held.held) == 1

    held.release_all_and_stop_holding()
    expect(child).to_be_visible()
    expect(child).to_have_count(1)
    expect(table.get_by_text("alpha-two", exact=True)).to_have_count(1)
    expect(loading).to_have_count(0)
    expect(toggle).to_be_focused()
    _controlled_ids_exist(page, toggle)

    toggle.click()
    expect(child).to_be_hidden()
    toggle.click()
    expect(child).to_be_visible()
    assert len(requests) == 1

    # A nested group arrives closed and opens the same way.
    outer = table.get_by_role("button", name="beta", exact=True)
    outer.click()
    inner = table.get_by_role("button", name="beta-inner", exact=True)
    expect(inner).to_have_attribute("aria-expanded", "false")
    inner.click()
    grandchild = table.get_by_text("beta-inner-one", exact=True)
    expect(grandchild).to_be_visible()
    outer.click()
    expect(grandchild).to_be_hidden()

    table.get_by_role("button", name="empty", exact=True).click()
    expect(table.get_by_text("Note: nothing here")).to_be_visible()

    for viewport in (desktop, tablet, QA_VIEWPORTS[0]):
        resize_viewport(page, viewport)
        assert_no_horizontal_overflow(page)

    cards = page.locator(f"{_REGION} [data-table-layout] > ul")
    # Opened in the table, so the cards hold its rows too.
    expect(cards.get_by_text("alpha-one", exact=True)).to_be_visible()
    card_toggle = cards.get_by_role("button", name="delta", exact=True)
    card_toggle.click()
    expect(cards.get_by_text("delta-one", exact=True)).to_be_visible()
    expect(card_toggle).to_have_attribute("aria-expanded", "true")
    _controlled_ids_exist(page, card_toggle)
    assert_no_horizontal_overflow(page)
    assert_canvas_holds_only_boxes(page)
    for viewport in (tablet, desktop):
        resize_viewport(page, viewport)
        assert_no_horizontal_overflow(page)
        assert_canvas_holds_only_boxes(page)
