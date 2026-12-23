"""Browser flow for an entry stream.

The stub stream view sits behind a login, so a `Client` signs in server-side
and its session cookie is added to the test's browser context only.
"""

from __future__ import annotations

import re

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Browser, Locator, Page, Request, expect

from django.contrib.sites.models import Site
from django.urls import reverse

from tests.playwright.assertions import assert_canvas_holds_only_boxes
from tests.playwright.helpers import (
    QA_VIEWPORTS,
    HeldRoutes,
    assert_no_horizontal_overflow,
    resize_viewport,
    sign_in_as_staff,
)
from tests.stub_panels import StubStreamPanel, make_stream_rows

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
            button.scroll_into_view_if_needed()
            _expect_expanded(entry, False)
            top = _top(entry)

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


def test_a_failed_load_older_says_so_until_it_is_retried(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
) -> None:
    _open_stream(page, live_server)
    page.route("**/stub-stream?stream-page=2", lambda route: route.fulfill(status=500))
    error = page.locator("#stream-table").get_by_role("alert")
    expect(error).to_be_hidden()

    _older_link(page).click()

    expect(error).to_have_text("Older stub messages did not load. Try again.")
    expect(_entries(page)).to_have_count(3)
    for viewport in QA_VIEWPORTS:
        resize_viewport(page, viewport)
        assert_no_horizontal_overflow(page)

    page.unroute("**/stub-stream?stream-page=2")
    held = HeldRoutes(page, "**/stub-stream**", only=_is_older)
    _older_link(page).click()
    held.wait_for_count(1)
    expect(error).to_be_hidden()
    held.release(0)
    expect(_entries(page)).to_have_count(6)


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
