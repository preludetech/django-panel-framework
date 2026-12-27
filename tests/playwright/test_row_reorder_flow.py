"""Browser flow for a reorderable table: moving a row by its handle, with the
mouse or the keyboard, or a card by its handle or arrows, saves the new order,
and a move that is not saved goes back.

The stub list view has no authentication, so the flow needs no login.
"""

from __future__ import annotations

import re
from functools import partial
from urllib.parse import parse_qs

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Locator, Page, Request, Response, Route, expect

from django.contrib.sites.models import Site

from tests.helpers import make_stub_sortable
from tests.playwright.assertions import assert_canvas_holds_only_boxes
from tests.playwright.helpers import (
    QA_VIEWPORTS,
    HeldRoutes,
    assert_no_horizontal_overflow,
    resize_viewport,
)
from tests.stub_models import StubSortable

pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]

_LIST_PATH = "/test-panel/reorder/sortables/"
_MOVES = "**/__actions/reorder_sortable"
# A status of None stands for a request that never reaches the server.
_FAILURES: list[tuple[int | None, str]] = [
    (422, ""),
    (403, ""),
    (404, "<div data-htmx-swap-error>Gone</div>"),
    (500, "Server error"),
    (None, ""),
]


def _is_move(request: Request) -> bool:
    return request.method == "POST" and "__actions/reorder_sortable" in request.url


def _answers_a_move(response: Response) -> bool:
    return _is_move(response.request)


def _answers_a_refresh(response: Response) -> bool:
    request = response.request
    return request.method == "GET" and "/reorder/sortables" in request.url


def _fail(route: Route, *, status: int | None, body: str) -> None:
    if status is None:
        route.abort()
    else:
        route.fulfill(status=status, body=body, content_type="text/html")


def _abort_refresh(route: Route) -> None:
    """Lets a move through and loses the refresh that follows it."""
    if route.request.method == "GET":
        route.abort()
    else:
        route.fallback()


def _is_list_url(url: str) -> bool:
    return "/reorder/sortables" in url


def _rows(page: Page) -> Locator:
    return page.locator("tbody tr[data-sortable-item]")


def _row(page: Page, name: str) -> Locator:
    return page.locator(f'tbody tr[data-sortable-label="{name}"]')


def _drag(page: Page, name: str, *, onto: str, half: str) -> None:
    """Drag `name`'s handle into the upper or lower half of the row `onto`,
    leaving the button down."""
    handle = page.get_by_role("button", name=f"Reorder {name}").bounding_box()
    target = _row(page, onto).bounding_box()
    assert handle is not None
    assert target is not None
    x = handle["x"] + handle["width"] / 2
    page.mouse.move(x, handle["y"] + handle["height"] / 2)
    page.mouse.down()
    share = 0.25 if half == "upper" else 0.75
    page.mouse.move(x, target["y"] + target["height"] * share, steps=8)


def _handle(page: Page, name: str) -> Locator:
    return page.get_by_role("button", name=f"Reorder {name}")


def _alerts_with_a_message(page: Page) -> Locator:
    """The alerts that say something. The toast region is an alert too, and
    stays empty."""
    return page.get_by_role("alert").filter(has_text=re.compile(r"\S"))


