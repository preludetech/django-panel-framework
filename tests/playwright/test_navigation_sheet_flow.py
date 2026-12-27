"""Browser flows for the phone navigation sheet while a navigation is in flight.

Opening the sheet pushes a history entry and closing it goes back over that
entry, so each close has to leave whatever is on its way alone.
"""

from __future__ import annotations

import re

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Locator, Page, ViewportSize, expect

from django.contrib.sites.models import Site
from django.urls import reverse

from tests.helpers import make_stub
from tests.playwright.assertions import expect_settled
from tests.playwright.helpers import (
    NAVIGATION_LOADING,
    NAVIGATION_PENDING,
    HeldRoutes,
    panel_path,
    resize_viewport,
    sign_in_as_staff,
)

# transaction=True: the live server reads the rows on another connection.
pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]

_PHONE: ViewportSize = {"width": 375, "height": 812}
_DESKTOP: ViewportSize = {"width": 1280, "height": 720}

# Counts the history entries gone back to or forward to, and the calls the page
# makes to history.back(). It runs before the page's scripts, so it hears a
# popstate before a listener that keeps it to itself.
_WATCH_HISTORY = """
window.popped = 0;
window.backs = 0;
window.addEventListener("popstate", () => { window.popped += 1; });
const back = history.back.bind(history);
history.back = () => { window.backs += 1; back(); };
"""


class _Sheet:
    def __init__(self, page: Page) -> None:
        self.page = page
        self.dialog = page.locator("dialog[data-shell-navigation]")
        self.toggle = page.locator("#main-content").get_by_role(
            "button", name="Open navigation panel"
        )
        links = self.dialog.get_by_role("navigation", name="Sections").get_by_role(
            "link"
        )
        self.stubs = links.first
        self.stub_base = links.filter(has_text="Stub base")

    def open(self) -> None:
        self.toggle.click()
        expect(self.dialog).to_be_visible()

    def tap(self, link: Locator) -> None:
        link.click()
        expect(self.dialog).to_be_hidden()

    def popped(self) -> int:
        return self.page.evaluate("window.popped")

    def expect_popped(self, count: int) -> None:
        self.page.wait_for_function("count => window.popped === count", arg=count)


def _record_requests(page: Page) -> list[str]:
    """The URL of every htmx request the page sends from now on."""
    sent: list[str] = []
    page.on(
        "request",
        lambda request: (
            sent.append(request.url) if "hx-request" in request.headers else None
        ),
    )
    return sent


def _heading(page: Page) -> Locator:
    return page.locator("#main-content h1")


def test_sheet_leaves_a_navigation_to_land_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    make_stub(name="Row 1")
    sign_in_as_staff(page, live_server)
    page.set_viewport_size(_PHONE)
    stubs_url = live_server.url + panel_path("framework", "stubs")
    stub_base_url = live_server.url + panel_path("framework", "stub-base")
    page.add_init_script(_WATCH_HISTORY)
    page.goto(stubs_url)
    stubs_heading = _heading(page).inner_text()
    sent = _record_requests(page)
    sheet = _Sheet(page)
    area = page.locator("#main-content")

    held = HeldRoutes(page, f"**{panel_path('framework', 'stub-base')}")
    sheet.open()
    sheet.tap(sheet.stub_base)
    held.wait_for_count(1)
    expect(area, "the tap: the area shows the wait").to_have_attribute(
        "aria-busy", "true"
    )

    for popped, way in enumerate(("Escape", "backdrop", "Back"), start=1):
        sheet.open()
        if way == "Escape":
            page.keyboard.press("Escape")
        elif way == "backdrop":
            page.mouse.click(10, 10)
        else:
            page.go_back()
        expect(sheet.dialog, way).to_be_hidden()
        sheet.expect_popped(popped)
        expect(area, f"{way}: still busy").to_have_attribute("aria-busy", "true")
        expect(page, f"{way}: address").to_have_url(stubs_url)

    sheet.open()
    sheet.tap(sheet.stub_base)
    sheet.expect_popped(4)
    assert len(sent) == 1, f"closing the sheet or tapping again sent {sent}"

    held.release_all_and_stop_holding()
    expect(page).to_have_url(stub_base_url)
    expect(_heading(page)).not_to_have_text(stubs_heading)
    expect(page.locator(NAVIGATION_PENDING)).to_have_count(0)
    expect(page.locator(NAVIGATION_LOADING)).to_have_count(0)
    expect_settled(page)
    stub_base_heading = _heading(page).inner_text()

    # The page load of a Back is a navigation the sheet leaves alone too.
    held = HeldRoutes(page, f"**{panel_path('framework', 'stubs')}")
    page.go_back()
    held.wait_for_count(1)
    expect(area, "Back: busy").to_have_attribute("aria-busy", "true")
    popped = sheet.popped()
    sent.clear()
    sheet.open()
    page.keyboard.press("Escape")
    sheet.expect_popped(popped + 1)
    assert sent == [], f"closing the sheet during a Back sent {sent}"
    held.release_all_and_stop_holding()
    expect(_heading(page), "Back: the earlier page lands").to_have_text(stubs_heading)
    expect(page).to_have_url(stubs_url)
    expect(page.locator(NAVIGATION_LOADING)).to_have_count(0)
    expect_settled(page)
    expect(_heading(page)).not_to_have_text(stub_base_heading)

    # Forward onto the closed sheet's entry opens no page, so it ends nothing.
    held = HeldRoutes(page, f"**{panel_path('framework', 'stubs')}?*")
    page.get_by_role("searchbox", name="Search").first.fill("Row")
    held.wait_for_count(1)
    popped = sheet.popped()
    page.go_forward()
    sheet.expect_popped(popped + 1)
    region = page.locator("[data-table-region]")
    expect(region, "Forward: still busy").to_have_attribute("aria-busy", "true")
    held.release_all_and_stop_holding()
    expect(page).to_have_url(re.compile("q=Row"))
    expect(page.locator(NAVIGATION_LOADING)).to_have_count(0)
    expect_settled(page)


