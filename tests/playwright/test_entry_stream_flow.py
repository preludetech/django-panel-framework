"""Browser flows for an entry stream: opening it, reading back, new entries
arriving, filtering, and the same page with JavaScript off.

The stub stream view sits behind a login, so a `Client` signs in server-side
and its session cookie is added to the test's browser context only.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from dataclasses import replace

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Browser, Locator, Page, Request, Route, expect

from django.contrib.sites.models import Site
from django.urls import reverse

from panel_framework.filters import ChoiceFilter, DateRangeFilter, TableFilter
from tests.playwright.assertions import assert_canvas_holds_only_boxes
from tests.playwright.helpers import (
    QA_VIEWPORTS,
    HeldRoutes,
    assert_no_horizontal_overflow,
    resize_viewport,
    sign_in_as_staff,
    stop_clock,
)
from tests.stub_panels import (
    StubEntryStream,
    StubStreamPanel,
    StubStreamRow,
    make_stream_rows,
)

pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]

_PHONE, _TABLET, _DESKTOP = QA_VIEWPORTS
# Long enough that three entries are taller than the box at every viewport.
_LONG_TEXT = "A sentence that fills the line. " * 60 + "unbroken" * 40
_SHORT = "The short version."
_FULL = "The long version. " * 60
_DETAILS = "A detail line. " * 30
_NEW_LABEL = "Fresh stubs"
# Longer than the stream's poll interval in these tests, several times over.
_POLL_WAIT_MS = 6000
# Where the box sits for a reader who has scrolled up from its end.
_AWAY = -150


def _address(live_server: pytest_django.live_server_helper.LiveServer) -> str:
    path = reverse("panel_framework_test:stream", kwargs={"path_string": "stub-stream"})
    return f"{live_server.url}{path}"


@pytest.fixture
def stream_url(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
) -> str:
    """The stream's address, with `page` signed in and not yet there."""
    sign_in_as_staff(page, live_server)
    return _address(live_server)


@pytest.fixture
def page_without_javascript(
    browser: Browser,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
) -> Iterator[Page]:
    context = browser.new_context(java_script_enabled=False)
    page = context.new_page()
    sign_in_as_staff(page, live_server)
    yield page
    context.close()


def _set_rows(monkeypatch: pytest.MonkeyPatch, rows: list[StubStreamRow]) -> None:
    monkeypatch.setattr(StubStreamPanel, "rows", rows)


def _edit(
    monkeypatch: pytest.MonkeyPatch, rows: list[StubStreamRow], number: int, text: str
) -> None:
    """Change the text of one entry, adding none."""
    _set_rows(
        monkeypatch,
        [replace(row, text=text) if row.pk == number else row for row in rows],
    )


def _box(page: Page) -> Locator:
    return page.locator("[data-entry-stream-box]")


def _entries(page: Page) -> Locator:
    return page.locator("article[data-entry]")


def _entry(page: Page, number: int) -> Locator:
    return page.locator(f"#stream-table-entry-{number}")


def _older_link(page: Page) -> Locator:
    return page.locator("[data-entry-stream-older]")


def _new_button(page: Page) -> Locator:
    return page.locator("[data-entry-stream-new]")


def _status(page: Page) -> Locator:
    return page.locator("[data-entry-stream-status]")


def _section(page: Page) -> Locator:
    """The panel's section, which carries htmx's class while its own request,
    a poll or a refresh, runs."""
    return page.locator("section[data-panel]")


_RUNNING = re.compile("htmx-request")


def _top(locator: Locator) -> float:
    return locator.evaluate("element => element.getBoundingClientRect().top")


def _height(locator: Locator) -> float:
    return locator.evaluate("element => element.getBoundingClientRect().height")


def _offset(entry: Locator) -> float:
    """How far below the top of the box the entry starts."""
    return entry.evaluate(
        """article => article.getBoundingClientRect().top
            - article.closest("[data-entry-stream-box]").getBoundingClientRect().top"""
    )


def _gap_below_window(locator: Locator) -> float:
    """How far the element's foot is below the window's, negative when above."""
    return locator.evaluate(
        "element => element.getBoundingClientRect().bottom - window.innerHeight"
    )


def _distance_from_end(page: Page) -> float:
    return abs(_box(page).evaluate("box => box.scrollTop"))


def _scroll_box(page: Page, to: int) -> None:
    _box(page).evaluate("(box, to) => { box.scrollTop = to; }", to)


def _expect_at_end(page: Page, step: str) -> None:
    """The box scrolls, and its newest entry's foot is the part on screen."""
    overflows, gap = _box(page).evaluate(
        """box => {
            const last = Array.from(box.querySelectorAll("article")).at(-1);
            return [
                box.scrollHeight > box.clientHeight,
                box.getBoundingClientRect().bottom - last.getBoundingClientRect().bottom,
            ];
        }"""
    )
    assert overflows, f"{step}: the entries do not fill the box"
    assert 0 <= gap <= 24, f"{step}: the box is {gap}px away from its end"


def _expect_in_place(page: Page, entry: Locator, offset: float, step: str) -> None:
    """A reader who is away from the end has not moved."""
    moved = abs(_offset(entry) - offset)
    assert moved <= 1, f"{step}: the reader was moved {moved}px"
    assert _distance_from_end(page) > 2, f"{step}: the reader was taken to the end"


def _expect_side_offsets(page: Page) -> None:
    """Each side's entries reach their own edge of the list and not the other."""
    spaces: dict[str, list[float]] = _box(page).evaluate(
        """box => Object.fromEntries(["start", "end"].map(placement => {
            const entry = box.querySelector(`article[data-placement=${placement}]`);
            const list = entry.closest("ol").getBoundingClientRect();
            const bounds = entry.getBoundingClientRect();
            return [placement, [bounds.left - list.left, list.right - bounds.right]];
        }))"""
    )
    start_left, start_right = spaces["start"]
    end_left, end_right = spaces["end"]
    assert start_left < 1 < 8 < start_right, f"the start side is not offset: {spaces}"
    assert end_right < 1 < 8 < end_left, f"the end side is not offset: {spaces}"


