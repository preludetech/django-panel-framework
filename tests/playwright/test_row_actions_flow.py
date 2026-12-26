"""Browser flow for a table's row actions: the row menu by keyboard, a dialog
and a post from its items, and a refused post from a visible button. With
JavaScript off, the same items through a `<details>`.
"""

from __future__ import annotations

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Browser, Page, Request, expect

from django.contrib.sites.models import Site

from tests.helpers import make_stub_sortable
from tests.playwright.helpers import (
    QA_VIEWPORTS,
    assert_no_horizontal_overflow,
    panel_path,
    resize_viewport,
    sign_in_as_staff,
)

# transaction=True: the live server reads the rows on another connection.
pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]


def test_a_row_menu_is_used_by_keyboard_and_its_items_open_and_post(
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    page: Page,
) -> None:
    for position, name in enumerate(["Apple", "Banana"], start=1):
        make_stub_sortable(name, position)
    make_stub_sortable("Damson", 3, is_pinned=True)
    # The last row, so its menu opens past the foot of the table's scroll box.
    make_stub_sortable("Cherry", 4)
    sign_in_as_staff(page, live_server)
    page.goto(f"{live_server.url}{panel_path('row-actions', 'rows')}")
    rows = page.locator("tbody tr")
    trigger = page.get_by_role("button", name="More actions for Cherry")
    menu = page.get_by_role("menu", name="More actions for Cherry")
    items = menu.get_by_role("menuitem")

    page.get_by_role("button", name="Pin: Cherry").focus()
    page.keyboard.press("Tab")
    expect(trigger).to_be_focused()
    page.keyboard.press("Enter")
    expect(items.first).to_be_focused()
    page.keyboard.press("ArrowDown")
    expect(items.nth(1)).to_be_focused()
    page.keyboard.press("End")
    expect(items.last).to_be_focused()
    page.keyboard.press("Home")
    expect(items.first).to_be_focused()
    for item in items.all():
        expect(item).to_be_in_viewport(ratio=1)
    page.keyboard.press("Escape")
    expect(menu).to_be_hidden()
    expect(trigger).to_be_focused()

    trigger.click()
    menu.get_by_role("menuitem", name="History: Cherry").click()
    dialog = page.locator("#app-modal")
    expect(dialog).to_be_visible()
    dialog.get_by_role("button", name="Cancel").click()
    expect(dialog).to_be_hidden()

    posts: list[Request] = []
    page.on(
        "request",
        lambda request: posts.append(request) if request.method == "POST" else None,
    )
    page.get_by_role("button", name="More actions for Apple").click()
    page.get_by_role("menuitem", name="Send to end: Apple").click()
    expect(rows.last).to_contain_text("Apple")
    assert len(posts) == 1

    page.get_by_role("button", name="Pin: Damson").click()
    expect(dialog).to_be_visible()
    expect(dialog.get_by_role("button", name="Close").last).to_be_focused()
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()

    for viewport in QA_VIEWPORTS:
        resize_viewport(page, viewport)
        assert_no_horizontal_overflow(page)


def test_a_row_menu_works_without_javascript(
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    browser: Browser,
) -> None:
    for position, name in enumerate(["Apple", "Banana"], start=1):
        make_stub_sortable(name, position)
    context = browser.new_context(java_script_enabled=False)
    try:
        page = context.new_page()
        sign_in_as_staff(page, live_server)
        page_url = f"{live_server.url}{panel_path('row-actions', 'bulk')}"
        page.goto(page_url)
        rows = page.locator("tbody tr")
        summary = page.locator('tbody summary[aria-label="More actions for Apple"]')

        summary.click()
        page.get_by_role("menuitem", name="History: Apple").click()
        dialog = page.locator("#app-modal")
        expect(dialog).to_be_visible()
        dialog.get_by_role("link", name="Cancel").click()
        expect(page).to_have_url(page_url)

        summary.click()
        page.get_by_role("menuitem", name="Send to end: Apple").click()
        expect(rows.last).to_contain_text("Apple")
        expect(page).to_have_url(page_url)

        summary.click()
        for viewport in QA_VIEWPORTS:
            page.set_viewport_size(viewport)
            assert_no_horizontal_overflow(page)
    finally:
        context.close()
