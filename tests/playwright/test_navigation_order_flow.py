"""Browser flows for which request a click sends, and which response the page
shows, while navigations are in flight."""

from __future__ import annotations

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Dialog, Locator, Page, Request, expect

from django.contrib.sites.models import Site
from django.urls import reverse

from tests.helpers import make_stub
from tests.playwright.assertions import expect_settled
from tests.playwright.helpers import (
    NAVIGATION_AREA_ICON,
    NAVIGATION_LOADING,
    NAVIGATION_PENDING,
    HeldRoutes,
    panel_path,
    sign_in_as_staff,
    stop_clock,
)
from tests.stub_panels import StubDataTable

# transaction=True: the live server reads the rows on another connection.
pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]

# Longer than both the delay before an area shows it is loading and the delay
# before a search is sent.
_PAST_THE_DELAYS_MS = 600


def _is_htmx(request: Request) -> bool:
    return "hx-request" in request.headers


def _hold_navigations(page: Page) -> HeldRoutes:
    """Hold every htmx request to the stub interface, in the order sent."""
    return HeldRoutes(
        page, f"**{panel_path('framework', '')}**", only=_is_htmx
    )


def _record_requests(page: Page) -> list[str]:
    """The URL of every htmx request the page sends from now on."""
    sent: list[str] = []
    page.on(
        "request",
        lambda request: sent.append(request.url) if _is_htmx(request) else None,
    )
    return sent


def _expect_nothing_in_flight(page: Page, step: str) -> None:
    expect(page.locator(NAVIGATION_PENDING), f"{step}: pending").to_have_count(0)
    expect(page.locator(NAVIGATION_LOADING), f"{step}: dimmed").to_have_count(0)
    expect_settled(page)


def _page_state(page: Page) -> tuple[str, str, str, list[str]]:
    """What the user sees of where they are."""
    return (
        page.url,
        page.title(),
        page.locator("#main-content").inner_text(),
        page.locator("#sidebar-nav [aria-current]").all_inner_texts(),
    )


def _check_second_wins(
    page: Page, first: Locator, second: Locator, step: str, *, busy_area: str
) -> None:
    """Hold `first` until its area is busy, click `second`, and answer the
    first one last."""
    held = _hold_navigations(page)
    first.click()
    held.wait_for_count(1)
    page.clock.run_for(_PAST_THE_DELAYS_MS)
    expect(page.locator(busy_area), f"{step}: busy").to_have_attribute(
        "aria-busy", "true"
    )

    second.click()
    held.wait_for_count(2)

    # The clock is stopped, so no delay can pass before these are read.
    expect(page.locator("[aria-busy='true']"), f"{step}: busy at once").to_have_count(1)
    expect(page.locator(NAVIGATION_AREA_ICON), f"{step}: spinner").to_have_count(1)
    expect(page.locator(NAVIGATION_PENDING), f"{step}: one pending").to_have_count(1)

    with page.expect_event(
        "requestfinished", lambda request: request == held.held[1][0].request
    ):
        held.release(1)
    _expect_nothing_in_flight(page, step)
    shown = _page_state(page)
    held.release(0)
    held.release_all_and_stop_holding()
    expect_settled(page)
    assert _page_state(page) == shown, f"{step}: the first response changed the page"


