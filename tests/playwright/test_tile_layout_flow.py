"""Browser flow for a table drawn as tiles, on the stub tile table tab. The stub
views have no authentication, so the flow needs no login.
"""

from __future__ import annotations

import re

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Locator, Page, Route, expect

from django.contrib.sites.models import Site
from django.urls import reverse

from tests.helpers import make_stub
from tests.playwright.helpers import (
    QA_VIEWPORTS,
    assert_no_horizontal_overflow,
    resize_viewport,
)
from tests.stub_models import StubModel
from tests.stub_panels import StubTileDataTable

# transaction=True: the live server reads the rows on another connection.
pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]


def _press_picture(tile: Locator) -> None:
    """Press where the picture is. The name's link lies over it, so the press
    goes to whatever is on top there, as a person's would."""
    tile.locator("[data-tile-name]").locator("..").locator("> span").first.click(
        force=True
    )


# The points around a control's middle at which a click still reaches it, or the
# label around it: its click target, including any part drawn by a pseudo-element.
_CLICK_TARGET = """el => {
    const target = el.closest("label") || el;
    target.scrollIntoView({ block: "center" });
    const box = target.getBoundingClientRect();
    const x = box.x + box.width / 2;
    const y = box.y + box.height / 2;
    const reach = (dx, dy) => {
        let steps = 0;
        while (target.contains(document.elementFromPoint(
            x + dx * (steps + 1), y + dy * (steps + 1)))) steps += 1;
        return steps;
    };
    const top = y - reach(0, -1);
    const bottom = y + reach(0, 1);
    const left = x - reach(-1, 0);
    const right = x + reach(1, 0);
    return { x, y, top, bottom, left, right,
             width: right - left + 1, height: bottom - top + 1 };
}"""


def _click_target(control: Locator) -> dict[str, float]:
    return control.evaluate(_CLICK_TARGET)


