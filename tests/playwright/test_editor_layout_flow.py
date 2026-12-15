"""Browser flow for the editor layout on the stub instance page.

The stub views have no authentication, so the flow needs no login.
"""

from __future__ import annotations

import itertools

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Locator, Page, ViewportSize

from django.contrib.sites.models import Site

from tests.helpers import make_stub
from tests.playwright.assertions import assert_canvas_holds_only_boxes
from tests.playwright.helpers import (
    LAYOUT_VIEWPORTS,
    assert_no_horizontal_overflow,
    resize_viewport,
)

pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]

# The window width from which the layout, after the docked sidebar and the
# page padding, is wide enough for three areas. At 1440 only two fit.
_THREE_AREAS_SIDE_BY_SIDE_AT = 1920
_TWO_AREAS_SIDE_BY_SIDE_AT = 1440


def test_editor_layout_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    """One flow over the three-area and two-area editor tabs.

    Proves that the areas sit side by side only when the layout itself is wide
    enough, and stack in DOM order otherwise; that the page never scrolls
    sideways; that a side-by-side rail and pane stay in view while the page
    scrolls and scroll on their own; and that the layout puts nothing on the
    canvas outside a box.
    """
    stub = make_stub(name="Layout Stub")
    base = f"{live_server.url}/test-panel/framework/stubs/{stub.pk}/__tabs"
    for viewport in LAYOUT_VIEWPORTS:
        page.set_viewport_size(viewport)
        page.goto(f"{base}/editor")
        resize_viewport(page, viewport)
        _check_three_areas(page, viewport)
        page.goto(f"{base}/editor_two")
        resize_viewport(page, viewport)
        _check_two_areas(page, viewport)
    page.set_viewport_size({"width": _THREE_AREAS_SIDE_BY_SIDE_AT, "height": 1080})
    page.goto(f"{base}/editor")
    resize_viewport(page, {"width": _THREE_AREAS_SIDE_BY_SIDE_AT, "height": 1080})
    _check_sticky_rail_and_pane(page)


def _boxes(page: Page, areas: tuple[str, ...]) -> dict[str, dict[str, float]]:
    boxes: dict[str, dict[str, float]] = {}
    for area in areas:
        box = page.locator(f"[data-editor-area='{area}']").bounding_box()
        assert box is not None, f"{area} has no box"
        boxes[area] = box
    return boxes


def _assert_side_by_side(boxes: dict[str, dict[str, float]]) -> None:
    tops = {round(box["y"]) for box in boxes.values()}
    assert len(tops) == 1, f"areas do not share a top: {boxes}"
    ordered = sorted(boxes.values(), key=lambda box: box["x"])
    assert list(boxes.values()) == ordered, "areas are not left to right in DOM order"


def _assert_stacked(boxes: dict[str, dict[str, float]]) -> None:
    ordered = list(boxes.values())
    for above, below in itertools.pairwise(ordered):
        assert above["y"] + above["height"] <= below["y"] + 1, f"areas overlap: {boxes}"
        assert round(above["x"]) == round(below["x"]), f"areas are not aligned: {boxes}"


def _check_three_areas(page: Page, viewport: ViewportSize) -> None:
    boxes = _boxes(page, ("rail", "main", "pane"))
    if viewport["width"] >= _THREE_AREAS_SIDE_BY_SIDE_AT:
        _assert_side_by_side(boxes)
        assert round(boxes["rail"]["width"]) == 280
        assert round(boxes["pane"]["width"]) == 320
    else:
        _assert_stacked(boxes)
    assert_no_horizontal_overflow(page)
    assert_canvas_holds_only_boxes(page)


def _check_two_areas(page: Page, viewport: ViewportSize) -> None:
    boxes = _boxes(page, ("main", "pane"))
    if viewport["width"] >= _TWO_AREAS_SIDE_BY_SIDE_AT:
        _assert_side_by_side(boxes)
        assert round(boxes["pane"]["width"]) == 320
    else:
        _assert_stacked(boxes)
    assert_no_horizontal_overflow(page)
    assert_canvas_holds_only_boxes(page)


def _in_viewport(page: Page, area: Locator) -> bool:
    box = area.bounding_box()
    assert box is not None
    return 0 <= box["y"] < (page.viewport_size or {"height": 0})["height"]


def _check_sticky_rail_and_pane(page: Page) -> None:
    rail = page.locator("[data-editor-area='rail']")
    pane = page.locator("[data-editor-area='pane']")
    page.mouse.wheel(0, 400)
    page.wait_for_function("window.scrollY > 0")
    assert _in_viewport(page, rail)
    assert _in_viewport(page, pane)
    # The rail is taller than the screen, so it scrolls inside itself.
    assert rail.evaluate("el => el.scrollHeight > el.clientHeight")
    rail.evaluate("el => { el.scrollTop = 200; }")
    assert rail.evaluate("el => el.scrollTop") > 0
