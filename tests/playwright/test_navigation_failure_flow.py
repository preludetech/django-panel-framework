"""Browser flows for a navigation that does not end in a new page: one that
fails, and one that Back or Forward cuts short or starts."""

from __future__ import annotations

from collections.abc import Callable

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Locator, Page, Request, expect
from pytest_django.fixtures import SettingsWrapper

from django.contrib.sites.models import Site
from django.template.loader import render_to_string

from tests.helpers import make_stub
from tests.playwright.assertions import expect_settled
from tests.playwright.helpers import (
    NAVIGATION_LOADING,
    NAVIGATION_PENDING,
    QA_VIEWPORTS,
    HeldRoutes,
    assert_no_horizontal_overflow,
    panel_path,
    resize_viewport,
    sign_in_as_staff,
    stop_clock,
)
from tests.stub_panels import StubDataTable

# transaction=True: the live server reads the rows on another connection.
pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]

_ERROR = "[data-navigation-error]"
_PAST_THE_DELAY_MS = 600
# Long enough for the page to be seen waiting before the request gives up.
_TIMEOUT_MS = 3000
_IS_FIRST_IN = """(element, selector) =>
    element.parentElement.matches(selector)
    && element.parentElement.firstElementChild === element"""
_CLEAR_OF_WHAT_FOLLOWS = """(element) =>
    element.nextElementSibling.getBoundingClientRect().top
    > element.getBoundingClientRect().bottom"""


def _is_htmx(request: Request) -> bool:
    return "hx-request" in request.headers


def _is_page_load_of_back_or_forward(request: Request) -> bool:
    return "hx-history-restore-request" in request.headers


def _is_click_or_back_or_forward(request: Request) -> bool:
    return _is_htmx(request) or _is_page_load_of_back_or_forward(request)


def _hold(page: Page, only: Callable[[Request], bool] = _is_htmx) -> HeldRoutes:
    return HeldRoutes(page, f"**{panel_path('framework', '')}**", only=only)


def _expect_nothing_in_flight(page: Page, step: str) -> None:
    expect(page.locator(NAVIGATION_PENDING), f"{step}: pending").to_have_count(0)
    expect(page.locator(NAVIGATION_LOADING), f"{step}: dimmed").to_have_count(0)
    expect(page.locator("[aria-busy='true']"), f"{step}: busy").to_have_count(0)
    expect_settled(page)


def _expect_one_error(page: Page, kind: str, step: str) -> Locator:
    message = page.locator(_ERROR)
    expect(message, f"{step}: one message").to_have_count(1)
    expect(message, f"{step}: which message").to_have_attribute(
        "data-navigation-error", kind
    )
    expect(message.get_by_role("alert"), f"{step}: an alert").to_have_count(1)
    expect(message, f"{step}: in view").to_be_in_viewport()
    return message


