"""Browser flow for the default toast: when a card goes away, where it sits, and
what a post that fails to save shows.

The stub view needs no login of its own, but the shell's requests carry the
signed-in staff user's session.
"""

from __future__ import annotations

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import FloatRect, Locator, Page, Route, expect

from django.contrib.sites.models import Site

from tests.helpers import make_stub_sortable
from tests.playwright.helpers import (
    QA_VIEWPORTS,
    assert_no_horizontal_overflow,
    panel_path,
    resize_viewport,
    sign_in_as_staff,
    stop_clock,
)

# The live server reads on its own connection, so it only sees committed rows.
pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]

# From the card's edge to the window's: the region's padding.
_EDGE = 16
_PAGE_HEIGHT = "() => document.documentElement.scrollHeight"


def _box(locator: Locator) -> FloatRect:
    box = locator.bounding_box()
    assert box is not None
    return box


def test_toast_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    sign_in_as_staff(page, live_server)
    page.clock.install()
    page.goto(f"{live_server.url}{panel_path('toast', 'toast-stubs')}")
    stop_clock(page)
    announce = page.get_by_role("button", name="Announce", exact=True)
    everything = page.get_by_role("button", name="Say everything")
    polite = page.locator("#toast-region-polite > [data-toast-level]")
    assertive = page.locator("#toast-region-assertive > [data-toast-level]")

    announce.click()
    expect(polite).to_have_count(1)
    page.clock.run_for(4000)
    polite.hover()
    page.clock.run_for(10000)
    expect(polite, "the card left from under the pointer").to_have_count(1)
    page.mouse.move(0, 0)
    page.clock.run_for(1500)
    expect(polite, "the card lost time it had left").to_have_count(1)
    page.clock.run_for(1000)
    expect(polite, "the card started its time again").to_have_count(0)

    announce.click()
    expect(polite).to_have_count(1)
    polite.get_by_role("button", name="Close").focus()
    page.clock.run_for(10000)
    expect(polite, "the card left with focus inside it").to_have_count(1)

    everything.click()
    expect(assertive).to_have_count(2)
    expect(
        polite.locator("p"), "one response's cards stack, and replace the last"
    ).to_have_text(["For information", "It worked"])
    announce.click()
    expect(polite.locator("p"), "a new success card replaces the earlier").to_have_text(
        ["Announced"]
    )
    expect(assertive, "a success card removed a warning or error").to_have_count(2)

    page.clock.run_for(60000)
    expect(polite).to_have_count(0)
    expect(assertive, "a warning or error closed itself").to_have_count(2)
    error = assertive.filter(has_text="It broke")
    error.get_by_role("button", name="Close").click()
    expect(assertive.locator("p"), "Close left the card up").to_have_text(["Take care"])

    # A host may draw the toasts inside a component of its own.
    page.evaluate("document.body.setAttribute('x-data', '{}')")
    everything.click()
    expect(polite).to_have_count(2)
    page.mouse.move(0, 0)
    page.clock.run_for(4000)
    expect(polite, "two cards ran down one countdown").to_have_count(2)
    page.clock.run_for(2500)
    expect(polite, "the cards outstayed their time").to_have_count(0)

    page.clock.resume()
    for viewport in QA_VIEWPORTS:
        width, height = viewport["width"], viewport["height"]
        page.reload()
        resize_viewport(page, viewport)
        _make_page_tall(page)
        page_height = page.evaluate(_PAGE_HEIGHT)
        before = _box(everything)
        everything.click()
        expect(assertive, f"the cards at {width}").to_have_count(2)
        card = _box(assertive.last)
        assert card["y"] >= 0, f"above the window at {width}"
        assert card["y"] + card["height"] == pytest.approx(height - _EDGE, abs=1), (
            f"not at the bottom at {width}"
        )
        assert card["x"] + card["width"] == pytest.approx(width - _EDGE, abs=1), (
            f"not at the right at {width}"
        )
        assert (card["x"] == pytest.approx(_EDGE, abs=1)) == (width < 640), (
            f"the card spans a phone and no wider window, at {width}"
        )
        assert _box(everything) == before, f"the cards moved the page at {width}"
        assert_no_horizontal_overflow(page)
        _assert_page_scrolls_clear_of_cards(page)
        _close_cards(page)
        page.wait_for_function(f"({_PAGE_HEIGHT})() === {page_height}", timeout=5000)
        page.evaluate("window.scrollTo(0, 0)")

    make_stub_sortable("Apple", 1)
    make_stub_sortable("Banana", 2)
    page.goto(f"{live_server.url}{panel_path('undo', 'undo-stubs')}")
    _assert_failed_posts_say_so(page)


