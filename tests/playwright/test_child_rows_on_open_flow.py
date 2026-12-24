"""A group's rows are fetched when its chevron is pressed, and a fetch that
fails or is overtaken is handled in the row."""

from __future__ import annotations

import re
from collections.abc import Callable

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Browser, Locator, Page, Route, expect

from django.contrib.sites.models import Site
from django.template.loader import render_to_string

from tests.helpers import make_stub, make_stub_child
from tests.playwright.assertions import assert_canvas_holds_only_boxes
from tests.playwright.helpers import (
    QA_VIEWPORTS,
    HeldRoutes,
    assert_no_horizontal_overflow,
    resize_viewport,
    sign_in_as_staff,
)
from tests.stub_models import StubGrandchild, StubModel

pytestmark = [
    pytest.mark.playwright,
    pytest.mark.django_db(transaction=True),
]

_FRAMEWORK_PATH = "/test-panel/framework"
_REGION = "#onopen-table"
_CHILDREN = re.compile(r"onopen-children=")
_STORED_REGION = "#onopenquery-table"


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


def _card_start(card: Locator) -> float:
    """Where a card's content starts across the page."""
    box = card.locator("> *").first.bounding_box()
    assert box
    return box["x"]


def _child_cards_step_in_by_depth(page: Page) -> None:
    """Each level of child card starts one step further in, at every width."""
    cards = page.locator(f"{_REGION} [data-table-layout] > ul")
    outer = cards.get_by_role("button", name="beta", exact=True)
    resize_viewport(page, QA_VIEWPORTS[0])
    outer.click()
    group = cards.locator(f"[id='{outer.get_attribute('data-row')}-card']")
    nested = cards.get_by_role("listitem").filter(
        has=page.get_by_role("button", name="beta-inner", exact=True)
    )
    leaf = cards.get_by_role("listitem").filter(
        has=page.get_by_text("beta-inner-one", exact=True)
    )
    expect(leaf).to_be_visible()
    for viewport in QA_VIEWPORTS[:2]:
        resize_viewport(page, viewport)
        start = _card_start(group)
        assert [_card_start(nested) - start, _card_start(leaf) - start] == [
            16,
            32,
        ], f"child cards are not indented by depth at {viewport['width']}px"
    outer.click()
    resize_viewport(page, QA_VIEWPORTS[2])


def _text_start(element: Locator) -> float:
    """Where an element's text starts across the page, past any padding."""
    return element.evaluate(
        """element => {
            const nodes = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
            let node = nodes.nextNode();
            while (!node.textContent.trim()) node = nodes.nextNode();
            const range = document.createRange();
            range.setStart(node, node.textContent.search(/\\S/));
            range.setEnd(node, node.length);
            return range.getClientRects()[0].x;
        }"""
    )


def _status_rows_line_up_with_child_rows(
    page: Page, live_server_url: str, stub: StubModel, tab: str
) -> None:
    """A group's loading and error messages start where its child rows' text
    does, one step in from the group's own, at each depth."""
    page.goto(f"{live_server_url}{_FRAMEWORK_PATH}/stubs/{stub.pk}/__tabs/{tab}")
    table = page.locator(f"#{tab}-table table")
    requests = re.compile(f"{tab}-children=")
    for group, child_name in (("beta", "beta-leaf"), ("beta-inner", "beta-inner-one")):
        toggle = table.get_by_role("button", name=group, exact=True)
        row = table.locator(f"[id='{toggle.get_attribute('data-row')}']")
        title = row.get_by_role("cell").filter(
            has=page.get_by_role("button", name=group, exact=True)
        )

        # The columns take their widths from what the table holds, so each
        # position is read against the group's title at the same moment.
        def step_in(element: Locator, title: Locator = title) -> float:
            expect(element).to_be_visible()
            return _text_start(element) - _text_start(title)

        page.route(requests, lambda route: route.fulfill(status=500), times=1)
        toggle.click()
        error = table.locator("[data-child-rows-error]")
        error_step = step_in(error.locator("[data-child-rows-message]"))

        held = HeldRoutes(page, requests)
        error.get_by_role("button").click()
        held.wait_for_count(1)
        loading = table.locator("[data-child-rows-loading] [data-child-rows-message]")
        loading_step = step_in(loading)
        held.release_all_and_stop_holding()

        child_step = step_in(table.get_by_text(child_name, exact=True))
        assert [error_step, loading_step, child_step] == pytest.approx(
            [16, 16, 16], abs=1
        ), f"rows under {group} are out of line in the {tab} table"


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

    group = cards.locator(f"[id='{toggle.get_attribute('data-row')}-card']")
    resize_viewport(page, QA_VIEWPORTS[1])
    assert _card_start(error) - _card_start(group) == 16, "error row at 768px"
    held = HeldRoutes(page, _CHILDREN)
    error.get_by_role("button").click()
    held.wait_for_count(1)
    loading = cards.locator("[data-child-rows-loading]")
    assert _card_start(loading) - _card_start(group) == 16, "loading row at 768px"
    held.release_all_and_stop_holding()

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
    replaced = toggle.element_handle()
    page.evaluate("htmx.trigger(document.body, 'stubOnOpenChanged')")
    page.wait_for_function("element => !element.isConnected", arg=replaced)

    with page.expect_event("requestfinished"):
        held.release_all_and_stop_holding()

    # The swapped-in region already holds the open group's row.
    expect(toggle).to_have_attribute("aria-expanded", "true")
    for layout in ("table", "ul"):
        expect(_naming(page, layout, toggle)).to_have_count(1)


