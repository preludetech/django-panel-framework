"""Browser flow for a list section with tabs: switching tabs, each tab's own
search and the back button.

The stub views have no authentication, so the flow needs no login.
"""

from __future__ import annotations

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Page, expect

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


def test_switching_tabs_keeps_each_tabs_own_search(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    make_stub(name="Quartz", is_active=True)
    make_stub(name="Basalt", is_active=True)
    make_stub(name="Granite", is_active=False)
    section = f"{live_server.url}{_SECTION_PATH}"
    strip = page.locator("#main-content").get_by_role("navigation")
    all_items = page.locator("#all_items-table")
    active_items = page.locator("#active_items-table")

    for viewport in QA_VIEWPORTS:
        at = f"at {viewport['width']}px"
        resize_viewport(page, viewport)
        page.goto(section)

        _search(page, "all_items", "Granite")
        expect(page, f"search URL {at}").to_have_url(f"{section}?all_items-q=Granite")
        expect(all_items, f"match missing {at}").to_contain_text("Granite")
        expect(all_items, f"not filtered {at}").not_to_contain_text("Quartz")
        _check_layout(page)

        strip.get_by_role("link", name="Active items").click()
        expect(page, f"tab URL {at}").to_have_url(f"{section}/__tab/active")
        expect(
            strip.get_by_role("link", name="Active items"), f"tab not current {at}"
        ).to_have_attribute("aria-current", "page")
        expect(active_items, f"Quartz missing {at}").to_contain_text("Quartz")
        expect(active_items, f"Basalt missing {at}").to_contain_text("Basalt")
        _check_layout(page)

        _search(page, "active_items", "Quartz")
        expect(page, f"tab search URL {at}").to_have_url(
            f"{section}/__tab/active?active_items-q=Quartz"
        )
        expect(active_items, f"not filtered {at}").not_to_contain_text("Basalt")
        _check_layout(page)

        page.go_back()
        expect(page, f"URL after back {at}").to_have_url(
            f"{section}?all_items-q=Granite"
        )
        expect(all_items, f"search lost after back {at}").to_contain_text("Granite")
        expect(
            strip.get_by_role("link", name="All items"), f"tab after back {at}"
        ).to_have_attribute("aria-current", "page")