def test_the_box_opens_at_its_end_and_fits_the_window(
    page: Page, stream_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set_rows(monkeypatch, make_stream_rows(8, _LONG_TEXT))

    for viewport in QA_VIEWPORTS:
        size = f"at {viewport['width']}px"
        resize_viewport(page, viewport)
        page.goto(stream_url)

        expect(
            _entry(page, 7), f"{size}: the newest entry is off screen"
        ).to_be_in_viewport()
        page.wait_for_function(
            """() => document.querySelector("[data-entry-stream-box]")
                .getBoundingClientRect().bottom <= window.innerHeight + 1"""
        )
        _expect_at_end(page, size)
        assert_no_horizontal_overflow(page)
        assert_canvas_holds_only_boxes(page)
        if viewport == _PHONE:
            _expect_side_offsets(page)

    # Making the window lower keeps the reader's place.
    _scroll_box(page, -600)
    top_entry = _box(page).evaluate(
        """box => Array.from(box.querySelectorAll("article")).find(
            (article) => article.getBoundingClientRect().bottom
                > box.getBoundingClientRect().top
        ).id"""
    )
    first_in_view = page.locator(f"#{top_entry}")
    offset, height = _offset(first_in_view), _height(_box(page))
    page.set_viewport_size({"width": 1920, "height": 800})
    page.wait_for_function(
        """(height) => document.querySelector("[data-entry-stream-box]")
            .getBoundingClientRect().height < height""",
        arg=height,
    )
    _expect_in_place(page, first_in_view, offset, "in a lower window")

    # A window too low for the box: the box stops shrinking, and the page
    # scrolls just far enough to show its foot.
    page.set_viewport_size({"width": 1920, "height": 500})
    page.goto(stream_url)
    page.wait_for_function("window.scrollY > 0")
    gap = _gap_below_window(_box(page))
    assert abs(gap) <= 1, f"the box's foot is {gap}px below a low window's"
    lowest = _height(_box(page))
    page.set_viewport_size({"width": 1920, "height": 400})
    page.goto(stream_url)
    page.wait_for_function("window.scrollY > 0")
    assert _height(_box(page)) == lowest, "the box has no minimum height"


def test_a_reload_from_the_top_of_a_low_window_scrolls_the_box_on_screen(
    page: Page, stream_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The browser put the old scroll position back after the stream had scrolled."""
    _set_rows(monkeypatch, make_stream_rows(8, _LONG_TEXT))
    page.set_viewport_size({"width": 1920, "height": 1080})
    page.goto(stream_url)
    page.set_viewport_size({"width": 1920, "height": 500})
    assert page.evaluate("window.scrollY") == 0

    page.reload()
    # The browser restores the scroll position around the load event, so only
    # a position read some frames after it is the one the reader is left with.
    page.evaluate(
        """async () => {
            for (let frame = 0; frame < 10; frame += 1) {
                await new Promise(resolve => requestAnimationFrame(resolve));
            }
        }"""
    )

    assert abs(_gap_below_window(_box(page))) <= 1, "the box ends below the window"


def test_a_short_stream_is_only_as_tall_as_its_entries(
    page: Page, stream_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set_rows(monkeypatch, make_stream_rows(2))
    page.goto(stream_url)

    for viewport in QA_VIEWPORTS:
        resize_viewport(page, viewport)

        content = _height(_box(page).locator("> div"))
        assert abs(_height(_box(page)) - content) <= 1, (
            f"{viewport}: the box is not as tall as its entries"
        )
        assert content < 300, f"{viewport}: the two entries are 300px tall or more"


def _image(route: Route) -> None:
    route.fulfill(
        body='<svg xmlns="http://www.w3.org/2000/svg" width="400" height="900"/>',
        content_type="image/svg+xml",
    )


def test_an_image_that_arrives_late_does_not_move_a_reader(
    page: Page, stream_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = make_stream_rows(8, _LONG_TEXT)
    rows[7] = replace(rows[7], image="/stub-image.svg")
    _set_rows(monkeypatch, rows)
    held = HeldRoutes(page, "**/stub-image.svg")
    # The load event waits for the image, which is held.
    page.goto(stream_url, wait_until="domcontentloaded")
    held.wait_for_count(1)
    expect(_entries(page)).to_have_count(3)
    _scroll_box(page, -1200)
    offset = _offset(_entry(page, 6))

    _image(held.held[0][0])

    page.wait_for_function("() => document.querySelector('article img').complete")
    _expect_in_place(page, _entry(page, 6), offset, "once the image arrived")


def _toggle(entry: Locator) -> Locator:
    """The control that swaps the entry's short version for its full one."""
    return entry.locator("[data-entry-toggle]")


def _summary(entry: Locator) -> Locator:
    """The control of the entry's disclosure."""
    return entry.locator("[data-entry-disclosure] > summary")


def _expect_expanded(entry: Locator, expanded: bool, step: str) -> None:
    label = _toggle(entry).locator("[data-entry-toggle-label]")
    words = label.get_attribute(
        "data-expanded-text" if expanded else "data-collapsed-text"
    )
    expect(_toggle(entry), step).to_have_attribute(
        "aria-expanded", str(expanded).lower()
    )
    expect(label, f"{step}: the button's words").to_have_text(words or "")
    expect(entry.locator("[data-entry-short]"), step).to_be_visible(
        visible=not expanded
    )
    expect(entry.locator("[data-entry-full]"), step).to_be_visible(visible=expanded)


def _expect_disclosed(entry: Locator, disclosed: bool, step: str) -> None:
    expect(entry.locator("[data-test-details]"), step).to_be_visible(visible=disclosed)


def _check_opens_in_place(
    page: Page,
    entry: Locator,
    control: Locator,
    expect_open: Callable[[Locator, bool, str], None],
    where: str,
) -> None:
    """The control opens and closes its part of the entry by mouse and by
    keyboard, and the entry's top stays where it is."""
    # All of the closed entry, so its top is in the box's view.
    entry.scroll_into_view_if_needed()
    expect_open(entry, False, f"{where}: closed at first")
    top = _top(entry)
    assert top >= _top(_box(page)) - 1, f"{where}: the entry starts above the box"

    def expect_state(is_open: bool, action: str) -> None:
        expect_open(entry, is_open, f"{where}: {action}")
        moved = abs(_top(entry) - top)
        assert moved <= 1, f"{where}: the entry moved {moved}px on {action}"

    control.click()
    expect_state(True, "a click to open")
    assert_no_horizontal_overflow(page)

    control.evaluate("control => control.focus({ preventScroll: true })")
    page.keyboard.press("Enter")
    expect_state(False, "Enter to close")
    expect(control, f"{where}: focus was lost").to_be_focused()

    page.keyboard.press("Space")
    expect_state(True, "Space to open")
    control.click()
    expect_open(entry, False, f"{where}: a click to close")


def _detailed_rows(count: int) -> list[StubStreamRow]:
    """Rows with both a disclosure and a full version."""
    return [
        replace(row, details=_DETAILS) for row in make_stream_rows(count, _SHORT, _FULL)
    ]


def test_an_entrys_longer_content_opens_and_closes_in_place(
    page: Page, stream_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set_rows(monkeypatch, _detailed_rows(8))
    page.goto(f"{stream_url}?stream-page=2")

    for viewport in QA_VIEWPORTS:
        resize_viewport(page, viewport)
        page.reload()
        # The newest entry sits at the box's end; the other is scrolled away from it.
        for number in (7, 3):
            where = f"entry {number} at {viewport['width']}px"
            entry = _entry(page, number)
            expect(_summary(entry), where).to_have_accessible_name(
                f"Details message-{number} at 09:0{number}"
            )

            _check_opens_in_place(
                page, entry, _toggle(entry), _expect_expanded, f"{where}, toggle"
            )
            _check_opens_in_place(
                page, entry, _summary(entry), _expect_disclosed, f"{where}, disclosure"
            )

            # The disclosure shows its keyboard focus, and opens apart from
            # the full version.
            page.keyboard.press("Enter")
            expect(_summary(entry), where).not_to_have_css("outline-style", "none")
            _expect_expanded(entry, False, f"{where}: only the disclosure is open")
            _summary(entry).click()


def test_closing_a_tall_entry_from_its_foot_leaves_it_in_view(
    page: Page, stream_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The box kept the entry's top where it was, far above the box, so the
    short entry ended up out of sight."""
    # The entries after the tall one fill the box, so it can reach the box's top.
    rows = make_stream_rows(8, _LONG_TEXT)
    rows[4] = replace(rows[4], text=_SHORT, more=_FULL * 10)
    _set_rows(monkeypatch, rows)
    page.goto(f"{stream_url}?stream-page=2")

    for viewport in QA_VIEWPORTS:
        size = f"at {viewport['width']}px"
        resize_viewport(page, viewport)
        page.reload()
        entry = _entry(page, 4)
        button = _toggle(entry)
        button.scroll_into_view_if_needed()
        button.click()
        _expect_expanded(entry, True, size)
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

        _expect_expanded(entry, False, size)
        assert abs(_top(entry) - _top(_box(page))) <= 1, (
            f"the closed entry is not at the box's top {size}"
        )
        assert page.evaluate("window.scrollY") == scrolled, f"the page moved {size}"
        expect(button, size).to_be_focused()
        expect(button, size).to_be_in_viewport()


def test_the_stream_works_without_javascript(
    page_without_javascript: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    page = page_without_javascript
    rows = make_stream_rows(8, _LONG_TEXT)
    rows[6] = replace(rows[6], text=_SHORT, more=_FULL, details=_DETAILS)
    _set_rows(monkeypatch, rows)

    page.goto(_address(live_server))

    _expect_at_end(page, "on opening")
    entry = _entry(page, 6)
    expect(entry.locator("[data-entry-full]"), "the full version").to_be_visible()
    expect(entry.locator("[data-entry-short]"), "the short version").to_be_hidden()
    expect(_toggle(entry), "a toggle that cannot work").to_be_hidden()

    _expect_disclosed(entry, False, "before a click on the disclosure")
    _summary(entry).click()
    _expect_disclosed(entry, True, "after a click on the disclosure")

    _older_link(page).click()
    expect(page).to_have_url(f"{_address(live_server)}?stream-page=2")
    expect(_entries(page)).to_have_count(6)
    _expect_at_end(page, "after loading older entries")


def _expect_older_loaded(page: Page, shown: int, was_oldest: int, added: int) -> None:
    """`shown` entries show, focus is on the one that was the oldest, and the
    status line counts the ones `added` before it."""
    noun = StubEntryStream.noun_singular if added == 1 else StubEntryStream.noun
    step = f"with {shown} entries showing"
    expect(_entries(page)).to_have_count(shown)
    expect(_entry(page, was_oldest), f"{step}: focus").to_be_focused()
    expect(_status(page), f"{step}: status").to_have_text(
        re.compile(rf"^{added}\b.*\b{noun}\b")
    )


def test_loading_older_entries_keeps_the_readers_place(
    page: Page, stream_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One reader loads page after page, from the end, from part way up and
    from the top, while entries also arrive, and then goes back."""
    _set_rows(monkeypatch, make_stream_rows(23, _LONG_TEXT))
    resize_viewport(page, _DESKTOP)
    before = f"{stream_url}?came-from=here"
    page.goto(before)
    page.goto(stream_url)
    newest = _entry(page, 22)

    # From the end and from part way up. A real click would first scroll the
    # link, at the top of the box, into view.
    _older_link(page).dispatch_event("click")
    _expect_older_loaded(page, 6, was_oldest=20, added=3)
    _expect_at_end(page, "from the end")

    _scroll_box(page, _AWAY)
    offset = _offset(newest)
    _older_link(page).dispatch_event("click")
    _expect_older_loaded(page, 9, was_oldest=17, added=3)
    _expect_in_place(page, newest, offset, "from part way up")

    # From the top, at each width.
    for viewport, oldest in zip(QA_VIEWPORTS, (14, 11, 8), strict=True):
        resize_viewport(page, viewport)
        _older_link(page).scroll_into_view_if_needed()
        was_oldest = _entry(page, oldest)
        offset = _offset(was_oldest)
        _older_link(page).click()
        expect(_entry(page, oldest - 3)).to_be_attached()
        _expect_in_place(
            page, was_oldest, offset, f"from the top at {viewport['width']}px"
        )
        assert_no_horizontal_overflow(page)

    # Another entry comes in with the older ones, first for a reader away from
    # the end, who is offered a way there, then for one at the end.
    _scroll_box(page, _AWAY)
    offset = _offset(newest)
    _set_rows(monkeypatch, make_stream_rows(24, _LONG_TEXT))
    _older_link(page).dispatch_event("click")
    expect(_entry(page, 23)).to_be_attached()
    expect(_new_button(page), "a new entry out of view").to_be_visible()
    _expect_in_place(page, newest, offset, "with an arrival, away from the end")

    _scroll_box(page, 0)
    expect(_new_button(page), "scrolled to the end").to_be_hidden()
    _set_rows(monkeypatch, make_stream_rows(25, _LONG_TEXT))
    _older_link(page).dispatch_event("click")
    expect(_entry(page, 24)).to_be_attached()
    expect(_new_button(page), "a new entry in view").to_be_hidden()
    _expect_at_end(page, "with an arrival, at the end")

    # The last one, by keyboard.
    _older_link(page).focus()
    page.keyboard.press("Enter")
    _expect_older_loaded(page, 25, was_oldest=1, added=1)
    expect(page).to_have_url(re.compile(r"\?stream-page=\d+$"))

    page.go_back()
    expect(page, "loading older entries added history steps").to_have_url(before)


def _is_older(request: Request) -> bool:
    return "stream-page" in request.url


def _entry_tops_in_the_box(page: Page) -> list[float]:
    """How far down the box each entry starts. The package's own toast regions are
    in the page flow, so a toast moves the box itself down the window."""
    return [_offset(entry) for entry in _entries(page).all()]


def test_a_failed_load_older_says_so_in_a_toast_until_it_is_retried(
    page: Page, stream_url: str
) -> None:
    """The message used to be a callout inside the box, pushing the entries down."""
    page.goto(stream_url)
    older_requests: list[Request] = []
    page.on(
        "request",
        lambda request: older_requests.append(request) if _is_older(request) else None,
    )
    pattern = "**/stub-stream?stream-page=2"
    toasts = page.locator("#toast-region-assertive > *")
    link = _older_link(page)
    link.scroll_into_view_if_needed()
    before = _entry_tops_in_the_box(page)

    page.route(pattern, lambda route: route.fulfill(status=500))
    link.click()
    expect(toasts, "a server error").to_have_count(1)
    expect(toasts).to_contain_text(StubEntryStream.noun)
    expect(_entries(page)).to_have_count(3)
    assert _entry_tops_in_the_box(page) == before, "the failure moved the entries"

    with page.expect_request_finished(_is_older):
        link.click()
    expect(toasts, "a second failure replaces the first toast").to_have_count(1)
    for viewport in QA_VIEWPORTS:
        resize_viewport(page, viewport)
        assert_no_horizontal_overflow(page)

    page.unroute(pattern)
    page.route(pattern, lambda route: route.abort())
    # The click takes the toast away, so the one that shows is a new one.
    link.click()
    expect(toasts, "a server that cannot be reached").to_have_count(1)
    page.unroute(pattern)

    held = HeldRoutes(page, "**/stub-stream**", only=_is_older)
    older_requests.clear()
    link.click()
    held.wait_for_count(1)
    expect(toasts, "the retry left the toast up").to_have_count(0)
    expect(link.locator("[data-older-loading]")).to_be_visible()
    expect(link.locator("[data-older-label]")).to_be_hidden()
    link.click()
    held.release_all_and_stop_holding()
    expect(_entries(page)).to_have_count(6)
    assert len(older_requests) == 1, "a second click sent another request"


def _is_poll(request: Request) -> bool:
    return "x-panel-poll-marker" in request.headers


def _is_filter(request: Request) -> bool:
    return "stream-side" in request.url


def _is_event_refresh(request: Request) -> bool:
    return "x-panel-event-refresh" in request.headers


def _refresh(page: Page) -> None:
    page.evaluate("htmx.trigger(document.body, 'streamChanged')")


def _side_button(page: Page) -> Locator:
    """The toolbar's button for the Side filter."""
    return page.locator("#stream-table summary:visible", has_text="Side")


def _choose_side_a(page: Page) -> None:
    _side_button(page).click()
    page.locator("#stream-table a[data-filter-option]:visible").get_by_text(
        "Side A", exact=True
    ).click()


@pytest.fixture
def polled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(StubStreamPanel, "poll_seconds", 1)
    monkeypatch.setattr(StubStreamPanel, "poll_prompt_label", _NEW_LABEL)
    # An entry's text stands for what can change in place, as a status does.
    monkeypatch.setattr(
        StubStreamPanel, "get_poll_row_marker", lambda self, row: row.text
    )


@pytest.fixture
def refreshed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(StubStreamPanel, "refresh_events", ("streamChanged",))


@pytest.mark.usefixtures("polled")
def test_a_poll_answered_during_load_older_is_not_swapped_in(
    page: Page, stream_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    page.goto(stream_url)
    polls = HeldRoutes(page, "**/stub-stream**", fetch=True, only=_is_poll)
    _set_rows(monkeypatch, make_stream_rows(9))
    polls.wait_for_count(1)
    expect(_section(page)).to_have_class(_RUNNING)
    link = _older_link(page)
    expect(
        link.locator("[data-older-loading]"), "a poll shows the link as loading"
    ).to_be_hidden()
    expect(link.locator("[data-older-label]")).to_be_visible()
    older = HeldRoutes(page, "**/stub-stream**", fetch=True, only=_is_older)
    link.click()
    older.wait_for_count(1)

    polls.release(0)
    expect(_section(page), "the poll is over").not_to_have_class(_RUNNING)
    expect(_entries(page)).to_have_count(3)
    polls.open = True
    older.release(0)

    expect(_entry(page, 3)).to_be_visible()


@pytest.mark.usefixtures("polled")
def test_a_poll_answered_during_a_filter_change_is_not_swapped_in(
    page: Page, stream_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    page.goto(stream_url)
    polls = HeldRoutes(page, "**/stub-stream**", fetch=True, only=_is_poll)
    _set_rows(monkeypatch, make_stream_rows(9))
    polls.wait_for_count(1)
    filtered = HeldRoutes(page, "**/stub-stream**", fetch=True, only=_is_filter)
    _choose_side_a(page)
    filtered.wait_for_count(1)

    polls.release(0)
    expect(_section(page), "the poll is over").not_to_have_class(_RUNNING)
    expect(_entry(page, 8)).to_have_count(0)
    polls.open = True
    filtered.release(0)

    expect(_entry(page, 4)).to_be_visible()
    expect(_entry(page, 7)).to_have_count(0)


@pytest.mark.usefixtures("refreshed")
def test_a_refresh_dropped_during_load_older_is_sent_again(
    page: Page, stream_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    page.goto(stream_url)
    older = HeldRoutes(page, "**/stub-stream**", fetch=True, only=_is_older)
    _older_link(page).click()
    older.wait_for_count(1)
    # The held answer to the link was rendered before this entry existed.
    _set_rows(monkeypatch, make_stream_rows(9))
    refreshes = HeldRoutes(page, "**/stub-stream**", fetch=True, only=_is_event_refresh)
    _refresh(page)
    refreshes.wait_for_count(1)

    refreshes.release(0)
    expect(_section(page), "the refresh is over").not_to_have_class(_RUNNING)
    expect(_entries(page)).to_have_count(3)
    older.release(0)

    refreshes.wait_for_count(2)
    refreshes.release(1)
    expect(_entry(page, 8)).to_be_visible()
    expect(_entry(page, 3)).to_be_visible()


@pytest.mark.usefixtures("polled")
def test_polls_announce_new_entries_without_moving_the_reader(
    page: Page, stream_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # From the widest down: widening shortens the entries, which can bring the
    # end into view and so put the button away.
    resize_viewport(page, _DESKTOP)

    def show(count: int, edited: str) -> None:
        _edit(monkeypatch, make_stream_rows(count, _LONG_TEXT), 6, edited)

    show(8, "Not edited.")
    page.goto(stream_url)
    new_button, status, reading = _new_button(page), _status(page), _entry(page, 7)

    # Entries that change in place are no news, at the end or away from it.
    show(8, "First edit.")
    expect(_entry(page, 6)).to_contain_text("First edit.", timeout=_POLL_WAIT_MS)
    _expect_at_end(page, "after an edit")
    _scroll_box(page, _AWAY)
    offset = _offset(reading)
    show(8, "Second edit.")
    expect(_entry(page, 6)).to_contain_text("Second edit.", timeout=_POLL_WAIT_MS)
    _expect_in_place(page, reading, offset, "after an edit")
    # By the next poll an announcement of the last one would have been written.
    with page.expect_request(_is_poll):
        pass
    expect(status, "an edit was announced").to_have_text("")
    expect(new_button, "an edit offered new entries").to_be_hidden()

    # A new entry, for a reader away from the end.
    show(9, "Second edit.")
    expect(_entries(page)).to_have_count(4, timeout=_POLL_WAIT_MS)
    expect(status).to_have_text(_NEW_LABEL)
    expect(new_button, "away from the end").to_be_visible()
    _expect_in_place(page, reading, offset, "after a new entry")
    for viewport in reversed(QA_VIEWPORTS):
        resize_viewport(page, viewport)
        assert_no_horizontal_overflow(page)
    assert new_button.evaluate(
        "button => getComputedStyle(button.parentElement).backgroundColor"
    ) not in ("rgba(0, 0, 0, 0)", "transparent"), "entries show through the button"

    # The button keeps focus when another arrives, then leads to the end.
    new_button.focus()
    show(10, "Second edit.")
    expect(_entries(page)).to_have_count(5, timeout=_POLL_WAIT_MS)
    expect(new_button, "after the next poll").to_be_focused()
    new_button.click()
    _expect_at_end(page, "after the button")
    expect(new_button, "after its click").to_be_hidden()
    expect(_box(page), "the button's focus went nowhere").to_be_focused()

    # A new entry, for a reader at the end.
    status.evaluate("status => { status.textContent = ''; }")
    show(11, "Second edit.")
    expect(_entries(page)).to_have_count(6, timeout=_POLL_WAIT_MS)
    expect(status, "at the end").to_have_text(_NEW_LABEL)
    expect(new_button, "at the end").to_be_hidden()
    _expect_at_end(page, "after a new entry")


@pytest.mark.usefixtures("refreshed")
def test_a_refresh_goes_to_the_end_only_for_a_new_entry(
    page: Page, stream_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def rows(count: int) -> list[StubStreamRow]:
        made = make_stream_rows(count, _LONG_TEXT)
        made[6] = replace(made[6], text=_SHORT, more=_FULL)
        made[7] = replace(made[7], action="Pin", action_menu=True)
        return made

    _set_rows(monkeypatch, rows(8))
    page.goto(stream_url)
    reading, expanded = _entry(page, 7), _entry(page, 6)
    _toggle(expanded).click()

    _scroll_box(page, 0)
    _edit(monkeypatch, rows(8), 5, "First edit.")
    _refresh(page)
    expect(_entry(page, 5)).to_contain_text("First edit.")
    _expect_at_end(page, "an edit, at the end")

    _scroll_box(page, _AWAY)
    offset = _offset(reading)
    _edit(monkeypatch, rows(8), 5, "Second edit.")
    _refresh(page)
    expect(_entry(page, 5)).to_contain_text("Second edit.")
    _expect_in_place(page, reading, offset, "an edit, away from the end")
    expect(_new_button(page), "an edit offered new entries").to_be_hidden()

    _set_rows(monkeypatch, rows(9))
    _refresh(page)
    expect(_entries(page)).to_have_count(4)
    _expect_at_end(page, "a new entry, away from the end")
    expect(_new_button(page), "the reader is at the new entry").to_be_hidden()

    _set_rows(monkeypatch, rows(10))
    _refresh(page)
    expect(_entries(page)).to_have_count(5)
    _expect_at_end(page, "a new entry, at the end")
    _expect_expanded(expanded, True, "after four refreshes")

    # A button that a refresh renames is found again by its id.
    button = page.locator("#stream-action-7")
    button.focus()
    _set_rows(
        monkeypatch,
        [replace(row, action="Unpin") if row.pk == 7 else row for row in rows(10)],
    )
    _refresh(page)
    expect(button).to_have_text("Unpin")
    expect(button, "the renamed button lost the focus").to_be_focused()

    menu_button = page.get_by_role("button", name="Entry actions")
    menu_button.focus()
    _set_rows(monkeypatch, rows(10))
    _refresh(page)
    expect(button).to_have_text("Pin")
    expect(menu_button, "the menu's button lost the focus").to_be_focused()
    button.focus()

    # A disabled button cannot hold the focus, so the box takes it.
    _set_rows(
        monkeypatch,
        [
            replace(row, action="Sent", action_disabled=True) if row.pk == 7 else row
            for row in rows(10)
        ],
    )
    _refresh(page)
    expect(button).to_be_disabled()
    expect(_box(page), "the focus was dropped").to_be_focused()


def test_an_entrys_menu_closes_when_a_box_around_it_scrolls(
    page: Page, stream_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = make_stream_rows(8, _LONG_TEXT)
    rows[6] = replace(rows[6], menu=True)
    _set_rows(monkeypatch, rows)
    page.goto(stream_url)
    trigger = page.get_by_role("button", name="Entry menu")
    menu = page.get_by_role("menu", name="Entry menu")

    # The click first scrolls the box to bring the button into view.
    _scroll_box(page, 0)
    trigger.click()
    expect(menu, "the scroll to the button closed the menu").to_be_visible()

    # Neither the menu's own scroll nor a box that has not moved closes it.
    menu.evaluate("menu => menu.parentElement.dispatchEvent(new Event('scroll'))")
    _box(page).evaluate("box => box.dispatchEvent(new Event('scroll'))")
    page.evaluate(
        "() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))"
    )
    expect(menu).to_be_visible()

    _box(page).evaluate("box => { box.scrollTop -= 20; }")
    expect(menu, "a scroll of the box").to_be_hidden()

    page.evaluate("document.body.style.paddingBottom = '200vh'")
    trigger.click()
    expect(menu).to_be_visible()
    page.evaluate("window.scrollBy(0, 50)")
    expect(menu, "a scroll of the page").to_be_hidden()


@pytest.mark.usefixtures("polled")
def test_what_a_reader_opened_stays_open_through_swaps(
    page: Page, stream_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set_rows(monkeypatch, _detailed_rows(8))
    page.goto(stream_url)
    expanded, disclosed = _entry(page, 6), _entry(page, 5)
    _toggle(expanded).click()
    _summary(disclosed).click()

    def expect_both_as_left(step: str) -> None:
        _expect_expanded(expanded, True, step)
        _expect_disclosed(expanded, False, step)
        _expect_disclosed(disclosed, True, step)
        _expect_expanded(disclosed, False, step)

    _older_link(page).click()
    expect(_entries(page)).to_have_count(6)
    expect_both_as_left("after loading older entries")
    _expect_expanded(_entry(page, 3), False, "an older entry")
    _expect_disclosed(_entry(page, 3), False, "an older entry")

    _toggle(expanded).focus()
    _set_rows(monkeypatch, _detailed_rows(9))
    expect(_entry(page, 8)).to_be_attached(timeout=_POLL_WAIT_MS)
    expect_both_as_left("after a poll")
    _expect_expanded(_entry(page, 8), False, "a new entry")
    _expect_disclosed(_entry(page, 8), False, "a new entry")
    expect(_toggle(expanded), "a poll took the focus").to_be_focused()

    _toggle(expanded).click()
    _expect_expanded(expanded, False, "closed after the swaps")
    _summary(disclosed).click()
    _expect_disclosed(disclosed, False, "closed after the swaps")


def _expect_a_new_view(page: Page, newest: int, step: str) -> None:
    """The stream shows its end, and the count was announced."""
    expect(_entries(page).last, step).to_have_id(f"stream-table-entry-{newest}")
    expect(_entry(page, newest), step).to_be_in_viewport()
    _expect_at_end(page, step)
    expect(page.locator("#scope-announcer"), step).to_have_text(
        page.locator("[data-entry-count]").inner_text()
    )


def _filter_from_the_sheet(page: Page, choice: str, parameter: str) -> None:
    """Add a value from the phone's filter sheet, which gives focus back to the
    button that opens it."""
    trigger = page.locator("#stream-table [data-table-sheet-trigger]")
    trigger.click()
    sheet = page.locator("dialog#stream-sheet")
    sheet.get_by_text(choice, exact=True).click()
    sheet.locator("button[type=submit]").click()
    expect(page).to_have_url(re.compile(parameter))
    expect(trigger, f"after {choice} from the sheet").to_be_focused()


def _expect_remove_target(link: Locator, step: str) -> None:
    """A chip's remove link takes clicks over at least 24px each way without
    making the chip taller or covering the label or chevron beside it."""
    chip = link.locator("xpath=..")
    box = link.bounding_box()
    chip_box = chip.bounding_box()
    label_box = chip.locator(":scope > span").bounding_box()
    assert box is not None
    assert chip_box is not None
    assert label_box is not None
    assert box["width"] >= 24, f"{step}: {box}"
    assert box["height"] >= 24, f"{step}: {box}"
    assert chip_box["height"] == pytest.approx(28, abs=0.5), f"{step}: {chip_box}"
    assert label_box["x"] + label_box["width"] <= box["x"] + 0.5, f"{step}: label"
    chevron = chip.locator(":scope > svg[data-icon=dropdown]")
    if chevron.count():
        chevron_box = chevron.bounding_box()
        assert chevron_box is not None
        assert box["x"] + box["width"] <= chevron_box["x"] + 0.5, f"{step}: chevron"


def test_filtering_shows_the_end_and_keeps_focus_on_the_filter(
    page: Page, stream_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = make_stream_rows(8, _LONG_TEXT)
    rows[6] = replace(rows[6], more=_FULL)
    _set_rows(monkeypatch, rows)
    # A second filter, which the toolbar keeps under "Add filter" until used.
    filters = StubEntryStream.get_filters()
    filters.append(ChoiceFilter("sender", "Sender", choices=[("x", "Sender X")]))
    monkeypatch.setattr(StubEntryStream, "get_filters", lambda: filters)
    resize_viewport(page, _DESKTOP)
    page.goto(stream_url)
    _toggle(_entry(page, 6)).click()
    clear = page.locator("#stream-table [data-clear-filters]:visible")

    _scroll_box(page, -600)
    _choose_side_a(page)
    _expect_a_new_view(page, 6, "a filter chosen")
    expect(_side_button(page)).to_contain_text("Side A")
    expect(_side_button(page), "a filter chosen").to_be_focused()
    _expect_expanded(_entry(page, 6), True, "an entry that still matches")

    _expect_remove_target(_side_button(page).locator("a"), "in the toolbar")
    chevron = _side_button(page).locator("svg[data-icon=dropdown]")
    popover = _side_button(page).locator("xpath=..").locator(":scope > :not(summary)")
    chevron.click()
    expect(popover, "the chevron opens the filter").to_be_visible()
    chevron.click()
    expect(popover, "the chevron closes the filter").to_be_hidden()

    _scroll_box(page, -600)
    _side_button(page).locator("a").click()
    _expect_a_new_view(page, 7, "the filter removed")
    expect(_side_button(page)).not_to_contain_text("Side A")
    expect(_side_button(page), "the filter removed").to_be_focused()

    _choose_side_a(page)
    _expect_a_new_view(page, 6, "the filter chosen again")
    _scroll_box(page, -600)
    clear.click()
    _expect_a_new_view(page, 7, "the filters cleared")
    expect(_box(page), "the filters cleared").to_be_focused()

    add_filter = page.locator("#stream-table").get_by_test_id("add-filter")
    add_button = add_filter.locator(":scope > summary")
    add_button.click()
    add_filter.locator("summary", has_text="Sender").click()
    add_filter.get_by_text("Sender X", exact=True).click()
    expect(page).to_have_url(re.compile("stream-sender=x"))
    page.get_by_role("link", name="Remove Sender filter").press("Enter")
    expect(page).not_to_have_url(re.compile("stream-sender"))
    expect(add_button, "a filter removed back under Add filter").to_be_focused()

    resize_viewport(page, _PHONE)
    _filter_from_the_sheet(page, "Side A", "stream-side=a")
    _filter_from_the_sheet(page, "Side B", "stream-side=b")
    _expect_remove_target(
        page.locator('#stream-table a[aria-label="Remove Side filter"]:visible'),
        "on a phone",
    )

    # Nothing is left to show by the time the filters are cleared.
    resize_viewport(page, _DESKTOP)
    _set_rows(monkeypatch, [])
    clear.click()
    expect(_entries(page)).to_have_count(0)
    expect(page.locator("#stream-table"), "the stream emptied").to_be_focused()


def _expect_popover_in_window(page: Page, filter_: Locator, step: str) -> None:
    """The open filter's popover lies inside the window, starting at its
    trigger wherever it fits there, and the page is no wider than the window."""
    trigger = filter_.locator(":scope > summary")
    popover = filter_.locator(":scope > :not(summary)")
    expect(popover, step).to_be_visible()

    # The browser reports the opening a moment after it draws the popover.
    page.wait_for_function(
        """([trigger, popover]) => {
            const start = trigger.getBoundingClientRect().left;
            const box = popover.getBoundingClientRect();
            const width = document.documentElement.clientWidth;
            if (start + box.width <= width) return Math.abs(box.left - start) < 1;
            return box.left >= 0 && box.right <= width;
        }""",
        arg=[trigger.element_handle(), popover.element_handle()],
    )
    assert_no_horizontal_overflow(page)


def test_a_filters_popover_stays_inside_the_window(
    page: Page, stream_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A popover opened from a trigger near the right edge used to run off the
    screen and make the page scroll sideways."""
    choices = [("a", "A choice with a fairly long label"), ("b", "B")]
    topic = ChoiceFilter("topic", "Topic", choices=choices)
    topic.widget = "grouped_checklist"
    filters: list[TableFilter] = [
        ChoiceFilter(f"shown{n}", label, choices=choices, always_shown=True)
        for n, label in enumerate(("Entry kind", "Message channel", "Sender"))
    ]
    filters += [
        DateRangeFilter("date", "Date", always_shown=True),
        DateRangeFilter("edited", "Last edited", always_shown=True),
        topic,
    ]
    monkeypatch.setattr(StubEntryStream, "get_filters", lambda: filters)
    resize_viewport(page, _TABLET)
    page.goto(stream_url)
    toolbar_filters = page.locator("#stream-table details:has(> summary):visible")
    expect(toolbar_filters).to_have_count(6)

    for index in range(6):
        filter_ = toolbar_filters.nth(index)
        summary = filter_.locator(":scope > summary")
        summary.focus()
        page.keyboard.press("Enter")
        _expect_popover_in_window(page, filter_, f"filter {index}")
        summary.click()
        expect(filter_).not_to_have_attribute("open", "")

    # A filter opened inside "Add filter" widens the popover around it.
    add_filter = page.locator("#stream-table").get_by_test_id("add-filter")
    add_filter.locator(":scope > summary").click()
    add_filter.locator("summary", has_text="Topic").click()
    _expect_popover_in_window(page, add_filter, "a filter inside Add filter")

    # Widening the window gives an open popover its place under the trigger back.
    resize_viewport(page, _DESKTOP)
    _expect_popover_in_window(page, add_filter, "a wider window")


def _is_search(request: Request) -> bool:
    return request.headers.get("hx-trigger") == "stream-search"


def _search_box(page: Page) -> Locator:
    return page.locator("#stream-q")


def _type_more(page: Page, letters: str) -> None:
    """Type at the end of the search box."""
    _search_box(page).focus()
    page.keyboard.press("End")
    page.keyboard.type(letters)


def _expect_searched(page: Page, text: str, step: str) -> None:
    """The box holds `text` and the address says it was searched."""
    expect(page, step).to_have_url(
        re.compile(rf"[?&]stream-q={text.replace(' ', '(\\+|%20)')}(&|$)")
    )
    expect(_search_box(page), step).to_have_value(text)


@pytest.mark.usefixtures("polled", "refreshed")
def test_the_search_box_holds_the_right_text_and_clear_all_empties_it(
    page: Page, stream_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def show(count: int) -> None:
        _set_rows(monkeypatch, make_stream_rows(count, "hello world"))

    show(8)
    resize_viewport(page, _DESKTOP)
    # A stopped clock holds the search box's delay, so letters stay unsent
    # for as long as a step needs.
    page.clock.install()
    page.goto(stream_url)
    stop_clock(page)
    box = _search_box(page)

    box.click()
    page.keyboard.type("hel")
    page.clock.run_for(400)
    _expect_searched(page, "hel", "a search")
    page.clock.run_for(100)
    expect(box, "a search").to_be_focused()

    # A poll answers while a letter is unsent.
    show(9)
    polls = HeldRoutes(page, "**/stub-stream**", fetch=True, only=_is_poll)
    page.clock.run_for(1100)
    polls.wait_for_count(1)
    _type_more(page, "l")
    polls.release(0)
    expect(_section(page), "the poll is over").not_to_have_class(_RUNNING)
    expect(_entry(page, 8), "the poll was swapped in").to_have_count(0)
    expect(box).to_have_value("hell")
    polls.open = True
    page.clock.run_for(400)
    _expect_searched(page, "hell", "after a poll")
    expect(_entry(page, 8)).to_be_attached()
    page.clock.run_for(100)

    # A refresh answers while a letter is unsent, and is sent again after the
    # search.
    show(10)
    refreshes = HeldRoutes(page, "**/stub-stream**", fetch=True, only=_is_event_refresh)
    _refresh(page)
    refreshes.wait_for_count(1)
    _type_more(page, "o")
    refreshes.release(0)
    expect(_section(page), "the refresh is over").not_to_have_class(_RUNNING)
    expect(_entry(page, 9), "the refresh was swapped in").to_have_count(0)
    page.clock.run_for(400)
    _expect_searched(page, "hello", "after a refresh")
    refreshes.wait_for_count(2)
    refreshes.release(1)
    expect(_section(page), "the refresh is over").not_to_have_class(_RUNNING)
    page.clock.run_for(100)

    # "Load older" answers while letters are unsent.
    older = HeldRoutes(page, "**/stub-stream**", fetch=True, only=_is_older)
    _older_link(page).click()
    older.wait_for_count(1)
    _type_more(page, " w")
    older.release(0)
    # Long enough to settle the swap, too short for the box's own delay.
    expect(_entries(page), "older entries").to_have_count(6)
    page.clock.run_for(100)
    _expect_searched(page, "hello w", "after loading older entries")
    page.clock.run_for(100)

    # A letter typed while the search's own response is on the way.
    searches = HeldRoutes(page, "**/stub-stream**", fetch=True, only=_is_search)
    _type_more(page, "o")
    page.clock.run_for(400)
    searches.wait_for_count(1)
    _type_more(page, "r")
    searches.release(0)
    expect(page).to_have_url(re.compile(r"stream-q=hello(\+|%20)wo(&|$)"))
    page.clock.run_for(100)
    searches.wait_for_count(2)
    searches.release_all_and_stop_holding()
    _expect_searched(page, "hello wor", "after the search's own response")
    page.clock.run_for(100)

    _choose_side_a(page)
    expect(page).to_have_url(re.compile("stream-side=a"))
    page.clock.run_for(100)
    expect(box, "a filter chosen").to_have_value("hello wor")
    box.fill("hello")
    page.clock.run_for(400)
    _expect_searched(page, "hello", "a search of the filtered view")
    page.clock.run_for(100)

    page.go_back()
    expect(page).not_to_have_url(re.compile("stream-side"))
    page.clock.run_for(100)
    _expect_searched(page, "hello wor", "back")
    # The text the box held before Back is a new search again.
    box.fill("hello")
    page.clock.run_for(400)
    _expect_searched(page, "hello", "typing after back")
    page.clock.run_for(100)

    page.clock.resume()
    clear = page.locator("#stream-table [data-clear-filters]:visible")
    for viewport in QA_VIEWPORTS:
        size = f"at {viewport['width']}px"
        resize_viewport(page, viewport)
        box.fill("world")
        _expect_searched(page, "world", size)
        assert_no_horizontal_overflow(page)

        clear.click()

        expect(page, size).not_to_have_url(re.compile("stream-q"))
        expect(box, size).to_have_value("")
        expect(clear, size).to_have_count(0)


@pytest.mark.usefixtures("polled", "refreshed")
def test_a_stream_keeps_updating_after_its_search_failed(
    page: Page, stream_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The unsearched text left in the box used to hold back every update."""
    resize_viewport(page, _DESKTOP)
    page.goto(stream_url)
    searches = HeldRoutes(page, "**/stub-stream**", only=_is_search)
    _type_more(page, "hel")
    searches.wait_for_count(1)

    searches.fail(0)
    expect(page.locator("[data-navigation-error]")).to_have_count(1)
    # The same text put in again is no change, so it sends no search.
    _search_box(page).fill("hel")

    _set_rows(monkeypatch, make_stream_rows(9))
    expect(_entry(page, 8), "a poll").to_be_attached(timeout=_POLL_WAIT_MS)
    expect(_search_box(page)).to_have_value("hel")
    _set_rows(monkeypatch, make_stream_rows(10))
    _refresh(page)
    expect(_entry(page, 9), "a refresh").to_be_attached()

    # One more letter is a new search.
    searches.release_all_and_stop_holding()
    _type_more(page, "l")
    _expect_searched(page, "hell", "a search after the failed one")


# Long enough that a target view, a page past its entry, overflows the box.
_MEDIUM = "A sentence that fills the line. " * 8
_TARGET = 14


def _is_target(request: Request) -> bool:
    return "stream-entry" in request.url


def _target_link(page: Page, number: int) -> Locator:
    return _entry(page, number).locator("[data-entry-target-link]")


def _expect_clear_of_the_edges(page: Page, entry: Locator, step: str) -> None:
    above = _offset(entry)
    below = _height(_box(page)) - above - _height(entry)
    assert above >= 4, f"{step}: the target is {above}px below the box's top"
    assert below >= 4, f"{step}: the target is {below}px above the box's foot"


def _expect_at_target(page: Page, step: str) -> None:
    entry = _entry(page, _TARGET)
    expect(entry, step).to_be_focused()
    expect(entry, step).to_have_attribute("data-entry-target", "")
    expect(entry, step).to_be_in_viewport(ratio=1)
    _expect_clear_of_the_edges(page, entry, step)


def _expect_target_at_each_width(page: Page) -> None:
    for viewport in QA_VIEWPORTS:
        size = f"at {viewport['width']}px"
        resize_viewport(page, viewport)
        page.reload()
        _expect_at_target(page, size)
        assert_no_horizontal_overflow(page)


@pytest.mark.parametrize(
    ("text", "from_the_top"),
    [(_SHORT, False), (_MEDIUM * 30, True)],
    ids=["shorter-than-the-box", "taller-than-the-box"],
)
def test_a_target_entry_sits_in_the_middle_of_the_box_or_at_its_top(
    page: Page,
    stream_url: str,
    monkeypatch: pytest.MonkeyPatch,
    text: str,
    from_the_top: bool,
) -> None:
    rows = make_stream_rows(40, _MEDIUM)
    rows[_TARGET] = replace(rows[_TARGET], text=text)
    _set_rows(monkeypatch, rows)
    resize_viewport(page, _DESKTOP)

    page.goto(f"{stream_url}?stream-entry={_TARGET}")

    entry = _entry(page, _TARGET)
    expect(entry).to_be_focused()
    space = _height(_box(page)) - _height(entry)
    expected = 8 if from_the_top else space / 2
    assert (space < 0) == from_the_top, "the entry is the wrong height for the case"
    assert abs(_offset(entry) - expected) <= 2


def test_the_link_to_a_target_entry_opens_the_whole_stream_at_it(
    page: Page, stream_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set_rows(monkeypatch, make_stream_rows(20, _MEDIUM))
    resize_viewport(page, _DESKTOP)
    page.goto(f"{stream_url}?stream-side=a&stream-q=sentence")
    sent: list[Request] = []
    page.on("request", lambda r: sent.append(r) if _is_target(r) else None)
    pattern = "**/stub-stream?stream-entry=*"
    toasts = page.locator("#toast-region-assertive > *")
    link = _target_link(page, _TARGET)

    page.route(pattern, lambda route: route.fulfill(status=500))
    link.click()
    expect(toasts, "a server error").to_have_count(1)
    expect(toasts).to_contain_text(StubEntryStream.noun_singular)
    page.unroute(pattern)

    held = HeldRoutes(page, "**/stub-stream**", only=_is_target)
    sent.clear()
    link.click()
    held.wait_for_count(1)
    expect(toasts, "the retry left the toast up").to_have_count(0)
    expect(link.locator("[data-target-loading]")).to_be_visible()
    expect(link.locator("[data-target-label]")).to_be_hidden()
    expect(page.locator("[data-navigation-spinner]")).to_have_count(0)
    link.click()
    held.release_all_and_stop_holding()

    expect(page).to_have_url(f"{stream_url}?stream-entry={_TARGET}")
    _expect_at_target(page, "from the link")
    assert len(sent) == 1, "a second click sent another request"
    expect(_search_box(page)).to_have_value("")
    expect(_target_link(page, _TARGET)).to_have_count(0)
    _expect_target_at_each_width(page)


@pytest.mark.usefixtures("polled", "refreshed")
def test_a_reader_who_left_the_target_is_not_taken_back_to_it(
    page: Page, stream_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def rows(count: int, edited: str = _MEDIUM) -> None:
        _edit(monkeypatch, make_stream_rows(count, _MEDIUM), 18, edited)

    rows(20)
    resize_viewport(page, _DESKTOP)
    page.goto(f"{stream_url}?stream-entry={_TARGET}")
    _expect_at_target(page, "on opening")
    _scroll_box(page, _AWAY)
    reading = _entry(page, 18)
    offset = _offset(reading)

    rows(21)
    expect(_entry(page, 20)).to_be_attached(timeout=_POLL_WAIT_MS)
    _expect_in_place(page, reading, offset, "after a poll")
    expect(_entry(page, _TARGET), "after a poll").to_have_attribute(
        "data-entry-target", ""
    )

    rows(21, "Edited.")
    _refresh(page)
    expect(reading).to_contain_text("Edited.")
    offset_after_refresh = _offset(reading)
    assert abs(offset_after_refresh - offset) <= 1, "a refresh moved the reader"
    expect(_entry(page, _TARGET), "after a refresh").to_have_attribute(
        "data-entry-target", ""
    )

    offset = _offset(_entry(page, 19))
    _older_link(page).dispatch_event("click")
    expect(page).not_to_have_url(re.compile("stream-entry"))
    expect(page.locator("[data-entry-target]")).to_have_count(0)
    _expect_in_place(page, _entry(page, 19), offset, "after loading older entries")


def test_a_filter_in_flight_gives_way_to_a_link_to_a_target_entry(
    page: Page, stream_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set_rows(monkeypatch, make_stream_rows(20, _MEDIUM))
    resize_viewport(page, _DESKTOP)
    page.goto(f"{stream_url}?stream-q=sentence")
    filters = HeldRoutes(page, "**/stub-stream**", fetch=True, only=_is_filter)
    _choose_side_a(page)
    filters.wait_for_count(1)
    targets = HeldRoutes(page, "**/stub-stream**", fetch=True, only=_is_target)

    _target_link(page, 19).click()
    targets.wait_for_count(1)
    targets.release(0)
    expect(_entry(page, 19)).to_be_focused()
    filters.release(0)
    page.wait_for_function("() => !document.querySelector('.htmx-request')")

    expect(page).to_have_url(f"{stream_url}?stream-entry=19")
    expect(_entry(page, 19)).to_have_attribute("data-entry-target", "")


def test_load_older_in_flight_gives_way_to_a_link_to_a_target_entry(
    page: Page, stream_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set_rows(monkeypatch, make_stream_rows(20, _MEDIUM))
    resize_viewport(page, _DESKTOP)
    page.goto(f"{stream_url}?stream-q=sentence")
    older = HeldRoutes(page, "**/stub-stream**", fetch=True, only=_is_older)
    _older_link(page).click()
    older.wait_for_count(1)
    targets = HeldRoutes(page, "**/stub-stream**", fetch=True, only=_is_target)

    with page.expect_event("requestfailed", _is_older):
        _target_link(page, 19).click()
    targets.wait_for_count(1)
    targets.release(0)

    expect(_entry(page, 19)).to_be_focused()
    expect(page).to_have_url(f"{stream_url}?stream-entry=19")
    expect(page.locator("#toast-region-assertive > *")).to_have_count(0)


@pytest.mark.usefixtures("polled")
def test_a_search_typed_before_a_link_to_a_target_entry_gives_way_to_it(
    page: Page, stream_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set_rows(monkeypatch, make_stream_rows(20, _MEDIUM))
    resize_viewport(page, _DESKTOP)
    # A stopped clock holds the search's delay until after the click.
    page.clock.install()
    page.goto(f"{stream_url}?stream-q=sentenc")
    stop_clock(page)
    # The stopped clock stamps an event when it is first read, not when it fires,
    # so each is read as it fires.
    page.evaluate(
        "['input', 'click'].forEach((type) => document.addEventListener("
        "type, (event) => event.timeStamp, true))"
    )
    targets = HeldRoutes(page, "**/stub-stream**", only=_is_target)
    searches: list[Request] = []
    page.on("request", lambda r: searches.append(r) if _is_search(r) else None)

    _type_more(page, "e")
    page.clock.run_for(50)
    _target_link(page, 19).click()
    targets.wait_for_count(1)
    page.clock.run_for(400)
    targets.fail(0)

    # The search that gave way holds back no update once the link has failed.
    expect(page.locator("#toast-region-assertive > *")).to_have_count(1)
    _set_rows(monkeypatch, make_stream_rows(21, _MEDIUM))
    page.clock.run_for(2200)
    expect(_entry(page, 20)).to_be_attached()

    _type_more(page, "x")
    page.clock.run_for(50)
    _target_link(page, 19).click()
    targets.wait_for_count(2)
    page.clock.run_for(400)
    targets.release(1)

    expect(_entry(page, 19)).to_be_focused()
    expect(page).to_have_url(f"{stream_url}?stream-entry=19")
    expect(_search_box(page)).to_have_value("")
    assert searches == []


@pytest.mark.parametrize(
    ("act", "address"),
    [
        (_choose_side_a, "stream-q=sentence&stream-side=a"),
        (lambda page: _older_link(page).click(), "stream-q=sentence&stream-page=2"),
        (lambda page: _target_link(page, 18).click(), "stream-entry=18"),
    ],
    ids=["a-filter", "load-older", "another-link"],
)
def test_a_link_to_a_target_entry_in_flight_gives_way_to_a_later_click(
    page: Page,
    stream_url: str,
    monkeypatch: pytest.MonkeyPatch,
    act: Callable[[Page], None],
    address: str,
) -> None:
    _set_rows(monkeypatch, make_stream_rows(20, _MEDIUM))
    resize_viewport(page, _DESKTOP)
    page.goto(f"{stream_url}?stream-q=sentence")
    targets = HeldRoutes(page, "**/stub-stream**", fetch=True, only=_is_target)
    _target_link(page, 19).click()
    targets.wait_for_count(1)
    targets.open = True

    with page.expect_event(
        "requestfailed", lambda request: request.url.endswith("stream-entry=19")
    ):
        act(page)
    targets.release(0)

    expect(page).to_have_url(f"{stream_url}?{address}")
    expect(page.locator("#toast-region-assertive > *")).to_have_count(0)


# Entry 12 is several entries above the end of the three pages of results, so a
# box at its end does not show it.
_FOLLOWED = 12


def _expect_back_at_the_followed_entry(page: Page, results: str, step: str) -> None:
    expect(page, step).to_have_url(results)
    expect(_target_link(page, _FOLLOWED), step).to_be_focused()
    entry = _entry(page, _FOLLOWED)
    expect(entry, step).to_be_in_viewport(ratio=1)
    _expect_clear_of_the_edges(page, entry, step)
    expect(page.locator("[data-entry-target]"), step).to_have_count(0)
    expect(_search_box(page), step).to_have_value("sentence")


def _expect_the_followed_link_in_sight(page: Page, step: str) -> None:
    """The link has the focus, with all of it inside the box and the window."""
    link = _target_link(page, _FOLLOWED)
    expect(link, step).to_be_focused()
    expect(link, step).to_be_in_viewport(ratio=1)
    above, below = link.evaluate(
        """link => {
            const box = link.closest("[data-entry-stream-box]").getBoundingClientRect();
            const bounds = link.getBoundingClientRect();
            return [bounds.top - box.top, box.bottom - bounds.bottom];
        }"""
    )
    assert above >= 4, f"{step}: the link is {above}px below the box's top"
    assert below >= 4, f"{step}: the link is {below}px above the box's foot"


def test_back_from_a_target_entry_returns_to_the_link_that_was_followed(
    page: Page, stream_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set_rows(monkeypatch, make_stream_rows(20, _MEDIUM))
    resize_viewport(page, _DESKTOP)
    results = f"{stream_url}?stream-q=sentence&stream-page=3"
    target = f"{stream_url}?stream-entry={_FOLLOWED}"
    page.goto(results)
    _target_link(page, _FOLLOWED).click()
    expect(_entry(page, _FOLLOWED)).to_be_focused()

    page.go_back()
    _expect_back_at_the_followed_entry(page, results, "back")

    page.go_forward()
    expect(page, "forward").to_have_url(target)
    expect(_entry(page, _FOLLOWED), "forward").to_be_focused()
    expect(_entry(page, _FOLLOWED), "forward").to_have_attribute(
        "data-entry-target", ""
    )

    page.reload()
    expect(_entry(page, _FOLLOWED), "reloaded").to_be_focused()
    page.go_back()
    _expect_back_at_the_followed_entry(page, results, "back after a reload")

    # The same address asked for again, in this document and then afresh, is
    # not Back.
    page.evaluate(
        "url => htmx.ajax('GET', url, {target: '#main-content', swap: 'innerHTML'})",
        results,
    )
    expect(_target_link(page, _FOLLOWED), "asked again").not_to_be_focused()
    _expect_at_end(page, "asked again")
    page.goto(results)
    _expect_at_end(page, "opened afresh")

    # An entry taller than the box has its link far below its top.
    _edit(monkeypatch, make_stream_rows(20, _MEDIUM), _FOLLOWED, _MEDIUM * 30)
    resize_viewport(page, _PHONE)
    page.goto(results)
    entry = _entry(page, _FOLLOWED)
    assert _height(entry) > _height(_box(page)), "the entry fits in the box"
    _target_link(page, _FOLLOWED).click()
    expect(entry).to_be_focused()
    page.go_back()
    expect(page, "back to a tall entry").to_have_url(results)
    _expect_the_followed_link_in_sight(page, "back to a tall entry")

    # An entry that no longer offers the link takes the focus itself.
    page.go_forward()
    expect(entry).to_be_focused()
    rows = make_stream_rows(20, _MEDIUM)
    rows[_FOLLOWED] = replace(rows[_FOLLOWED], linked=False)
    _set_rows(monkeypatch, rows)
    # htmx itself would give a focused entry its focus back.
    entry.blur()
    page.go_back()
    expect(page, "back to an entry with no link").to_have_url(results)
    expect(page.locator("[data-entry-target]")).to_have_count(0)
    expect(entry, "back to an entry with no link").to_be_focused()
    _set_rows(monkeypatch, make_stream_rows(20, _MEDIUM))
    page.goto(results)

    # A browser that refuses to store still follows the link.
    page.evaluate(
        "() => { Storage.prototype.setItem = () => { throw new DOMException(); }; }"
    )
    _target_link(page, _FOLLOWED).click()
    expect(page, "with no storage").to_have_url(target)
    expect(_entry(page, _FOLLOWED), "with no storage").to_be_focused()


def test_back_drops_a_link_to_a_target_entry_in_flight(
    page: Page, stream_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set_rows(monkeypatch, make_stream_rows(20, _MEDIUM))
    resize_viewport(page, _DESKTOP)
    page.goto(f"{stream_url}?stream-q=sentence")
    _choose_side_a(page)
    expect(page).to_have_url(re.compile("stream-side=a"))
    targets = HeldRoutes(page, "**/stub-stream**", fetch=True, only=_is_target)
    _target_link(page, 18).click()
    targets.wait_for_count(1)

    with page.expect_event(
        "requestfailed", lambda request: request.url.endswith("stream-entry=18")
    ):
        page.go_back()
    targets.release(0)

    expect(page).to_have_url(f"{stream_url}?stream-q=sentence")
    expect(_entry(page, 19)).to_be_attached()
    expect(page.locator("[data-entry-target]")).to_have_count(0)
    expect(page.locator("#toast-region-assertive > *")).to_have_count(0)
