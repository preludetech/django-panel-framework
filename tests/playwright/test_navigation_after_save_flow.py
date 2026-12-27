"""Browser flows for the page load that follows a saved action: it shows its
loading state, a failure says the change was saved, and it is sent unless the
user has gone somewhere else since."""

from __future__ import annotations

from collections.abc import Callable

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Page, Request, expect

from django.contrib.sites.models import Site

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
from tests.stub_models import StubModel

# transaction=True: the live server reads the rows on another connection.
pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]

_ERROR = "[data-navigation-error]"
# Either side of the delay before a search is sent; two of the shorter fit in it.
_PAST_THE_SEARCH_DELAY_MS = 600
_WITHIN_THE_SEARCH_DELAY_MS = 100

# Counts the table refreshes htmx has finished with. It writes the address before
# it says so.
_WATCH_TABLE_REFRESHES = """() => {
    window.tableRefreshes = 0;
    document.addEventListener("htmx:afterRequest", (event) => {
        const { requestConfig, target } = event.detail;
        if (requestConfig.verb === "get" && target.id === "stubs-table") {
            window.tableRefreshes += 1;
        }
    });
}"""

# Records each follow-up htmx offers to send, and whether it was refused. The
# listener is added after the package's, so its answer is already in.
_WATCH_FOLLOW_UPS = """() => {
    window.followUpsRefused = [];
    document.addEventListener("htmx:confirm", (event) => {
        const { verb, elt, target, triggeringEvent } = event.detail;
        // A table the save's events refresh comes from <body> with no event
        // too, but targets its own region.
        if (verb !== "get" || elt !== document.body || triggeringEvent) return;
        if (target.id === "main-content") {
            window.followUpsRefused.push(event.defaultPrevented);
        }
    });
}"""

# Records whether each page load htmx is about to send was refused. htmx sends it
# from <body>. The listener is added after the package's, so its answer is
# already in.
_WATCH_PAGE_LOAD_SENDS = """() => {
    window.pageLoadsRefused = [];
    document.addEventListener("htmx:beforeRequest", (event) => {
        const { elt, target } = event.detail;
        if (elt === document.body && target.id === "main-content") {
            window.pageLoadsRefused.push(event.defaultPrevented);
        }
    });
}"""


def _is_page_load(request: Request) -> bool:
    return (
        request.method == "GET" and request.headers.get("hx-target") == "main-content"
    )


def _is_save(request: Request) -> bool:
    return request.method == "POST"


def _is_search(request: Request) -> bool:
    return request.method == "GET" and "-q=Row" in request.url


def _is_history_restore(request: Request) -> bool:
    return "hx-history-restore-request" in request.headers


def _is_table_refresh(request: Request) -> bool:
    return request.method == "GET" and request.headers.get("hx-target") == "stubs-table"


def _page_load_recorder(page_loads: list[str]) -> Callable[[Request], None]:
    def record_page_load(request: Request) -> None:
        # Back loads its page too, and says so.
        if _is_page_load(request) and not _is_history_restore(request):
            page_loads.append(request.url)

    return record_page_load


def _pattern() -> str:
    return f"**{panel_path('framework', '')}**"


def _submit_new_stub(page: Page, name: str) -> None:
    page.get_by_role("link", name="Create Item").first.click()
    dialog = page.locator("#app-modal")
    dialog.get_by_label("Name").fill(name)
    dialog.get_by_role("button", name="Add", exact=True).click()


def _arrive_at_stubs_from_stub_base(
    page: Page, live_server: pytest_django.live_server_helper.LiveServer
) -> None:
    """Open the stub list from a fresh load of another section, so Back has
    somewhere to go, and mark what the list page shows."""
    page.goto(live_server.url + panel_path("framework", "stub-base"))
    page.get_by_role("navigation", name="Sections").get_by_role("link").first.click()
    expect(page).to_have_url(live_server.url + panel_path("framework", "stubs"))
    expect_settled(page)
    page.locator("#main-content").evaluate(
        "(element) => { element.dataset.shownBefore = ''; }"
    )


def _expect_earlier_page_landed(page: Page) -> None:
    # Its content, not just its address.
    expect(page.locator("#main-content[data-shown-before]")).to_have_count(0)


