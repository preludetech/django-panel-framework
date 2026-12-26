"""Browser flow for the tab row's overflow fade on the stub instance page.

The stub views have no authentication, so the flow needs no login.
"""

from __future__ import annotations

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Locator, Page, expect

from django.contrib.sites.models import Site

from tests.helpers import make_stub
from tests.playwright.helpers import QA_VIEWPORTS, HeldRoutes, resize_viewport

pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]

_PHONE, _TABLET, _DESKTOP = QA_VIEWPORTS
# The tab row's accessible name is the title the stub tab set declares.
_TAB_ROW = "Stub sections"
_STRIP = f'nav[aria-label="{_TAB_ROW}"] ul'


def _scroll_to_end(strip: Locator) -> None:
    strip.evaluate("el => { el.scrollLeft = el.scrollWidth; }")


def _room_beside(tab: Locator) -> dict[str, float]:
    """How far a tab's two edges are from its row's, and the width of a fade."""
    return tab.evaluate(
        """(tab) => {
            const strip = tab.closest("ul");
            const probe = document.createElement("li");
            probe.style.cssText = "position: absolute";
            const box = strip.getBoundingClientRect();
            probe.style.width = "var(--panel-tab-fade)";
            strip.append(probe);
            const fade = probe.getBoundingClientRect().width;
            probe.remove();
            const own = tab.getBoundingClientRect();
            return {
                start: own.left - box.left,
                end: box.right - own.right,
                fade: fade,
                scroll: strip.scrollLeft,
            };
        }"""
    )


def _show_only_the_start_of(tab: Locator, width: int) -> None:
    """Scroll the row until just `width` pixels of a tab show at its end."""
    tab.evaluate(
        """(tab, width) => {
            const strip = tab.closest("ul");
            const edge = strip.getBoundingClientRect().right - width;
            strip.scrollLeft += tab.getBoundingClientRect().left - edge;
        }""",
        width,
    )


def _show_only_the_end_of(tab: Locator, width: int) -> None:
    """Scroll the row until just `width` pixels of a tab show at its start."""
    tab.evaluate(
        """(tab, width) => {
            const strip = tab.closest("ul");
            const edge = strip.getBoundingClientRect().left + width;
            strip.scrollLeft += tab.getBoundingClientRect().right - edge;
        }""",
        width,
    )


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

    # A tab reached by keyboard from either side ends up clear of the fade. It
    # once stopped flush with the row's edge, where the fade hid its end.
    middle = tabs.nth(5)
    strip.evaluate("el => { el.scrollLeft = 0; }")
    tabs.nth(4).focus()
    _show_only_the_start_of(middle, 20)
    page.keyboard.press("Tab")
    expect(middle).to_be_focused()
    room = _room_beside(middle)
    assert room["fade"] > 0
    # One pixel of slack: scroll offsets are rounded to whole pixels.
    assert room["end"] >= room["fade"] - 1, room

    tabs.nth(6).focus()
    _show_only_the_end_of(middle, 20)
    page.keyboard.press("Shift+Tab")
    expect(middle).to_be_focused()
    room = _room_beside(middle)
    assert room["start"] >= room["fade"] - 1, room
    middle.blur()

    # A press near the end of what shows of a tab still follows it, and its
    # spinner, at the tab's end, is clear of the fade while the page is slow.
    strip.evaluate("el => { el.scrollLeft = 0; }")
    _show_only_the_start_of(middle, 40)
    href = middle.get_attribute("href")
    assert href is not None
    held = HeldRoutes(page, f"**{href}")
    strip_box = strip.bounding_box()
    tab_box = middle.bounding_box()
    assert strip_box is not None
    assert tab_box is not None
    page.mouse.click(
        strip_box["x"] + strip_box["width"] - 4, tab_box["y"] + tab_box["height"] / 2
    )
    held.wait_for_count(1)
    room = _room_beside(middle)
    assert room["end"] >= room["fade"] - 1, room
    held.release_all_and_stop_holding()
    expect(middle).to_have_attribute("aria-current", "page")

    # A tab too wide to sit between the fades shows its start and stays put.
    middle.evaluate("el => { el.style.minWidth = '340px'; }")
    strip.evaluate("el => { el.scrollLeft = 0; }")
    middle.click()
    first_look = _room_beside(middle)
    middle.click()
    assert abs(first_look["start"] - first_look["fade"]) <= 1, first_look
    assert _room_beside(middle)["scroll"] == first_look["scroll"]
    page.reload()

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
