"""Browser flow for a reorderable table: dragging a row by its handle saves the
new order.

The stub list view has no authentication, so the flow needs no login.
"""

from __future__ import annotations

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Locator, Page, Request, Response, expect

from django.contrib.sites.models import Site

from tests.helpers import make_stub_sortable
from tests.playwright.assertions import assert_canvas_holds_only_boxes
from tests.playwright.helpers import (
    QA_VIEWPORTS,
    assert_no_horizontal_overflow,
    resize_viewport,
)

pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]

_LIST_PATH = "/test-panel/reorder/sortables/"


def _is_move(request: Request) -> bool:
    return request.method == "POST" and "__actions/reorder_sortable" in request.url


def _answers_a_move(response: Response) -> bool:
    return _is_move(response.request)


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


def test_a_dragged_row_keeps_its_new_place(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
) -> None:
    make_stub_sortable("Pinned", 1, is_pinned=True)
    for position, name in enumerate(["Alpha", "Bravo", "Charlie"], start=2):
        make_stub_sortable(name, position)
    moves: list[Request] = []
    page.on("request", lambda r: moves.append(r) if _is_move(r) else None)
    page.goto(f"{live_server.url}{_LIST_PATH}")

    expect(page.get_by_role("button", name="Reorder Pinned")).to_have_count(0)

    # Dropped where it started: nothing to save. The one request counted after
    # the next drag shows this one sent none.
    _drag(page, "Charlie", onto="Alpha", half="upper")
    expect(_row(page, "Charlie")).to_have_attribute("data-sortable-dragging", "")
    expect(page.locator("[data-sortable-marker]")).to_be_visible()
    start = _row(page, "Bravo").bounding_box()
    assert start is not None
    page.mouse.move(start["x"] + 20, start["y"] + start["height"] * 1.5, steps=8)
    page.mouse.up()
    expect(page.locator("[data-sortable-marker]")).to_be_hidden()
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

    for viewport in QA_VIEWPORTS:
        resize_viewport(page, viewport)
        assert_no_horizontal_overflow(page)
    assert_canvas_holds_only_boxes(page)