def test_page_load_after_a_save_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    sign_in_as_staff(page, live_server)
    list_url = live_server.url + panel_path("framework", "stubs")
    content = page.locator("#main-content")
    page.goto(list_url)

    # The page load is held: the area dims, with no control to mark.
    held = HeldRoutes(page, _pattern(), only=_is_page_load)
    _submit_new_stub(page, "First")
    held.wait_for_count(1)
    expect(content).to_have_attribute("aria-busy", "true")
    expect(page.locator(NAVIGATION_PENDING)).to_have_count(0)
    held.release_all_and_stop_holding()
    first = StubModel.objects.get(name="First")
    expect(page).to_have_url(
        live_server.url + panel_path("framework", f"stubs/{first.pk}")
    )
    expect(page.locator("#instance-title")).to_have_text("First")
    expect(page.locator(NAVIGATION_LOADING)).to_have_count(0)
    expect(page.locator(_ERROR)).to_have_count(0)

    # The page load fails: the message says the change was saved.
    page.goto(list_url)
    held = HeldRoutes(page, _pattern(), only=_is_page_load)
    _submit_new_stub(page, "Second")
    held.wait_for_count(1)
    held.fail(0)
    message = page.locator(_ERROR)
    expect(message).to_have_count(1)
    expect(message).to_have_attribute("data-navigation-error", "saved")
    expect(message.get_by_role("alert")).to_be_visible()
    expect(page.locator(NAVIGATION_LOADING)).to_have_count(0)
    expect(page.locator("[aria-busy='true']")).to_have_count(0)
    expect(page).to_have_url(list_url)
    assert StubModel.objects.filter(name="Second").exists()
    for viewport in QA_VIEWPORTS:
        resize_viewport(page, viewport)
        expect(message, f"saved message at {viewport}").to_be_visible()
        assert_no_horizontal_overflow(page)


def test_save_the_user_has_navigated_away_from_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    sign_in_as_staff(page, live_server)
    list_url = live_server.url + panel_path("framework", "stubs")
    base_url = live_server.url + panel_path("framework", "stub-base")
    sections = page.get_by_role("navigation", name="Sections")
    page_loads: list[str] = []
    record_page_load = _page_load_recorder(page_loads)

    def expect_follow_up_refused(step: str, url: str) -> None:
        page.wait_for_function("window.followUpsRefused.length === 1")
        assert page.evaluate("window.followUpsRefused") == [True], step
        expect_settled(page)
        expect(page, step).to_have_url(url)
        expect(page.locator(NAVIGATION_LOADING), step).to_have_count(0)
        expect(page.locator(_ERROR), step).to_have_count(0)
        assert page_loads == [], step

    # The dialog is closed and another section opens before the save answers.
    page.goto(list_url)
    page.evaluate(_WATCH_FOLLOW_UPS)
    held = HeldRoutes(page, _pattern(), only=_is_save)
    _submit_new_stub(page, "Left behind")
    held.wait_for_count(1)
    dialog = page.locator("#app-modal")
    dialog.get_by_role("button", name="Cancel").click()
    expect(dialog).to_be_hidden()
    sections.get_by_role("link", name="Stub base").click()
    expect(page).to_have_url(base_url)
    expect(page.locator(NAVIGATION_PENDING)).to_have_count(0)
    page.on("request", record_page_load)
    held.release_all_and_stop_holding()
    expect_follow_up_refused("another section", base_url)

    # Back before the save answers.
    page.remove_listener("request", record_page_load)
    sections.get_by_role("link").first.click()
    expect(page).to_have_url(list_url)
    expect_settled(page)
    page.evaluate("window.followUpsRefused = []")
    held = HeldRoutes(page, _pattern(), only=_is_save)
    _submit_new_stub(page, "Backed away")
    held.wait_for_count(1)
    page.locator("#main-content").evaluate(
        "(element) => { element.dataset.shownBefore = ''; }"
    )
    page.go_back()
    _expect_earlier_page_landed(page)
    expect(page).to_have_url(base_url)
    page.on("request", record_page_load)
    held.release_all_and_stop_holding()
    expect_follow_up_refused("Back", base_url)