def _move_from_the_keyboard(page: Page, list_url: str, moves: list[Request]) -> None:
    """Starts from Alpha, Charlie, Pinned, Bravo and leaves that order."""
    status = page.locator("[role=region] [data-sortable-status]")
    marker = page.locator("[role=region] [data-sortable-marker]")
    busy = page.locator("[data-table-region][aria-busy]")
    lifted = page.locator("[data-sortable-dragging]")
    start = ["Alpha", "Charlie", "Pinned", "Bravo"]
    page.goto(list_url)
    alpha = _handle(page, "Alpha")
    bravo = _handle(page, "Bravo")
    expect(bravo).to_be_visible()
    expect(bravo).to_have_accessible_description(re.compile(r"\S"))
    moves.clear()

    alpha.focus()
    alpha.press("Space")
    expect(status).to_contain_text("Alpha picked up, place 1 of 4")
    alpha.press("ArrowUp")
    expect(status, "up at the top does nothing").to_contain_text("picked up, place 1")
    alpha.press("Escape")
    expect(status).to_have_text("Alpha put back, place 1 of 4.")
    expect(lifted).to_have_count(0)

    bravo.focus()
    bravo.press("Space")
    bravo.press("ArrowUp")
    expect(status).to_have_text("Bravo, place 3 of 4.")
    expect(marker).to_be_visible()
    bravo.press("Escape")
    expect(status).to_have_text("Bravo put back, place 4 of 4.")
    expect(marker).to_be_hidden()
    expect(_rows(page)).to_have_text(start)

    bravo.press("Space")
    bravo.press("ArrowUp")
    bravo.press("Tab")
    expect(status).to_have_text("Bravo put back, place 4 of 4.")
    expect(lifted).to_have_count(0)
    expect(_rows(page)).to_have_text(start)

    # A held Enter picks up once.
    alpha.focus()
    page.keyboard.down("Enter")
    page.keyboard.down("Enter")
    page.keyboard.up("Enter")
    expect(status).to_contain_text("Alpha picked up")
    expect(lifted).to_have_count(1)
    alpha.press("Escape")

    # Two places up, the first of them past a row that cannot move. While the
    # move saves, a key press sends nothing.
    held = HeldRoutes(page, _MOVES)
    bravo.focus()
    bravo.press("Space")
    bravo.press("ArrowUp")
    bravo.press("ArrowUp")
    expect(status).to_have_text("Bravo, place 2 of 4.")
    bravo.press("Space")
    held.wait_for_count(1)
    expect(status).to_have_text("Bravo dropped, place 2 of 4.")
    bravo.press("Space")
    expect(lifted).to_have_count(0)
    held.release_all_and_stop_holding()
    expect(busy).to_have_count(0)
    expect(_rows(page)).to_have_text(["Alpha", "Bravo", "Charlie", "Pinned"])
    expect(bravo, "focus follows the row after Space").to_be_focused()
    assert len(moves) == 1, "only the drop sends a request"

    bravo.press("Enter")
    expect(status).to_contain_text("Bravo picked up, place 2 of 4.")
    bravo.press("ArrowDown")
    bravo.press("ArrowDown")
    with page.expect_response(_answers_a_refresh):
        bravo.press("Enter")
    expect(_rows(page)).to_have_text(start)
    expect(bravo, "focus follows the row after Enter").to_be_focused()

    page.route(_MOVES, partial(_fail, status=422, body=""))
    bravo.press("Space")
    bravo.press("ArrowUp")
    with page.expect_response(_answers_a_refresh):
        bravo.press("Space")
    expect(_alerts_with_a_message(page)).to_have_count(1)
    expect(_rows(page)).to_have_text(start)
    expect(bravo, "focus is on the handle after a refused move").to_be_focused()
    page.unroute(_MOVES)

    # With nothing picked up, the arrows scroll the page as usual.
    page.set_viewport_size({"width": 1280, "height": 220})
    page.goto(list_url)
    expect(alpha).to_be_visible()
    alpha.focus()
    top = "document.querySelector('thead').getBoundingClientRect().top"
    before = page.evaluate(top)
    page.keyboard.press("ArrowDown")
    page.wait_for_function(f"before => {top} < before", arg=before)
    page.set_viewport_size({"width": 1280, "height": 720})


# Each table row's name beside the text of the row under it.
_ROWS_WITH_DETAILS = """() => Array.from(
    document.querySelectorAll("tbody tr[data-sortable-item]"),
    (row) => [row.dataset.sortableLabel, row.nextElementSibling.textContent.trim()],
)"""


def _with_details(*names: str) -> list[list[str]]:
    return [[name, f"Detail for {name}"] for name in names]


def _more_about(page: Page, name: str) -> Locator:
    return page.get_by_role("button", name=f"More about {name}")


