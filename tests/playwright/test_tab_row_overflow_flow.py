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
# The tab row's accessible name is the title the stub tab set declares.
_TAB_ROW = "Stub sections"
_STRIP = f'nav[aria-label="{_TAB_ROW}"] ul'


def _scroll_to_end(strip: Locator) -> None:
    strip.evaluate("el => { el.scrollLeft = el.scrollWidth; }")


def test_tab_row_fades_its_clipped_edges_and_shows_a_tab_focused_by_keyboard(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    stub = make_stub()
    page.goto(f"{live_server.url}/test-panel/framework/stubs/{stub.pk}")
    nav = page.get_by_role("navigation", name=_TAB_ROW)
    strip = nav.locator("ul")
    tabs = nav.locator("a")

    resize_viewport(page, _PHONE)
    expect(strip).to_have_attribute("data-overflow-end", "")
    expect(strip).not_to_have_attribute("data-overflow-start", "")

    _scroll_to_end(strip)
    expect(strip).to_have_attribute("data-overflow-start", "")
    expect(strip).not_to_have_attribute("data-overflow-end", "")

    # Leave only a 6px sliver of the last tab showing, then Tab onto it. The
    # browser treats such a tab as already visible, so the strip once did not
    # scroll and the focus ring stayed mostly under the edge fade.
    page.evaluate(
        """(selector) => {
            const strip = document.querySelector(selector);
            const last = strip.querySelector("li:last-child a");
            const edge = strip.getBoundingClientRect().right - 6;
            strip.scrollLeft += last.getBoundingClientRect().left - edge;
        }""",
        _STRIP,
    )
    tabs.nth(tabs.count() - 2).focus()
    page.keyboard.press("Tab")
    expect(tabs.last).to_be_focused()
    expect(tabs.last).to_be_in_viewport()
    inside = page.evaluate(
        """(selector) => {
            const strip = document.querySelector(selector);
            const tab = document.activeElement.getBoundingClientRect();
            const box = strip.getBoundingClientRect();
            // One pixel of slack: scroll offsets are rounded to whole pixels.
            return tab.left >= box.left - 1 && tab.right <= box.right + 1;
        }""",
        _STRIP,
    )
    assert inside

    back = page.get_by_role("navigation", name="Back").get_by_role("link")
    back_box = back.bounding_box()
    assert back_box is not None
    assert back_box["height"] >= 44, "the back link is too short to tap"

    # The stub page has more tabs than fit even at desktop width, so keep three
    # and let the resize be what clears the fades.
    strip.evaluate(
        "el => el.querySelectorAll('li:nth-child(n+4)')"
        ".forEach(li => { li.hidden = true; })"
    )
    resize_viewport(page, _DESKTOP)
    expect(strip).not_to_have_attribute("data-overflow-start", "")
    expect(strip).not_to_have_attribute("data-overflow-end", "")
