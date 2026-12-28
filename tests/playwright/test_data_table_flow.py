"""Browser flow for the stub data table: sorting, paging, search, selection,
bulk actions, tabs and the phone layout.

The stub list view has no authentication, so the flow needs no login.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import (
    Browser,
    Locator,
    Page,
    Request,
    Route,
    ViewportSize,
    expect,
)
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from django.contrib.sites.models import Site

from tests.helpers import make_stub, make_stub_entry
from tests.playwright.assertions import assert_is_error_callout, expect_no_nested_panel
from tests.playwright.helpers import (
    QA_VIEWPORTS,
    HeldRoutes,
    assert_no_horizontal_overflow,
)
from tests.stub_models import StubModel
from tests.stub_panels import (
    StubArchiveBulkAction,
    StubBulkAction,
    StubDataTable,
    StubExportBulkAction,
    StubListConfig,
    StubRecordedBulkAction,
)

pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]

_FRAMEWORK_PATH = "/test-panel/framework"
_LIST_PATH = f"{_FRAMEWORK_PATH}/stubs/"
PAGE_SIZE = StubDataTable.get_page_size()
# Below Tailwind's `md` breakpoint the table is replaced by a card list.
_PHONE_MAX_WIDTH = 768
_PHONE_VIEWPORT: ViewportSize = {"width": 390, "height": 844}


def _expect_swap_settled(page: Page) -> None:
    """htmx attaches triggers to swapped-in content only once it settles."""
    expect(page.locator(".htmx-added")).to_have_count(0)


def _is_history_load(request: Request) -> bool:
    """The page load of Back or Forward."""
    return "hx-history-restore-request" in request.headers


def _page_link(page: Page, number: int) -> Locator:
    """The pagination link for page ``number`` (exact: row links also hold digits)."""
    return page.get_by_role("link", name=str(number), exact=True).first


@contextmanager
def _no_js_page(
    browser: Browser, viewport: ViewportSize | None = None
) -> Iterator[Page]:
    """A page in a fresh browser context with JavaScript disabled."""
    context = browser.new_context(java_script_enabled=False, viewport=viewport)
    try:
        yield context.new_page()
    finally:
        context.close()


def _check_phone_filter_sheet_disclosure(page: Page, list_url: str) -> None:
    """With JavaScript off below md the filter sheet stays closed behind Filter.

    It used to render open in flow under the search box, pushing the rows
    down. Closed on load, the rows follow the toolbar; Filter opens the form
    in flow above them and Show results filters by a plain GET.
    """
    page.set_viewport_size({"width": 375, "height": 812})
    page.goto(list_url)
    sheet = page.locator("#stubs-sheet")
    filter_summary = page.locator("details > summary").filter(
        has_text=re.compile(r"^\s*Filter\s*$")
    )

    expect(sheet, "filter sheet open on load with JavaScript off").to_be_hidden()
    filter_button = page.get_by_role(
        "button", name="Filter", exact=True, include_hidden=True
    )
    expect(filter_button).to_have_count(1)
    expect(filter_button, "inert Filter button shown").to_be_hidden()
    expect(filter_summary, "Filter disclosure missing").to_be_visible()
    expect(
        filter_summary.locator("svg[data-icon=dropdown]"),
        "Filter disclosure shows no chevron",
    ).to_be_visible()
    closed_row_box = page.get_by_role("link", name="row-00", exact=True).bounding_box()
    assert closed_row_box is not None

    filter_summary.click()
    expect(sheet, "Filter did not open the form").to_be_visible()
    expect(sheet.get_by_role("button", name="Show results")).to_be_visible()
    open_row_box = page.get_by_role("link", name="row-00", exact=True).bounding_box()
    assert open_row_box is not None
    assert open_row_box["y"] > closed_row_box["y"] + 100, (
        "the open sheet is not in flow above the rows"
    )
    sheet.get_by_text("Beta", exact=True).click()
    sheet.get_by_role("button", name="Show results").click()
    expect(page.get_by_role("link", name="zz-beta", exact=True)).to_be_visible()
    expect(page.get_by_role("link", name="row-00", exact=True)).to_have_count(0)


def _check_navigation_menu_disclosure(
    page: Page, list_url: str, viewport: ViewportSize
) -> None:
    """With JavaScript off below lg the navigation sits behind a Menu disclosure.

    It used to render open in flow above the page content. Closed on load, it
    leaves the content first, lines up with the page header's left edge, is a
    tap target at least 44px tall, and opens and closes with the keyboard. It
    ends in a dropdown chevron that flips while the disclosure is open; the
    summary used to show bare text because its flex display dropped the marker.
    """
    width = viewport["width"]
    page.set_viewport_size(viewport)
    page.goto(list_url)
    navigation = page.locator("dialog[data-shell-navigation]")
    menu = page.get_by_text("Menu", exact=True)

    expect(menu, f"Menu disclosure missing at {width}px").to_be_visible()
    expect(navigation, f"navigation open on load at {width}px").to_be_hidden()
    heading_box = page.locator("#main-content h1").bounding_box()
    assert heading_box is not None
    assert heading_box["y"] < 200, f"content pushed down at {width}px"

    summary_box = page.locator("summary", has_text="Menu").bounding_box()
    assert summary_box is not None
    assert summary_box["height"] >= 44, f"Menu tap target under 44px at {width}px"
    summary_left = page.locator("summary", has_text="Menu").evaluate(
        "el => el.getBoundingClientRect().left"
        " + parseFloat(getComputedStyle(el).paddingLeft)"
    )
    assert abs(summary_left - heading_box["x"]) <= 2, (
        f"Menu starts at {summary_left}px but the page header at "
        f"{heading_box['x']}px at {width}px"
    )

    chevron = page.locator("summary", has_text="Menu").locator(
        "svg[data-icon=dropdown]"
    )
    expect(chevron, f"Menu chevron missing at {width}px").to_be_visible()
    marker = page.locator("summary", has_text="Menu").evaluate(
        "el => getComputedStyle(el).display"
    )
    assert marker == "flex", f"Menu summary shows a browser marker at {width}px"
    closed_transform = chevron.evaluate("el => getComputedStyle(el).rotate")

    menu.focus()
    page.keyboard.press("Enter")
    expect(navigation, f"Menu did not open at {width}px").to_be_visible()
    page.wait_for_timeout(400)
    open_transform = chevron.evaluate("el => getComputedStyle(el).rotate")
    assert open_transform != closed_transform, (
        f"Menu chevron did not flip while open at {width}px"
    )
    page.keyboard.press("Enter")
    expect(navigation, f"Menu did not close at {width}px").to_be_hidden()


def _check_bar_takes_toolbar_place(page: Page, list_url: str) -> None:
    """The selection bar replaces the toolbar in its row without moving the
    table; Clear brings the toolbar back. Below lg it does the same."""
    table = page.locator("#stubs-table")
    bar = page.locator("[data-total-count]")
    search = table.get_by_role("searchbox")
    row_checkboxes = table.locator("tbody input[name='keys']")
    top_of_table = "el => el.querySelector('table').getBoundingClientRect().top"

    page.set_viewport_size(QA_VIEWPORTS[2])
    page.goto(list_url)
    expect(bar, "selection bar shown with nothing selected").to_be_hidden()
    expect(search, "toolbar search hidden with nothing selected").to_be_visible()
    top_before = table.evaluate(top_of_table)

    # The toolbar and the bar swap in one frame: sampled frame by frame, a
    # swap a frame apart leaves the table a row higher or lower for that frame.
    assert _tops_after_click(row_checkboxes.first) == [top_before] * 6, (
        "table moved when the bar replaced the toolbar"
    )
    expect(bar, "bar hidden after selecting a row").to_be_visible()
    expect(search, "toolbar still shown beside the bar").to_be_hidden()

    assert (
        _tops_after_click(bar.get_by_role("button", name="Clear", exact=True))
        == [top_before] * 6
    ), "table moved when the toolbar replaced the bar"
    expect(bar, "bar still shown after Clear").to_be_hidden()
    expect(search, "toolbar hidden after Clear").to_be_visible()
    expect(table.locator("tbody input[name='keys']:checked")).to_have_count(0)
    assert table.evaluate(top_of_table) == top_before, "table top changed after Clear"

    page.set_viewport_size(QA_VIEWPORTS[1])
    page.goto(list_url)
    page.locator("#stubs-table input[data-key]:visible").first.check()
    expect(bar, "bar hidden at 768px with a row selected").to_be_visible()
    expect(search, "toolbar shown beside the bar at 768px").to_be_hidden()


def _check_bar_folds_promoted_actions_at_tablet_width(
    page: Page, list_url: str
) -> None:
    """Between md and lg the bar is one row as tall as the toolbar, because
    the promoted actions sit in the More menu instead of beside it. It used to
    wrap to a second row. On a desktop they are text buttons, and on a phone
    every action is still a button on its own line."""
    table = page.locator("#stubs-table")
    bar = page.locator("[data-total-count]")
    search = table.get_by_role("searchbox")
    promoted = bar.locator("fieldset > button[formaction]")
    more = page.get_by_role("button", name="More actions")
    toolbar_height = """el => {
        let row = el;
        while (row.parentElement && !row.parentElement.contains(
            document.querySelector('#stubs-table table'))) row = row.parentElement;
        return row.getBoundingClientRect().height;
    }"""

    page.set_viewport_size(QA_VIEWPORTS[1])
    page.goto(list_url)
    expected = search.evaluate(toolbar_height)
    table.locator("tbody input[data-key]:visible").first.check()
    expect(bar).to_be_visible()
    bar_box = bar.bounding_box()
    assert bar_box is not None
    assert abs(bar_box["height"] - expected) <= 1, (
        f"bar is {bar_box['height']}px tall at 768px, the toolbar {expected}px"
    )
    assert promoted.count() == 4
    for index in range(4):
        expect(promoted.nth(index), "promoted action shown at 768px").to_be_hidden()
    more.click()
    menu = page.get_by_role("menu", name="More actions")
    expect(menu.get_by_role("menuitem").first).to_be_visible()
    assert menu.get_by_role("menuitem").all_inner_texts()[:4] == [
        text.strip() for text in promoted.all_inner_texts()
    ]
    expect(menu.get_by_role("menuitem").last).to_have_text(re.compile("Discard"))

    page.set_viewport_size(QA_VIEWPORTS[2])
    page.goto(list_url)
    table.locator("tbody input[data-key]:visible").first.check()
    for index in range(4):
        expect(promoted.nth(index), "promoted action hidden at 1920px").to_be_visible()
    more.click()
    expect(
        page.get_by_role("menu", name="More actions").get_by_role("menuitem")
    ).to_have_count(1)

    page.set_viewport_size(QA_VIEWPORTS[0])
    page.goto(list_url)
    table.locator("ul li input[data-key]").first.check()
    expect(more).to_be_hidden()
    phone_actions = bar.locator("fieldset button:visible")
    expect(phone_actions, "a phone lists every action, once").to_have_count(5)
    boxes = [b.bounding_box() for b in phone_actions.all()]
    tops = [round(box["y"]) for box in boxes if box]
    assert tops == sorted(set(tops)), "two phone bulk actions share a line"


def _check_four_actions_need_no_menu_on_a_desktop(
    page: Page, list_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Four non-destructive actions are all buttons on a desktop, so there is
    no More actions menu to open. Between md and lg the menu holds them."""
    bar = page.locator("[data-total-count]")
    more = page.get_by_role("button", name="More actions")
    actions = [
        StubBulkAction(),
        StubArchiveBulkAction(),
        StubExportBulkAction(),
        StubRecordedBulkAction(),
    ]
    with monkeypatch.context() as patched:
        patched.setattr(
            StubListConfig,
            "get_bulk_actions",
            classmethod(lambda cls, request: actions),
        )
        page.set_viewport_size(QA_VIEWPORTS[2])
        page.goto(list_url)
        page.locator("#stubs-table input[data-key]:visible").first.check()
        expect(bar.locator("fieldset button:visible")).to_have_count(4)
        expect(more, "a menu with nothing of its own at 1920px").to_be_hidden()

        page.set_viewport_size(QA_VIEWPORTS[1])
        page.goto(list_url)
        page.locator("#stubs-table input[data-key]:visible").first.check()
        expect(more, "no menu for the hidden buttons at 768px").to_be_visible()