def test_failures_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
    settings: SettingsWrapper,
) -> None:
    settings.PANEL_FRAMEWORK_SHELL_NOTICES = "tests.shell_notice_providers.plain_notice"
    stubs = [
        make_stub(name=f"Row {number:02}")
        for number in range(StubDataTable.get_page_size() + 1)
    ]
    sign_in_as_staff(page, live_server)
    page.clock.install()
    notices = page.locator("#shell-notices")

    # A tab answered with a server error.
    page.set_viewport_size({"width": 1280, "height": 360})
    page.goto(live_server.url + panel_path("framework", f"stubs/{stubs[0].pk}"))
    stop_clock(page)
    tab = page.get_by_role("navigation", name="Stub sections").get_by_role(
        "link", name="Details"
    )
    region = page.locator("[data-tab-set]")
    held = _hold(page)
    tab.click()
    held.wait_for_count(1)
    page.clock.run_for(_PAST_THE_DELAY_MS)
    expect(region, "500: busy").to_have_attribute("aria-busy", "true")
    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    held.fail(0)

    message = _expect_one_error(page, "page", "500")
    _expect_nothing_in_flight(page, "500")
    assert message.evaluate(_IS_FIRST_IN, "[data-tab-set]"), "500: under the tabs"
    assert message.evaluate(_CLEAR_OF_WHAT_FOLLOWS), "500: clear of the content"
    expect(region, "500: old content").to_contain_text(stubs[0].name)
    expect(notices, "500: shell notice").to_be_hidden()

    held.release_all_and_stop_holding()
    tab.click()
    expect(page.locator(_ERROR), "500: next navigation").to_have_count(0)
    expect(notices, "500: shell notice back").to_be_visible()
    _expect_nothing_in_flight(page, "500: next navigation")

    # A table's page link whose connection is lost. The table's own callouts
    # make way, and one already hidden stays so.
    page.set_viewport_size({"width": 1280, "height": 720})
    page.clock.resume()
    page.goto(live_server.url + panel_path("framework", "stubs"))
    stop_clock(page)
    table = page.locator("[data-table-region]")
    table.evaluate(
        """(region) => {
            for (const id of ["shown-callout", "hidden-callout"]) {
                const callout = document.createElement("div");
                callout.id = id;
                callout.dataset.panelCalloutForm = "";
                callout.textContent = id;
                callout.hidden = id === "hidden-callout";
                region.append(callout);
            }
        }"""
    )
    second_page = page.get_by_role("link", name="2", exact=True).first
    held = _hold(page)
    second_page.click()
    held.wait_for_count(1)
    page.clock.run_for(_PAST_THE_DELAY_MS)
    expect(table, "dropped: busy").to_have_attribute("aria-busy", "true")
    held.drop(0)

    message = _expect_one_error(page, "list", "dropped")
    _expect_nothing_in_flight(page, "dropped")
    assert message.evaluate(
        "(el) => el.previousElementSibling.matches('[data-navigation-keep]')"
    ), "dropped: below the toolbar"
    expect(table, "dropped: old rows").to_contain_text(stubs[0].name)
    expect(page.locator("#shown-callout"), "dropped: form callout").to_be_hidden()
    expect(notices, "dropped: the page's notice stays").to_be_visible()
    for viewport in QA_VIEWPORTS:
        resize_viewport(page, viewport)
        expect(message).to_be_visible()
        assert_no_horizontal_overflow(page)
    resize_viewport(page, {"width": 1280, "height": 720})

    # The next navigation in the table: its search.
    held.release_all_and_stop_holding()
    held = _hold(page)
    page.get_by_role("searchbox", name="Search").first.fill("Row")
    page.clock.run_for(_PAST_THE_DELAY_MS)
    held.wait_for_count(1)
    expect(page.locator(_ERROR), "dropped: next navigation").to_have_count(0)
    expect(page.locator("#shown-callout"), "dropped: callout back").to_be_visible()
    expect(page.locator("#hidden-callout"), "dropped: still hidden").to_be_hidden()
    held.release_all_and_stop_holding()
    _expect_nothing_in_flight(page, "dropped: next navigation")

    # A sidebar item that times out.
    page.evaluate(f"htmx.config.timeout = {_TIMEOUT_MS}")
    item = page.get_by_role("navigation", name="Sections").get_by_role(
        "link", name="Stub base"
    )
    held = _hold(page)
    url_before = page.url
    item.click()
    held.wait_for_count(1)
    page.clock.run_for(_PAST_THE_DELAY_MS)
    expect(page.locator("#main-content"), "timeout: busy").to_have_attribute(
        "aria-busy", "true"
    )

    message = _expect_one_error(page, "page", "timeout")
    _expect_nothing_in_flight(page, "timeout")
    assert message.evaluate(
        "(el) => el.closest('#main-content') !== null"
        " && el.parentElement.firstElementChild === el"
    ), "timeout: at the top of the page"
    expect(page).to_have_url(url_before)
    expect(notices, "timeout: shell notice").to_be_hidden()

    held.release_all_and_stop_holding()
    page.evaluate("htmx.config.timeout = 0")
    item.click()
    expect(page).to_have_url(live_server.url + panel_path("framework", "stub-base"))
    expect(page.locator(_ERROR), "timeout: next navigation").to_have_count(0)
    expect(notices, "timeout: shell notice").to_be_visible()


def test_answers_that_bring_their_own_message_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    stub = make_stub(name="Nav Stub")
    sign_in_as_staff(page, live_server)
    page.goto(live_server.url + panel_path("framework", f"stubs/{stub.pk}"))
    tab = page.get_by_role("navigation", name="Stub sections").get_by_role(
        "link", name="Details"
    )

    held = _hold(page)
    tab.click()
    held.wait_for_count(1)
    held.held[0][0].fulfill(
        status=404,
        content_type="text/html",
        body=render_to_string("panel_framework/partials/action_unavailable.html"),
    )
    dialog = page.locator("#app-modal")
    expect(dialog.get_by_test_id("action-unavailable")).to_be_visible()
    _expect_nothing_in_flight(page, "unavailable")
    expect(page.locator(_ERROR), "unavailable: no second message").to_have_count(0)
    dialog.get_by_role("button", name="Close").last.click()
    expect(dialog).to_be_hidden()
    held.release_all_and_stop_holding()

    held = _hold(page)
    tab.click()
    held.wait_for_count(1)
    held.held[0][0].fulfill(
        status=500,
        content_type="text/html",
        body=render_to_string(
            "panel_framework/partials/toast.html", {"message": "Not available"}
        ),
    )
    expect(page.locator("#toast-region-polite")).not_to_be_empty()
    _expect_nothing_in_flight(page, "toast")
    expect(page.locator(_ERROR), "toast: no second message").to_have_count(0)