def test_repeat_clicks_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    stubs = [
        make_stub(name=f"Row {number:02}")
        for number in range(StubDataTable.get_page_size() + 1)
    ]
    sign_in_as_staff(page, live_server)
    page.clock.install()
    sent = _record_requests(page)

    page.goto(live_server.url + panel_path("framework", f"stubs/{stubs[0].pk}"))
    stop_clock(page)
    tab = page.get_by_role("navigation", name="Stub sections").get_by_role(
        "link", name="Details"
    )
    held = _hold_navigations(page)
    sent.clear()
    tab.click()
    held.wait_for_count(1)
    page.clock.run_for(_PAST_THE_DELAYS_MS)
    for _ in range(4):
        tab.click()
    tab.press("Enter")
    expect(tab, "tab: pending").to_have_attribute("data-navigation-pending", "inside")
    expect(page.locator("[data-tab-set]"), "tab: busy").to_have_attribute(
        "aria-busy", "true"
    )
    assert len(sent) == 1, f"tab: sent {sent}"
    held.release_all_and_stop_holding()
    _expect_nothing_in_flight(page, "tab")
    assert len(sent) == 1, f"tab: sent after release {sent}"

    held = _hold_navigations(page)
    sent.clear()
    item = page.get_by_role("navigation", name="Sections").get_by_role(
        "link", name="Stub base"
    )
    item.click()
    held.wait_for_count(1)
    item.click()
    item.click()
    held.release_all_and_stop_holding()
    _expect_nothing_in_flight(page, "sidebar item")
    assert len(sent) == 1, f"sidebar item: sent {sent}"

    page.clock.resume()
    page.goto(live_server.url + panel_path("framework", "stubs"))
    stop_clock(page)
    held = _hold_navigations(page)
    sent.clear()
    second_page = page.get_by_role("link", name="2", exact=True).first
    second_page.click()
    held.wait_for_count(1)
    second_page.click()
    second_page.press("Enter")
    held.release_all_and_stop_holding()
    _expect_nothing_in_flight(page, "table page link")
    assert len(sent) == 1, f"table page link: sent {sent}"

    page.clock.resume()
    page.goto(live_server.url + reverse("panel_framework_test:component_reference"))
    region = page.locator("#data-table-free-input-filters-region")
    add_filter = region.get_by_test_id("add-filter")
    add_filter.locator("summary").first.click()
    add_filter.locator("summary", has_text="Pages").click()
    form = add_filter.locator("details", has_text="Pages").locator("form")
    form.get_by_label("From").fill("18")
    form.get_by_label("To").fill("30")
    apply = form.get_by_role("button", name="Apply")
    held = HeldRoutes(
        page,
        f"**{reverse('panel_framework_test:component_reference')}*",
        only=_is_htmx,
    )
    sent.clear()
    apply.click()
    held.wait_for_count(1)
    apply.click()
    expect(
        form.locator(NAVIGATION_PENDING).and_(apply), "filter form: Apply is pending"
    ).to_have_count(1)
    assert len(sent) == 1, f"filter form: same values sent {sent}"

    form.get_by_label("To").fill("40")
    apply.click()
    held.wait_for_count(2)
    held.release(1, 0)
    held.release_all_and_stop_holding()
    _expect_nothing_in_flight(page, "filter form")
    assert len(sent) == 2, f"filter form: changed values sent {sent}"
    expect(
        region.get_by_text("Pages: 18 to 40").filter(visible=True).first
    ).to_be_visible()


def test_last_click_wins_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    stubs = [
        make_stub(name=f"Row {number:02}")
        for number in range(StubDataTable.get_page_size() + 1)
    ]
    sign_in_as_staff(page, live_server)
    page.clock.install()
    instance_url = live_server.url + panel_path("framework", f"stubs/{stubs[0].pk}")
    tabs = page.get_by_role("navigation", name="Stub sections")
    sections = page.get_by_role("navigation", name="Sections")

    page.goto(instance_url)
    stop_clock(page)
    _check_second_wins(
        page,
        tabs.get_by_role("link", name="Details"),
        tabs.get_by_role("link", name="Pair"),
        "tab then tab",
        busy_area="[data-tab-set]",
    )
    expect(page).to_have_url(f"{instance_url}/__tabs/pair")

    # Two tables side by side load independently.
    tables = page.locator("[data-table-region]")
    held = _hold_navigations(page)
    page.locator("#a-table").get_by_role(
        "link", name="2", exact=True
    ).first.click()
    page.locator("#b-table").get_by_role(
        "link", name="2", exact=True
    ).first.click()
    held.wait_for_count(2)
    expect(page.locator(NAVIGATION_PENDING), "two tables: both").to_have_count(2)
    held.release_all_and_stop_holding()
    _expect_nothing_in_flight(page, "two tables")
    expect(tables).to_have_count(2)
    for table in ("a", "b"):
        expect(
            page.locator(f"#{table}-table"), f"two tables: {table}"
        ).to_contain_text(stubs[-1].name)

    # A table's page link, then a tab around the table.
    _check_second_wins(
        page,
        page.locator("#a-table")
        .get_by_role("link", name="1", exact=True)
        .first,
        tabs.get_by_role("link", name="Details"),
        "table page link then tab",
        busy_area="#a-table",
    )
    expect(page).to_have_url(f"{instance_url}/__tabs/details")

    _check_second_wins(
        page,
        sections.get_by_role("link", name="Stub base"),
        sections.get_by_role("link").first,
        "sidebar item then another",
        busy_area="#main-content",
    )
    expect(page).to_have_url(live_server.url + panel_path("framework", "stubs"))


