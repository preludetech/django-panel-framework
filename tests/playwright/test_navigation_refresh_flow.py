"""Browser flows for a navigation whose area a background refresh replaces or
removes, and for the poll prompt, which is a navigation of its own."""

from __future__ import annotations

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Page, Request, expect

from django.contrib.sites.models import Site

from tests.helpers import make_stub
from tests.playwright.assertions import expect_settled
from tests.playwright.helpers import (
    NAVIGATION_AREA_ICON,
    NAVIGATION_LOADING,
    NAVIGATION_PENDING,
    HeldRoutes,
    panel_path,
    sign_in_as_staff,
)
from tests.stub_panels import StubDataTable, StubPollTablePanel

# transaction=True: the live server reads the rows on another connection.
pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]

_POLL_HEADER = "x-panel-poll-marker"
_EVENT_REFRESH_HEADER = "x-panel-event-refresh"
# A poll runs every second, so a change shows within a few of them.
_SHOWS_WITHIN_MS = 6000


def _is_click(request: Request) -> bool:
    """An htmx request that is neither a poll nor an event refresh."""
    return (
        "hx-request" in request.headers
        and _POLL_HEADER not in request.headers
        and _EVENT_REFRESH_HEADER not in request.headers
    )


def _expect_nothing_in_flight(page: Page, step: str) -> None:
    expect(page.locator(NAVIGATION_PENDING), f"{step}: pending").to_have_count(0)
    expect(page.locator(NAVIGATION_LOADING), f"{step}: dimmed").to_have_count(0)
    expect(page.locator("[aria-busy='true']"), f"{step}: busy").to_have_count(0)
    expect_settled(page)


def test_refresh_under_a_held_navigation_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    for number in range(StubDataTable.get_page_size() + 1):
        make_stub(name=f"Row {number:02}")
    sign_in_as_staff(page, live_server)
    path = panel_path("framework", "stub-base")
    page.goto(live_server.url + path)
    table = page.locator("[data-table-region]")
    second_page = page.get_by_role("link", name="2", exact=True).first

    # An event refresh replaces the table while its page link is held.
    held = HeldRoutes(page, f"**{path}*", only=_is_click)
    second_page.focus()
    second_page.press("Enter")
    held.wait_for_count(1)
    expect(table, "replaced: busy before").to_have_attribute("aria-busy", "true")
    table.evaluate("(region) => { region.dataset.shownBefore = ''; }")

    page.evaluate("htmx.trigger(document.body, 'itemChanged')")

    expect(
        page.locator("[data-table-region][data-shown-before]"), "replaced: new region"
    ).to_have_count(0)
    expect(table, "replaced: still busy").to_have_attribute("aria-busy", "true")
    expect(
        page.locator(NAVIGATION_AREA_ICON), "replaced: one area spinner"
    ).to_have_count(1)
    expect(second_page, "replaced: focus kept").to_be_focused()

    held.release_all_and_stop_holding()

    expect(page).to_have_url(f"{live_server.url}{path}?stub-page=2")
    expect(table.get_by_role("row"), "replaced: the second page").to_have_count(2)
    _expect_nothing_in_flight(page, "replaced")

    # A refresh that removes the table while a link of it is held.
    page.goto(live_server.url + path)
    held = HeldRoutes(page, f"**{path}*", only=_is_click)
    second_page.click()
    held.wait_for_count(1)
    expect(table, "removed: busy before").to_have_attribute("aria-busy", "true")

    page.evaluate(
        """(url) => {
            const section = document.querySelector("section[data-panel]");
            htmx.ajax("GET", url, { target: section, swap: "outerHTML" });
        }""",
        path,
    )
    held.wait_for_count(2)
    held.held[1][0].fulfill(
        status=200, content_type="text/html", body='<p id="gone">Gone</p>'
    )

    expect(page.locator("#gone")).to_be_visible()
    expect(table).to_have_count(0)
    expect(page.locator("#scope-announcer"), "removed: ended").to_be_empty()
    _expect_nothing_in_flight(page, "removed")
    held.release_all_and_stop_holding()
    expect_settled(page)
    expect(page, "removed: the response was not used").to_have_url(
        live_server.url + path
    )


def test_poll_prompt_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    for number in range(1, 6):
        make_stub(name=f"Row {number}")
    sign_in_as_staff(page, live_server)
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    path = panel_path("poll", "stub-poll")
    second_page_url = f"{live_server.url}{path}?polled-page=2"
    table = page.locator("[data-table-region]")
    prompt = page.get_by_role("button", name=StubPollTablePanel.poll_prompt_label)

    def open_second_page_and_wait_for_the_prompt(new_row: str) -> None:
        page.goto(second_page_url)
        make_stub(name=new_row)
        expect(prompt).to_be_visible(timeout=_SHOWS_WITHIN_MS)

    open_second_page_and_wait_for_the_prompt("Prompted row")
    held = HeldRoutes(page, f"**{path}*", only=_is_click)

    prompt.click()
    held.wait_for_count(1)

    pending = prompt.and_(page.locator(NAVIGATION_PENDING))
    expect(pending, "held: the button is pending").to_have_count(1)
    expect(table, "held: busy").to_have_attribute("aria-busy", "true")
    prompt.click()
    expect(pending, "repeat: the prompt stays").to_have_count(1)
    assert len(held.held) == 1, f"repeat: {len(held.held)} requests"

    held.release_all_and_stop_holding()

    expect(
        table.get_by_role("link", name="Prompted row", exact=True).first,
        "landed: the first page",
    ).to_be_visible()
    expect(prompt, "landed: the prompt goes").to_have_count(0)
    _expect_nothing_in_flight(page, "landed")

    open_second_page_and_wait_for_the_prompt("Lost row")
    held = HeldRoutes(page, f"**{path}*", only=_is_click)
    prompt.click()
    held.wait_for_count(1)

    held.drop(0)

    message = page.locator("[data-navigation-error]")
    expect(message, "failed: the list message").to_have_attribute(
        "data-navigation-error", "list"
    )
    expect(prompt, "failed: the prompt stays").to_be_visible()
    _expect_nothing_in_flight(page, "failed")
    assert errors == [], f"the page raised {errors}"