def _check_clearing_bar_returns_focus(page: Page, list_url: str) -> None:
    """Emptying the selection hides the bar that held focus, so focus goes to
    the page checkbox on screen: the header's on desktop, the card list's on
    a phone."""
    table = page.locator("#stubs-table")
    bar = page.locator("[data-total-count]")
    clear = bar.get_by_role("button", name="Clear", exact=True)
    select_all = bar.get_by_role("button", name=re.compile(r"^(Select|Deselect) all"))

    page.set_viewport_size(QA_VIEWPORTS[2])
    page.goto(list_url)
    header_checkbox = table.locator("thead").get_by_label("Select all on this page")
    table.locator("tbody input[name='keys']").first.check()
    clear.click()
    expect(header_checkbox, "header checkbox unfocused after Clear").to_be_focused()

    table.locator("tbody input[name='keys']").first.check()
    # A partial selection leaves the bar checkbox unchecked and indeterminate,
    # so it is ticked to cover the page before it is unticked.
    bar_checkbox = bar.get_by_label("Select page")
    bar_checkbox.check()
    bar_checkbox.uncheck()
    expect(
        header_checkbox, "header checkbox unfocused after unticking the page"
    ).to_be_focused()

    page.set_viewport_size(QA_VIEWPORTS[0])
    page.goto(list_url)
    card_checkbox = table.locator("[data-card-select-all]").get_by_label(
        "Select all on this page"
    )
    cards = table.locator("ul li input[data-key]")
    cards.first.check()
    clear.click()
    expect(card_checkbox, "card checkbox unfocused after Clear").to_be_focused()

    cards.first.check()
    select_all.click()
    select_all.click()
    expect(select_all).to_be_hidden()
    expect(card_checkbox, "card checkbox unfocused after Deselect all").to_be_focused()


_IS_TOPMOST = """el => {
    const box = el.getBoundingClientRect();
    return document.elementFromPoint(
        box.x + box.width / 2, box.y + box.height / 2) === el;
}"""


def _tops_after_click(control: Locator) -> list[float]:
    """Click a control inside the table region and read the table's top
    over the next six frames."""
    tops: list[float] = control.evaluate(
        """async control => {
            const table = control.closest('[data-table-region]').querySelector('table');
            const frame = () => new Promise(resolve => requestAnimationFrame(resolve));
            control.click();
            const tops = [];
            for (let i = 0; i < 6; i++) {
                await frame();
                tops.push(table.getBoundingClientRect().top);
            }
            return tops;
        }"""
    )
    return tops


def _check_row_dialog_without_javascript(
    page: Page, live_server: pytest_django.live_server_helper.LiveServer
) -> None:
    """A row's form dialog over a filtered, sorted table on its second page.

    The dialog opens from a row link, Cancel returns to the exact page it
    opened from, an invalid submit shows its error in the open dialog over the
    same table, and a valid one lands back on that page with its flash. Status
    codes, redirect targets and the 422 page are in the pytest tests.
    """
    start_url = (
        f"{live_server.url}{_FRAMEWORK_PATH}/rename-stubs"
        "?rename_stubs-kind=a&rename_stubs-sort=-name&rename_stubs-page=2"
    )
    page.set_viewport_size({"width": 1280, "height": 1400})
    page.goto(start_url)
    modal = page.locator("#app-modal")
    expect(page.get_by_role("link", name="Rename row-02")).to_be_visible()
    expect(modal).to_be_hidden()

    page.get_by_role("link", name="Rename row-01").click()
    expect(modal).to_be_visible()
    expect(modal.get_by_role("heading", name="Rename stub")).to_be_visible()
    modal.get_by_role("link", name="Cancel").click()
    expect(page).to_have_url(start_url)
    expect(modal).to_be_hidden()

    page.get_by_role("link", name="Rename row-01").click()
    modal.get_by_label("Name").fill("row-02")
    modal.get_by_role("button", name="Save").click()
    expect(modal).to_be_visible()
    expect(modal.get_by_text("Another stub has this name.")).to_be_visible()
    expect(
        page.get_by_role("link", name="Rename row-02"),
        "the table behind the dialog keeps its filter, sort and page",
    ).to_be_attached()
    expect(page.get_by_text("row-other")).to_have_count(0)

    modal.get_by_label("Name").fill("row-005")
    modal.get_by_role("button", name="Save").click()
    expect(page).to_have_url(start_url)
    expect(modal).to_be_hidden()
    expect(page.get_by_text("Renamed to row-005.")).to_be_visible()
    expect(page.get_by_role("link", name="Rename row-005")).to_be_visible()

    page.get_by_role("link", name="Rename row-005").click()
    for viewport in QA_VIEWPORTS:
        page.set_viewport_size(viewport)
        try:
            assert_no_horizontal_overflow(page)
        except PlaywrightTimeoutError as error:
            width = viewport["width"]
            raise AssertionError(
                f"the open dialog overflows horizontally at {width}px"
            ) from error


