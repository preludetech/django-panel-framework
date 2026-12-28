"""Browser flow for a post-on-click action's Undo: what it restores, what
refuses it, and how long it is offered.

The stub view needs no login of its own, but the shell's requests carry the
signed-in staff user's session.
"""

from __future__ import annotations

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Browser, Page, expect

from django.contrib.sites.models import Site

from tests.helpers import make_stub_sortable
from tests.playwright.helpers import (
    QA_VIEWPORTS,
    HeldRoutes,
    assert_no_horizontal_overflow,
    panel_path,
    resize_viewport,
    sign_in_as_staff,
    stop_clock,
)
from tests.stub_models import StubSortable

# The live server reads on its own connection, so it only sees committed rows.
pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]


def _load_afresh(page: Page) -> None:
    """Restore every row and reload, under the paused clock."""
    StubSortable.objects.update(is_archived=False)
    page.reload()
    # htmx finishes starting on a timer, which the paused clock holds back.
    page.clock.run_for(100)


def test_undo_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    apple = make_stub_sortable("Apple", 1)
    make_stub_sortable("Banana", 2)
    sign_in_as_staff(page, live_server)
    page.clock.install()
    url = f"{live_server.url}{panel_path('undo', 'undo-stubs')}"
    page.goto(url)
    stop_clock(page)
    archive_apple = page.get_by_role("button", name="Archive: Apple")
    archive_banana = page.get_by_role("button", name="Archive: Banana")
    cards = page.locator("#toast-region-polite > [data-toast-level]")
    offered = page.locator("#toast-region-polite > [data-toast-undo]")
    undo = offered.get_by_role("button", name="Undo")
    dialog = page.locator("#app-modal")
    lock_apple = page.get_by_role("button", name="Lock: Apple")

    lock_apple.click()
    expect(dialog.get_by_role("heading", name="Lock")).to_be_visible()
    dialog.get_by_role("button", name="Close").last.click()
    expect(dialog).to_be_hidden()
    expect(lock_apple, "focus did not return to the refused button").to_be_focused()

    archive_apple.click()
    expect(archive_apple).to_have_count(0)
    expect(
        page.locator("[data-table-anchor]"), "focus was lost with the row"
    ).to_be_focused()
    undo.click()
    expect(archive_apple, "Undo did not bring the row back").to_have_count(1)
    expect(cards.locator("p"), "the answered card stayed").to_have_text(["Undone."])

    archive_apple.click()
    expect(undo).to_have_count(1)
    StubSortable.objects.filter(pk=apple.pk).update(position=3)
    undo.click()
    expect(dialog.get_by_role("heading", name="Not undone")).to_be_visible()
    expect(cards, "the refused undo kept its card").to_have_count(0)
    page.clock.run_for(60000)
    expect(dialog, "the refusal closed by itself").to_be_visible()
    expect(archive_apple, "a refused undo restored the row").to_have_count(0)
    dialog.get_by_role("button", name="Close").last.click()
    expect(dialog).to_be_hidden()

    _load_afresh(page)
    archive_apple.click()
    expect(offered).to_have_count(1)
    page.mouse.move(0, 0)
    page.clock.run_for(6500)
    expect(offered, "a card with Undo left as early as any other").to_have_count(1)
    page.clock.run_for(4000)
    expect(offered, "the card outstayed its time").to_have_count(0)

    _load_afresh(page)
    held = HeldRoutes(page, "**/__actions/restore")
    archive_apple.click()
    undo.click()
    held.wait_for_count(1)
    page.mouse.move(0, 0)
    page.clock.run_for(15000)
    expect(offered, "the card left while its Undo was out").to_have_count(1)
    expect(
        offered.get_by_role("button", name="Close"),
        "Close would lose the answer to an Undo that is out",
    ).to_be_disabled()
    offered.dispatch_event("keydown", {"key": "Escape"})
    expect(offered, "Escape closed a card whose Undo is out").to_have_count(1)
    archive_banana.click()
    expect(cards, "a new toast replaced a card whose Undo is out").to_have_count(2)
    held.release_all_and_stop_holding()
    expect(cards.locator("p"), "the answered card stayed").to_have_text(["Undone."])

    _load_afresh(page)
    archive_apple.click()
    expect(offered).to_have_count(1)
    page.mouse.move(0, 0)
    dialog.evaluate("element => element.showModal()")
    page.clock.run_for(30000)
    expect(offered, "the card ran down behind a dialog").to_have_count(1)
    dialog.evaluate("element => element.close()")
    page.clock.run_for(10500)
    expect(offered).to_have_count(0)

    page.clock.resume()
    for viewport in QA_VIEWPORTS:
        width = viewport["width"]
        StubSortable.objects.update(is_archived=False)
        page.reload()
        resize_viewport(page, viewport)
        archive_apple.click()
        expect(undo, f"no Undo at {width}").to_be_visible()
        card = offered.bounding_box()
        assert card is not None
        assert card["x"] >= 0, f"the card leaves the window at {width}"
        assert card["x"] + card["width"] <= width, f"the card is too wide at {width}"
        assert_no_horizontal_overflow(page)


