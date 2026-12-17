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

    # The stub page has more tabs than fit even at desktop width, so keep three
    # and let the resize be what clears the fades.
    strip.evaluate(
        "el => el.querySelectorAll('li:nth-child(n+4)')"
        ".forEach(li => { li.hidden = true; })"
    )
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
    # Leave only a 6px sliver of the last tab showing, then Tab onto it.
    page.evaluate(
        """() => {
            const strip = document.querySelector("ul.panel-tab-strip");
            const last = strip.querySelector("li:last-child a");
            const edge = strip.getBoundingClientRect().right - 6;
            strip.scrollLeft += last.getBoundingClientRect().left - edge;
        }"""
    )
    tabs.nth(tabs.count() - 2).focus()
    page.keyboard.press("Tab")
    expect(tabs.last).to_be_focused()
    expect(tabs.last).to_be_in_viewport()


def test_tabbing_onto_a_clipped_tab_scrolls_it_fully_into_the_strip(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    """A tab focused by keyboard used to stay half under the strip's edge fade.

    The browser treats a tab with a sliver showing as already visible, so the
    strip did not scroll and the focus ring was mostly clipped.
    """
    stub = make_stub()
    page.goto(f"{live_server.url}/test-panel/framework/stubs/{stub.pk}")
    resize_viewport(page, _PHONE)
    tabs = page.locator("ul.panel-tab-strip a")
    # Leave only a 6px sliver of the last tab showing, then Tab onto it.
    page.evaluate(
        """() => {
            const strip = document.querySelector("ul.panel-tab-strip");
            const last = strip.querySelector("li:last-child a");
            const edge = strip.getBoundingClientRect().right - 6;
            strip.scrollLeft += last.getBoundingClientRect().left - edge;
        }"""
    )
    tabs.nth(tabs.count() - 2).focus()
    page.keyboard.press("Tab")
    expect(tabs.last).to_be_focused()
    inside = page.evaluate(
        """() => {
            const strip = document.querySelector("ul.panel-tab-strip");
            const tab = document.activeElement.getBoundingClientRect();
            const box = strip.getBoundingClientRect();
            // One pixel of slack: scroll offsets are rounded to whole pixels.
            return tab.left >= box.left - 1 && tab.right <= box.right + 1;
        }"""
    )
    assert inside