def _move_rows_with_details(page: Page, url: str) -> None:
    """Starts from Alpha, Charlie, Pinned, Bravo and leaves that order."""
    start = ["Alpha", "Charlie", "Pinned", "Bravo"]
    busy = page.locator("[data-table-region][aria-busy]")
    page.goto(url)
    _more_about(page, "Charlie").click()
    detail = page.locator("tbody").get_by_text("Detail for Charlie")
    expect(detail).to_be_visible()

    # The landing line goes below a row's open detail, not between the two.
    _drag(page, "Alpha", onto="Charlie", half="lower")
    marker = page.locator("[role=region] [data-sortable-marker]").bounding_box()
    box = page.locator("tbody tr[data-row-detail]:visible").bounding_box()
    assert marker is not None
    assert box is not None
    assert marker["y"] >= box["y"] + box["height"] - 2
    target = _row(page, "Alpha").bounding_box()
    assert target is not None
    page.mouse.move(target["x"] + 20, target["y"] + 2)
    page.mouse.up()

    # To the last place, then back above a row, with the detail open.
    for onto, half, order in [
        ("Bravo", "lower", ["Alpha", "Pinned", "Bravo", "Charlie"]),
        ("Pinned", "upper", start),
    ]:
        held = HeldRoutes(page, _MOVES)
        _drag(page, "Charlie", onto=onto, half=half)
        page.mouse.up()
        held.wait_for_count(1)
        assert page.evaluate(_ROWS_WITH_DETAILS) == _with_details(*order)
        expect(detail, "the open detail went along").to_be_visible()
        held.release_all_and_stop_holding()
        expect(busy).to_have_count(0)
        page.reload()
        expect(_rows(page)).to_have_text(order)
        _more_about(page, "Charlie").click()

    # With the refresh failing too, the row and its detail are both put back.
    page.route("**/*", lambda route: route.abort())
    _drag(page, "Charlie", onto="Alpha", half="upper")
    page.mouse.up()
    expect(_alerts_with_a_message(page)).to_have_count(1)
    assert page.evaluate(_ROWS_WITH_DETAILS) == _with_details(*start)
    page.unroute("**/*")

    page.set_viewport_size({"width": 375, "height": 812})
    page.goto(url)
    names = page.locator("li[data-sortable-item] [data-card-primary-line]")
    _more_about(page, "Alpha").click()
    expect(page.locator("li").get_by_text("Detail for Alpha")).to_be_visible()
    with page.expect_response(_answers_a_move):
        _arrow(page, "Alpha", "down").click()
    page.reload()
    expect(names).to_have_text(["Charlie", "Alpha", "Pinned", "Bravo"])
    _more_about(page, "Alpha").click()
    with page.expect_response(_answers_a_move):
        _arrow(page, "Alpha", "up").click()
    page.reload()
    expect(names).to_have_text(start)
    page.set_viewport_size({"width": 1280, "height": 720})


def _move_with_bulk_actions(page: Page, url: str) -> None:
    """Starts from Alpha, Charlie, Pinned, Bravo and leaves that order."""
    page.goto(url)
    page.get_by_role("checkbox", name="Select Bravo").check()
    with page.expect_request(_is_move) as move:
        _drag(page, "Bravo", onto="Alpha", half="upper")
        page.mouse.up()
    assert set(parse_qs(move.value.post_data)) == {"sortable", "anchor", "position"}
    expect(page.locator("[data-table-region][aria-busy]")).to_have_count(0)
    page.reload()
    expect(_rows(page)).to_have_text(["Bravo", "Alpha", "Charlie", "Pinned"])
    _drag(page, "Bravo", onto="Pinned", half="lower")
    with page.expect_response(_answers_a_move):
        page.mouse.up()
    page.reload()
    expect(_rows(page)).to_have_text(["Alpha", "Charlie", "Pinned", "Bravo"])


def _is_poll(request: Request) -> bool:
    return "x-panel-poll-marker" in request.headers


def _move_on_a_polled_table(page: Page, url: str) -> None:
    """Starts from Alpha, Charlie, Pinned, Bravo and leaves that order."""
    start = ["Alpha", "Charlie", "Pinned", "Bravo"]
    lifted = page.locator("[data-sortable-dragging]")
    page.goto(url)
    expect(_rows(page)).to_have_text(start)
    # A poll is already out when the drag starts, with a new row in its answer.
    make_stub_sortable("Delta", 10)
    held = HeldRoutes(page, "**/reorder/poll-sortables**", fetch=True, only=_is_poll)
    held.wait_for_count(1)
    _drag(page, "Alpha", onto="Charlie", half="lower")
    page.evaluate(
        """() => document.addEventListener(
            "htmx:afterRequest", () => { window.pollAnswered = true; })"""
    )
    held.release_all_and_stop_holding()
    page.wait_for_function("window.pollAnswered")
    expect(lifted, "the answer leaves the table alone").to_have_count(1)
    expect(_rows(page)).to_have_text(start)

    # A poll that comes due during the drag is not sent.
    polls: list[Request] = []
    record = lambda r: polls.append(r) if _is_poll(r) else None  # noqa: E731
    page.on("request", record)
    page.locator('[x-data="panelPoller"]').dispatch_event("refresh")
    expect(lifted).to_have_count(1)
    assert polls == []
    page.remove_listener("request", record)

    # Dropped where it started, the table takes the new row at the next poll.
    handle = _handle(page, "Alpha").bounding_box()
    row = _row(page, "Alpha").bounding_box()
    assert handle is not None
    assert row is not None
    page.mouse.move(handle["x"], row["y"] + 2)
    page.mouse.up()
    expect(_rows(page)).to_have_text([*start, "Delta"])
    StubSortable.objects.filter(name="Delta").delete()