def test_tile_layout_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    """A tile opens its record and its quick view, its tick box feeds the bulk
    actions, and the search, sort and page reached in tile layout are still there
    in table layout, with focus on the switch."""
    size = StubTileDataTable.page_size
    records = [make_stub(f"Harbour {number}") for number in range(size * 2)]
    make_stub("Ridge")
    last, first = records[-1], records[0]
    tab_path = reverse(
        "panel_framework_test:framework",
        kwargs={"path_string": f"stubs/{first.pk}/__tabs/tiles"},
    )
    tab_url = f"{live_server.url}{tab_path}"
    page.goto(tab_url)
    region = page.locator("#tiles-table")
    tiles = region.locator("[data-table-tiles] > li")
    names = region.locator("[data-tile-name] a:not([data-quick-view-trigger])")
    expect(tiles).to_have_count(size)

    _press_picture(tiles.first)
    expect(page).to_have_url(re.compile(rf"/stubs/{first.pk}$"))
    page.go_back()
    expect(page).to_have_url(tab_url)

    region.get_by_role("link", name=f"Quick view: {first.name}").click()
    expect(page.locator("#quick-view")).to_be_visible()
    expect(page).to_have_url(tab_url)
    page.keyboard.press("Escape")
    expect(page.locator("#quick-view")).to_be_hidden()

    region.get_by_role("searchbox", name="Search").fill("Harbour")
    expect(page).to_have_url(re.compile(r"tiles-q=Harbour"))
    expect(region.get_by_role("link", name="Ridge", exact=True)).to_have_count(0)

    region.get_by_role("button", name="Sort", exact=True).click()
    page.get_by_role("menuitem", name="Name").click()
    expect(names.first).to_have_text(last.name)

    region.get_by_role("link", name="2", exact=True).click()
    expect(names.last).to_have_text(first.name)

    # Ticking leaves the record closed, and the bulk action gets the rows
    # ticked on this page.
    paged_url = page.url
    bar = region.locator("[data-total-count]")
    boxes = tiles.get_by_role("checkbox")
    ticked = region.locator("input[name='keys']:checked")
    boxes.nth(0).check()
    boxes.nth(1).check()
    expect(bar).to_contain_text("2 selected")
    expect(page).to_have_url(paged_url)

    bar.get_by_role("button", name=f"Select all {len(records)}").click()
    expect(bar).to_contain_text(f"{len(records)} selected")
    expect(ticked).to_have_count(size)
    bar.get_by_role("button", name="Clear", exact=True).click()
    expect(ticked).to_have_count(0)
    expect(bar).to_be_hidden()

    region.get_by_label("Select all on this page").check()
    expect(ticked).to_have_count(size)
    bar.get_by_role("button", name="Mark processed").click()
    modal = page.locator("#app-modal")
    modal.get_by_role("button", name="Mark processed").click()
    expect(modal).to_contain_text(f"{size} stub models changed.")
    page.keyboard.press("Escape")
    expect(modal).to_be_hidden()
    expect(ticked).to_have_count(0)
    assert StubModel.objects.filter(is_active=False).count() == size

    switch = region.get_by_role("group", name="Layout")
    switch.get_by_role("link", name="Table").focus()
    page.keyboard.press("Enter")
    expect(region.locator("tbody tr")).to_have_count(size)
    expect(tiles).to_have_count(0)
    expect(ticked).to_have_count(0)
    expect(switch.get_by_role("link", name="Table")).to_be_focused()
    expect(switch.get_by_role("link", name="Table")).to_have_attribute(
        "aria-current", "true"
    )
    expect(region.locator("tbody tr").last).to_contain_text(first.name)
    for parameter in (
        "tiles-q=Harbour",
        "tiles-sort=-name",
        "tiles-page=2",
        "tiles-layout=table",
    ):
        expect(page).to_have_url(re.compile(re.escape(parameter)))

    switch.get_by_role("link", name="Tiles").click()
    expect(tiles).to_have_count(size)
    expect(switch.get_by_role("link", name="Tiles")).to_be_focused()

    for viewport in QA_VIEWPORTS:
        resize_viewport(page, viewport)
        expect(tiles).to_have_count(size)
        assert_no_horizontal_overflow(page)

    # The last size is the narrowest, with two columns.
    paged_url = page.url
    boxes.nth(1).click()
    expect(bar).to_contain_text("1 selected")
    expect(page).to_have_url(paged_url)
    assert_no_horizontal_overflow(page)
    bar.get_by_role("button", name="Clear", exact=True).click()
    expect(bar).to_be_hidden()

    # The page's tick boxes are easy to hit: a click near the edge of the target
    # ticks them, and the larger target takes nothing from the button above it.
    select_all = region.get_by_label("Select all on this page")
    page_box = bar.get_by_label("Select page")
    resize_viewport(page, {"width": 390, "height": 844})
    sort = region.get_by_role("button", name="Sort", exact=True)
    assert _click_target(sort)["height"] >= 44
    target = _click_target(select_all)
    assert target["height"] >= 44
    page.mouse.click(target["x"], target["top"])
    expect(ticked).to_have_count(size)
    target = _click_target(page_box)
    assert target["height"] >= 44
    assert target["width"] >= 44
    page.mouse.click(target["left"], target["y"])
    expect(ticked).to_have_count(0)
    expect(bar).to_be_hidden()
    target = _click_target(select_all)
    page.mouse.click(target["x"], target["bottom"])
    expect(ticked).to_have_count(size)
    target = _click_target(page_box)
    page.mouse.click(target["x"], target["bottom"])
    expect(ticked).to_have_count(0)

    resize_viewport(page, QA_VIEWPORTS[2])
    target = _click_target(select_all)
    assert target["height"] >= 24
    page.mouse.click(target["x"], target["bottom"])
    expect(ticked).to_have_count(size)
    target = _click_target(page_box)
    assert target["height"] >= 24
    assert target["width"] >= 24
    page.mouse.click(target["x"], target["top"])
    expect(ticked).to_have_count(0)
    expect(bar).to_be_hidden()
    resize_viewport(page, QA_VIEWPORTS[0])

    # A tile whose record is still loading keeps the spinner of its link inside itself.
    held: list[Route] = []
    page.route(re.compile(r"/stubs/\d+$"), lambda route: held.append(route))
    end_tile = tiles.nth(1)
    _press_picture(end_tile)
    spinner = end_tile.locator("[data-navigation-control-spinner]")
    expect(spinner).to_be_visible()
    tile_box, spinner_box = end_tile.bounding_box(), spinner.bounding_box()
    assert tile_box is not None
    assert spinner_box is not None
    assert spinner_box["x"] + spinner_box["width"] <= tile_box["x"] + tile_box["width"]
    assert (
        spinner_box["y"] + spinner_box["height"] <= tile_box["y"] + tile_box["height"]
    )
    assert_no_horizontal_overflow(page)
    held[0].continue_()
    expect(page).to_have_url(re.compile(r"/stubs/\d+$"))
