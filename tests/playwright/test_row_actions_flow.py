"""Browser flow for a table's row actions: the row menu by keyboard, a dialog
and a post from its items, where focus goes afterwards, and a refused post from
a visible button. With JavaScript off, the same items through a `<details>`.
"""

from __future__ import annotations

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Browser, Locator, Page, Request, expect

from django.contrib.sites.models import Site

from tests.helpers import make_stub_sortable
from tests.playwright.helpers import (
    QA_VIEWPORTS,
    assert_no_horizontal_overflow,
    panel_path,
    resize_viewport,
    sign_in_as_staff,
)
from tests.stub_models import StubSortable

# transaction=True: the live server reads the rows on another connection.
pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]


def _assert_hit_area(target: Locator, size: int) -> None:
    """Pointer presses anywhere in a `size` square about `target`'s centre land
    on it."""
    target.scroll_into_view_if_needed()
    assert target.evaluate(
        """(element, size) => {
            const box = element.getBoundingClientRect();
            const reach = size / 2 - 1;
            return [[-reach, 0], [reach, 0], [0, -reach], [0, reach]].every(([x, y]) =>
                element.contains(document.elementFromPoint(
                    box.left + box.width / 2 + x, box.top + box.height / 2 + y,
                )),
            );
        }""",
        size,
    )


def _place_on_page(target: Locator) -> list[float]:
    """Where `target` is on the page, and its size. Scrolling does not change it."""
    place: list[float] = target.evaluate(
        """element => {
            const box = element.getBoundingClientRect();
            return [box.left + scrollX, box.top + scrollY, box.width, box.height]
                .map((value) => Math.round(value * 10) / 10);
        }"""
    )
    return place


def _assert_opening_moves_nothing(page: Page, summary: Locator) -> None:
    """Opening the `<details>` menu of `summary` at each viewport leaves its
    button where it was, level with the buttons beside it, and shows every item
    on screen, not cut off."""
    for viewport in QA_VIEWPORTS:
        resize_viewport(page, viewport)
        # Hovering scrolls the button into view and waits until it has settled.
        summary.hover()
        closed = _place_on_page(summary)
        summary.click()
        assert _place_on_page(summary) == closed, f"the button moved at {viewport}"
        assert summary.evaluate(
            """summary => {
                const middle = (el) => {
                    const box = el.getBoundingClientRect();
                    return box.top + box.height / 2;
                };
                const buttons = summary.closest("[data-action-menu]").parentElement
                    .querySelectorAll(":scope > a, :scope > button");
                return buttons.length > 0 && [...buttons].every(
                    (button) => Math.abs(middle(button) - middle(summary)) < 1.5,
                );
            }"""
        ), f"the button is out of line with its neighbours at {viewport}"
        items = summary.locator("xpath=..").get_by_role("menuitem")
        for item in items.all():
            assert item.evaluate(
                """item => {
                    const box = item.getBoundingClientRect();
                    return [[box.left + 2, box.top + 2], [box.right - 2, box.bottom - 2]]
                        .every(([x, y]) => item.contains(document.elementFromPoint(x, y)));
                }"""
            ), f"a menu item is cut off at {viewport}"
        assert_no_horizontal_overflow(page)
        summary.click()