def test_back_and_forward_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    make_stub(name="Nav Stub")
    sign_in_as_staff(page, live_server)
    page.clock.install()
    list_url = live_server.url + panel_path("framework", "stubs")
    base_url = live_server.url + panel_path("framework", "stub-base")
    sections = page.get_by_role("navigation", name="Sections")
    base_item = sections.get_by_role("link", name="Stub base")
    list_item = sections.get_by_role("link").first
    content = page.locator("#main-content")
    announcer = page.locator("#scope-announcer")

    def mark_page() -> None:
        content.evaluate("(element) => { element.dataset.shownBefore = ''; }")

    old_page = page.locator("#main-content[data-shown-before]")

    def open_base() -> None:
        base_item.click()
        expect(page).to_have_url(base_url)
        expect_settled(page)

    page.goto(list_url)
    stop_clock(page)
    open_base()

    # Back while a sidebar item is in flight. The URL changes before the page
    # of the Back lands, so that page is waited for before the late response.
    mark_page()
    held = _hold(page, _is_click_or_back_or_forward)
    list_item.click()
    held.wait_for_count(1)
    page.go_back()
    held.wait_for_count(2)
    expect(page).to_have_url(list_url)
    _expect_nothing_in_flight(page, "Back over a click")
    expect(page.locator(_ERROR), "Back over a click: no message").to_have_count(0)
    held.release(1)
    expect(old_page, "Back over a click: lands").to_have_count(0)
    mark_page()
    held.release_all_and_stop_holding()
    expect_settled(page)
    expect(old_page, "Back over a click: late response").to_have_count(1)
    expect(page).to_have_url(list_url)

    # A slow Back, then a slow Forward.
    open_base()
    for step, move, url in (
        ("Back", page.go_back, list_url),
        ("Forward", page.go_forward, base_url),
    ):
        mark_page()
        held = _hold(page, _is_page_load_of_back_or_forward)
        move()
        held.wait_for_count(1)
        page.clock.run_for(_PAST_THE_DELAY_MS)
        expect(content, f"{step}: busy").to_have_attribute("aria-busy", "true")
        expect(page.locator(NAVIGATION_PENDING), f"{step}: no control").to_have_count(0)
        expect(announcer, f"{step}: announced").not_to_be_empty()
        held.release_all_and_stop_holding()
        expect(old_page, f"{step}: lands").to_have_count(0)
        expect(page).to_have_url(url)
        _expect_nothing_in_flight(page, step)
        expect(page.locator(_ERROR), f"{step}: no message").to_have_count(0)

    # A Back that fails.
    for status in (500, 404):
        step = f"Back answered {status}"
        mark_page()
        held = _hold(page, _is_page_load_of_back_or_forward)
        page.go_back()
        held.wait_for_count(1)
        page.clock.run_for(_PAST_THE_DELAY_MS)
        expect(content, f"{step}: busy").to_have_attribute("aria-busy", "true")
        held.held[0][0].fulfill(status=status, body="Not here")

        _expect_one_error(page, "page", step)
        _expect_nothing_in_flight(page, step)
        expect(old_page, f"{step}: old content").to_have_count(1)
        held.release_all_and_stop_holding()
        open_base()
        expect(page.locator(_ERROR), f"{step}: next navigation").to_have_count(0)

    # A click while the page of a Back is in flight.
    held = _hold(page, _is_click_or_back_or_forward)
    page.go_back()
    held.wait_for_count(1)
    base_item.click()
    held.wait_for_count(2)
    held.release(1)
    expect(page).to_have_url(base_url)
    _expect_nothing_in_flight(page, "click over Back")
    mark_page()
    held.release(0)
    held.release_all_and_stop_holding()
    expect_settled(page)
    expect(old_page, "click over Back: late response").to_have_count(1)
    expect(page).to_have_url(base_url)
    expect(page.locator(_ERROR)).to_have_count(0)