def test_search_order_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    stubs = [make_stub(name=f"Row {number:02}") for number in range(5)]
    sign_in_as_staff(page, live_server)
    page.clock.install()
    sent = _record_requests(page)

    # A search still waiting to be sent when a tab is clicked is dropped.
    instance_url = live_server.url + panel_path("framework", f"stubs/{stubs[0].pk}")
    page.goto(f"{instance_url}/__tabs/pair")
    stop_clock(page)
    # The stopped clock stamps an event when it is first read, not when it fires,
    # so each is read as it happens to keep the order of the user's actions.
    page.evaluate(
        "['input', 'click'].forEach((type) => document.addEventListener("
        "type, (event) => event.timeStamp, true))"
    )
    held = _hold_navigations(page)
    sent.clear()
    page.locator("#a-q").press_sequentially("Row 03")
    page.clock.run_for(50)
    page.get_by_role("navigation", name="Stub sections").get_by_role(
        "link", name="Details"
    ).click()
    held.wait_for_count(1)
    page.clock.run_for(_PAST_THE_DELAYS_MS)
    assert len(sent) == 1, f"search before a tab click: sent {sent}"
    held.release_all_and_stop_holding()
    _expect_nothing_in_flight(page, "search before a tab click")
    expect(page).to_have_url(f"{instance_url}/__tabs/details")
    page.clock.resume()

    # Typing on while a search is held.
    page.goto(live_server.url + panel_path("framework", "stubs"))
    search = page.get_by_role("searchbox", name="Search").first
    held = _hold_navigations(page)
    search.press_sequentially("Row 0")
    held.wait_for_count(1)
    search.press_sequentially("3")
    held.wait_for_count(2)
    expect(search, "typing on: caret").to_be_focused()
    held.release(1, 0)
    held.release_all_and_stop_holding()
    _expect_nothing_in_flight(page, "typing on")
    expect(search).to_have_value("Row 03")
    expect(search).to_be_focused()
    assert search.evaluate("(input) => input.selectionStart") == len("Row 03")
    region = page.locator("[data-table-region]")
    expect(region).to_contain_text("Row 03")
    expect(region).not_to_contain_text("Row 01")

    # Letters typed just before the response lands, too late for the field's
    # own delay to have sent them: the list still ends on the whole text.
    page.goto(live_server.url + panel_path("framework", "stubs"))
    stop_clock(page)
    held = _hold_navigations(page)
    sent.clear()
    search.press_sequentially("Row 0")
    page.clock.run_for(_PAST_THE_DELAYS_MS)
    held.wait_for_count(1)
    search.press_sequentially("3")
    held.release(0)
    held.wait_for_count(2)
    page.clock.run_for(_PAST_THE_DELAYS_MS)
    expect(region, "late letters: loading").to_have_attribute("aria-busy", "true")
    held.release(1)
    _expect_nothing_in_flight(page, "late letters")
    expect(region).to_contain_text("Row 03")
    expect(region).not_to_contain_text("Row 01")
    expect(search).to_be_focused()
    # The response for the whole text asks for nothing further.
    page.clock.run_for(_PAST_THE_DELAYS_MS)
    assert len(sent) == 2, f"late letters: sent {sent}"

    # The follow-up search gives way to a click made after it.
    search.fill("")
    page.clock.run_for(_PAST_THE_DELAYS_MS)
    held.wait_for_count(3)
    search.press_sequentially("Row 0")
    held.release(2)
    held.wait_for_count(4)
    page.get_by_role("navigation", name="Sections").get_by_role(
        "link", name="Stub base"
    ).click()
    held.wait_for_count(5)
    held.release(4)
    held.release_all_and_stop_holding()
    _expect_nothing_in_flight(page, "click after late letters")
    expect(page).to_have_url(live_server.url + panel_path("framework", "stub-base"))


def test_cancelling_the_unsaved_changes_prompt_leaves_a_navigation_to_land(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    stub = make_stub(name="Nav Stub")
    sign_in_as_staff(page, live_server)
    page.goto(
        live_server.url + panel_path("framework", f"stubs/{stub.pk}/__tabs/editor")
    )
    page.route("**/__areas/main/__actions/edit", lambda route: route.abort())
    page.locator("#id_name").press_sequentially("!")
    # A live form whose save failed asks before the page is left.
    expect(page.locator("[data-live-status]")).not_to_be_empty()
    expect(page.locator("[data-live-status]")).not_to_have_text("Saving…")

    leave = True

    def answer(dialog: Dialog) -> None:
        if leave:
            dialog.accept()
        else:
            dialog.dismiss()

    page.on("dialog", answer)
    held = HeldRoutes(
        page, f"**{panel_path('framework', 'stub-base')}", only=_is_htmx
    )
    item = page.get_by_role("navigation", name="Sections").get_by_role(
        "link", name="Stub base"
    )
    item.click()
    held.wait_for_count(1)
    sent = _record_requests(page)

    leave = False
    tab = page.get_by_role("navigation", name="Stub sections").get_by_role(
        "link", name="Details"
    )
    with page.expect_event("dialog"):
        tab.click()

    expect(page.locator(NAVIGATION_PENDING)).to_have_count(1)
    expect(item.and_(page.locator(NAVIGATION_PENDING))).to_have_count(1)
    assert sent == [], f"the cancelled click sent {sent}"

    held.release_all_and_stop_holding()

    expect(page).to_have_url(live_server.url + panel_path("framework", "stub-base"))
    _expect_nothing_in_flight(page, "held navigation")