def test_data_table_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The stub data table from sort to layout.

    Proves sorting, paging, search, the search box after Back and Forward,
    two tables on one page, the header checkbox, the bulk-action modal, tab
    history, the phone navigation toggle and, at each viewport: no overflow,
    the filter sheet, phone cards and touch targets, the sticky selection bar,
    the bulk-action fieldset drawing no box, the More actions menu staying on
    screen, the bar taking the toolbar's place without moving the table, focus
    returning to the page checkbox after Clear, the list's refresh host taking
    no space, and four non-destructive actions needing no More actions menu on
    a desktop.
    """
    stubs = [make_stub(name=f"row-{i:02d}") for i in range(PAGE_SIZE + 5)]
    list_url = f"{live_server.url}{_LIST_PATH}"
    page.set_viewport_size(QA_VIEWPORTS[2])

    # Sorting and paging a panel on an instance page never nests panel frames.
    page.goto(f"{live_server.url}{_FRAMEWORK_PATH}/stubs/{stubs[0].pk}/")
    expect_no_nested_panel(page)
    # Each click waits for its pushed URL so the next one hits the swapped link.
    # Name is the table's default sort, so the first click flips to descending.
    for sort_param in ("-name", "name", "-name"):
        page.get_by_role("link", name="Name").click()
        expect(page).to_have_url(re.compile(rf"stub-sort={sort_param}$"))
        expect_no_nested_panel(page)
    _page_link(page, 2).click()
    expect(page).to_have_url(re.compile(r"stub-page=2"))
    expect_no_nested_panel(page)

    # An event refresh keeps the table's sort and page, leaves the address bar
    # alone and adds no history entry.
    sorted_page_url = page.url
    history_length = page.evaluate("history.length")
    page.evaluate(
        """() => new Promise((resolve) => {
            document.body.addEventListener("htmx:afterSettle", (event) => {
                if (event.detail.pathInfo.requestPath.endsWith("/__tabs/default")) {
                    resolve();
                }
            });
            document.body.dispatchEvent(new CustomEvent("itemChanged"));
        })"""
    )
    expect(page).to_have_url(sorted_page_url)
    assert page.evaluate("history.length") == history_length
    rows = page.locator("[data-panel] tbody tr")
    expect(rows).to_have_count(5)
    expect(rows.first).to_contain_text("row-04")
    expect_no_nested_panel(page)
    _page_link(page, 1).click()
    expect(page).not_to_have_url(re.compile(r"stub-page=2"))
    expect_no_nested_panel(page)

    # Sorting the list swaps without nesting, moves focus to the table anchor
    # and leaves the filter and sort sheet closed.
    page.goto(list_url)
    expect(page.locator("[data-panel]")).to_have_count(1)
    expect_no_nested_panel(page, name="")
    refresh_host = page.locator('[x-data="eventRefresh"]')
    expect(refresh_host).to_have_count(1)
    assert refresh_host.bounding_box() is None, "the refresh host takes up space"
    sheet = page.locator("#stubs-sheet")
    expect(sheet).to_have_count(1)
    expect(sheet).not_to_have_attribute("open", re.compile(".*"))

    page.get_by_role("link", name="Name").click()
    expect(page).to_have_url(re.compile(r"stubs-sort=-name"))
    expect(page.locator("#stubs-table [data-table-anchor]")).to_be_focused()
    expect(page.locator("#stubs-search input[name='stubs-sort']")).to_have_count(1)
    expect(page.locator("[data-panel]")).to_have_count(1)
    expect_no_nested_panel(page, name="")
    expect(sheet).not_to_have_attribute("open", re.compile(".*"))

    # Paging keeps the sort param and does not nest frames.
    page2_link = _page_link(page, 2)
    expect(page2_link).to_have_attribute("href", re.compile(r"stubs-sort=-name"))
    expect(page2_link).to_have_attribute("href", re.compile(r"stubs-page=2"))
    # Paging from the foot of the table used to leave the window where it was,
    # below the new rows. The spare height stops the shorter last page from
    # bringing the table's top into view by shortening the document.
    page.set_viewport_size({"width": QA_VIEWPORTS[2]["width"], "height": 400})
    page.evaluate("document.body.style.paddingBottom = '2000px'")
    anchor = page.locator("#stubs-table [data-table-anchor]")
    page2_link.scroll_into_view_if_needed()
    expect(anchor).not_to_be_in_viewport()
    page2_link.click()
    expect(page).to_have_url(re.compile(r"stubs-page=2"))
    expect(page).to_have_url(re.compile(r"stubs-sort=-name"))
    expect(anchor).to_be_in_viewport()
    expect_no_nested_panel(page, name="")
    page.evaluate("document.body.style.paddingBottom = ''")
    page.set_viewport_size(QA_VIEWPORTS[2])

    # Back restores the sorted, unpaged table in the URL and the rows.
    page.go_back()
    expect(page).to_have_url(re.compile(r"stubs-sort=-name"))
    expect(page).not_to_have_url(re.compile(r"stubs-page"))
    rows = page.locator("#stubs-table tbody tr")
    expect(rows.first).to_contain_text(f"row-{PAGE_SIZE + 4:02d}")

    # Search narrows the table while a sort is active.
    search = page.locator("#stubs-q")
    search.fill("row-01")
    expect(rows).to_have_count(1)
    expect(rows.first).to_contain_text("row-01")
    _expect_swap_settled(page)

    # Back and Forward leave the box holding the search in the address, not the
    # text it held when the reader left.
    page.go_back()
    expect(page).not_to_have_url(re.compile(r"stubs-q"))
    expect(rows).to_have_count(PAGE_SIZE)
    expect(search, "back").to_have_value("")
    _expect_swap_settled(page)
    page.go_forward()
    expect(rows).to_have_count(1)
    expect(search, "forward").to_have_value("row-01")
    _expect_swap_settled(page)

    # A search still waiting to be sent at Back is not sent, even when its delay
    # runs out while the earlier page is loading.
    searches: list[Request] = []

    def record_search(request: Request) -> None:
        if request.headers.get("hx-trigger") == "stubs-search":
            searches.append(request)

    page.on("request", record_search)
    page.evaluate(
        """() => document.addEventListener(
            "panel-navigation-dropped", () => { window.searchDropped = true; }
        )"""
    )
    search.press_sequentially("x")
    loads = HeldRoutes(page, "**/*", only=_is_history_load)
    page.go_back()
    loads.wait_for_count(1)
    page.wait_for_function("window.searchDropped")
    loads.release_all_and_stop_holding()
    expect(rows).to_have_count(PAGE_SIZE)
    _expect_swap_settled(page)
    expect(search, "back with a search unsent").to_have_value("")
    expect(page).not_to_have_url(re.compile(r"stubs-q"))
    assert searches == []
    page.remove_listener("request", record_search)

    # Typing the text the box held before Back searches for it again.
    search.fill("row-01")
    expect(page).to_have_url(re.compile(r"stubs-q=row-01"))
    expect(rows).to_have_count(1)
    _expect_swap_settled(page)

    # A reader who pauses mid-search and carries on typing keeps focus and
    # every character.
    search.fill("")
    expect(rows).to_have_count(PAGE_SIZE)
    _expect_swap_settled(page)
    search.click()
    search.press_sequentially("row-0")
    expect(page).to_have_url(re.compile(r"stubs-q=row-0"))
    _expect_swap_settled(page)
    page.keyboard.type("1")
    expect(search).to_have_value("row-01")
    expect(search).to_be_focused()
    expect(rows).to_have_count(1)
    expect(rows.first).to_contain_text("row-01")

    # Paging one of two tables keeps the other's page in the URL and across a
    # reload; the first page click on a nested table pushes the tab's own URL.
    pair_url = f"{live_server.url}{_FRAMEWORK_PATH}/stubs/{stubs[0].pk}/__tabs/pair"
    page.goto(pair_url)
    page.locator("#a-table").get_by_role("link", name="2", exact=True).first.click()
    expect(page).to_have_url(re.compile(r"__tabs/pair\?a-page=2$"))
    expect(page).not_to_have_url(re.compile(r"__panels"))

    page.goto(pair_url)
    page.locator("#b-table").get_by_role("link", name="2", exact=True).click()
    expect(page).to_have_url(re.compile(r"b-page=2"))
    page.locator("#a-table").get_by_role("link", name="2", exact=True).click()
    expect(page).to_have_url(re.compile(r"a-page=2"))
    expect(page).to_have_url(re.compile(r"b-page=2"))
    page.reload()
    expect(page.locator("#a-table")).to_contain_text(f"row-{PAGE_SIZE:02d}")
    expect(page.locator("#b-table")).to_contain_text(f"row-{PAGE_SIZE:02d}")

    # The header checkbox is checked, indeterminate or clear to match the rows.
    page.goto(list_url)
    # The mobile card list has its own "select all" control with the same
    # label, so the header checkbox is scoped to the desktop table.
    header_checkbox = page.locator("#stubs-table thead").get_by_label(
        "Select all on this page"
    )
    row_checkboxes = page.locator("#stubs-table tbody input[name='keys']")
    expect(row_checkboxes).to_have_count(PAGE_SIZE)
    row_checkboxes.first.check()
    expect(header_checkbox).to_be_checked(indeterminate=True)
    for i in range(1, PAGE_SIZE):
        row_checkboxes.nth(i).check()
    expect(header_checkbox).to_be_checked()
    row_checkboxes.first.uncheck()
    header_checkbox.check()
    for i in range(PAGE_SIZE):
        expect(row_checkboxes.nth(i)).to_be_checked()

    # Sorting clears the selection.
    expect(
        page.locator("[data-total-count]").get_by_text(f"{PAGE_SIZE} selected")
    ).to_be_visible()
    page.get_by_role("link", name="Name").click()
    expect(page.locator("#stubs-table").get_by_role("status")).to_have_text("")
    expect(page.locator("#stubs-table").get_by_role("searchbox")).to_be_visible()
    expect(page.locator("#stubs-table tbody input[name='keys']:checked")).to_have_count(
        0
    )

    # A bulk action confirms in the shared modal; Cancel acts on nothing.
    page.goto(list_url)
    modal = page.locator("#app-modal")
    row_checkboxes.nth(0).check()
    row_checkboxes.nth(1).check()
    page.get_by_role("button", name="Mark processed").click()
    expect(modal).to_be_visible()
    expect(modal.locator("#app-modal-body")).to_contain_text(re.compile(r"\b2\b"))
    modal.get_by_role("button", name="Cancel").click()
    expect(modal).to_be_hidden()
    assert not StubModel.objects.filter(is_active=False).exists()

    # While the confirm is in flight the dialog cannot be dismissed; a 422
    # unlocks it and shows the error.
    page.get_by_role("button", name="Mark processed").click()
    expect(modal).to_be_visible()
    held: list[Route] = []
    page.route("**/__actions/**", lambda route: held.append(route))
    modal.get_by_role("button", name="Mark processed").click()
    expect(modal.locator("#bulk-run-status")).not_to_be_empty()
    expect(modal.get_by_role("button", name="Cancel")).to_be_disabled()
    expect(modal.get_by_role("button", name="Close", exact=True).first).to_be_disabled()
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    expect(modal).to_be_visible()
    # Releasing the held request with a wrong expected count makes the server
    # answer 422 with the whole confirmation again.
    stale_post = re.sub(
        r"expected_count=\d+", "expected_count=99", held[0].request.post_data or ""
    )
    held[0].continue_(post_data=stale_post)
    refusal = modal.locator("#app-modal-body [data-tone=warning]")
    expect(refusal).to_have_count(1)
    expect(refusal).to_be_visible()
    expect(refusal).not_to_be_empty()
    expect(modal.get_by_role("button", name="Close", exact=True).first).to_be_enabled()
    page.unroute("**/__actions/**")
    page.keyboard.press("Escape")
    expect(modal).to_be_hidden()

    # A server error on the confirm unlocks the dialog and says so in it.
    page.get_by_role("button", name="Mark processed").click()
    expect(modal).to_be_visible()
    held.clear()
    page.route("**/__actions/**", lambda route: held.append(route))
    modal.get_by_role("button", name="Mark processed").click()
    expect(modal.get_by_role("button", name="Cancel")).to_be_disabled()
    expect(modal.locator("#bulk-run-status")).not_to_be_empty()
    held[0].fulfill(status=500, body="server error")
    page.unroute("**/__actions/**")
    expect(modal.get_by_role("alert")).to_be_visible()
    expect(modal.get_by_role("alert")).not_to_be_empty()
    assert_is_error_callout(modal.get_by_role("alert"))
    # The message sits outside the footer's button row: Cancel and the confirm
    # button share a row and the confirm button stays at the footer's right edge.
    cancel_box = modal.get_by_role("button", name="Cancel").bounding_box()
    confirm_box = modal.get_by_role("button", name="Mark processed").bounding_box()
    footer_box = (
        modal.locator("[data-modal-footer]").filter(has_text="Cancel").bounding_box()
    )
    assert cancel_box
    assert confirm_box
    assert footer_box
    assert (
        abs(
            (cancel_box["y"] + cancel_box["height"] / 2)
            - (confirm_box["y"] + confirm_box["height"] / 2)
        )
        <= 3
    )
    assert (
        abs(
            (confirm_box["x"] + confirm_box["width"])
            - (footer_box["x"] + footer_box["width"] - 24)
        )
        <= 3
    )
    expect(modal.get_by_role("button", name="Cancel")).to_be_enabled()
    expect(modal.get_by_role("button", name="Close", exact=True).first).to_be_enabled()
    # Running it again clears the last failure's message while it runs.
    held.clear()
    page.route("**/__actions/**", lambda route: held.append(route))
    modal.get_by_role("button", name="Mark processed").click()
    expect(modal.get_by_role("button", name="Cancel")).to_be_disabled()
    expect(modal.get_by_role("alert")).to_have_count(0)
    held[0].fulfill(status=500, body="server error")
    page.unroute("**/__actions/**")
    expect(modal.get_by_role("alert")).to_be_visible()
    page.keyboard.press("Escape")
    expect(modal).to_be_hidden()

    page.get_by_role("button", name="Mark processed").click()
    expect(modal).to_be_visible()
    modal.get_by_role("button", name="Mark processed").click()
    expect(modal.locator("#bulk-result-headline")).to_contain_text(re.compile(r"\b2\b"))
    expect(modal.locator("#bulk-result-headline")).to_be_visible()
    modal.get_by_role("button", name="Close", exact=True).first.click()
    expect(modal).to_be_hidden()
    active_by_name = dict(StubModel.objects.values_list("name", "is_active"))
    assert active_by_name["row-00"] is False
    assert active_by_name["row-01"] is False
    assert active_by_name["row-02"] is True

    # Switching tab, then Back and Forward, keeps the URL and the tab together.
    instance_url = f"{live_server.url}{_FRAMEWORK_PATH}/stubs/{stubs[5].pk}"
    page.goto(instance_url)
    expect(page.locator("[data-panel='default']")).to_have_count(1)
    history_length = page.evaluate("history.length")

    details_link = page.get_by_role("link", name="Details", exact=True)
    details_link.click()
    expect(page).to_have_url(re.compile(r"/__tabs/details$"))
    expect(page.locator("[data-panel='details']")).to_have_count(1)
    expect(page.locator("[data-panel='default']")).to_have_count(0)
    expect_no_nested_panel(page, name="details")
    expect(details_link).to_have_attribute("aria-current", "page")
    assert page.evaluate("history.length") == history_length + 1
    assert (
        page.evaluate(
            "document.activeElement && document.activeElement.textContent.trim()"
        )
        == "Details"
    )

    page.go_back()
    expect(page).to_have_url(re.compile(rf"/stubs/{stubs[5].pk}$"))
    expect(page.locator("[data-panel='default']")).to_have_count(1)
    expect(page.locator("[data-panel='details']")).to_have_count(0)

    page.go_forward()
    expect(page).to_have_url(re.compile(r"/__tabs/details$"))
    expect(page.locator("[data-panel='details']")).to_have_count(1)
    expect(page.locator("[data-panel='default']")).to_have_count(0)

    # On a phone the navigation toggle shares the heading's row, and keeps
    # working after an htmx navigation replaces it.
    page.set_viewport_size(QA_VIEWPORTS[0])
    page.goto(list_url)
    expect(
        page.get_by_text("Menu", exact=True),
        "the no-script Menu disclosure shows with JavaScript on",
    ).to_be_hidden()
    toggle = page.get_by_role("button", name="Open navigation panel")
    expect(toggle).to_have_count(1)
    toggle_box = toggle.bounding_box()
    heading_box = page.locator("#main-content h1").bounding_box()
    assert toggle_box is not None
    assert heading_box is not None
    assert toggle_box["y"] < heading_box["y"] + heading_box["height"]
    assert heading_box["y"] < toggle_box["y"] + toggle_box["height"]
    page.locator(f"#main-content a[href$='/stubs/{stubs[3].pk}']:visible").first.click()
    expect(page.locator("#instance-title")).to_have_text("row-03")
    page.get_by_role("button", name="Open navigation panel").click()
    navigation = page.locator("dialog[aria-label='Navigation']")
    expect(navigation).to_be_visible()
    page.keyboard.press("Escape")
    expect(navigation).to_be_hidden()

    # On a desktop the sidebar is docked and the filter sheet stays closed.
    page.set_viewport_size(QA_VIEWPORTS[2])
    page.goto(list_url)
    expect(page.locator("dialog[aria-label='Navigation']")).to_be_visible()
    expect(page.locator("#stubs-sheet")).not_to_have_attribute("open", re.compile(".*"))

    # Layout at each viewport.
    for viewport in QA_VIEWPORTS:
        width = viewport["width"]
        page.set_viewport_size(viewport)
        page.goto(list_url)
        assert_no_horizontal_overflow(page)
        is_phone = viewport["width"] < _PHONE_MAX_WIDTH
        sheet = page.locator("#stubs-sheet")
        expect(sheet).not_to_have_attribute("open", re.compile(".*"))

        # A table swap leaves the closed sheet hidden: the no-JavaScript
        # override once leaked into the page through the swapped fragment.
        page.locator("#stubs-q").fill("row")
        expect(page).to_have_url(re.compile(r"stubs-q=row"))
        _expect_swap_settled(page)
        expect(sheet).to_be_hidden()
        expect(sheet).not_to_have_attribute("open", re.compile(".*"))

        if is_phone:
            expect(page.locator("#stubs-table table")).to_be_hidden()
            expect(page.locator("#stubs-table ul li").first).to_be_visible()

            card_checkboxes = page.locator("#stubs-table ul li input[data-key]")
            expect(card_checkboxes).to_have_count(PAGE_SIZE)
            card_checkboxes.first.check()
            expect(
                page.locator("[data-total-count]").get_by_text("1 selected")
            ).to_be_visible()
            # The bar takes the toolbar's place; Clear brings the toolbar back.
            page.locator("[data-total-count]").get_by_role(
                "button", name="Clear", exact=True
            ).click()

            # The phone toolbar buttons and the pager keep their small look
            # and reach the 44px touch target through their ::after hit area.
            for control in (
                page.get_by_role("button", name="Filter"),
                page.get_by_role("button", name="Sort"),
                page.get_by_role("link", name="Next", exact=True),
            ):
                box = control.bounding_box()
                assert box is not None
                assert box["height"] < 40, f"{control} is {box['height']}px high"
                hit_height = control.evaluate(
                    "(el) => parseFloat(getComputedStyle(el, '::after').height)"
                )
                assert hit_height >= 44, f"{control} hit area is {hit_height}px"

            # "Sort" opens a menu of columns; choosing the sorted column again
            # flips its direction. "Filter" opens the sheet, whose inputs sit
            # behind their chip labels, so a tap lands on the label.
            page.get_by_role("button", name="Sort").click()
            page.get_by_role("menuitem", name="Name").click()
            expect(page).to_have_url(re.compile(r"stubs-sort=-name"))
            page.get_by_role("button", name="Filter").click()
            page.locator("label", has_text="Alpha").click()
            page.get_by_role("button", name="Show results").click()
            expect(page).to_have_url(re.compile(r"stubs-sort=-name"))
            expect(page).to_have_url(re.compile(r"stubs-kind=a"))
        else:
            expect(page.locator("#stubs-table table")).to_be_visible()
            header = page.locator("#stubs-table thead th").filter(
                has=page.get_by_role("link", name="Name")
            )
            link = header.get_by_role("link", name="Name")
            # A sortable header label is not drawn in the link colour.
            assert link.evaluate("el => getComputedStyle(el).color") == header.evaluate(
                "el => getComputedStyle(el).color"
            )
            # A squeezed label does not shrink the sort icon to a dot.
            link.evaluate("el => { el.style.width = '2rem'; }")
            icon_width = link.locator("svg").evaluate(
                "el => el.getBoundingClientRect().width"
            )
            assert icon_width == 16

        page.goto(list_url)
        checkboxes = page.locator("#stubs-table input[data-key]:visible")
        checkboxes.first.check()
        bar = page.locator("[data-total-count]")
        expect(bar, f"selection bar hidden at {width}px").to_be_visible()
        assert bar.evaluate("el => getComputedStyle(el).position") == "sticky", (
            f"bar not sticky at {width}px"
        )
        bar_bottom = bar.evaluate("el => el.getBoundingClientRect().bottom")
        first_top = checkboxes.first.evaluate("el => el.getBoundingClientRect().top")
        assert bar_bottom <= first_top, f"bar below the first row at {width}px"

        if is_phone:
            actions = bar.locator("fieldset")
            expect(actions).to_be_visible()
            box_styles = actions.evaluate(
                """el => {
                    const s = getComputedStyle(el);
                    return [s.borderTopWidth, s.paddingTop, s.paddingLeft, s.borderTopLeftRadius];
                }"""
            )
            assert box_styles == ["0px", "0px", "0px", "0px"], (
                f"bulk-action fieldset draws a box at {width}px"
            )

        page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        bar_box = bar.bounding_box()
        assert bar_box is not None
        assert 0 <= bar_box["y"] < viewport["height"] / 2, (
            f"bar scrolled out of view at {width}px"
        )
        assert page.get_by_role("link", name="Next", exact=True).evaluate(
            _IS_TOPMOST
        ), f"bar covers the pager at {width}px"

        page.evaluate("window.scrollTo(0, 0)")
        more = page.get_by_role("button", name="More actions")
        if width < 768:
            # A phone has no More menu: every action is a button on a line of
            # its own, all starting at the same left edge.
            expect(more).to_be_hidden()
            boxes = [
                button.bounding_box()
                for button in bar.locator("fieldset button:visible").all()
            ]
            assert len(boxes) > 4, "the overflow actions are missing on a phone"
            assert len({round(box["x"]) for box in boxes if box}) == 1, (
                "phone bulk actions do not share a left edge"
            )
            tops = [round(box["y"]) for box in boxes if box]
            assert tops == sorted(set(tops)), "two phone bulk actions share a line"
            continue
        chevron = more.locator("svg")
        expect(chevron).to_have_css("rotate", "none")
        more.click()
        expect(chevron, f"More actions chevron not turned up at {width}px").to_have_css(
            "rotate", "180deg"
        )
        last_item = (
            page.get_by_role("menu", name="More actions").get_by_role("menuitem").last
        )
        expect(last_item).to_be_visible()
        item_box = last_item.bounding_box()
        assert item_box is not None
        assert item_box["y"] >= 0, f"menu item above the viewport at {width}px"
        assert item_box["y"] + item_box["height"] <= viewport["height"], (
            f"menu item below the viewport at {width}px"
        )

    _check_bar_takes_toolbar_place(page, list_url)
    _check_bar_folds_promoted_actions_at_tablet_width(page, list_url)
    _check_clearing_bar_returns_focus(page, list_url)
    _check_four_actions_need_no_menu_on_a_desktop(page, list_url, monkeypatch)


def test_data_table_select_all_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    """Select all matching across pages, then on a single-page table.

    Proves the selection status, Select all and Deselect all, partial
    selection, a bulk run over every match, sort and Clear resetting the
    selection, no overflow at each viewport, and Select all staying in page
    mode when one page holds every row.
    """
    matching = 2 * PAGE_SIZE + 3
    for i in range(matching):
        make_stub(name=f"pick-{i:02d}")
    for i in range(4):
        make_stub(name=f"other-{i}")
    filtered_url = f"{live_server.url}{_LIST_PATH}?stubs-q=pick"
    page.set_viewport_size(QA_VIEWPORTS[2])
    page.goto(filtered_url)

    # The status region exists before anything is ticked.
    status = page.locator("#stubs-table").get_by_role("status")
    expect(status).to_have_count(1)
    row_checkboxes = page.locator("#stubs-table tbody input[name='keys']")
    expect(row_checkboxes).to_have_count(PAGE_SIZE)
    bar = page.locator("[data-total-count]")
    select_all = bar.get_by_role("button", name=re.compile(r"^(Select|Deselect) all"))
    header_checkbox = page.locator("#stubs-table thead").get_by_label(
        "Select all on this page"
    )
    bar_checkbox = bar.get_by_label("Select page")
    expect(select_all).to_be_hidden()

    # Ticking one row offers to select every match.
    row_checkboxes.first.check()
    expect(status).to_have_text("1 selected")
    expect(select_all).to_have_text(f"Select all {matching}")

    # Selecting every match flips the link and keeps both page checkboxes checked.
    select_all.click()
    expect(status).to_have_text(f"{matching} selected")
    expect(select_all).to_have_text("Deselect all")
    clears_notice = bar.locator("[x-show='allMatchingMode']")
    expect(clears_notice).to_have_count(1)
    expect(clears_notice).to_be_visible()
    expect(header_checkbox).to_be_checked()
    expect(bar_checkbox).to_be_checked()

    # Unticking one row leaves every other matching row selected.
    row_checkboxes.first.uncheck()
    expect(status).to_have_text(f"{matching - 1} selected")
    expect(select_all).to_have_text(f"Select all {matching}")
    expect(header_checkbox).to_be_checked(indeterminate=True)
    expect(bar_checkbox).to_be_checked(indeterminate=True)
    select_all.click()
    expect(row_checkboxes.first).to_be_checked()
    expect(status).to_have_text(f"{matching} selected")

    select_all.click()
    expect(status.get_by_text("selected")).to_be_hidden()
    row_checkboxes.first.check()
    row_checkboxes.nth(1).check()
    select_all.click()
    row_checkboxes.first.uncheck()
    expect(status).to_have_text(f"{matching - 1} selected")

    bar.get_by_role("button", name="Mark processed").click()
    modal = page.locator("#app-modal")
    changing = re.compile(rf"\b{matching - 1}\b")
    expect(modal.locator("#app-modal-body")).to_contain_text(changing)
    modal.get_by_role("button", name="Mark processed").click()
    expect(modal.locator("#bulk-result-headline")).to_contain_text(changing)
    expect(modal.locator("#bulk-result-headline")).to_be_visible()
    assert StubModel.objects.filter(is_active=False).count() == matching - 1
    assert StubModel.objects.get(name="pick-00").is_active
    assert not StubModel.objects.filter(
        name__startswith="other", is_active=False
    ).exists()

    # Sorting swaps the table and clears the selection.
    page.goto(filtered_url)
    header_checkbox.check()
    select_all.click()
    expect(status).to_have_text(f"{matching} selected")
    page.get_by_role("link", name="Name").click()
    expect(status.get_by_text("selected")).to_be_hidden()
    expect(page.locator("#stubs-table tbody input[name='keys']:checked")).to_have_count(
        0
    )

    # Clear after Select all hides the bar; the next selection starts in page mode.
    header_checkbox.check()
    select_all.click()
    bar.get_by_role("button", name="Clear", exact=True).click()
    expect(status.get_by_text("selected")).to_be_hidden()
    expect(page.locator("#stubs-table").get_by_role("searchbox")).to_be_visible()
    row_checkboxes.first.check()
    expect(status).to_have_text("1 selected")
    expect(select_all).to_have_text(f"Select all {matching}")

    # Deselect all hides the bar and unticks every row.
    select_all.click()
    select_all.click()
    expect(status.get_by_text("selected")).to_be_hidden()
    expect(page.locator("#stubs-table tbody input[name='keys']:checked")).to_have_count(
        0
    )

    for viewport in QA_VIEWPORTS:
        page.set_viewport_size(viewport)
        page.goto(filtered_url)
        assert_no_horizontal_overflow(page)

    page.set_viewport_size(QA_VIEWPORTS[2])
    page.goto(f"{live_server.url}{_LIST_PATH}?stubs-q=other")
    single_page_rows = 4
    row_checkboxes.first.check()
    bar.get_by_role("button", name=f"Select all {single_page_rows}").click()

    expect(page.locator("#stubs-table tbody input[name='keys']:checked")).to_have_count(
        single_page_rows
    )
    expect(bar.get_by_role("button", name="Deselect all")).to_be_visible()
    expect(status).to_have_text(f"{single_page_rows} selected")
    expect(page.locator("input[name='mode']")).to_have_value("keys")


def test_data_table_no_js_flow(
    browser: Browser,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    """The data table with JavaScript off.

    Proves the filter sheet stays closed behind Filter, the sticky bar covers nothing at each
    width, the More actions trigger is hidden in favour of a <details> menu,
    a bulk action confirms and posts as plain forms, and a row's form dialog
    works over a filtered, sorted table on its second page. The bulk post runs
    after the checks that only read, and before the rename.
    """
    for i in range(PAGE_SIZE + 3):
        make_stub(name=f"row-{i:02d}", kind="a")
    make_stub(name="zz-beta", kind="b")
    make_stub(name="row-other", kind="b")
    list_url = f"{live_server.url}{_LIST_PATH}"

    with _no_js_page(browser, _PHONE_VIEWPORT) as no_js_page:
        for viewport in QA_VIEWPORTS[:2]:
            _check_navigation_menu_disclosure(no_js_page, list_url, viewport)
        no_js_page.set_viewport_size(QA_VIEWPORTS[2])
        no_js_page.goto(list_url)
        expect(
            no_js_page.get_by_text("Menu", exact=True),
            "Menu disclosure shown on a desktop with JavaScript off",
        ).to_be_hidden()
        expect(
            no_js_page.locator("dialog[data-shell-navigation]"),
            "docked navigation missing on a desktop with JavaScript off",
        ).to_be_visible()

        no_js_page.set_viewport_size(_PHONE_VIEWPORT)
        no_js_page.goto(list_url)

        _check_phone_filter_sheet_disclosure(no_js_page, list_url)
        no_js_page.set_viewport_size(_PHONE_VIEWPORT)

        for viewport in QA_VIEWPORTS:
            width = viewport["width"]
            no_js_page.set_viewport_size(viewport)
            no_js_page.goto(list_url)

            bar = no_js_page.locator("[data-total-count]")
            assert bar.evaluate("el => getComputedStyle(el).position") == "sticky", (
                f"bar not sticky with JavaScript off at {width}px"
            )

            no_js_page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            assert no_js_page.get_by_role("link", name="Next", exact=True).evaluate(
                _IS_TOPMOST
            ), f"bar covers the pager with JavaScript off at {width}px"

        no_js_page.goto(list_url)
        no_js_page.locator("#stubs-table tbody input[name='keys']").nth(0).check()

        expect(no_js_page.get_by_role("button", name="Mark processed")).to_be_visible()
        expect(
            no_js_page.get_by_role("button", name="More actions"),
            "More actions trigger shown inert with JavaScript off",
        ).to_be_hidden()

        # In its place a <details> menu opens without script, never loose buttons.
        more = no_js_page.locator("[data-total-count] details")
        menu = more.get_by_role("menu", name="More actions")
        expect(menu).to_be_hidden()
        more.locator("summary").click()
        expect(menu).to_be_visible()
        expect(menu.get_by_role("menuitem").first).to_be_visible()

        no_js_page.goto(list_url)
        row_checkboxes = no_js_page.locator("#stubs-table tbody input[name='keys']")
        row_checkboxes.nth(0).check()
        row_checkboxes.nth(1).check()
        # The selection controls need JavaScript; only the actions remain.
        expect(
            no_js_page.get_by_role("button", name=re.compile("Select all"))
        ).to_have_count(0)
        expect(
            no_js_page.get_by_role("button", name="Clear", exact=True)
        ).to_have_count(0)
        expect(no_js_page.get_by_text(" selected")).to_have_count(0)
        no_js_page.get_by_role("button", name="Mark processed").click()
        # The confirmation is the same modal JavaScript opens, over the list.
        modal = no_js_page.locator("#app-modal")
        expect(modal).to_be_visible()
        expect(modal.locator("#app-modal-body")).to_contain_text(re.compile(r"\b2\b"))
        expect(modal.get_by_role("link", name="Cancel")).to_be_visible()
        expect(no_js_page.locator("#stubs-table")).to_be_attached()

        modal.get_by_role("button", name="Mark processed").click()
        expect(no_js_page).to_have_url(f"{live_server.url}{_FRAMEWORK_PATH}/stubs")
        flash = no_js_page.locator("#toast-region-polite [data-toast-level]")
        expect(flash).to_be_visible()
        expect(flash).to_contain_text(re.compile(r"\b2\b"))
        active_by_name = dict(StubModel.objects.values_list("name", "is_active"))
        assert active_by_name["row-00"] is False
        assert active_by_name["row-01"] is False
        assert active_by_name["row-02"] is True

        _check_row_dialog_without_javascript(no_js_page, live_server)

    assert StubModel.objects.filter(name="row-005").exists()
    assert not StubModel.objects.filter(name="row-01").exists()


def _check_row_detail_shows_without_javascript(
    browser: Browser | None, detail_url: str
) -> None:
    """With JavaScript off no toggle can open a row detail, so every one shows.

    They used to stay hidden, in the table and on the phone cards alike.
    """
    assert browser is not None
    with _no_js_page(browser, viewport=QA_VIEWPORTS[2]) as no_js_page:
        no_js_page.goto(detail_url)
        table = no_js_page.locator("#detail-table table")
        expect(
            table.get_by_text("Detail for row-00"),
            "table: row detail hidden with JavaScript off",
        ).to_be_visible()
        # A detail row stays a table row, spanning the columns under its row.
        expect(
            table.locator("tr[data-row-detail]").first,
            "table: detail row lost its table layout",
        ).to_have_css("display", "table-row")

        no_js_page.set_viewport_size(_PHONE_VIEWPORT)
        expect(
            no_js_page.locator("#detail-table ul").get_by_text("Detail for row-00"),
            "phone card: row detail hidden with JavaScript off",
        ).to_be_visible()


def test_data_table_row_expansion_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    """Row detail, group rows and the switch between table and cards.

    Proves a row detail opens and closes by mouse and keyboard, closes again
    when a page is fetched, toggles on a phone card and shows with JavaScript
    off; that group rows hide and show their descendants by mouse and keyboard
    and stay closed when the table is refreshed; that compact rows are level
    and the tables overflow at no width; that expanded groups and ticked rows
    carry over from the table to the cards; that a card with no control has no
    footer; and that a table that swaps on its own width does so in a narrow
    container on a wide screen.
    """
    stubs = [
        make_stub(name=f"row-{i:02d}", kind="a", is_active=i > 0)
        for i in range(PAGE_SIZE + 2)
    ]
    make_stub_entry(stubs[0], title="Alpha")
    tab_url = f"{live_server.url}{_FRAMEWORK_PATH}/stubs/{stubs[0].pk}/__tabs"
    detail_url = f"{live_server.url}{_FRAMEWORK_PATH}/stubs/{stubs[0].pk}/__tabs/detail"
    page.set_viewport_size(QA_VIEWPORTS[2])
    page.goto(detail_url)
    table = page.locator("#detail-table table")
    first = table.get_by_role("button", name="More about row-00")
    second = table.get_by_role("button", name="More about row-01")
    first_detail = table.get_by_text("Detail for row-00")
    second_detail = table.get_by_text("Detail for row-01")

    expect(first_detail).to_be_hidden()
    first.click()
    expect(first_detail).to_be_visible()
    expect(first).to_have_attribute("aria-expanded", "true")

    # The detail keeps as much space above it, under the row's divider, as below.
    detail_cell = table.locator("tr[data-row-detail]:not([hidden]) > td").last
    bottom_space = detail_cell.evaluate("cell => getComputedStyle(cell).paddingBottom")
    expect(detail_cell, "table: row detail touches the divider above").to_have_css(
        "padding-top", bottom_space
    )

    # A second row opens without closing the first.
    second.click()
    expect(second_detail).to_be_visible()
    expect(first_detail).to_be_visible()

    first.focus()
    page.keyboard.press("Enter")
    expect(first_detail).to_be_hidden()
    expect(first).to_have_attribute("aria-expanded", "false")
    expect(first).to_be_focused()
    expect(second_detail).to_be_visible()

    # Fetching a page replaces the table, so every row starts closed.
    _page_link(page, 2).click()
    expect(page).to_have_url(re.compile(r"detail-page=2$"))
    _expect_swap_settled(page)
    page.locator("#detail-table").get_by_role(
        "link", name="1", exact=True
    ).first.click()
    expect(page).not_to_have_url(re.compile(r"detail-page=2"))
    _expect_swap_settled(page)
    expect(table.get_by_role("button", name="More about row-01")).to_have_attribute(
        "aria-expanded", "false"
    )
    expect(table.get_by_text("Detail for row-01")).to_be_hidden()

    # On a phone the card's chevron opens and closes its detail too.
    page.set_viewport_size(_PHONE_VIEWPORT)
    cards = page.locator("#detail-table ul")
    card_toggle = cards.get_by_role("button", name="More about row-00")
    card_detail = cards.get_by_text("Detail for row-00")
    expect(card_detail).to_be_hidden()
    card_toggle.click()
    expect(card_detail).to_be_visible()
    expect(card_toggle).to_have_attribute("aria-expanded", "true")
    card_toggle.click()
    expect(card_detail).to_be_hidden()
    expect(card_toggle).to_have_attribute("aria-expanded", "false")

    _check_row_detail_shows_without_javascript(page.context.browser, detail_url)

    page.set_viewport_size(QA_VIEWPORTS[2])
    page.goto(
        f"{live_server.url}{_FRAMEWORK_PATH}/stubs/{stubs[0].pk}/__tabs/childrows"
    )
    table = page.locator("#childrows-table table")
    outer = table.get_by_role("button", name="group", exact=True)
    inner = table.get_by_role("button", name="inner-group", exact=True)
    grandchild = table.get_by_text("leaf-one")

    expect(grandchild).to_be_visible()
    outer.click()
    expect(outer).to_have_attribute("aria-expanded", "false")
    expect(inner).to_be_hidden()
    expect(grandchild).to_be_hidden()

    outer.focus()
    page.keyboard.press("Enter")
    expect(grandchild).to_be_visible()
    expect(outer).to_be_focused()

    page.keyboard.press("Space")
    expect(grandchild).to_be_hidden()
    expect(outer).to_be_focused()
    page.keyboard.press("Space")

    inner.click()
    expect(grandchild).to_be_hidden()
    expect(table.get_by_text("Note: note")).to_be_visible()
    outer.click()
    expect(table.get_by_text("Note: note")).to_be_hidden()
    outer.click()
    expect(table.get_by_text("Note: note")).to_be_visible()
    outer.click()
    outer.click()
    expect(inner).to_be_visible()
    expect(inner).to_have_attribute("aria-expanded", "false")
    expect(grandchild).to_be_hidden()

    outer.click()
    outer.focus()
    page.keyboard.press("Tab")
    expect(table.locator('button[aria-label="inner-group"]')).not_to_be_focused()
    outer.click()

    outer_box = outer.bounding_box()
    inner_box = inner.bounding_box()
    assert outer_box is not None
    assert inner_box is not None
    assert inner_box["x"] > outer_box["x"]

    # A group row's chevron and a leaf row's chevron spacer take the same
    # height, so one-line rows of both kinds are level.
    group_row = table.locator(
        "tbody tr", has=page.locator('button[aria-label="inner-group"]')
    )
    leaf_row = table.locator("tbody tr", has_text="top-leaf")
    group_box = group_row.bounding_box()
    leaf_box = leaf_row.bounding_box()
    assert group_box is not None
    assert leaf_box is not None
    assert abs(group_box["height"] - leaf_box["height"]) <= 1

    page.set_viewport_size(QA_VIEWPORTS[0])
    page.goto(
        f"{live_server.url}{_FRAMEWORK_PATH}/stubs/{stubs[0].pk}/__tabs/childrows"
    )
    cards = page.locator("#childrows-table ul")
    card_outer = cards.get_by_role("button", name="group", exact=True)
    card_leaf = cards.get_by_text("leaf-one")
    expect(card_leaf).to_be_visible()
    card_outer.click()
    expect(card_leaf).to_be_hidden()
    expect(card_outer).to_have_attribute("aria-expanded", "false")
    card_outer.click()
    expect(card_leaf).to_be_visible()
    assert_no_horizontal_overflow(page)

    for viewport in (QA_VIEWPORTS[1], QA_VIEWPORTS[2]):
        page.set_viewport_size(viewport)
        page.goto(
            f"{live_server.url}{_FRAMEWORK_PATH}/stubs/{stubs[0].pk}/__tabs/childrows"
        )
        default_row = page.locator("#childrows-table tbody tr", has_text="top-leaf")
        default_height = default_row.bounding_box()
        page.goto(
            f"{live_server.url}{_FRAMEWORK_PATH}/stubs/{stubs[0].pk}/__tabs/compact"
        )
        compact_rows = page.locator("#compact-table tbody tr")
        expect(compact_rows).to_have_count(5)
        compact_heights = [row.bounding_box() for row in compact_rows.all()]
        assert default_height is not None
        assert all(box is not None for box in compact_heights)
        heights = [box["height"] for box in compact_heights if box]
        assert max(heights) - min(heights) <= 1
        assert max(heights) < default_height["height"]

    for viewport in QA_VIEWPORTS:
        page.set_viewport_size(viewport)
        assert_no_horizontal_overflow(page)

    _check_groups_stay_closed_through_a_refresh(page, tab_url)
    _check_state_survives_the_layout_switch(page, tab_url, stubs)
    _check_narrow_container_on_a_wide_screen(page, tab_url)


def _check_groups_stay_closed_through_a_refresh(page: Page, tab_url: str) -> None:
    """A group the reader closed stays closed when the table's region is
    swapped for a fresh one."""
    page.set_viewport_size(QA_VIEWPORTS[2])
    page.goto(f"{tab_url}/childrows")
    table = page.locator("#childrows-table table")
    outer = table.get_by_role("button", name="group", exact=True)
    grandchild = table.get_by_text("leaf-one")
    expect(grandchild).to_be_visible()

    outer.click()
    expect(grandchild).to_be_hidden()

    table.evaluate("(node) => { window.oldTable = node; }")
    page.evaluate(
        """() => htmx.ajax("GET", window.location.href, {
            target: "#childrows-table", select: "#childrows-table", swap: "outerHTML",
        })"""
    )
    page.wait_for_function("() => !window.oldTable.isConnected")

    expect(outer).to_have_attribute("aria-expanded", "false")
    expect(grandchild).to_be_hidden()


def _check_state_survives_the_layout_switch(
    page: Page, tab_url: str, stubs: list[StubModel]
) -> None:
    """A group opened in the table is still open in the cards once the
    container narrows, two ticked rows are two ticked cards counted as
    "2 selected", and the bulk form submits each ticked key once. A card whose
    row has no button shows no footer."""
    wide = QA_VIEWPORTS[2]

    page.set_viewport_size(wide)
    page.goto(f"{tab_url}/narrowgroups")
    table = page.locator("#narrowgroups-table table")
    cards = page.locator("#narrowgroups-table ul")
    expect(table.get_by_text("middle-leaf")).to_be_hidden()
    table.get_by_role("button", name="group", exact=True).click()
    expect(table.get_by_text("middle-leaf")).to_be_visible()
    page.set_viewport_size(_PHONE_VIEWPORT)
    expect(cards.get_by_text("middle-leaf")).to_be_visible()
    expect(cards.get_by_role("button", name="group", exact=True)).to_have_attribute(
        "aria-expanded", "true"
    )
    expect(cards.get_by_text("leaf-one")).to_be_hidden()

    page.set_viewport_size(wide)
    page.goto(f"{tab_url}/narrowselect")
    region = page.locator("#narrowselect-table")
    status = region.get_by_role("status")
    table_boxes = region.locator("tbody input[name='keys']")
    table_boxes.nth(0).check()
    table_boxes.nth(1).check()
    expect(status).to_have_text("2 selected")
    page.set_viewport_size(_PHONE_VIEWPORT)
    card_boxes = region.locator("ul input[type='checkbox']")
    expect(card_boxes.nth(0)).to_be_checked()
    expect(card_boxes.nth(1)).to_be_checked()
    expect(card_boxes.nth(2)).not_to_be_checked()
    expect(status).to_have_text("2 selected")

    card_boxes.nth(2).check()
    expect(status).to_have_text("3 selected")
    card_boxes.nth(0).uncheck()
    expect(status).to_have_text("2 selected")
    submitted = region.locator("form[method=post]").evaluate(
        "form => new FormData(form).getAll('keys')"
    )
    assert sorted(submitted) == sorted([str(stubs[1].pk), str(stubs[2].pk)]), submitted
    page.set_viewport_size(wide)
    expect(table_boxes.nth(0)).not_to_be_checked()
    expect(table_boxes.nth(2)).to_be_checked()

    page.set_viewport_size(_PHONE_VIEWPORT)
    footers = region.locator("ul > li [data-item-footer]")
    expect(footers.nth(1), "a card with a button lost its footer").to_be_visible()
    assert footers.nth(0).bounding_box() is None, "an empty footer takes up space"


def _check_narrow_container_on_a_wide_screen(page: Page, tab_url: str) -> None:
    """A table that declares it swaps on its own width shows cards in a narrow
    container on a wide screen; any other table swaps on the viewport alone."""
    page.set_viewport_size(QA_VIEWPORTS[2])
    narrow = "el => { el.style.width = '700px'; }"

    page.goto(f"{tab_url}/narrowselect")
    panel = page.locator("[data-panel='narrowselect']")
    select_all = panel.locator("[data-card-select-all]")
    expect(panel.locator("table")).to_be_visible()
    expect(select_all).to_be_hidden()
    panel.evaluate(narrow)
    expect(panel.locator("table"), "data table in a narrow column").to_be_hidden()
    expect(panel.locator("[data-table-layout] > ul")).to_be_visible()
    expect(select_all, "cards with no select all").to_be_visible()

    page.goto(f"{tab_url}/entries_table")
    panel = page.locator("[data-panel='entries_table']")
    table = panel.locator("table")
    cards = panel.locator("ul[data-row-cards]")
    panel.evaluate(narrow)
    expect(table, "editable list in a narrow column").to_be_hidden()
    expect(cards).to_be_visible()
    panel.evaluate("el => { el.style.width = ''; }")
    expect(table, "editable list in a wide column").to_be_visible()
    expect(cards).to_be_hidden()

    page.goto(f"{tab_url}/childrows")
    panel = page.locator("[data-panel='childrows']")
    panel.evaluate(narrow)
    expect(panel.locator("table"), "plain table in a narrow column").to_be_visible()
    expect(panel.locator("[data-table-layout] > ul")).to_be_hidden()
