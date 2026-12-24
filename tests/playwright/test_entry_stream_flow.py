"""Browser flow for an entry stream.

The stub stream view sits behind a login, so a `Client` signs in server-side
and its session cookie is added to the test's browser context only.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import replace

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Browser, Locator, Page, Request, Route, expect
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from django.contrib.sites.models import Site
from django.urls import reverse

from tests.playwright.assertions import assert_canvas_holds_only_boxes
from tests.playwright.helpers import (
    QA_VIEWPORTS,
    HeldRoutes,
    assert_no_horizontal_overflow,
    resize_viewport,
    serve_silent_clip,
    sign_in_as_staff,
)
from tests.stub_panels import StubStreamPanel, StubStreamRow, make_stream_rows

pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]

_PATH = reverse("panel_framework_test:stream", kwargs={"path_string": "stub-stream"})
# Long enough that three entries are taller than the box at every viewport.
_LONG_TEXT = "A sentence that fills the line. " * 60 + "unbroken" * 40


def _box(page: Page) -> Locator:
    return page.locator("[data-entry-stream-box]")


def _expect_the_box_at_its_end(page: Page) -> None:
    """The box scrolls, and its newest entry's foot is the part on screen."""
    expect(_box(page).locator("article").last).to_contain_text("message-7")
    overflows, gap = _box(page).evaluate(
        """box => {
            const entries = box.querySelectorAll("article");
            const last = entries[entries.length - 1].getBoundingClientRect();
            return [
                box.scrollHeight > box.clientHeight,
                box.getBoundingClientRect().bottom - last.bottom,
            ];
        }"""
    )
    assert overflows, "the entries do not fill the box"
    assert 0 <= gap <= 24, f"the box is {gap}px away from its end"