def _content_follows_each_group(table: Locator, stub: StubModel) -> None:
    """A group's cell swaps what it shows as the group opens and closes, and
    its own button opens the group."""
    toggle = table.get_by_role("button", name=str(stub), exact=True)
    row = table.locator(f"[id='{toggle.get_attribute('data-row')}']")
    closed = row.locator("[data-stub-closed]")
    opened = row.locator("[data-stub-open]")
    button = row.get_by_role("button", name=f"Open {stub}", exact=True)
    expect(closed).to_be_visible()
    expect(opened).to_be_hidden()

    button.click()

    expect(toggle).to_be_focused()
    expect(toggle).to_have_attribute("aria-expanded", "true")
    expect(opened).to_be_visible()
    expect(closed).to_be_hidden()

    toggle.click()

    expect(closed).to_be_visible()
    expect(opened).to_be_hidden()


def _a_browser_without_javascript_loads_every_row(
    browser: Browser,
    live_server: pytest_django.live_server_helper.LiveServer,
    stub: StubModel,
) -> None:
    context = browser.new_context(java_script_enabled=False, viewport=QA_VIEWPORTS[2])
    page = context.new_page()
    sign_in_as_staff(page, live_server)
    page.goto(f"{live_server.url}{_FRAMEWORK_PATH}/stubs/{stub.pk}/__tabs/onopen")
    table = page.locator(f"{_REGION} table")
    grandchild = table.get_by_text("beta-inner-one", exact=True)
    expect(grandchild).to_have_count(0)

    link = page.locator(f"{_REGION} a[href*='onopen-all=1']")
    heading = page.get_by_role("heading", name="Rows on open", exact=True)
    for viewport in QA_VIEWPORTS:
        page.set_viewport_size(viewport)
        assert _text_start(link) == pytest.approx(_text_start(heading), abs=1), (
            f"Show all rows is out of line with the heading at {viewport['width']}px"
        )
    link.click()

    expect(grandchild).to_be_visible()
    expect(link).to_have_count(0)
    context.close()


def _swap_stored_region(page: Page, swap: Callable[[], object]) -> None:
    replaced = page.locator(_STORED_REGION).element_handle()
    swap()
    page.wait_for_function("element => !element.isConnected", arg=replaced)


