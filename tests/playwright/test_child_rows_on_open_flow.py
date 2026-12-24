"""A group's rows are fetched when its chevron is pressed, and a fetch that
fails or is overtaken is handled in the row."""

from __future__ import annotations

import re

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Locator, Page, Route, expect

from django.contrib.sites.models import Site
from django.template.loader import render_to_string

from tests.helpers import make_stub
from tests.playwright.assertions import assert_canvas_holds_only_boxes
from tests.playwright.helpers import (
    QA_VIEWPORTS,
    HeldRoutes,
    assert_no_horizontal_overflow,
    resize_viewport,
    sign_in_as_staff,
)

pytestmark = [
    pytest.mark.playwright,
    pytest.mark.django_db(transaction=True),
]

_FRAMEWORK_PATH = "/test-panel/framework"
_REGION = "#onopen-table"
_CHILDREN = re.compile(r"onopen-children=")


def _controlled_ids_exist(page: Page, toggle: Locator) -> None:
    controlled = (toggle.get_attribute("aria-controls") or "").split()
    assert controlled
    for element_id in controlled:
        expect(page.locator(f"[id='{element_id}']")).to_have_count(1)


def _answer_once(page: Page, *, status: int, body: str) -> None:
    """Answer the next children request with `body` in place of the server."""

    def answer(route: Route) -> None:
        route.fulfill(status=status, content_type="text/html", body=body)

    page.route(_CHILDREN, answer, times=1)


def _naming(page: Page, layout: str, toggle: Locator) -> Locator:
    """The rows of one layout that sit under the toggle's group."""
    row_id = toggle.get_attribute("data-row")
    return page.locator(f"{_REGION} {layout} [data-parents~='{row_id}']")


def _expect_failed(page: Page, layout: str, toggle: Locator) -> Locator:
    """The group's error row, alone under it, shown and announced, on a page
    that neither reloaded nor opened a dialog."""
    rows = _naming(page, layout, toggle)
    expect(rows).to_have_count(1)
    expect(rows).to_have_attribute("data-child-rows-error", "")
    expect(rows).to_be_visible()
    message = rows.locator("[data-child-rows-message]").inner_text()
    status = page.locator(f"{_REGION} [data-table-layout] > [role='status']")
    expect(status).to_have_text(message)
    expect(page.locator("#app-modal[open]")).to_have_count(0)
    assert page.evaluate("window.stillTheSamePage === true")
    return rows


def _a_server_error_is_retried(page: Page) -> None:
    table = page.locator(f"{_REGION} table")
    toggle = table.get_by_role("button", name="alpha", exact=True)
    _answer_once(page, status=500, body="<h1>Server error</h1>")
    toggle.click()
    error = _expect_failed(page, "table", toggle)

    # A retry that gets no answer at all fails the same way.
    page.route(_CHILDREN, lambda route: route.abort(), times=1)
    error.get_by_role("button").click()
    error = _expect_failed(page, "table", toggle)

    held = HeldRoutes(page, _CHILDREN)
    error.get_by_role("button").click()
    held.wait_for_count(1)
    expect(toggle).to_be_focused()
    expect(table.locator("[data-child-rows-loading]")).to_be_visible()
    expect(table.locator("[data-child-rows-error]")).to_have_count(0)
    held.release_all_and_stop_holding()
    expect(table.get_by_text("alpha-one", exact=True)).to_be_visible()


def _a_refusal_is_retried_in_the_cards(page: Page) -> None:
    cards = page.locator(f"{_REGION} [data-table-layout] > ul")
    toggle = cards.get_by_role("button", name="beta", exact=True)
    resize_viewport(page, QA_VIEWPORTS[0])
    _answer_once(page, status=403, body="<h1>Forbidden</h1>")
    toggle.click()
    error = _expect_failed(page, "ul", toggle)
    assert_no_horizontal_overflow(page)

    error.get_by_role("button").click()

    expect(toggle).to_be_focused()
    expect(cards.get_by_text("beta-leaf", exact=True)).to_be_visible()
    expect(cards.locator("[data-child-rows-error]")).to_have_count(0)
    resize_viewport(page, QA_VIEWPORTS[2])


def _a_missing_group_is_fetched_again_on_reopening(page: Page) -> None:
    table = page.locator(f"{_REGION} table")
    toggle = table.get_by_role("button", name="delta", exact=True)
    body = render_to_string("panel_framework/partials/action_unavailable.html")
    _answer_once(page, status=404, body=body)
    toggle.click()
    error = _expect_failed(page, "table", toggle)

    toggle.click()
    expect(error).to_be_hidden()
    toggle.click()

    expect(table.get_by_text("delta-one", exact=True)).to_be_visible()
    expect(table.locator("[data-child-rows-error]")).to_have_count(0)


def _a_whole_page_adds_no_row(page: Page) -> None:
    table = page.locator(f"{_REGION} table")
    toggle = table.get_by_role("button", name="epsilon", exact=True)
    title = page.title()
    _answer_once(
        page,
        status=200,
        body="<html><head><title>Sign in</title></head>"
        "<body><table><tr><td>Sign in</td></tr></table></body></html>",
    )
    toggle.click()

    _expect_failed(page, "table", toggle)
    assert page.title() == title