def test_the_stream_opens_at_its_end(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(StubStreamPanel, "rows", make_stream_rows(8, _LONG_TEXT))
    sign_in_as_staff(page, live_server)
    page.goto(f"{live_server.url}{_PATH}")

    for viewport in QA_VIEWPORTS:
        resize_viewport(page, viewport)
        page.reload()

        _expect_the_box_at_its_end(page)
        assert_no_horizontal_overflow(page)
        assert_canvas_holds_only_boxes(page)


def _side_offsets(page: Page, placement: str) -> tuple[float, float]:
    """The space left and right of the newest entry of `placement`, in the list."""
    left, right = (
        _box(page)
        .locator(f"article[data-placement={placement}]")
        .last.evaluate(
            """article => {
                const list = article.closest("ol").getBoundingClientRect();
                const entry = article.getBoundingClientRect();
                return [entry.left - list.left, list.right - entry.right];
            }"""
        )
    )
    return left, right


def test_each_side_keeps_its_offset_on_a_phone(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(StubStreamPanel, "rows", make_stream_rows(8, _LONG_TEXT))
    sign_in_as_staff(page, live_server)
    resize_viewport(page, min(QA_VIEWPORTS, key=lambda viewport: viewport["width"]))
    page.goto(f"{live_server.url}{_PATH}")

    start_left, start_right = _side_offsets(page, "start")
    end_left, end_right = _side_offsets(page, "end")

    assert start_left < 1 and start_right > 8, "the start side is not offset"
    assert end_right < 1 and end_left > 8, "the end side is not offset"
    assert_no_horizontal_overflow(page)


_SHORT = "The short version."
_FULL = "The long version. " * 60


def _entry(page: Page, number: int) -> Locator:
    return page.locator(f"#stream-table-entry-{number}")


def _top(entry: Locator) -> float:
    return entry.evaluate("article => article.getBoundingClientRect().top")


def _expect_expanded(entry: Locator, expanded: bool) -> None:
    button = entry.get_by_role(
        "button", name="Show less" if expanded else "Show more"
    )
    expect(button).to_have_attribute("aria-expanded", str(expanded).lower())
    expect(entry.get_by_text("The short version.")).to_be_visible(visible=not expanded)
    expect(entry.get_by_text("The long version.")).to_be_visible(visible=expanded)


def test_an_entry_expands_and_collapses_in_place(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(StubStreamPanel, "rows", make_stream_rows(8, _SHORT, _FULL))
    sign_in_as_staff(page, live_server)
    page.goto(f"{live_server.url}{_PATH}?stream-page=2")

    for viewport in QA_VIEWPORTS:
        resize_viewport(page, viewport)
        page.reload()
        # The newest entry sits at the box's end; the other is scrolled away from it.
        for number in (7, 3):
            entry = _entry(page, number)
            button = entry.locator("button[aria-expanded]")
            # All of the short entry, so its top is in the box's view.
            entry.scroll_into_view_if_needed()
            _expect_expanded(entry, False)
            top = _top(entry)
            assert top >= _top(_box(page)) - 1, "the entry starts above the box"

            button.click()
            _expect_expanded(entry, True)
            assert abs(_top(entry) - top) <= 1, "the entry moved as it opened"
            assert_no_horizontal_overflow(page)

            button.evaluate("button => button.focus({ preventScroll: true })")
            page.keyboard.press("Enter")
            _expect_expanded(entry, False)
            assert abs(_top(entry) - top) <= 1, "the entry moved as it closed"
            expect(button).to_be_focused()

            page.keyboard.press("Space")
            _expect_expanded(entry, True)
            button.click()
            _expect_expanded(entry, False)


def test_closing_a_tall_entry_from_its_foot_leaves_it_in_view(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The box kept the entry's top where it was, far above the box, so the
    short entry ended up out of sight."""
    # The entries after the tall one fill the box, so it can reach the box's top.
    rows = make_stream_rows(8, _LONG_TEXT)
    rows[4] = replace(rows[4], text=_SHORT, more=_FULL * 10)
    monkeypatch.setattr(StubStreamPanel, "rows", rows)
    sign_in_as_staff(page, live_server)
    page.goto(f"{live_server.url}{_PATH}?stream-page=2")

    for viewport in QA_VIEWPORTS:
        size = f"at {viewport['width']}px"
        resize_viewport(page, viewport)
        page.reload()
        entry = _entry(page, 4)
        button = entry.locator("button[aria-expanded]")
        button.scroll_into_view_if_needed()
        button.click()
        _expect_expanded(entry, True)
        button.evaluate(
            """button => {
                const box = button.closest("[data-entry-stream-box]");
                box.scrollTop +=
                    button.getBoundingClientRect().bottom -
                    box.getBoundingClientRect().bottom;
            }"""
        )
        assert _top(entry) < _top(_box(page)), f"the entry fits the box {size}"
        scrolled = page.evaluate("window.scrollY")

        button.click()

        _expect_expanded(entry, False)
        assert abs(_top(entry) - _top(_box(page))) <= 1, (
            f"the closed entry is not at the box's top {size}"
        )
        assert page.evaluate("window.scrollY") == scrolled, f"the page moved {size}"
        expect(button).to_be_focused()
        expect(button).to_be_in_viewport()


def test_every_entry_shows_in_full_without_javascript(
    browser: Browser,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(StubStreamPanel, "rows", make_stream_rows(1, _SHORT, _FULL))
    context = browser.new_context(java_script_enabled=False)
    page = context.new_page()
    sign_in_as_staff(page, live_server)

    page.goto(f"{live_server.url}{_PATH}")

    entry = _entry(page, 0)
    expect(entry.get_by_text("The long version.")).to_be_visible()
    expect(entry.get_by_text("The short version.")).to_be_hidden()
    expect(entry.locator("button[aria-expanded]")).to_be_hidden()

    context.close()


def test_the_stream_works_without_javascript(
    browser: Browser,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(StubStreamPanel, "rows", make_stream_rows(8, _LONG_TEXT))
    context = browser.new_context(java_script_enabled=False)
    page = context.new_page()
    sign_in_as_staff(page, live_server)

    page.goto(f"{live_server.url}{_PATH}")
    _expect_the_box_at_its_end(page)

    page.get_by_role("link", name="Load older").click()

    expect(page).to_have_url(f"{live_server.url}{_PATH}?stream-page=2")
    expect(page.locator("article[data-entry]")).to_have_count(6)
    _expect_the_box_at_its_end(page)

    context.close()


def _open_stream(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    query: str = "",
) -> None:
    sign_in_as_staff(page, live_server)
    page.goto(f"{live_server.url}{_PATH}{query}")


def _entries(page: Page) -> Locator:
    return page.locator("article[data-entry]")


def _older_link(page: Page) -> Locator:
    return page.get_by_role("link", name="Load older")


def _offset(entry: Locator) -> float:
    """How far below the top of the box the entry starts."""
    return entry.evaluate(
        """article => article.getBoundingClientRect().top
            - article.closest("[data-entry-stream-box]").getBoundingClientRect().top"""
    )


def _distance_from_end(page: Page) -> float:
    return abs(_box(page).evaluate("box => box.scrollTop"))


def test_load_older_keeps_a_reader_at_the_top_in_place(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(StubStreamPanel, "rows", make_stream_rows(8, _LONG_TEXT))
    _open_stream(page, live_server)

    for viewport in QA_VIEWPORTS:
        resize_viewport(page, viewport)
        page.goto(f"{live_server.url}{_PATH}")
        _older_link(page).scroll_into_view_if_needed()
        oldest = _entry(page, 5)
        offset = _offset(oldest)

        _older_link(page).click()

        expect(_entries(page)).to_have_count(6)
        assert abs(_offset(oldest) - offset) <= 1, "the reader's entry moved"
        assert _distance_from_end(page) > 2
        assert_no_horizontal_overflow(page)


def test_load_older_keeps_a_reader_part_way_up_in_place(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(StubStreamPanel, "rows", make_stream_rows(8, _LONG_TEXT))
    _open_stream(page, live_server)
    _box(page).evaluate("box => { box.scrollTop = -150; }")
    newest = _entry(page, 7)
    offset = _offset(newest)

    # A real click would first scroll the link, at the top of the box, into view.
    _older_link(page).dispatch_event("click")

    expect(_entries(page)).to_have_count(6)
    assert abs(_offset(newest) - offset) <= 1, "the reader's entry moved"


def test_load_older_keeps_a_reader_at_the_end_there(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(StubStreamPanel, "rows", make_stream_rows(8, _LONG_TEXT))
    _open_stream(page, live_server)

    _older_link(page).dispatch_event("click")

    expect(_entries(page)).to_have_count(6)
    _expect_the_box_at_its_end(page)
    assert _distance_from_end(page) <= 2


def test_an_expanded_entry_stays_expanded_after_load_older(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(StubStreamPanel, "rows", make_stream_rows(8, _SHORT, _FULL))
    _open_stream(page, live_server)
    entry = _entry(page, 6)
    entry.get_by_role("button", name="Show more").click()

    _older_link(page).click()

    expect(_entries(page)).to_have_count(6)
    _expect_expanded(entry, True)
    _expect_expanded(_entry(page, 3), False)
    entry.get_by_role("button", name="Show less").click()
    _expect_expanded(entry, False)


@pytest.mark.parametrize(
    ("rows", "message"),
    [(8, "3 older stub messages loaded"), (4, "1 older stub message loaded")],
)
def test_load_older_moves_focus_and_says_how_many_came(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
    rows: int,
    message: str,
) -> None:
    monkeypatch.setattr(StubStreamPanel, "rows", make_stream_rows(rows))
    _open_stream(page, live_server)
    was_oldest = _entry(page, rows - 3)

    _older_link(page).focus()
    page.keyboard.press("Enter")

    expect(was_oldest).to_be_focused()
    expect(page.locator("[data-entry-stream-status]")).to_have_text(message)


def test_back_leaves_the_page_after_load_older(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
) -> None:
    before = f"{live_server.url}{_PATH}?came-from=here"
    _open_stream(page, live_server, "?came-from=here")
    page.goto(f"{live_server.url}{_PATH}")
    _older_link(page).click()
    expect(page).to_have_url(f"{live_server.url}{_PATH}?stream-page=2")

    page.go_back()

    expect(page).to_have_url(before)


def _entry_tops_in_the_box(page: Page) -> list[float]:
    """How far down the box each entry starts. The package's own toast regions are
    in the page flow, so a toast moves the box itself down the window."""
    tops = _box(page).evaluate(
        """box => Array.from(box.querySelectorAll("article"), entry =>
            entry.getBoundingClientRect().top - box.getBoundingClientRect().top)"""
    )
    return [float(top) for top in tops]


def _is_older(request: Request) -> bool:
    return "stream-page" in request.url


def test_a_second_click_on_load_older_sends_nothing(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
) -> None:
    _open_stream(page, live_server)
    held = HeldRoutes(page, "**/stub-stream**", only=_is_older)
    link = page.locator("[data-entry-stream-older]")
    link.click()
    held.wait_for_count(1)
    expect(link).to_contain_text("Loading…")
    expect(link.get_by_text("Load older")).to_be_hidden()

    link.click()
    # Long enough for a second request to reach the route.
    page.wait_for_timeout(300)

    assert len(held.held) == 1
    held.release(0)
    expect(_entries(page)).to_have_count(6)


def test_a_failed_load_older_says_so_in_a_toast_until_it_is_retried(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
) -> None:
    """The message used to be a callout inside the box, pushing the entries down."""
    _open_stream(page, live_server)
    page.route("**/stub-stream?stream-page=2", lambda route: route.fulfill(status=500))
    toasts = page.locator("#toast-region-assertive > *")
    expect(toasts).to_have_count(0)
    _older_link(page).scroll_into_view_if_needed()
    before = _entry_tops_in_the_box(page)

    _older_link(page).click()

    expect(toasts).to_have_text(["Older stub messages did not load. Try again."])
    expect(_entries(page)).to_have_count(3)
    assert _entry_tops_in_the_box(page) == before, "the failure moved the entries"

    with page.expect_request_finished(_is_older):
        _older_link(page).click()
    expect(toasts).to_have_count(1)
    for viewport in QA_VIEWPORTS:
        resize_viewport(page, viewport)
        assert_no_horizontal_overflow(page)

    page.unroute("**/stub-stream?stream-page=2")
    held = HeldRoutes(page, "**/stub-stream**", only=_is_older)
    _older_link(page).click()
    held.wait_for_count(1)
    expect(toasts).to_have_count(0)
    held.release(0)
    expect(_entries(page)).to_have_count(6)


def test_a_load_older_that_cannot_reach_the_server_says_so_in_a_toast(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
) -> None:
    _open_stream(page, live_server)
    page.route("**/stub-stream?stream-page=2", lambda route: route.abort())

    _older_link(page).click()

    expect(page.locator("#toast-region-assertive > *")).to_have_text(
        ["Older stub messages did not load. Try again."]
    )


def _is_poll(request: Request) -> bool:
    return "x-panel-poll-marker" in request.headers


def _is_filter(request: Request) -> bool:
    return "stream-side" in request.url


def _expect_the_poll_to_be_over(page: Page) -> None:
    """The panel's section carries htmx's class while its own request runs."""
    expect(page.locator("section[data-panel]")).not_to_have_class(
        re.compile("htmx-request")
    )


def _choose_side_a(page: Page) -> None:
    region = page.locator("#stream-table")
    region.locator("summary:visible", has_text="Side").first.click()
    region.locator("a[data-filter-option]:visible").get_by_text(
        "Side A", exact=True
    ).click()


def test_a_poll_answered_during_load_older_is_not_swapped_in(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(StubStreamPanel, "poll_seconds", 1)
    _open_stream(page, live_server)
    polls = HeldRoutes(page, "**/stub-stream**", fetch=True, only=_is_poll)
    monkeypatch.setattr(StubStreamPanel, "rows", make_stream_rows(9))
    polls.wait_for_count(1)
    older = HeldRoutes(page, "**/stub-stream**", fetch=True, only=_is_older)
    _older_link(page).click()
    older.wait_for_count(1)

    polls.release(0)
    _expect_the_poll_to_be_over(page)
    expect(_entries(page)).to_have_count(3)
    polls.open = True
    older.release(0)

    expect(_entry(page, 3)).to_be_visible()


def test_a_poll_answered_during_a_filter_change_is_not_swapped_in(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(StubStreamPanel, "poll_seconds", 1)
    _open_stream(page, live_server)
    polls = HeldRoutes(page, "**/stub-stream**", fetch=True, only=_is_poll)
    monkeypatch.setattr(StubStreamPanel, "rows", make_stream_rows(9))
    polls.wait_for_count(1)
    filtered = HeldRoutes(page, "**/stub-stream**", fetch=True, only=_is_filter)
    _choose_side_a(page)
    filtered.wait_for_count(1)

    polls.release(0)
    _expect_the_poll_to_be_over(page)
    expect(_entry(page, 8)).to_have_count(0)
    polls.open = True
    filtered.release(0)

    expect(_entry(page, 4)).to_be_visible()
    expect(_entry(page, 7)).to_have_count(0)


def _is_event_refresh(request: Request) -> bool:
    return "x-panel-event-refresh" in request.headers


def test_a_refresh_dropped_during_load_older_is_sent_again(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(StubStreamPanel, "refresh_events", ("streamChanged",))
    _open_stream(page, live_server)
    older = HeldRoutes(page, "**/stub-stream**", fetch=True, only=_is_older)
    _older_link(page).click()
    older.wait_for_count(1)
    # The held answer to "Load older" was rendered before this entry existed.
    monkeypatch.setattr(StubStreamPanel, "rows", make_stream_rows(9))
    refreshes = HeldRoutes(
        page, "**/stub-stream**", fetch=True, only=_is_event_refresh
    )
    page.evaluate("htmx.trigger(document.body, 'streamChanged')")
    refreshes.wait_for_count(1)

    refreshes.release(0)
    expect(page.locator("section[data-panel]")).not_to_have_class(
        re.compile("htmx-request")
    )
    expect(_entries(page)).to_have_count(3)
    older.release(0)

    refreshes.wait_for_count(2)
    refreshes.release(1)
    expect(_entry(page, 8)).to_be_visible()
    expect(_entry(page, 3)).to_be_visible()


def test_a_poll_does_not_show_load_older_as_loading(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(StubStreamPanel, "poll_seconds", 1)
    _open_stream(page, live_server)
    polls = HeldRoutes(page, "**/stub-stream**", only=_is_poll)
    polls.wait_for_count(1)

    expect(page.locator("section[data-panel]")).to_have_class(
        re.compile("htmx-request")
    )
    expect(page.get_by_text("Loading…")).to_be_hidden()
    expect(_older_link(page)).to_be_visible()


# Longer than the stream's poll interval in these tests, several times over.
_POLL_WAIT_MS = 6000
# Where the box sits for a reader who has scrolled up from its end.
_AWAY = -150
_POSITIONS = pytest.mark.parametrize("position", ["end", "away"])


def _new_button(page: Page) -> Locator:
    return page.get_by_role("button", name="New items")


def _status(page: Page) -> Locator:
    return page.locator("[data-entry-stream-status]")


def _polling_stream(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    monkeypatch: pytest.MonkeyPatch,
    rows: list[StubStreamRow],
) -> None:
    monkeypatch.setattr(StubStreamPanel, "rows", rows)
    monkeypatch.setattr(StubStreamPanel, "poll_seconds", 1)
    # An entry's text stands for what can change in place, as a status does.
    monkeypatch.setattr(
        StubStreamPanel, "get_poll_row_marker", lambda self, row: row.text
    )
    _open_stream(page, live_server)


def _refreshing_stream(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    monkeypatch: pytest.MonkeyPatch,
    rows: list[StubStreamRow],
) -> None:
    monkeypatch.setattr(StubStreamPanel, "rows", rows)
    monkeypatch.setattr(StubStreamPanel, "refresh_events", ("streamChanged",))
    _open_stream(page, live_server)


def _refresh(page: Page) -> None:
    page.evaluate("htmx.trigger(document.body, 'streamChanged')")


def _edit(
    monkeypatch: pytest.MonkeyPatch, rows: list[StubStreamRow], number: int
) -> None:
    """Change the text of one entry, adding none."""
    edited = [
        replace(row, text="Edited since.") if row.pk == number else row for row in rows
    ]
    monkeypatch.setattr(StubStreamPanel, "rows", edited)


def _place_reader(page: Page, position: str) -> float:
    """Leave the reader at the box's end or scroll them away from it, and
    return where the newest entry then sits in the box."""
    if position == "away":
        _box(page).evaluate("(box, to) => { box.scrollTop = to; }", _AWAY)
    return _offset(_entry(page, 7))


def _expect_at_end(page: Page) -> None:
    page.wait_for_function(
        """() => Math.abs(
            document.querySelector("[data-entry-stream-box]").scrollTop
        ) <= 2"""
    )


def _expect_in_place(page: Page, position: str, offset: float) -> None:
    """A reader at the end is still there; one away from it has not moved."""
    if position == "end":
        _expect_at_end(page)
    else:
        assert abs(_offset(_entry(page, 7)) - offset) <= 1, "the reader was moved"
        assert _distance_from_end(page) > 2


@pytest.mark.parametrize(
    ("position", "shows_button"), [("end", False), ("away", True)]
)
def test_a_poll_with_a_new_entry_announces_it_without_moving_the_reader(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
    position: str,
    shows_button: bool,
) -> None:
    _polling_stream(page, live_server, monkeypatch, make_stream_rows(8, _LONG_TEXT))
    offset = _place_reader(page, position)

    monkeypatch.setattr(StubStreamPanel, "rows", make_stream_rows(9, _LONG_TEXT))

    expect(_entries(page)).to_have_count(4, timeout=_POLL_WAIT_MS)
    expect(_status(page)).to_have_text("New items")
    expect(_new_button(page)).to_be_visible(visible=shows_button)
    _expect_in_place(page, position, offset)


@_POSITIONS
def test_a_poll_without_a_new_entry_says_nothing(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
    position: str,
) -> None:
    rows = make_stream_rows(8, _LONG_TEXT)
    _polling_stream(page, live_server, monkeypatch, rows)
    offset = _place_reader(page, position)

    _edit(monkeypatch, rows, 6)

    expect(_entry(page, 6)).to_contain_text("Edited since.", timeout=_POLL_WAIT_MS)
    # Long enough for an announcement to have been written.
    page.wait_for_timeout(200)
    expect(_status(page)).to_have_text("")
    expect(_new_button(page)).to_be_hidden()
    _expect_in_place(page, position, offset)


@_POSITIONS
def test_a_refresh_with_a_new_entry_goes_to_the_end(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
    position: str,
) -> None:
    _refreshing_stream(page, live_server, monkeypatch, make_stream_rows(8, _LONG_TEXT))
    _place_reader(page, position)
    monkeypatch.setattr(StubStreamPanel, "rows", make_stream_rows(9, _LONG_TEXT))

    _refresh(page)

    expect(_entries(page)).to_have_count(4)
    _expect_at_end(page)
    expect(_new_button(page)).to_be_hidden()


@_POSITIONS
def test_a_refresh_without_a_new_entry_leaves_the_reader_in_place(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
    position: str,
) -> None:
    rows = make_stream_rows(8, _LONG_TEXT)
    _refreshing_stream(page, live_server, monkeypatch, rows)
    offset = _place_reader(page, position)
    _edit(monkeypatch, rows, 6)

    _refresh(page)

    expect(_entry(page, 6)).to_contain_text("Edited since.")
    expect(_new_button(page)).to_be_hidden()
    _expect_in_place(page, position, offset)


@pytest.mark.parametrize(
    ("position", "shows_button"), [("end", False), ("away", True)]
)
def test_load_older_that_brings_a_new_entry_too_does_not_move_the_reader(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
    position: str,
    shows_button: bool,
) -> None:
    monkeypatch.setattr(StubStreamPanel, "rows", make_stream_rows(8, _LONG_TEXT))
    _open_stream(page, live_server)
    offset = _place_reader(page, position)
    monkeypatch.setattr(StubStreamPanel, "rows", make_stream_rows(9, _LONG_TEXT))

    # A real click would first scroll the link, at the top of the box, into view.
    _older_link(page).dispatch_event("click")

    expect(_entries(page)).to_have_count(6)
    expect(_new_button(page)).to_be_visible(visible=shows_button)
    _expect_in_place(page, position, offset)


def _receive_while_away(page: Page, monkeypatch: pytest.MonkeyPatch) -> None:
    _place_reader(page, "away")
    monkeypatch.setattr(StubStreamPanel, "rows", make_stream_rows(9, _LONG_TEXT))
    expect(_new_button(page)).to_be_visible(timeout=_POLL_WAIT_MS)


def test_the_new_entries_button_goes_when_the_reader_scrolls_to_the_end(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _polling_stream(page, live_server, monkeypatch, make_stream_rows(8, _LONG_TEXT))
    _receive_while_away(page, monkeypatch)

    _box(page).evaluate("box => { box.scrollTop = 0; }")

    expect(_new_button(page)).to_be_hidden()


def test_the_new_entries_button_takes_the_reader_to_the_end(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # From the widest down: widening shortens the entries, which can bring the
    # end into view and so put the button away.
    resize_viewport(page, QA_VIEWPORTS[-1])
    _polling_stream(page, live_server, monkeypatch, make_stream_rows(8, _LONG_TEXT))
    _receive_while_away(page, monkeypatch)
    for viewport in reversed(QA_VIEWPORTS):
        resize_viewport(page, viewport)
        assert_no_horizontal_overflow(page)

    assert _new_button(page).evaluate(
        "button => getComputedStyle(button.parentElement).backgroundColor"
    ) not in ("rgba(0, 0, 0, 0)", "transparent"), "entries show through the button"
    _new_button(page).click()

    _expect_at_end(page)
    expect(_new_button(page)).to_be_hidden()
    expect(_box(page)).to_be_focused()


def test_the_new_entries_button_keeps_focus_through_a_poll(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _polling_stream(page, live_server, monkeypatch, make_stream_rows(8, _LONG_TEXT))
    _receive_while_away(page, monkeypatch)
    _new_button(page).focus()

    monkeypatch.setattr(StubStreamPanel, "rows", make_stream_rows(10, _LONG_TEXT))

    expect(_entries(page)).to_have_count(5, timeout=_POLL_WAIT_MS)
    expect(_new_button(page)).to_be_focused()


def test_an_expanded_entry_stays_expanded_through_a_poll(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _polling_stream(page, live_server, monkeypatch, make_stream_rows(8, _SHORT, _FULL))
    _entry(page, 6).get_by_role("button", name="Show more").click()

    monkeypatch.setattr(StubStreamPanel, "rows", make_stream_rows(9, _SHORT, _FULL))

    expect(_entries(page)).to_have_count(4, timeout=_POLL_WAIT_MS)
    _expect_expanded(_entry(page, 6), True)
    _expect_expanded(_entry(page, 7), False)


def test_an_expanded_entry_stays_expanded_through_a_refresh(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows = make_stream_rows(8, _SHORT, _FULL)
    _refreshing_stream(page, live_server, monkeypatch, rows)
    _entry(page, 6).get_by_role("button", name="Show more").click()
    monkeypatch.setattr(StubStreamPanel, "rows", make_stream_rows(9, _SHORT, _FULL))

    _refresh(page)

    expect(_entries(page)).to_have_count(4)
    _expect_expanded(_entry(page, 6), True)


def test_focus_on_an_entry_control_survives_a_poll(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _polling_stream(page, live_server, monkeypatch, make_stream_rows(8, _SHORT, _FULL))
    button = _entry(page, 6).locator("button[aria-expanded]")
    button.focus()

    monkeypatch.setattr(StubStreamPanel, "rows", make_stream_rows(9, _SHORT, _FULL))

    expect(_entries(page)).to_have_count(4, timeout=_POLL_WAIT_MS)
    expect(button).to_be_focused()


def _count_polls(page: Page) -> list[Request]:
    """The polls sent from here on."""
    polls: list[Request] = []
    page.on(
        "request",
        lambda request: polls.append(request) if _is_poll(request) else None,
    )
    return polls


def test_no_poll_is_sent_while_audio_plays(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows = make_stream_rows(3)
    rows[2] = replace(rows[2], clip="/stub-clip.wav")
    page.route("**/stub-clip.wav", serve_silent_clip)
    _polling_stream(page, live_server, monkeypatch, rows)
    audio = page.locator("audio")
    audio.evaluate("audio => audio.play()")
    page.wait_for_function("() => document.querySelector('audio').currentTime > 0")
    polls = _count_polls(page)

    # Three ticks of the poller.
    page.wait_for_timeout(3500)

    assert not polls, "a poll was sent while audio played"
    with page.expect_request(_is_poll):
        audio.evaluate("audio => audio.pause()")


def test_no_poll_is_sent_while_a_dialog_is_open(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _polling_stream(page, live_server, monkeypatch, make_stream_rows(3))
    page.evaluate(
        """() => {
            const dialog = document.body.appendChild(document.createElement("dialog"));
            dialog.textContent = "Open";
            dialog.showModal();
        }"""
    )
    polls = _count_polls(page)

    # Three ticks of the poller.
    page.wait_for_timeout(3500)

    assert not polls, "a poll was sent while a dialog was open"
    with page.expect_request(_is_poll):
        page.keyboard.press("Escape")


def _image(route: Route) -> None:
    route.fulfill(
        body='<svg xmlns="http://www.w3.org/2000/svg" width="400" height="900"/>',
        content_type="image/svg+xml",
    )


def test_an_image_that_arrives_late_does_not_move_a_reader(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows = make_stream_rows(8, _LONG_TEXT)
    rows[7] = replace(rows[7], image="/stub-image.svg")
    monkeypatch.setattr(StubStreamPanel, "rows", rows)
    sign_in_as_staff(page, live_server)
    held = HeldRoutes(page, "**/stub-image.svg")
    # The load event waits for the image, which is held.
    page.goto(f"{live_server.url}{_PATH}", wait_until="domcontentloaded")
    held.wait_for_count(1)
    expect(_entries(page)).to_have_count(3)
    _box(page).evaluate("box => { box.scrollTop = -1200; }")
    offset = _offset(_entry(page, 6))

    _image(held.held[0][0])

    page.wait_for_function("() => document.querySelector('article img').complete")
    assert abs(_offset(_entry(page, 6)) - offset) <= 1, "the reader was moved"


def _height(locator: Locator) -> float:
    return locator.evaluate("element => element.getBoundingClientRect().height")


def _gap_below_window(locator: Locator) -> float:
    """How far the element's foot is below the window's, negative when above."""
    return locator.evaluate(
        "element => element.getBoundingClientRect().bottom - window.innerHeight"
    )


def test_the_newest_entry_is_on_screen_on_open(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(StubStreamPanel, "rows", make_stream_rows(8, _LONG_TEXT))
    sign_in_as_staff(page, live_server)

    for viewport in QA_VIEWPORTS:
        resize_viewport(page, viewport)
        page.goto(f"{live_server.url}{_PATH}")

        expect(
            _entry(page, 7), message=f"{viewport}: the newest entry is on screen"
        ).to_be_in_viewport()
        try:
            page.wait_for_function(
                """() => document.querySelector("[data-entry-stream-box]")
                    .getBoundingClientRect().bottom <= window.innerHeight + 1"""
            )
        except PlaywrightTimeoutError as error:
            raise AssertionError(
                f"{viewport}: the box ends below the window"
            ) from error
        assert_no_horizontal_overflow(page)


def test_a_short_stream_is_only_as_tall_as_its_entries(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(StubStreamPanel, "rows", make_stream_rows(2))
    _open_stream(page, live_server)

    for viewport in QA_VIEWPORTS:
        resize_viewport(page, viewport)

        content = _height(_box(page).locator("> div"))
        assert abs(_height(_box(page)) - content) <= 1, (
            f"{viewport}: the box is not as tall as its entries"
        )
        assert content < 300, f"{viewport}: the two entries are 300px tall or more"


def test_a_low_window_keeps_the_box_at_its_minimum_and_scrolls_just_enough(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(StubStreamPanel, "rows", make_stream_rows(8, _LONG_TEXT))
    page.set_viewport_size({"width": 1920, "height": 500})

    _open_stream(page, live_server)

    page.wait_for_function("window.scrollY > 0")
    assert abs(_height(_box(page)) - 384) <= 1
    assert abs(_gap_below_window(_box(page))) <= 1


def test_a_reload_from_the_top_of_a_low_window_scrolls_the_box_on_screen(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The browser put the old scroll position back after the stream had scrolled."""
    monkeypatch.setattr(StubStreamPanel, "rows", make_stream_rows(8, _LONG_TEXT))
    page.set_viewport_size({"width": 1920, "height": 1080})
    _open_stream(page, live_server)
    page.set_viewport_size({"width": 1920, "height": 500})
    assert page.evaluate("window.scrollY") == 0

    page.reload()
    # The browser restores the scroll position around the load event, so only
    # a position read well after it is the one the reader is left with.
    page.wait_for_timeout(500)

    assert abs(_gap_below_window(_box(page))) <= 1, "the box ends below the window"


def test_a_resize_keeps_the_readers_place(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(StubStreamPanel, "rows", make_stream_rows(8, _LONG_TEXT))
    page.set_viewport_size({"width": 1920, "height": 1080})
    _open_stream(page, live_server)
    _box(page).evaluate("box => { box.scrollTop = -600; }")
    top_entry = _box(page).evaluate(
        """box => Array.from(box.querySelectorAll("article")).find(
            (article) => article.getBoundingClientRect().bottom
                > box.getBoundingClientRect().top
        ).id"""
    )
    offset = _offset(page.locator(f"#{top_entry}"))
    height = _height(_box(page))

    page.set_viewport_size({"width": 1920, "height": 800})

    page.wait_for_function(
        """(height) => document.querySelector("[data-entry-stream-box]")
            .getBoundingClientRect().height < height""",
        arg=height,
    )
    assert abs(_offset(page.locator(f"#{top_entry}")) - offset) <= 1


def _side_summary(page: Page, text: str) -> Locator:
    """The toolbar's button for the Side filter, as it reads with `text`."""
    return page.locator("#stream-table summary:visible").filter(
        has_text=re.compile(rf"^\s*{text}\s*$")
    )


def _scrolled_up_stream(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    monkeypatch: pytest.MonkeyPatch,
    query: str = "",
) -> None:
    monkeypatch.setattr(StubStreamPanel, "rows", make_stream_rows(8, _LONG_TEXT))
    page.set_viewport_size({"width": 1920, "height": 1080})
    _open_stream(page, live_server, query)
    _box(page).evaluate("box => { box.scrollTop = -600; }")


def _choose_the_filter(page: Page) -> None:
    _choose_side_a(page)


def _remove_the_filter(page: Page) -> None:
    page.get_by_role("link", name="Remove Side filter").locator(
        "visible=true"
    ).click()


def _clear_the_filters(page: Page) -> None:
    page.get_by_role("link", name="Clear all").locator("visible=true").click()


@pytest.mark.parametrize(
    ("query", "change", "newest", "count"),
    [
        ("", _choose_the_filter, 6, "Showing the newest 3 of 4 stub messages"),
        (
            "?stream-side=a",
            _remove_the_filter,
            7,
            "Showing the newest 3 of 8 stub messages",
        ),
        (
            "?stream-side=a",
            _clear_the_filters,
            7,
            "Showing the newest 3 of 8 stub messages",
        ),
    ],
    ids=["choose", "remove", "clear"],
)
def test_a_filter_change_shows_the_end_and_announces_the_count(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
    query: str,
    change: Callable[[Page], None],
    newest: int,
    count: str,
) -> None:
    _scrolled_up_stream(page, live_server, monkeypatch, query)

    change(page)

    expect(page.locator("#scope-announcer")).to_have_text(count)
    expect(_entry(page, newest)).to_be_in_viewport()
    assert _distance_from_end(page) <= 2


def test_choosing_a_filter_leaves_focus_on_its_button(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _scrolled_up_stream(page, live_server, monkeypatch)

    _choose_side_a(page)

    expect(_side_summary(page, "Side: Side A")).to_be_focused()


def test_removing_a_filter_leaves_focus_on_its_button(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _scrolled_up_stream(page, live_server, monkeypatch, "?stream-side=a")

    _remove_the_filter(page)

    expect(_side_summary(page, "Side")).to_be_focused()


def test_clearing_the_filters_leaves_focus_on_the_box(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _scrolled_up_stream(page, live_server, monkeypatch, "?stream-side=a")

    _clear_the_filters(page)

    expect(_box(page)).to_be_focused()


def test_clearing_the_filters_of_an_emptied_stream_leaves_focus_on_the_region(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _open_stream(page, live_server, "?stream-side=a")
    monkeypatch.setattr(StubStreamPanel, "rows", [])

    _clear_the_filters(page)

    expect(page.locator("#stream-table")).to_be_focused()


@pytest.mark.parametrize(
    ("query", "choice"),
    [("", "Side A"), ("?stream-side=a", "Side B")],
    ids=["first-value", "another-value"],
)
def test_a_filter_from_the_phone_sheet_leaves_focus_on_the_filter_button(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    query: str,
    choice: str,
) -> None:
    resize_viewport(page, min(QA_VIEWPORTS, key=lambda viewport: viewport["width"]))
    _open_stream(page, live_server, query)
    trigger = page.get_by_role("button", name="Filter", exact=True)
    trigger.click()
    sheet = page.get_by_role("dialog", name="Filter")

    sheet.get_by_text(choice, exact=True).click()
    sheet.get_by_role("button", name="Show results").click()

    expect(page).to_have_url(re.compile("stream-side"))
    expect(trigger).to_be_focused()


def test_a_filter_change_keeps_a_matching_entry_expanded(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(StubStreamPanel, "rows", make_stream_rows(8, _SHORT, _FULL))
    _open_stream(page, live_server)
    _entry(page, 6).get_by_role("button", name="Show more").click()

    _choose_side_a(page)

    expect(_entry(page, 7)).to_have_count(0)
    _expect_expanded(_entry(page, 6), True)


_DETAILS = "A detail line. " * 30


def _detailed_rows(count: int, text: str = "Hello") -> list[StubStreamRow]:
    """Rows with both a disclosure and a longer version behind "Show more"."""
    return [
        replace(row, details=_DETAILS)
        for row in make_stream_rows(count, text, _FULL)
    ]


def _summary(entry: Locator) -> Locator:
    return entry.locator("summary")


def _expect_open(entry: Locator, is_open: bool) -> None:
    expect(entry.locator("[data-test-details]")).to_be_visible(visible=is_open)


def test_a_disclosure_opens_and_closes_in_place(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(StubStreamPanel, "rows", _detailed_rows(8, _SHORT))
    _open_stream(page, live_server, "?stream-page=2")

    for viewport in QA_VIEWPORTS:
        size = f"at {viewport['width']}px"
        resize_viewport(page, viewport)
        page.reload()
        # The newest entry sits at the box's end; the other is scrolled away from it.
        for number in (7, 3):
            entry = _entry(page, number)
            summary = _summary(entry)
            expect(summary).to_have_accessible_name(
                f"Details message-{number} at 09:0{number}"
            )
            entry.scroll_into_view_if_needed()
            _expect_open(entry, False)
            top = _top(entry)

            summary.click()
            _expect_open(entry, True)
            assert abs(_top(entry) - top) <= 1, f"the entry moved as it opened {size}"
            _expect_expanded(entry, False)
            assert_no_horizontal_overflow(page)

            summary.evaluate("summary => summary.focus({ preventScroll: true })")
            page.keyboard.press("Enter")
            _expect_open(entry, False)
            assert abs(_top(entry) - top) <= 1, f"the entry moved as it closed {size}"
            expect(summary).to_be_focused()
            expect(summary).not_to_have_css("outline-style", "none")

            page.keyboard.press("Space")
            _expect_open(entry, True)
            assert abs(_top(entry) - top) <= 1, f"the entry moved on Space {size}"
            summary.click()
            _expect_open(entry, False)


def test_an_open_disclosure_stays_open_through_swaps(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _polling_stream(page, live_server, monkeypatch, _detailed_rows(8, _SHORT))
    entry = _entry(page, 6)
    _summary(entry).click()
    _expect_open(entry, True)

    _older_link(page).click()

    expect(_entries(page)).to_have_count(6)
    _expect_open(entry, True)
    _expect_expanded(entry, False)
    _expect_open(_entry(page, 3), False)

    monkeypatch.setattr(StubStreamPanel, "rows", _detailed_rows(9, _SHORT))

    expect(_entry(page, 8)).to_be_visible(timeout=_POLL_WAIT_MS)
    _expect_open(entry, True)
    _expect_open(_entry(page, 8), False)
    _summary(entry).click()
    _expect_open(entry, False)


def test_a_disclosure_works_without_javascript(
    browser: Browser,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(StubStreamPanel, "rows", _detailed_rows(1, _SHORT))
    context = browser.new_context(java_script_enabled=False)
    page = context.new_page()
    sign_in_as_staff(page, live_server)
    page.goto(f"{live_server.url}{_PATH}")
    entry = _entry(page, 0)
    _expect_open(entry, False)

    _summary(entry).click()

    _expect_open(entry, True)
    context.close()