def test_a_message_covers_nothing_without_javascript(
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    browser: Browser,
) -> None:
    """Nothing can close the card there, so it takes its own place in the page."""
    make_stub_sortable("Apple", 1)
    context = browser.new_context(java_script_enabled=False, viewport=QA_VIEWPORTS[0])
    try:
        page = context.new_page()
        sign_in_as_staff(page, live_server)
        page.goto(f"{live_server.url}{panel_path('undo', 'undo-stubs')}")
        main = page.locator("#interface-main")
        top = main.bounding_box()
        with page.expect_navigation():
            page.locator('[aria-label="Archive: Apple"]').locator(
                "visible=true"
            ).click()
        card = page.locator("#toast-region-polite > [data-toast-level]").bounding_box()
        moved = main.bounding_box()
        assert top is not None
        assert card is not None
        assert moved is not None
        assert card["y"] + card["height"] <= moved["y"], "the card covers the page"
        assert top["y"] < moved["y"], "the card takes no space of its own"
    finally:
        context.close()


def test_a_toast_is_used_from_the_keyboard(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    apple = make_stub_sortable("Apple", 1)
    make_stub_sortable("Banana", 2)
    sign_in_as_staff(page, live_server)
    page.goto(f"{live_server.url}{panel_path('undo', 'undo-stubs')}")
    archive_apple = page.get_by_role("button", name="Archive: Apple")
    archive_banana = page.get_by_role("button", name="Archive: Banana")
    anchor = page.locator("[data-table-anchor]")
    offered = page.locator("#toast-region-polite > [data-toast-undo]")
    cards = page.locator("#toast-region-polite > [data-toast-level]")
    undo = offered.get_by_role("button", name="Undo")
    close = cards.get_by_role("button", name="Close")
    hint = undo.locator("kbd")
    dialog = page.locator("#app-modal")

    archive_apple.press("Enter")
    expect(archive_apple).to_have_count(0)
    expect(undo).to_be_visible()
    expect(anchor, "the card took focus as it arrived").to_be_focused()
    expect(
        offered.locator(":scope > :last-child"), "the card does not name its key"
    ).to_contain_text("F8")

    page.keyboard.press("F8")
    expect(undo).to_be_focused()
    expect(hint).to_be_visible()
    expect(close.locator("kbd"), "two controls show the key").to_be_hidden()
    for viewport in QA_VIEWPORTS:
        width = viewport["width"]
        resize_viewport(page, viewport)
        expect(hint, f"no key hint at {width}").to_be_visible()
        card = offered.bounding_box()
        assert card is not None
        assert card["x"] >= 0, f"the card leaves the window at {width}"
        assert card["x"] + card["width"] <= width, f"the card is too wide at {width}"
        for control in (undo, close):
            box = control.bounding_box()
            assert box is not None
            assert min(box["width"], box["height"]) >= 24, f"too small at {width}"
        assert_no_horizontal_overflow(page)

    # Docking the sidebar moves focus, so the card is entered from the table again.
    anchor.focus()
    page.keyboard.press("F8")
    page.keyboard.press("Enter")
    expect(archive_apple, "Undo did not bring the row back").to_have_count(1)
    expect(anchor, "focus did not land in the table").to_be_focused()

    expect(cards).to_have_count(1)
    page.keyboard.press("F8")
    expect(close, "F8 did not reach the Close of a card with no Undo").to_be_focused()
    expect(close.locator("kbd")).to_be_visible()
    page.keyboard.press("Escape")
    expect(cards, "Escape did not close the card").to_have_count(0)
    expect(anchor).to_be_focused()

    archive_apple.press("Enter")
    expect(archive_apple).to_have_count(0)
    expect(offered).to_have_count(1)
    page.get_by_role("button", name="Lock: Banana").press("Enter")
    expect(dialog).to_be_visible()
    expect(dialog.locator(":focus")).to_have_count(1)
    page.keyboard.press("F8")
    expect(dialog.locator(":focus"), "F8 left the dialog").to_have_count(1)
    header_close = dialog.get_by_role("button", name="Close").first.bounding_box()
    assert header_close is not None
    assert header_close["width"] == header_close["height"], "a dialog header grew"
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()

    StubSortable.objects.filter(pk=apple.pk).update(position=3)
    archive_banana.focus()
    page.keyboard.press("F8")
    expect(undo).to_be_focused()
    page.keyboard.press("Enter")
    expect(dialog.get_by_role("heading", name="Not undone")).to_be_visible()
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    # The refusal refreshes the table, so the button the card was entered from
    # is gone and its region takes focus.
    expect(anchor, "focus did not return to the table").to_be_focused()

    page.route(
        "**/__actions/archive?*", lambda route: route.fulfill(status=500), times=1
    )
    archive_banana.press("Enter")
    errors = page.locator('#toast-region-assertive > [data-toast-level="error"]')
    expect(errors).to_have_count(1)
    expect(archive_banana).to_be_focused()
    page.keyboard.press("F8")
    expect(
        errors.get_by_role("button", name="Close"),
        "F8 did not reach the card of a failed save",
    ).to_be_focused()
    # A save that succeeds takes the failure's card away from under the reader.
    archive_banana.dispatch_event("click")
    expect(errors).to_have_count(0)
    expect(anchor, "focus was lost with the card").to_be_focused()