def _open_groups_are_kept_over_a_swap(
    page: Page, live_server_url: str, stub: StubModel
) -> None:
    child = make_stub_child(stub)
    grandchild = StubGrandchild.objects.create(parent=child)
    requests: list[str] = []
    page.on(
        "request",
        lambda request: (
            requests.append(request.url)
            if "onopenquery-children=" in request.url
            else None
        ),
    )
    page.goto(f"{live_server_url}{_FRAMEWORK_PATH}/stubs/{stub.pk}/__tabs/onopenquery")
    table = page.locator(f"{_STORED_REGION} table")
    outer = table.get_by_role("button", name=str(stub), exact=True)
    inner = table.get_by_role("button", name=str(child), exact=True)
    leaf = table.get_by_text(str(grandchild), exact=True)
    _content_follows_each_group(table, stub)
    outer.click()
    inner.click()
    expect(leaf).to_be_visible()
    # The group's own button and its chevron share one fetch.
    assert len(requests) == 2

    def sort() -> None:
        table.get_by_role("link", name="Name", exact=True).click()

    def refresh() -> None:
        page.evaluate("htmx.trigger(document.body, 'stubOnOpenChanged')")

    for swap in (sort, refresh):
        _swap_stored_region(page, swap)
        expect(leaf).to_be_visible()
        expect(outer).to_have_attribute("aria-expanded", "true")
        expect(inner).to_have_attribute("aria-expanded", "true")
        _controlled_ids_exist(page, outer)
    assert len(requests) == 2

    # A nested group left open under a closed one is open when that one opens.
    outer.click()
    _swap_stored_region(page, sort)
    expect(leaf).to_have_count(0)
    # With JavaScript on, a swapped-in region with a closed group does not show
    # the link that is there for a browser without it.
    show_all = page.locator(f"{_STORED_REGION} a[href*='onopenquery-all=1']")
    expect(show_all).to_have_count(1)
    expect(show_all).to_be_hidden()
    outer.click()
    expect(leaf).to_be_visible()
    expect(inner).to_have_attribute("aria-expanded", "true")

    tabs = page.get_by_role("navigation", name="Stub sections")
    tabs.get_by_role("link", name="Rows on open", exact=True).click()
    expect(page.locator(_REGION)).to_be_visible()
    tabs.get_by_role("link", name="Stored rows on open", exact=True).click()

    expect(outer).to_have_attribute("aria-expanded", "false")
    outer.click()
    expect(inner).to_have_attribute("aria-expanded", "false")
    expect(leaf).to_have_count(0)


def test_a_group_is_fetched_when_it_is_opened_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
    browser: Browser,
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
    _child_cards_step_in_by_depth(page)

    # Loaded again, so every group is unfetched.
    page.reload()
    page.evaluate("window.stillTheSamePage = true")
    _a_server_error_is_retried(page)
    _a_refusal_is_retried_in_the_cards(page)
    _a_missing_group_is_fetched_again_on_reopening(page)
    _a_whole_page_adds_no_row(page)
    _a_group_closed_while_it_loads_stays_closed(page)
    _an_answer_after_a_swap_adds_no_row(page)
    _open_groups_are_kept_over_a_swap(page, live_server.url, stub)
    for tab in ("onopen", "leadingonopen"):
        _status_rows_line_up_with_child_rows(page, live_server.url, stub, tab)
    _a_browser_without_javascript_loads_every_row(browser, live_server, stub)


def test_only_the_groups_opened_last_stay_open_past_the_header_limit_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    stub = make_stub()
    sign_in_as_staff(page, live_server)
    page.set_viewport_size(QA_VIEWPORTS[2])
    page.goto(
        f"{live_server.url}{_FRAMEWORK_PATH}/stubs/{stub.pk}/__tabs/manygroups"
        "?manygroups-all=1"
    )
    table = page.locator("#manygroups-table table")
    opened = table.locator("button[data-row][aria-expanded='true']")
    expect(opened).to_have_count(205)
    replaced = page.locator("#manygroups-table").element_handle()

    with page.expect_request(lambda request: "manygroups" in request.url) as refresh:
        page.evaluate("htmx.trigger(document.body, 'stubOnOpenChanged')")
    page.wait_for_function("element => !element.isConnected", arg=replaced)

    header = refresh.value.all_headers()["x-panel-open-groups"]
    assert len(header) < 4096
    # Loaded together, the groups count as opened in the order they are shown.
    expect(opened).to_have_count(200)
    for number, state in ((0, "false"), (4, "false"), (5, "true"), (204, "true")):
        toggle = table.get_by_role("button", name=f"many-{number:03}", exact=True)
        expect(toggle).to_have_attribute("aria-expanded", state)
