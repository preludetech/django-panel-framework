"""Browser flow for a list section with tabs: switching tabs, each tab's own
search and the back button.

The stub views have no authentication, so the flow needs no login.
"""

from __future__ import annotations

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Page, ViewportSize, expect

from django.contrib.sites.models import Site

from tests.helpers import make_stub
from tests.playwright.assertions import assert_canvas_holds_only_boxes
from tests.playwright.helpers import (
    QA_VIEWPORTS,
    assert_no_horizontal_overflow,
    resize_viewport,
)

pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]

_SECTION_PATH = "/test-panel/tabbed/tabbed"


def _search(page: Page, table_key: str, text: str) -> None:
    box = page.locator(f"#{table_key}-search input[type=search]")
    box.fill(text)
    box.press("Enter")


def _check_layout(page: Page) -> None:
    assert_no_horizontal_overflow(page)
    assert_canvas_holds_only_boxes(page)


@pytest.mark.parametrize("viewport", QA_VIEWPORTS)
def test_switching_tabs_keeps_each_tabs_own_search(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
    viewport: ViewportSize,
) -> None:
    make_stub(name="Quartz", is_active=True)
    make_stub(name="Basalt", is_active=True)
    make_stub(name="Granite", is_active=False)
    page.goto(f"{live_server.url}{_SECTION_PATH}")
    resize_viewport(page, viewport)
    strip = page.locator("ul.panel-tab-strip")

    _search(page, "all_items", "Granite")
    expect(page).to_have_url(f"{live_server.url}{_SECTION_PATH}?all_items-q=Granite")
    expect(page.locator("#all_items-table")).to_contain_text("Granite")
    expect(page.locator("#all_items-table")).not_to_contain_text("Quartz")
    _check_layout(page)

    strip.get_by_role("link", name="Active items").click()
    expect(page).to_have_url(f"{live_server.url}{_SECTION_PATH}/__tab/active")
    expect(strip.get_by_role("link", name="Active items")).to_have_attribute(
        "aria-current", "page"
    )
    expect(page.locator("#active_items-table")).to_contain_text("Quartz")
    expect(page.locator("#active_items-table")).to_contain_text("Basalt")
    _check_layout(page)

    _search(page, "active_items", "Quartz")
    expect(page).to_have_url(
        f"{live_server.url}{_SECTION_PATH}/__tab/active?active_items-q=Quartz"
    )
    expect(page.locator("#active_items-table")).not_to_contain_text("Basalt")
    _check_layout(page)

    page.go_back()
    expect(page).to_have_url(f"{live_server.url}{_SECTION_PATH}?all_items-q=Granite")
    expect(page.locator("#all_items-table")).to_contain_text("Granite")
    expect(strip.get_by_role("link", name="All items")).to_have_attribute(
        "aria-current", "page"
    )