def _cards(page: Page) -> Locator:
    return page.locator("li[data-sortable-item]")


def _card_names(page: Page) -> Locator:
    return _cards(page).locator("[data-card-primary-line]")


def _card(page: Page, name: str) -> Locator:
    return page.locator(f'li[data-sortable-label="{name}"]')


def _arrow(page: Page, name: str, direction: str) -> Locator:
    return page.get_by_role("button", name=f"Move {name} {direction}")


def _hold(page: Page, name: str) -> float:
    """Presses `name`'s handle and returns where across the page the pointer is."""
    handle = _handle(page, name).bounding_box()
    assert handle is not None
    x = handle["x"] + handle["width"] / 2
    page.mouse.move(x, handle["y"] + handle["height"] / 2)
    page.mouse.down()
    return x


def _move_on_cards(page: Page, list_url: str, moves: list[Request]) -> None:
    """Starts from Alpha, Charlie, Pinned, Bravo."""
    busy = page.locator("[data-table-region][aria-busy]")
    page.set_viewport_size({"width": 375, "height": 812})
    page.goto(list_url)
    expect(_arrow(page, "Alpha", "up")).to_be_disabled()
    expect(_arrow(page, "Bravo", "down")).to_be_disabled()
    expect(_handle(page, "Pinned")).to_have_count(0)
    expect(_arrow(page, "Pinned", "up")).to_have_count(0)

    x = _hold(page, "Bravo")
    target = _card(page, "Charlie").bounding_box()
    assert target is not None
    page.mouse.move(x, target["y"] + target["height"] * 0.25, steps=8)
    with page.expect_response(_answers_a_refresh):
        page.mouse.up()
    expect(_card_names(page)).to_have_text(["Alpha", "Bravo", "Charlie", "Pinned"])

    with page.expect_response(_answers_a_refresh):
        _arrow(page, "Alpha", "down").click()
    expect(_card_names(page)).to_have_text(["Bravo", "Alpha", "Charlie", "Pinned"])
    expect(_handle(page, "Alpha"), "focus goes to the handle").to_be_focused()

    with page.expect_response(_answers_a_refresh):
        _arrow(page, "Charlie", "down").click()
    expect(_card_names(page), "one step passes a card that cannot move").to_have_text(
        ["Bravo", "Alpha", "Pinned", "Charlie"]
    )
    with page.expect_response(_answers_a_refresh):
        _arrow(page, "Charlie", "up").click()
    expect(_card_names(page)).to_have_text(["Bravo", "Alpha", "Charlie", "Pinned"])

    held = HeldRoutes(page, _MOVES)
    moves.clear()
    _arrow(page, "Alpha", "down").click()
    held.wait_for_count(1)
    expect(busy).to_have_count(1)
    _arrow(page, "Bravo", "down").click()
    expect(page.locator("[data-sortable-dragging]")).to_have_count(0)
    held.release_all_and_stop_holding()
    expect(busy).to_have_count(0)
    expect(_card_names(page)).to_have_text(["Bravo", "Charlie", "Alpha", "Pinned"])
    assert len(moves) == 1

    # A list longer than the window: the page scrolls while a card is held
    # near its edge.
    extras = [f"Extra {number:02}" for number in range(1, 31)]
    for position, name in enumerate(extras, start=10):
        make_stub_sortable(name, position)
    page.goto(list_url)
    expect(_card(page, "Extra 30")).not_to_be_in_viewport()
    off_screen = page.evaluate(
        """() => Array.from(document.querySelectorAll("li[data-sortable-item]"))
            .filter((card) => card.getBoundingClientRect().top > window.innerHeight)
            .map((card) => card.dataset.sortableLabel)"""
    )
    x = _hold(page, "Bravo")
    page.mouse.move(x, 812 - 4, steps=8)
    # The pointer stays still from here: only the scrolling moves the list.
    page.wait_for_function(
        """name => document.querySelector(`li[data-sortable-label="${name}"]`)
            .getBoundingClientRect().bottom < window.innerHeight - 100""",
        arg=off_screen[3],
    )
    expect(_card(page, "Bravo"), "the card stays by the pointer").to_be_in_viewport()
    with page.expect_response(_answers_a_refresh):
        page.mouse.up()
    names = [name.strip() for name in _card_names(page).all_inner_texts()]
    assert names[names.index("Bravo") - 1] in off_screen

    page.set_viewport_size({"width": 1280, "height": 400})
    page.goto(list_url)
    expect(_row(page, "Charlie")).to_be_visible()
    expect(_arrow(page, "Charlie", "down"), "no arrows beside a table").to_have_count(0)
    top = "document.querySelector('thead').getBoundingClientRect().top"
    before = page.evaluate(top)
    x = _hold(page, "Charlie")
    page.mouse.move(x, 400 - 4, steps=8)
    page.wait_for_function(f"before => {top} < before - 200", arg=before)
    with page.expect_response(_answers_a_refresh):
        page.mouse.up()


