"""Browser flow for the tab row's overflow fade on the stub instance page.

The stub views have no authentication, so the flow needs no login.
"""

from __future__ import annotations

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Locator, Page, expect

from django.contrib.sites.models import Site

from tests.helpers import make_stub
from tests.playwright.helpers import QA_VIEWPORTS, resize_viewport

pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]

_PHONE, _TABLET, _DESKTOP = QA_VIEWPORTS


def _scroll_to_end(strip: Locator) -> None:
    strip.evaluate("el => { el.scrollLeft = el.scrollWidth; }")


def test_tab_row_fades_the_edges_that_have_tabs_past_them(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    stub = make_stub()
    page.goto(f"{live_server.url}/test-panel/framework/stubs/{stub.pk}")
    strip = page.locator("ul.panel-tab-strip")

    resize_viewport(page, _PHONE)
    expect(strip).to_have_attribute("data-overflow-end", "")
    expect(strip).not_to_have_attribute("data-overflow-start", "")

    _scroll_to_end(strip)
    expect(strip).to_have_attribute("data-overflow-start", "")
    expect(strip).not_to_have_attribute("data-overflow-end", "")

    resize_viewport(page, _DESKTOP)
    expect(strip).not_to_have_attribute("data-overflow-start", "")
    expect(strip).not_to_have_attribute("data-overflow-end", "")


def test_a_tab_past_the_edge_is_reachable_by_keyboard(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    stub = make_stub()
    page.goto(f"{live_server.url}/test-panel/framework/stubs/{stub.pk}")
    resize_viewport(page, _PHONE)
    tabs = page.locator("ul.panel-tab-strip a")
    tabs.first.focus()
    for _ in range(tabs.count() - 1):
        page.keyboard.press("Tab")
    expect(tabs.last).to_be_focused()
    expect(tabs.last).to_be_in_viewport()