def _a_group_closed_while_it_loads_stays_closed(page: Page) -> None:
    table = page.locator(f"{_REGION} table")
    toggle = table.get_by_role("button", name="zeta", exact=True)
    held = HeldRoutes(page, _CHILDREN)
    toggle.click()
    held.wait_for_count(1)
    toggle.click()

    with page.expect_event("requestfinished"):
        held.release_all_and_stop_holding()

    child = table.get_by_text("zeta-one", exact=True)
    expect(child).to_have_count(1)
    expect(child).to_be_hidden()
    expect(toggle).to_have_attribute("aria-expanded", "false")


def _an_answer_after_a_swap_adds_no_row(page: Page) -> None:
    toggle = page.locator(f"{_REGION} table").get_by_role(
        "button", name="empty", exact=True
    )
    held = HeldRoutes(page, _CHILDREN)
    toggle.click()
    held.wait_for_count(1)
    toggle.click()
    replaced = toggle.element_handle()
    page.evaluate("htmx.trigger(document.body, 'stubOnOpenChanged')")
    page.wait_for_function("element => !element.isConnected", arg=replaced)

    with page.expect_event("requestfinished"):
        held.release_all_and_stop_holding()

    expect(toggle).to_have_attribute("aria-expanded", "false")
    for layout in ("table", "ul"):
        expect(_naming(page, layout, toggle)).to_have_count(0)


def test_a_group_is_fetched_when_it_is_opened_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    stub = make_stub()
    sign_in_as_staff(page, live_server)
    requests: list[str] = []
    page.on(
        "request",
        lambda request: (
            requests.append(request.url) if "onopen-children=" in request.url else None
        ),
    )
    tablet, desktop = QA_VIEWPORTS[1], QA_VIEWPORTS[2]
    page.set_viewport_size(desktop)
    page.goto(f"{live_server.url}{_FRAMEWORK_PATH}/stubs/{stub.pk}/__tabs/onopen")

    table = page.locator(f"{_REGION} table")
    toggle = table.get_by_role("button", name="alpha", exact=True)
    loading = table.locator("[data-child-rows-loading]")
    child = table.get_by_text("alpha-one", exact=True)
    held = HeldRoutes(page, _CHILDREN)

    toggle.focus()
    page.keyboard.press("Enter")
    held.wait_for_count(1)
    expect(toggle).to_have_attribute("aria-expanded", "true")
    expect(loading).to_be_visible()
    expect(page.locator(f"{_REGION} [role='status']").last).not_to_be_empty()

    # Closing hides the loading row, and opening again sends nothing more.
    page.keyboard.press("Enter")
    expect(loading).to_be_hidden()
    page.keyboard.press("Enter")
    expect(loading).to_be_visible()
    assert len(held.held) == 1

    held.release_all_and_stop_holding()
    expect(child).to_be_visible()
    expect(child).to_have_count(1)
    expect(table.get_by_text("alpha-two", exact=True)).to_have_count(1)
    expect(loading).to_have_count(0)
    expect(toggle).to_be_focused()
    _controlled_ids_exist(page, toggle)

    toggle.click()
    expect(child).to_be_hidden()
    toggle.click()
    expect(child).to_be_visible()
    assert len(requests) == 1

    # A nested group arrives closed and opens the same way.
    outer = table.get_by_role("button", name="beta", exact=True)
    outer.click()
    inner = table.get_by_role("button", name="beta-inner", exact=True)
    expect(inner).to_have_attribute("aria-expanded", "false")
    inner.click()
    grandchild = table.get_by_text("beta-inner-one", exact=True)
    expect(grandchild).to_be_visible()
    outer.click()
    expect(grandchild).to_be_hidden()

    table.get_by_role("button", name="empty", exact=True).click()
    expect(table.get_by_text("Note: nothing here")).to_be_visible()

    for viewport in (desktop, tablet, QA_VIEWPORTS[0]):
        resize_viewport(page, viewport)
        assert_no_horizontal_overflow(page)

    cards = page.locator(f"{_REGION} [data-table-layout] > ul")
    # Opened in the table, so the cards hold its rows too.
    expect(cards.get_by_text("alpha-one", exact=True)).to_be_visible()
    card_toggle = cards.get_by_role("button", name="delta", exact=True)
    card_toggle.click()
    expect(cards.get_by_text("delta-one", exact=True)).to_be_visible()
    expect(card_toggle).to_have_attribute("aria-expanded", "true")
    _controlled_ids_exist(page, card_toggle)
    assert_no_horizontal_overflow(page)
    assert_canvas_holds_only_boxes(page)
    for viewport in (tablet, desktop):
        resize_viewport(page, viewport)
        assert_no_horizontal_overflow(page)
        assert_canvas_holds_only_boxes(page)

    # Loaded again, so every group is unfetched.
    page.reload()
    page.evaluate("window.stillTheSamePage = true")
    _a_server_error_is_retried(page)
    _a_refusal_is_retried_in_the_cards(page)
    _a_missing_group_is_fetched_again_on_reopening(page)
    _a_whole_page_adds_no_row(page)
    _a_group_closed_while_it_loads_stays_closed(page)
    _an_answer_after_a_swap_adds_no_row(page)