def _card_buttons_are_level(page: Page, url: str) -> None:
    """The icon-only arrows are as high as the text button beside them."""
    page.set_viewport_size({"width": 375, "height": 812})
    page.goto(url)
    edit = page.get_by_role("button", name="Edit Alpha")
    expect(edit).to_be_visible()
    text_button = edit.bounding_box()
    assert text_button is not None
    for direction in ("up", "down"):
        arrow = _arrow(page, "Alpha", direction)
        expect(arrow).to_be_visible()
        box = arrow.bounding_box()
        assert box is not None
        assert box["height"] == text_button["height"], f"the {direction} arrow"
    page.set_viewport_size({"width": 1280, "height": 720})


def test_a_moved_row_keeps_its_new_place(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
) -> None:
    make_stub_sortable("Pinned", 1, is_pinned=True)
    for position, name in enumerate(["Alpha", "Bravo", "Charlie"], start=2):
        make_stub_sortable(name, position)
    moves: list[Request] = []
    page.on("request", lambda r: moves.append(r) if _is_move(r) else None)
    # An unhandled promise rejection arrives here too.
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(f"{live_server.url}{_LIST_PATH}")

    expect(page.get_by_role("button", name="Reorder Pinned")).to_have_count(0)

    # Dropped where it started: nothing to save. The one request counted after
    # the next drag shows this one sent none.
    _drag(page, "Charlie", onto="Alpha", half="upper")
    expect(_row(page, "Charlie")).to_have_attribute("data-sortable-dragging", "")
    expect(page.locator("[role=region] [data-sortable-marker]")).to_be_visible()
    start = _row(page, "Bravo").bounding_box()
    assert start is not None
    page.mouse.move(start["x"] + 20, start["y"] + start["height"] * 1.5, steps=8)
    page.mouse.up()
    expect(page.locator("[role=region] [data-sortable-marker]")).to_be_hidden()
    expect(page.locator("[data-sortable-dragging]")).to_have_count(0)

    _drag(page, "Charlie", onto="Pinned", half="upper")
    with page.expect_response(_answers_a_move):
        page.mouse.up()
    expect(_rows(page)).to_have_text(["Charlie", "Pinned", "Alpha", "Bravo"])
    assert len(moves) == 1
    page.reload()
    expect(_rows(page)).to_have_text(["Charlie", "Pinned", "Alpha", "Bravo"])

    # A row that cannot move still takes another beside it.
    _drag(page, "Bravo", onto="Pinned", half="lower")
    with page.expect_response(_answers_a_move):
        page.mouse.up()
    page.reload()
    expect(_rows(page)).to_have_text(["Charlie", "Pinned", "Bravo", "Alpha"])

    saved = ["Charlie", "Pinned", "Bravo", "Alpha"]
    message = _alerts_with_a_message(page)
    busy = page.locator("[data-table-region][aria-busy]")
    page.evaluate("window.stayedOnThisPage = true")

    for status, body in _FAILURES:
        page.route(_MOVES, partial(_fail, status=status, body=body))
        _drag(page, "Alpha", onto="Charlie", half="upper")
        with page.expect_response(_answers_a_refresh) as refresh:
            page.mouse.up()
        assert refresh.value.request.headers.get("x-panel-event-refresh") == "true", (
            f"{status}: the refresh says the user did not start it"
        )
        expect(message, f"{status}: the message shows").to_have_count(1)
        expect(_rows(page), f"{status}: the order is back").to_have_text(saved)
        expect(busy, f"{status}: the table is unlocked").to_have_count(0)
        expect(page.locator("dialog:modal"), f"{status}: no dialog").to_have_count(0)
        assert page.evaluate("window.stayedOnThisPage"), f"{status}: no reload"
        page.unroute(_MOVES)

    message_box = message.bounding_box()
    region_box = page.locator("[data-table-region]").bounding_box()
    assert message_box is not None
    assert region_box is not None
    assert message_box["x"] > region_box["x"], "the message is inset from the edge"

    # With the refresh failing too, the row is put back where it was.
    page.route("**/*", lambda route: route.abort())
    _drag(page, "Alpha", onto="Charlie", half="upper")
    page.mouse.up()
    expect(message, "offline: the message shows").to_have_count(1)
    expect(_rows(page), "offline: the order is back").to_have_text(saved)
    expect(busy, "offline: the table is unlocked").to_have_count(0)
    assert errors == [], "a move that is not saved leaves nothing unhandled"
    page.unroute("**/*")

    # While a move is saving, the table takes no second one.
    held = HeldRoutes(page, _MOVES)
    moves.clear()
    _drag(page, "Alpha", onto="Charlie", half="upper")
    page.mouse.up()
    held.wait_for_count(1)
    expect(message, "the next move hides the message").to_have_count(0)
    expect(busy).to_have_count(1)
    _drag(page, "Bravo", onto="Alpha", half="upper")
    expect(page.locator("[data-sortable-dragging]")).to_have_count(0)
    page.mouse.up()
    held.release_all_and_stop_holding()
    expect(busy, "the refresh unlocks the table").to_have_count(0)
    expect(_rows(page)).to_have_text(["Alpha", "Charlie", "Pinned", "Bravo"])
    expect(message).to_have_count(0)
    assert len(moves) == 1

    # A saved move whose refresh is lost stays where it was dropped, and the
    # table takes the next one.
    page.route(_is_list_url, _abort_refresh)
    _drag(page, "Bravo", onto="Alpha", half="upper")
    with page.expect_event("requestfailed", lambda r: r.method == "GET"):
        page.mouse.up()
    expect(busy, "a lost refresh unlocks the table").to_have_count(0)
    expect(_rows(page)).to_have_text(["Bravo", "Alpha", "Charlie", "Pinned"])
    expect(message, "a saved move shows no message").to_have_count(0)
    page.unroute(_is_list_url)
    _drag(page, "Bravo", onto="Pinned", half="lower")
    with page.expect_response(_answers_a_refresh):
        page.mouse.up()
    expect(_rows(page)).to_have_text(["Alpha", "Charlie", "Pinned", "Bravo"])

    _move_from_the_keyboard(page, f"{live_server.url}{_LIST_PATH}", moves)

    search = page.get_by_role("searchbox")
    search.fill("a")
    expect(_rows(page)).to_have_text(["Alpha", "Charlie", "Bravo"])
    page.route(_MOVES, partial(_fail, status=422, body=""))
    _drag(page, "Bravo", onto="Alpha", half="upper")
    page.mouse.up()
    expect(message).to_have_count(1)
    expect(search, "the search survives a failure").to_have_value("a")
    expect(_rows(page)).to_have_text(["Alpha", "Charlie", "Bravo"])

    # A list longer than the window, moved from its far end.
    page.set_viewport_size({"width": 1280, "height": 220})
    page.goto(f"{live_server.url}{_LIST_PATH}")
    page.locator("[data-table-region]").evaluate(
        "element => element.scrollIntoView({block: 'end'})"
    )
    expect(page.locator("thead")).not_to_be_in_viewport()
    _drag(page, "Bravo", onto="Pinned", half="upper")
    page.mouse.up()
    expect(message, "the message is scrolled into view").to_be_in_viewport(ratio=1)
    page.unroute(_MOVES)

    page.set_viewport_size({"width": 1280, "height": 720})
    lists = f"{live_server.url}/test-panel/reorder"
    _move_rows_with_details(page, f"{lists}/detail-sortables/")
    _move_with_bulk_actions(page, f"{lists}/bulk-sortables/")
    _move_on_a_polled_table(page, f"{lists}/poll-sortables/")
    _card_buttons_are_level(page, f"{lists}/button-sortables/")

    _move_on_cards(page, f"{live_server.url}{_LIST_PATH}", moves)

    for viewport in QA_VIEWPORTS:
        resize_viewport(page, viewport)
        assert_no_horizontal_overflow(page)
    assert_canvas_holds_only_boxes(page)