def test_navigation_landing_under_an_open_sheet_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    make_stub(name="Row 1")
    sign_in_as_staff(page, live_server)
    page.set_viewport_size(_PHONE)
    stubs_url = live_server.url + panel_path("framework", "stubs")
    stub_base_url = live_server.url + panel_path("framework", "stub-base")
    page.add_init_script(_WATCH_HISTORY)
    page.goto(stubs_url)
    stubs_heading = _heading(page).inner_text()
    sheet = _Sheet(page)

    held = HeldRoutes(page, f"**{panel_path('framework', 'stub-base')}")
    sheet.open()
    sheet.tap(sheet.stub_base)
    held.wait_for_count(1)
    sheet.open()
    held.release_all_and_stop_holding()
    expect(page).to_have_url(stub_base_url)
    expect(_heading(page)).not_to_have_text(stubs_heading)
    expect_settled(page)
    stub_base_heading = _heading(page).inner_text()
    expect(sheet.dialog, "the sheet stays open").to_be_visible()

    page.keyboard.press("Escape")
    # The toggle says closed once the dialog's close handler has run.
    expect(sheet.toggle).to_have_attribute("aria-expanded", "false")
    assert page.evaluate("window.backs") == 0, "closing went back off the new page"
    expect(page).to_have_url(stub_base_url)
    expect(_heading(page)).to_have_text(stub_base_heading)

    held = HeldRoutes(page, f"**{panel_path('framework', 'stubs')}")
    sheet.open()
    sheet.tap(sheet.stubs)
    held.wait_for_count(1)
    sheet.open()
    held.release_all_and_stop_holding()
    expect(page).to_have_url(stubs_url)
    expect(_heading(page)).to_have_text(stubs_heading)
    expect_settled(page)
    expect(sheet.dialog).to_be_visible()

    page.go_back()
    expect(sheet.dialog, "Back closes the sheet").to_be_hidden()
    expect(_heading(page), "and returns").to_have_text(stub_base_heading)
    expect(page).to_have_url(stub_base_url)
    expect_settled(page)


def test_idle_and_widened_sheet_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    make_stub(name="Row 1")
    sign_in_as_staff(page, live_server)
    page.set_viewport_size(_PHONE)
    stubs_url = live_server.url + panel_path("framework", "stubs")
    stub_base_url = live_server.url + panel_path("framework", "stub-base")
    page.add_init_script(_WATCH_HISTORY)
    page.goto(stubs_url)
    stubs_heading = _heading(page).inner_text()
    sheet = _Sheet(page)
    sheet.open()
    sheet.tap(sheet.stub_base)
    expect(page).to_have_url(stub_base_url)
    expect_settled(page)

    sent = _record_requests(page)
    sheet.open()
    page.keyboard.press("Escape")
    sheet.expect_popped(1)
    expect(page).to_have_url(stub_base_url)
    assert sent == [], f"closing the sheet sent {sent}"

    page.go_back()
    expect(_heading(page), "Back leaves the page").to_have_text(stubs_heading)
    expect(page).to_have_url(stubs_url)
    expect_settled(page)

    popped = sheet.popped()
    sheet.open()
    resize_viewport(page, _DESKTOP)
    sheet.expect_popped(popped + 1)
    expect(sheet.dialog, "the docked panel stays open").to_be_visible()

    # A repeat click is no reason to close a docked panel.
    held = HeldRoutes(page, f"**{panel_path('framework', 'stub-base')}")
    sheet.stub_base.click()
    held.wait_for_count(1)
    sheet.stub_base.click()
    held.release_all_and_stop_holding()
    expect(page).to_have_url(stub_base_url)
    expect_settled(page)
    expect(sheet.dialog).to_be_visible()


def test_sheet_stays_open_across_a_count_poll_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    sign_in_as_staff(page, live_server)
    page.set_viewport_size(_PHONE)
    page.add_init_script(_WATCH_HISTORY)
    page.goto(live_server.url + panel_path("counted", "stub-counted"))
    url = page.url
    sheet = _Sheet(page)
    sheet.open()
    sheet.stubs.focus()

    for _ in range(2):
        with page.expect_response(f"**{reverse('panel_framework_test:counted_count')}"):
            pass

    expect(sheet.dialog, "a count poll leaves the sheet open").to_be_visible()
    expect(sheet.stubs, "and focus where it was").to_be_focused()
    assert page.evaluate("window.backs") == 0

    page.go_back()
    expect(sheet.dialog, "one Back closes the sheet").to_be_hidden()
    sheet.expect_popped(1)
    expect(page).to_have_url(url)

    sheet.open()
    sheet.tap(sheet.stubs)