def test_page_load_after_a_save_the_user_has_not_left_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    sign_in_as_staff(page, live_server)
    page.clock.install()
    list_url = live_server.url + panel_path("framework", "stubs")
    dialog = page.locator("#app-modal")

    def expect_saved_page(step: str, name: str) -> None:
        expect(page.locator("#instance-title"), step).to_have_text(name)
        saved = StubModel.objects.get(name=name)
        expect(page, step).to_have_url(
            live_server.url + panel_path("framework", f"stubs/{saved.pk}")
        )
        expect(page.locator(NAVIGATION_LOADING), step).to_have_count(0)
        expect(page.locator(_ERROR), step).to_have_count(0)

    # The section the user asked for during the save did not load.
    page.goto(list_url)
    held = HeldRoutes(
        page,
        _pattern(),
        only=lambda request: _is_save(request) or _is_page_load(request),
    )
    _submit_new_stub(page, "Still here")
    held.wait_for_count(1)
    dialog.get_by_role("button", name="Cancel").click()
    expect(dialog).to_be_hidden()
    page.get_by_role("navigation", name="Sections").get_by_role(
        "link", name="Stub base"
    ).click()
    held.wait_for_count(2)
    held.fail(1)
    expect(page.locator(_ERROR)).to_have_count(1)
    held.release_all_and_stop_holding()
    expect_saved_page("a failed click", "Still here")

    # Letters typed before the save are searched for during it.
    page.goto(list_url)
    stop_clock(page)
    # The stopped clock stamps an event when it is first read, not when it fires,
    # so each is read as it happens to keep the order of the user's actions.
    page.evaluate(
        "['input', 'submit'].forEach((type) => document.addEventListener("
        "type, (event) => event.timeStamp, true))"
    )
    held = HeldRoutes(
        page,
        _pattern(),
        only=lambda request: _is_save(request) or _is_search(request),
    )
    search = page.get_by_role("searchbox", name="Search").first
    search.press_sequentially("Row")
    page.clock.run_for(_PAST_THE_SEARCH_DELAY_MS)
    held.wait_for_count(1)
    search.press_sequentially("s")
    page.get_by_role("link", name="Create Item").first.click()
    name = dialog.get_by_label("Name")
    expect(name).to_be_visible()
    page.clock.run_for(_WITHIN_THE_SEARCH_DELAY_MS)
    name.fill("Searched meanwhile")
    dialog.get_by_role("button", name="Add", exact=True).click()
    held.wait_for_count(2)
    page.clock.run_for(_WITHIN_THE_SEARCH_DELAY_MS)
    held.release(0)
    held.wait_for_count(3)
    # The table refresh the save brings asks for the search too, and goes through.
    held.open = True
    held.release(1)
    page.clock.resume()
    expect_saved_page("a search sent again", "Searched meanwhile")
    held.release_all_and_stop_holding()
    expect_settled(page)
    expect_saved_page("a search sent again, landing late", "Searched meanwhile")


def test_back_while_a_save_is_answered_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    sign_in_as_staff(page, live_server)
    base_url = live_server.url + panel_path("framework", "stub-base")
    heading = page.locator("#main-content h1")

    # The user stays: the page load waits behind the list's refresh, then opens
    # the saved record.
    page.goto(live_server.url + panel_path("framework", "stubs"))
    held = HeldRoutes(page, _pattern(), only=_is_table_refresh)
    _submit_new_stub(page, "Stayed")
    held.wait_for_count(1)
    held.release(0)
    expect(page.locator("#instance-title")).to_have_text("Stayed")
    stayed = StubModel.objects.get(name="Stayed")
    expect(page).to_have_url(
        live_server.url + panel_path("framework", f"stubs/{stayed.pk}")
    )
    held.release_all_and_stop_holding()

    page.goto(base_url)
    base_heading = heading.inner_text()

    # Back is pressed, then the save is answered and the list refreshes itself.
    # The refresh and the earlier page are answered in either order.
    for first_answered in ("refresh", "Back"):
        _arrive_at_stubs_from_stub_base(page, live_server)
        page.evaluate(_WATCH_TABLE_REFRESHES)
        held = HeldRoutes(
            page,
            _pattern(),
            only=lambda request: (
                _is_save(request)
                or _is_history_restore(request)
                or _is_table_refresh(request)
            ),
        )
        _submit_new_stub(page, f"Answered {first_answered} first")
        held.wait_for_count(1)
        page.go_back()
        held.wait_for_count(2)
        held.release(0)
        held.wait_for_count(3)

        if first_answered == "refresh":
            held.release(2)
            page.wait_for_function("window.tableRefreshes === 1")
            held.release(1)
            _expect_earlier_page_landed(page)
        else:
            held.release(1)
            _expect_earlier_page_landed(page)
            held.release(2)
            page.wait_for_function("window.tableRefreshes === 1")

        expect(page, first_answered).to_have_url(base_url)
        expect(heading, first_answered).to_have_text(base_heading)
        held.release_all_and_stop_holding()

    # Back is pressed after the save is answered, while the page load waits
    # behind the list's refresh.
    _arrive_at_stubs_from_stub_base(page, live_server)
    page.evaluate(_WATCH_PAGE_LOAD_SENDS)
    held = HeldRoutes(page, _pattern(), only=_is_table_refresh)
    _submit_new_stub(page, "Left while waiting")
    held.wait_for_count(1)
    page.go_back()
    _expect_earlier_page_landed(page)
    page_loads: list[str] = []
    page.on("request", _page_load_recorder(page_loads))
    held.release(0)
    page.wait_for_function("window.pageLoadsRefused.length === 1")
    assert page.evaluate("window.pageLoadsRefused") == [True]
    expect_settled(page)
    assert page_loads == []
    expect(page).to_have_url(base_url)
    expect(heading).to_have_text(base_heading)
    expect(page.locator(NAVIGATION_LOADING)).to_have_count(0)
    expect(page.locator(_ERROR)).to_have_count(0)
    held.release_all_and_stop_holding()

    page.reload()
    expect(page).to_have_url(base_url)
    expect(heading).to_have_text(base_heading)
