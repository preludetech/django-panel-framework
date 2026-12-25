"""Browser flows for the page load that follows a saved action: it shows its
loading state, a failure says the change was saved, and it is not sent once the
user has gone somewhere else."""

from __future__ import annotations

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
)
from tests.stub_models import StubModel

# transaction=True: the live server reads the rows on another connection.
pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]

_ERROR = "[data-navigation-error]"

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


def _is_page_load(request: Request) -> bool:
    return (
        request.method == "GET" and request.headers.get("hx-target") == "main-content"
    )


def _is_save(request: Request) -> bool:
    return request.method == "POST"


def _pattern() -> str:
    return f"**{panel_path('framework', '')}**"


def _submit_new_stub(page: Page, name: str) -> None:
    page.get_by_role("link", name="Create Item").first.click()
    dialog = page.locator("#app-modal")
    dialog.get_by_label("Name").fill(name)
    dialog.get_by_role("button", name="Add", exact=True).click()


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

    def record_page_load(request: Request) -> None:
        # Back loads its page too, and says so.
        if _is_page_load(request) and "hx-history-restore-request" not in (
            request.headers
        ):
            page_loads.append(request.url)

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
    # The earlier page has landed, not just its address.
    expect(page.locator("#main-content[data-shown-before]")).to_have_count(0)
    expect(page).to_have_url(base_url)
    page.on("request", record_page_load)
    held.release_all_and_stop_holding()
    expect_follow_up_refused("Back", base_url)