def _make_page_tall(page: Page) -> None:
    """End the page's content well below the window, as a long list does."""
    page.locator("#interface-main").evaluate(
        """main => {
            const tail = document.createElement("div");
            tail.dataset.pageTail = "";
            tail.style.height = "150vh";
            main.append(tail);
        }"""
    )


def _assert_page_scrolls_clear_of_cards(page: Page) -> None:
    """Scrolled to its end, the page's content stops above the topmost card."""
    page.wait_for_function(
        """() => {
            window.scrollTo(0, document.documentElement.scrollHeight);
            const tail = document.querySelector("[data-page-tail]");
            const card = document.querySelector("[id^=toast-region] > [data-toast-level]");
            return tail.getBoundingClientRect().bottom <= card.getBoundingClientRect().top;
        }""",
        timeout=5000,
    )


def _close_cards(page: Page) -> None:
    """Close every card, the last one with Escape."""
    cards = page.locator("[id^=toast-region] > [data-toast-level]")
    for left in range(cards.count() - 1, 0, -1):
        cards.first.get_by_role("button", name="Close").click()
        expect(cards).to_have_count(left)
    cards.get_by_role("button", name="Close").press("Escape")
    expect(cards).to_have_count(0)


def _assert_failed_posts_say_so(page: Page) -> None:
    """A row's post button, then Undo, against a server that fails them."""
    archive_apple = page.get_by_role("button", name="Archive: Apple")
    archive_banana = page.get_by_role("button", name="Archive: Banana")
    errors = page.locator('#toast-region-assertive > [data-toast-level="error"]')
    offered = page.locator("#toast-region-polite > [data-toast-undo]")
    undo = offered.get_by_role("button", name="Undo")

    def server_error(route: Route) -> None:
        route.fulfill(status=500)

    page.route("**/__actions/archive?*", server_error, times=1)
    archive_apple.click()
    expect(errors).to_have_count(1)
    expect(archive_apple, "focus did not return to the failed button").to_be_focused()

    errors.evaluate("card => card.dataset.earlier = ''")
    page.route("**/__actions/archive?*", lambda route: route.abort(), times=1)
    archive_apple.click()
    expect(
        page.locator("[data-earlier]"), "the first failure's card stayed"
    ).to_have_count(0)
    expect(errors).to_have_count(1)

    archive_apple.click()
    expect(archive_apple).to_have_count(0)
    expect(errors, "a successful post left the failure up").to_have_count(0)

    page.route("**/__actions/restore", server_error, times=1)
    undo.click()
    expect(errors).to_have_count(1)
    expect(offered, "a failed Undo lost its card").to_have_count(1)
    undo.click()
    expect(archive_apple, "Undo could not be pressed again").to_have_count(1)
    expect(errors).to_have_count(0)

    own_toast = (
        '<div hx-swap-oob="beforeend:#toast-region-assertive">'
        '<div data-toast-level="error" data-own-toast></div></div>'
    )
    page.route(
        "**/__actions/archive?*",
        lambda route: route.fulfill(
            status=500, content_type="text/html", body=own_toast
        ),
        times=1,
    )
    archive_banana.click()
    expect(page.locator("[data-own-toast]")).to_have_count(1)
    expect(errors, "a second card beside the response's own").to_have_count(1)
