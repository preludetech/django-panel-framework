"""Browser flows for what a page shows while a navigation is in flight."""

from __future__ import annotations

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Locator, Page, expect

from django.contrib.sites.models import Site
from django.urls import reverse

from tests.helpers import make_stub
from tests.playwright.helpers import (
    QA_VIEWPORTS,
    HeldRoutes,
    assert_no_horizontal_overflow,
    resize_viewport,
    sign_in_as_staff,
)
from tests.stub_panels import StubDataTable

# transaction=True: the live server reads the rows on another connection.
pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]

_POLL_HEADER = "x-panel-poll-marker"
_EVENT_REFRESH_HEADER = "x-panel-event-refresh"
_PENDING = "[data-navigation-pending]"
_SPINNER = "[data-navigation-control-spinner]"
_BOXES = """(elements) => elements.map((element) => {
    const { x, y, width, height } = element.getBoundingClientRect();
    return { x, y, width, height };
})"""


def _path(name: str, path: str) -> str:
    return reverse(f"panel_framework_test:{name}", args=[path])


def _url(
    live_server: pytest_django.live_server_helper.LiveServer, name: str, path: str
) -> str:
    return live_server.url + _path(name, path)


def _check_pending_until_the_response_lands(
    page: Page,
    control: Locator,
    neighbours: Locator,
    held_path: str,
    step: str,
    *,
    while_held: tuple[dict[str, int], ...] = (),
) -> None:
    """Click `control` with its response held, then let the response land."""
    held = HeldRoutes(page, f"**{held_path}")
    control.scroll_into_view_if_needed()
    before = neighbours.evaluate_all(_BOXES)

    control.click()
    held.wait_for_count(1)

    expect(page.locator(_PENDING), f"{step}: one control is pending").to_have_count(1)
    expect(control.locator(_SPINNER), f"{step}: it shows a spinner").to_be_visible()
    assert neighbours.evaluate_all(_BOXES) == before, f"{step}: a neighbour moved"
    expect(control, f"{step}: focus stays on the control").to_be_focused()
    for viewport in while_held:
        resize_viewport(page, viewport)
        expect(
            control.locator(_SPINNER), f"{step}: spinner at {viewport}"
        ).to_be_visible()
        assert_no_horizontal_overflow(page)

    with page.expect_event(
        "requestfinished", lambda request: request == held.held[0][0].request
    ):
        held.release_all_and_stop_holding()

    expect(page.locator(_PENDING), f"{step}: nothing stays pending").to_have_count(0)
    expect(page.locator(_SPINNER), f"{step}: no spinner stays").to_have_count(0)


def test_pending_control_flow(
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

    page.goto(_url(live_server, "framework", f"stubs/{stubs[0].pk}"))
    tabs = page.get_by_role("navigation", name="Stub sections")
    details_tab = tabs.get_by_role("link", name="Details")
    _check_pending_until_the_response_lands(
        page,
        details_tab,
        tabs.get_by_role("link"),
        _path("framework", f"stubs/{stubs[0].pk}/__tabs/details"),
        "region tab",
    )
    expect(details_tab, "region tab: the tab row survives").to_have_attribute(
        "aria-current", "page"
    )

    sections = page.get_by_role("navigation", name="Sections")
    _check_pending_until_the_response_lands(
        page,
        sections.get_by_role("link", name="Stub base"),
        sections.get_by_role("link"),
        _path("framework", "stub-base"),
        "sidebar item",
    )
    expect(page).to_have_url(_url(live_server, "framework", "stub-base"))

    page.goto(_url(live_server, "framework", "stubs"))
    second_page = page.get_by_role("link", name="2", exact=True).first
    _check_pending_until_the_response_lands(
        page,
        second_page,
        second_page.locator("xpath=..").locator("> *"),
        f"{_path('framework', 'stubs')}*page=2*",
        "table page link",
    )
    expect(page.get_by_role("link", name="1", exact=True).first).to_be_visible()

    page.goto(_url(live_server, "framework", "host-link"))
    host_link = page.get_by_role("link", name="Host link")
    _check_pending_until_the_response_lands(
        page,
        host_link,
        page.locator("[data-host-neighbour], a:has-text('Host link')"),
        _path("framework", "stubs"),
        "host link",
        while_held=QA_VIEWPORTS,
    )
    expect(page).to_have_url(_url(live_server, "framework", "stubs"))

    # A shell that does not carry the feedback markup still navigates.
    page.goto(_url(live_server, "framework", "host-link"))
    page.evaluate(
        "document.querySelectorAll('template[data-navigation-template]')"
        ".forEach((template) => template.remove())"
    )
    held = HeldRoutes(page, f"**{_path('framework', 'stubs')}")
    host_link.click()
    held.wait_for_count(1)
    expect(host_link, "no markup: still pending").to_have_attribute(
        "data-navigation-pending", "outside"
    )
    expect(page.locator(_SPINNER)).to_have_count(0)
    held.release_all_and_stop_holding()
    expect(page).to_have_url(_url(live_server, "framework", "stubs"))
    expect(page.locator(_PENDING)).to_have_count(0)


def _expect_nothing_marked(page: Page, held: HeldRoutes, request_name: str) -> None:
    held.wait_for_count(1)
    expect(page.locator(_PENDING), f"{request_name} marked a control").to_have_count(0)
    expect(page.locator(_SPINNER), f"{request_name} showed a spinner").to_have_count(0)
    held.release_all_and_stop_holding()


def test_background_requests_mark_nothing(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    make_stub(name="Row 1")
    sign_in_as_staff(page, live_server)

    polls = HeldRoutes(
        page,
        f"**{_path('poll', 'stub-poll')}*",
        only=lambda request: _POLL_HEADER in request.headers,
    )
    page.goto(_url(live_server, "poll", "stub-poll"))
    _expect_nothing_marked(page, polls, "a panel poll")

    counts = HeldRoutes(page, f"**{reverse('panel_framework_test:counted_count')}")
    page.goto(_url(live_server, "counted", "stub-counted"))
    _expect_nothing_marked(page, counts, "a menu count")

    page.goto(_url(live_server, "framework", "stub-base"))
    refreshes = HeldRoutes(
        page,
        f"**{_path('framework', 'stub-base')}*",
        only=lambda request: _EVENT_REFRESH_HEADER in request.headers,
    )
    page.evaluate("document.body.dispatchEvent(new Event('itemChanged'))")
    _expect_nothing_marked(page, refreshes, "a panel event refresh")

    older = HeldRoutes(page, f"**{_path('stream', 'stub-stream')}?*")
    page.goto(_url(live_server, "stream", "stub-stream"))
    page.get_by_role("link", name="Load older").click()
    _expect_nothing_marked(page, older, '"Load older"')