def test_a_row_menu_is_used_by_keyboard_and_its_items_open_and_post(
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    page: Page,
) -> None:
    for position, name in enumerate(["Apple", "Banana"], start=1):
        make_stub_sortable(name, position)
    make_stub_sortable("Damson", 3, is_pinned=True)
    # The last row, so its menu opens past the foot of the table's scroll box.
    make_stub_sortable("Cherry", 4)
    sign_in_as_staff(page, live_server)
    page.goto(f"{live_server.url}{panel_path('row-actions', 'lock')}")
    rows = page.locator("tbody tr")
    trigger = page.get_by_role("button", name="More actions for Cherry")
    menu = page.get_by_role("menu", name="More actions for Cherry")
    items = menu.get_by_role("menuitem")

    page.get_by_role("button", name="Pin: Cherry").focus()
    page.keyboard.press("Tab")
    expect(trigger).to_be_focused()
    page.keyboard.press("Enter")
    expect(items.first).to_be_focused()
    page.keyboard.press("ArrowDown")
    expect(items.nth(1)).to_be_focused()
    page.keyboard.press("End")
    expect(items.last).to_be_focused()
    page.keyboard.press("Home")
    expect(items.first).to_be_focused()
    for item in items.all():
        expect(item).to_be_in_viewport(ratio=1)
    page.keyboard.press("Escape")
    expect(menu).to_be_hidden()
    expect(trigger).to_be_focused()

    # A click on the button of a menu that is still fading out opens it again.
    trigger.click()
    expect(items.first).to_be_visible()
    trigger.dblclick()
    expect(trigger).to_have_attribute("aria-expanded", "true")
    menu.get_by_role("menuitem", name="Lock: Cherry").click()
    dialog = page.locator("#app-modal")
    expect(dialog).to_be_visible()
    dialog.get_by_role("button", name="Cancel").click()
    expect(dialog).to_be_hidden()
    expect(trigger).to_be_focused()

    trigger.click()
    menu.get_by_role("menuitem", name="Lock: Cherry").click()
    dialog.get_by_role("button", name="Lock", exact=True).click()
    expect(dialog).to_be_hidden()
    # The item leaving the page shows the table has been refreshed.
    expect(page.locator('tbody [aria-label="Lock: Cherry"]')).to_have_count(0)
    expect(trigger).to_be_focused()

    errors = page.locator('#toast-region-assertive > [data-toast-level="error"]')
    page.route(
        "**/__actions/send_row_to_end**",
        lambda route: route.fulfill(status=500),
        times=1,
    )
    page.get_by_role("button", name="More actions for Apple").click()
    page.get_by_role("menuitem", name="Send to end: Apple").click()
    expect(errors).to_have_count(1)
    expect(page.get_by_role("button", name="More actions for Apple")).to_be_focused()

    posts: list[Request] = []
    page.on(
        "request",
        lambda request: posts.append(request) if request.method == "POST" else None,
    )
    page.get_by_role("button", name="More actions for Apple").click()
    page.get_by_role("menuitem", name="Send to end: Apple").click()
    expect(rows.last).to_contain_text("Apple")
    expect(errors, "a successful post left the failure up").to_have_count(0)
    expect(page.get_by_role("button", name="More actions for Apple")).to_be_focused()
    assert len(posts) == 1

    # Deleting a row of a scrolled page used to jump to the top: focus moves to
    # the table's anchor, which is above the window, and the page followed it.
    page.set_viewport_size({"width": 1920, "height": 300})
    # Spare height below the table, so losing a row cannot shorten the page
    # past where it is scrolled.
    page.evaluate("document.body.style.paddingBottom = '600px'")
    anchor = page.locator("[data-table-anchor]")
    anchor.evaluate(
        "element => window.scrollBy(0, element.getBoundingClientRect().bottom + 20)"
    )
    expect(anchor).not_to_be_in_viewport()
    scrolled_to = page.evaluate("window.scrollY")
    page.get_by_role("button", name="More actions for Banana").click()
    page.get_by_role("menuitem", name="Delete: Banana").click()
    dialog.get_by_role("button", name="Delete", exact=True).click()
    expect(rows).to_have_count(3)
    expect(anchor).to_be_focused()
    assert page.evaluate("window.scrollY") == scrolled_to

    sent = len(posts)
    page.get_by_role("button", name="Pin: Damson").click()
    expect(dialog).to_be_visible()
    expect(dialog.get_by_role("button", name="Close").last).to_be_focused()
    # The button submits a form too, and htmx's request is the only one sent.
    assert len(posts) == sent + 1
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()

    for viewport in QA_VIEWPORTS:
        resize_viewport(page, viewport)
        assert_no_horizontal_overflow(page)

    # At phone width the same menu is on the row's card.
    resize_viewport(page, QA_VIEWPORTS[0])
    expect(rows.first).to_be_hidden()
    _assert_hit_area(trigger, 44)
    trigger.click()
    menu.get_by_role("menuitem", name="History: Cherry").click()
    expect(dialog).to_be_visible()
    dialog.get_by_role("button", name="Cancel").click()
    expect(dialog).to_be_hidden()
    expect(trigger).to_be_focused()

    # A save from a header's menu replaces the header, menu and all.
    resize_viewport(page, QA_VIEWPORTS[-1])
    cherry = StubSortable.objects.get(name="Cherry")
    page.goto(f"{live_server.url}{panel_path('row-actions', f'headers/{cherry.pk}')}")
    header = page.locator("#instance-header")
    more = header.get_by_role("button", name="More actions")
    more.click()
    header.get_by_role("menuitem", name="Renumber").click()
    dialog.get_by_role("button", name="Renumber", exact=True).click()
    expect(dialog).to_be_hidden()
    expect(header).to_contain_text("Position 9")
    expect(more).to_be_focused()


def test_a_row_menu_works_without_javascript(
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    browser: Browser,
) -> None:
    for position, name in enumerate(["Apple", "Banana"], start=1):
        make_stub_sortable(name, position)
    context = browser.new_context(java_script_enabled=False)
    try:
        page = context.new_page()
        sign_in_as_staff(page, live_server)
        page_url = f"{live_server.url}{panel_path('row-actions', 'bulk')}"
        page.goto(page_url)
        rows = page.locator("tbody tr")
        summary = page.locator('tbody summary[aria-label="More actions for Apple"]')

        summary.click()
        page.get_by_role("menuitem", name="History: Apple").click()
        dialog = page.locator("#app-modal")
        expect(dialog).to_be_visible()
        dialog.get_by_role("link", name="Cancel").click()
        expect(page).to_have_url(page_url)

        summary.click()
        page.get_by_role("menuitem", name="Send to end: Apple").click()
        expect(rows.last).to_contain_text("Apple")
        expect(page).to_have_url(page_url)

        with page.expect_navigation():
            page.locator('tbody [aria-label="Pin: Banana"]').click()
        expect(page).to_have_url(page_url)
        assert StubSortable.objects.get(name="Banana").is_pinned

        _assert_opening_moves_nothing(
            page,
            page.locator('summary[aria-label="More actions for Apple"]').locator(
                "visible=true"
            ),
        )

        apple = StubSortable.objects.get(name="Apple")
        header_url = (
            f"{live_server.url}{panel_path('row-actions', f'headers/{apple.pk}')}"
        )
        page.goto(header_url)
        header = page.locator("#instance-header")
        more = header.locator('summary[aria-label="More actions"]')
        _assert_opening_moves_nothing(page, more)
        more.click()
        header.get_by_role("menuitem", name="Pin").click()
        expect(header).to_contain_text(", pinned")
        expect(page).to_have_url(header_url)
    finally:
        context.close()
