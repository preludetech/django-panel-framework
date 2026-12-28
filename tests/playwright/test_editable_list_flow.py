"""Browser flow for the editable-list panel on the stub instance page.

The stub views have no authentication, so the flow needs no login.
"""

from __future__ import annotations

import re
import time

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import (
    APIResponse,
    Locator,
    Page,
    Request,
    Response,
    Route,
    expect,
)

from django.contrib.sites.models import Site
from django.urls import reverse

from tests.helpers import make_stub, make_stub_entry
from tests.playwright.helpers import (
    QA_VIEWPORTS,
    HeldRoutes,
    assert_no_horizontal_overflow,
    resize_viewport,
)
from tests.stub_models import StubEntry

pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]


def test_editable_list_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    """One flow over the editable-list panel on the stub instance page.

    Proves that add, edit and remove update the list without a page load, with
    focus and announcer text; that an entry deleted behind the page's back is
    reported as unavailable; the cap line; "Add and add another"; the table
    layout's focus; that the dialogs stay inside the viewport; that a list
    without an Edit trigger announces and focuses the entry's Remove; that a
    slow refresh is not taken for the next Add's answer; that saving one entry
    twice announces both saves; that an Add refused on submit focuses the
    refusal's Close button; and that each row and card lays out its Edit
    and Remove buttons tidily at every viewport on both layouts.
    """
    _check_add_edit_remove_without_a_page_load(page, live_server)
    _check_entry_without_an_edit_trigger(page, live_server)
    _check_slow_refresh_from_add_another(page, live_server)
    _check_saving_one_entry_twice(page, live_server)
    _check_add_refused_on_submit_focuses_close(page, live_server)
    for tab in ("entries", "entries_table"):
        _check_footer_layout(page, live_server, tab)


_MOVES = "**/__actions/reorder_entry"


def _is_move(response: Response) -> bool:
    return "__actions/reorder_entry" in response.url


def _is_marked_as_refresh(request: Request) -> bool:
    """Whether the request says the user did not start it, which a table needs so
    that its answer leaves the address alone."""
    return request.headers.get("x-panel-event-refresh") == "true"


def test_editable_list_reorder_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    """One flow over a reorderable list: a move by keyboard, button and drag is
    saved and focus returns to the moved entry's handle; while one move saves
    no second one starts and a refresh of the panel neither aborts it nor
    leaves the old order on show; a move that fails goes back, with the list
    saying so; and the fetch after a refused move, or after one saved while a
    refresh replaced the list, is marked as a refresh."""
    parent = make_stub(name="Ordered parent")
    for position, title in enumerate(("Alpha", "Bravo", "Charlie")):
        make_stub_entry(parent, title, position=position)
    url = reverse(
        "panel_framework_test:framework",
        kwargs={"path_string": f"stubs/{parent.pk}/__tabs/entries_reorder"},
    )
    panel = page.locator("[data-panel='entries_reorder']")
    entries = panel.locator("li[data-editable-list-entry]")
    lifted = page.locator("[data-sortable-dragging]")

    def button(name: str) -> Locator:
        return panel.get_by_role("button", name=name, exact=True)

    def stored() -> list[str]:
        return list(
            StubEntry.objects.filter(parent=parent)
            .order_by("position")
            .values_list("title", flat=True)
        )

    def shows(*titles: str) -> None:
        expect(entries).to_have_count(3)
        for index, title in enumerate(titles):
            expect(entries.nth(index)).to_have_attribute("data-entry-title", title)

    page.goto(f"{live_server.url}{url}")
    page.evaluate("window.pageLoadMarker = 'still here'")

    # The ends have nowhere to go.
    expect(button("Move Alpha up")).to_be_disabled()
    expect(button("Move Charlie down")).to_be_disabled()
    expect(button("Move Alpha down")).to_be_enabled()

    # By keyboard.
    handle = button("Reorder Alpha")
    handle.focus()
    handle.press("Space")
    handle.press("ArrowDown")
    with page.expect_response(lambda r: r.request.method == "GET"):
        handle.press("Space")
    shows("Bravo", "Alpha", "Charlie")
    expect(handle).to_be_focused()
    assert stored() == ["Bravo", "Alpha", "Charlie"]

    # By button.
    with page.expect_response(lambda r: r.request.method == "GET"):
        button("Move Charlie up").click()
    shows("Bravo", "Charlie", "Alpha")
    expect(button("Reorder Charlie")).to_be_focused()
    expect(button("Move Alpha down")).to_be_disabled()
    assert stored() == ["Bravo", "Charlie", "Alpha"]

    # By drag, the last entry to above the first.
    start = button("Reorder Alpha").bounding_box()
    target = entries.nth(0).bounding_box()
    assert start is not None
    assert target is not None
    x = start["x"] + start["width"] / 2
    page.mouse.move(x, start["y"] + start["height"] / 2)
    page.mouse.down()
    page.mouse.move(x, target["y"] + target["height"] / 4, steps=8)
    with page.expect_response(lambda r: r.request.method == "GET"):
        page.mouse.up()
    shows("Alpha", "Bravo", "Charlie")
    expect(button("Reorder Alpha")).to_be_focused()
    assert stored() == ["Alpha", "Bravo", "Charlie"]

    # While a move saves, no second one starts, and a refresh of the panel
    # leaves the save running.
    held = HeldRoutes(page, _MOVES)
    button("Move Alpha down").click()
    held.wait_for_count(1)
    button("Move Charlie up").click()
    button("Reorder Charlie").press("Space")
    expect(lifted).to_have_count(0)
    shows("Bravo", "Alpha", "Charlie")
    with page.expect_response(lambda r: r.request.method == "GET"):
        page.evaluate("htmx.trigger(document.body, 'entryChanged')")
    shows("Alpha", "Bravo", "Charlie")
    assert len(held.held) == 1
    with (
        page.expect_response(_is_move) as saved,
        page.expect_response(lambda r: r.request.method == "GET") as after_save,
    ):
        held.release_all_and_stop_holding()
    assert saved.value.status == 204
    assert _is_marked_as_refresh(after_save.value.request)
    shows("Bravo", "Alpha", "Charlie")
    assert stored() == ["Bravo", "Alpha", "Charlie"]

    # A move that is not saved goes back, and the list says so.
    page.goto(f"{live_server.url}{url}")
    page.evaluate("window.pageLoadMarker = 'still here'")
    page.route(_MOVES, lambda route: route.fulfill(status=422, body=""))
    with page.expect_response(lambda r: r.request.method == "GET") as after_refusal:
        button("Move Bravo down").click()
    assert _is_marked_as_refresh(after_refusal.value.request)
    shows("Bravo", "Alpha", "Charlie")
    expect(panel.get_by_role("alert")).not_to_be_empty()
    expect(button("Reorder Bravo")).to_be_focused()
    expect(panel.locator("[aria-busy]")).to_have_count(0)
    assert stored() == ["Bravo", "Alpha", "Charlie"]
    assert page.evaluate("window.pageLoadMarker") == "still here"

    # The same when a refresh replaced the list while the move was out.
    page.unroute(_MOVES)
    refused = HeldRoutes(page, _MOVES)
    button("Move Bravo down").click()
    refused.wait_for_count(1)
    with page.expect_response(lambda r: r.request.method == "GET"):
        page.evaluate("htmx.trigger(document.body, 'entryChanged')")
    expect(panel.get_by_role("alert")).to_have_count(0)
    fetches: list[str] = []
    page.on(
        "request",
        lambda request: (
            fetches.append(request.url) if request.method == "GET" else None
        ),
    )
    refused.held[0][0].fulfill(status=422, body="")
    expect(panel.get_by_role("alert")).not_to_be_empty()
    shows("Bravo", "Alpha", "Charlie")
    expect(button("Reorder Bravo")).to_be_focused()
    # A second fetch would queue behind the first and redraw over the message.
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(300)
    assert len(fetches) == 1

    for viewport in QA_VIEWPORTS:
        resize_viewport(page, viewport)
        expect(button("Move Bravo down")).to_be_visible()
        assert_no_horizontal_overflow(page)


def _check_add_edit_remove_without_a_page_load(
    page: Page, live_server: pytest_django.live_server_helper.LiveServer
) -> None:
    parent = make_stub(name="Parent")
    modal = page.locator("#app-modal")
    panel = page.locator("[data-panel='entries']")
    announcer = page.locator("#scope-announcer")
    removal = page.locator("#toast-region-polite [data-toast-level]")

    page.goto(
        f"{live_server.url}/test-panel/framework/stubs/{parent.pk}/__tabs/entries"
    )
    page.evaluate("window.pageLoadMarker = 'still here'")
    expect(panel.get_by_text("No entries yet.")).to_be_visible()

    # Adding an entry shows it, puts focus on it and announces it.
    panel.get_by_role("link", name="Add stub entry").click()
    # htmx focuses the form's autofocus field again when the swap settles, so
    # typing into a second field before then lands in the first.
    expect(modal.get_by_label("Title")).to_be_visible()
    expect(page.locator("#app-modal-body")).not_to_have_class(
        re.compile(r"\bhtmx-settling\b")
    )
    modal.get_by_label("Title").fill("Alpha")
    modal.get_by_label("Detail").fill("first note")
    modal.get_by_role("button", name="Add", exact=True).click()
    expect(modal).to_be_hidden()
    expect(panel.get_by_text("Alpha")).to_be_visible()
    expect(panel.get_by_text("No entries yet.")).to_have_count(0)
    expect(panel.get_by_role("link", name="Edit Alpha, first note")).to_be_focused()
    expect(announcer).to_have_text("Added Alpha.")

    # Editing it shows the new title, puts focus on it and announces it.
    panel.get_by_role("link", name="Edit Alpha, first note").click()
    expect(modal.get_by_label("Title")).to_have_value("Alpha")
    modal.get_by_label("Title").fill("Beta")
    modal.get_by_role("button", name="Save").click()
    expect(modal).to_be_hidden()
    expect(panel.get_by_text("Beta")).to_be_visible()
    expect(panel.get_by_text("Alpha")).to_have_count(0)
    expect(panel.get_by_role("link", name="Edit Beta, first note")).to_be_focused()
    expect(announcer).to_have_text("Saved Beta.")

    # Cancelling an edit returns focus to its trigger and announces nothing.
    panel.get_by_role("link", name="Edit Beta, first note").click()
    expect(modal.get_by_label("Title")).to_have_value("Beta")
    modal.get_by_role("button", name="Cancel").click()
    expect(modal).to_be_hidden()
    expect(panel.get_by_role("link", name="Edit Beta, first note")).to_be_focused()
    expect(announcer).to_have_text("Saved Beta.")

    for title in ("Cora", "Dina"):
        panel.get_by_role("link", name="Add stub entry").click()
        modal.get_by_label("Title").fill(title)
        modal.get_by_role("button", name="Add", exact=True).click()
        expect(modal).to_be_hidden()
    expect(announcer).to_have_text("Added Dina.")

    # Removing a middle entry focuses the next one's Edit trigger.
    panel.get_by_role("link", name="Remove Cora").click()
    modal.get_by_role("button", name="Remove", exact=True).click()
    expect(modal).to_be_hidden()
    expect(panel.get_by_text("Cora")).to_have_count(0)
    expect(panel.get_by_role("link", name="Edit Dina")).to_be_focused()
    expect(removal).to_contain_text("Removed Cora.")

    # Removing the last entry focuses the previous one's Edit trigger.
    panel.get_by_role("link", name="Remove Dina").click()
    modal.get_by_role("button", name="Remove", exact=True).click()
    expect(modal).to_be_hidden()
    expect(panel.get_by_role("link", name="Edit Beta, first note")).to_be_focused()
    expect(removal).to_contain_text("Removed Dina.")

    # Removing the only entry focuses the empty state's Add trigger.
    panel.get_by_role("link", name="Remove Beta, first note").click()
    expect(modal.locator("#app-modal-body [data-modal-scroll]")).to_contain_text("Beta")
    modal.get_by_role("button", name="Remove", exact=True).click()
    expect(modal).to_be_hidden()
    expect(panel.get_by_text("No entries yet.")).to_be_visible()
    expect(panel.get_by_role("link", name="Add stub entry")).to_be_focused()
    expect(removal).to_contain_text("Removed Beta.")

    # An entry deleted behind the page's back is reported as unavailable.
    panel.get_by_role("link", name="Add stub entry").click()
    modal.get_by_label("Title").fill("Zed")
    modal.get_by_role("button", name="Add", exact=True).click()
    expect(modal).to_be_hidden()
    expect(panel.get_by_role("link", name="Edit Zed")).to_be_visible()
    StubEntry.objects.filter(title="Zed").delete()
    panel.get_by_role("link", name="Edit Zed").click()
    expect(modal.get_by_test_id("action-unavailable")).to_be_visible()
    page.keyboard.press("Escape")
    expect(modal).to_be_hidden()

    # No step loaded a page.
    assert page.evaluate("window.pageLoadMarker") == "still here", (
        "a step loaded a page"
    )

    # A full list shows the cap line with focus on it and no Add trigger.
    page.goto(
        f"{live_server.url}/test-panel/framework/stubs/{parent.pk}/__tabs/entries_capped"
    )
    capped = page.locator("[data-panel='entries_capped']")
    for title in ("One", "Two"):
        capped.get_by_role("link", name="Add stub entry").click()
        modal.get_by_label("Title").fill(title)
        modal.get_by_role("button", name="Add", exact=True).click()
        expect(modal).to_be_hidden()
    expect(capped.locator("[data-editable-list-cap]")).to_be_focused()
    expect(capped.get_by_role("link", name="Add stub entry")).to_have_count(0)
    expect(announcer).to_have_text("Added Two.")

    # "Add and add another" stays in the dialog and announces through its own notice.
    empty_parent = make_stub(name="Empty parent")
    page.goto(
        f"{live_server.url}/test-panel/framework/stubs/{empty_parent.pk}/__tabs/entries_add_another"
    )
    another = page.locator("[data-panel='entries_add_another']")
    another.get_by_role("link", name="Add stub entry").click()
    modal.get_by_label("Title").fill("First")
    modal.get_by_role("button", name="Add and add another").click()
    expect(modal.locator("[data-status-message]")).to_have_text("Added First.")
    expect(modal.get_by_label("Title")).to_be_focused()
    expect(another.get_by_text("First")).to_be_visible()
    expect(announcer).to_have_text("")
    page.keyboard.press("Escape")
    expect(modal).to_be_hidden()
    expect(another.get_by_role("link", name="Add stub entry")).to_be_focused()

    # The table layout focuses the visible trigger of an entry drawn twice.
    table_parent = make_stub(name="Table parent")
    page.goto(
        f"{live_server.url}/test-panel/framework/stubs/{table_parent.pk}/__tabs/entries_table"
    )
    table = page.locator("[data-panel='entries_table']")
    table.get_by_role("link", name="Add stub entry").click()
    modal.get_by_label("Title").fill("Row")
    modal.get_by_role("button", name="Add", exact=True).click()
    expect(modal).to_be_hidden()
    expect(table.get_by_role("link", name="Edit Row")).to_be_focused()
    table.get_by_role("link", name="Remove Row").click()
    modal.get_by_role("button", name="Remove", exact=True).click()
    expect(modal).to_be_hidden()
    expect(table.get_by_role("link", name="Add stub entry")).to_be_focused()
    table.get_by_role("link", name="Add stub entry").click()
    modal.get_by_label("Title").fill("Kept")
    modal.get_by_role("button", name="Add", exact=True).click()
    expect(modal).to_be_hidden()

    for viewport in QA_VIEWPORTS:
        resize_viewport(page, viewport)
        assert_no_horizontal_overflow(page)
        for trigger in (
            table.get_by_role("link", name="Add stub entry"),
            table.get_by_role("link", name="Remove Kept"),
        ):
            trigger.click()
            expect(modal).to_be_visible()
            box = modal.bounding_box()
            assert box is not None
            assert box["x"] >= 0, (
                f"Dialog starts left of the viewport at {viewport['width']}px"
            )
            assert box["x"] + box["width"] <= viewport["width"], (
                f"Dialog runs past the right edge at {viewport['width']}px"
            )
            page.keyboard.press("Escape")
            expect(modal).to_be_hidden()


def _check_entry_without_an_edit_trigger(
    page: Page, live_server: pytest_django.live_server_helper.LiveServer
) -> None:
    """A person who may add and remove but not change still hears which entry
    changed, and focus lands on that entry's own trigger."""
    parent = make_stub(name="No edit parent")
    modal = page.locator("#app-modal")
    panel = page.locator("[data-panel='entries_no_edit']")
    announcer = page.locator("#scope-announcer")
    removal = page.locator("#toast-region-polite [data-toast-level]")
    page.goto(
        f"{live_server.url}/test-panel/framework/stubs/{parent.pk}/__tabs/entries_no_edit"
    )

    for title in ("Alpha", "Beta"):
        panel.get_by_role("link", name="Add stub entry").click()
        modal.get_by_label("Title").fill(title)
        modal.get_by_role("button", name="Add", exact=True).click()
        expect(modal).to_be_hidden()
        expect(announcer).to_have_text(f"Added {title}.")
        expect(panel.get_by_role("link", name=f"Remove {title}")).to_be_focused()
    expect(panel.get_by_role("link", name="Edit Alpha")).to_have_count(0)

    # Removing an entry focuses the next entry's Remove trigger.
    panel.get_by_role("link", name="Remove Alpha").click()
    modal.get_by_role("button", name="Remove", exact=True).click()
    expect(modal).to_be_hidden()
    expect(removal).to_contain_text("Removed Alpha.")
    expect(panel.get_by_role("link", name="Remove Beta")).to_be_focused()


def _check_slow_refresh_from_add_another(
    page: Page, live_server: pytest_django.live_server_helper.LiveServer
) -> None:
    """The list's refresh after "Add and add another" arrives late, after the
    next plain Add has closed the dialog. It shows the list before that Add,
    so it must not be read as the Add's answer."""
    parent = make_stub(name="Slow refresh parent")
    modal = page.locator("#app-modal")
    panel = page.locator("[data-panel='entries_add_another']")
    announcer = page.locator("#scope-announcer")
    claimed: list[Route] = []
    held: list[tuple[Route, APIResponse]] = []

    def hold_first_panel_refresh(route: Route) -> None:
        if route.request.headers.get("hx-request") != "true" or claimed:
            route.continue_()
            return
        # Claimed before the fetch, so a request arriving mid-fetch is not held too.
        claimed.append(route)
        # Answered now, so it holds the list as it was, and handed back later.
        held.append((route, route.fetch()))

    page.goto(
        f"{live_server.url}/test-panel/framework/stubs/{parent.pk}/__tabs/entries_add_another"
    )
    page.route("**/__tabs/entries_add_another*", hold_first_panel_refresh)

    panel.get_by_role("link", name="Add stub entry").click()
    modal.get_by_label("Title").fill("Alpha")
    modal.get_by_role("button", name="Add and add another").click()
    expect(modal.locator("[data-status-message]")).to_have_text("Added Alpha.")
    modal.get_by_label("Title").fill("Beta")
    modal.get_by_role("button", name="Add", exact=True).click()
    expect(modal).to_be_hidden()
    # The route handler runs between Playwright calls, and its fetch can still
    # be in flight once the dialog has closed, so give it time to finish.
    deadline = time.monotonic() + 5
    while not held and time.monotonic() < deadline:
        page.wait_for_timeout(50)
    assert len(held) == 1, "the first list refresh was not held"

    # htmx queues the plain Add's refresh behind the held one, so it runs
    # once the stale list has landed.
    stale_route, stale_response = held[0]
    stale_route.fulfill(response=stale_response)

    expect(panel.get_by_text("Beta")).to_be_visible()
    expect(announcer).to_have_text("Added Beta.")
    expect(panel.get_by_role("link", name="Edit Beta")).to_be_focused()


def _check_saving_one_entry_twice(
    page: Page, live_server: pytest_django.live_server_helper.LiveServer
) -> None:
    """A live region whose text does not change is not read again, so the
    announcer is emptied before each message."""
    parent = make_stub(name="Twice parent")
    make_stub_entry(parent, "Alpha")
    modal = page.locator("#app-modal")
    panel = page.locator("[data-panel='entries']")
    announcer = page.locator("#scope-announcer")
    page.goto(
        f"{live_server.url}/test-panel/framework/stubs/{parent.pk}/__tabs/entries"
    )
    page.evaluate(
        """() => {
            window.announced = [];
            const region = document.getElementById("scope-announcer");
            new MutationObserver(() => window.announced.push(region.textContent))
                .observe(region, {childList: true, characterData: true, subtree: true});
        }"""
    )

    for _ in range(2):
        panel.get_by_role("link", name="Edit Alpha").click()
        modal.get_by_role("button", name="Save").click()
        expect(modal).to_be_hidden()
        expect(announcer).to_have_text("Saved Alpha.")
        expect(panel.get_by_role("link", name="Edit Alpha")).to_be_focused()

    # The announcer clears and refills a moment after the list refreshes, so
    # wait for the observer to have seen all three changes before comparing.
    page.wait_for_function("window.announced.length >= 3")

    # The region starts empty, so only the second save has a text to clear.
    assert page.evaluate("window.announced") == [
        "Saved Alpha.",
        "",
        "Saved Alpha.",
    ], "announcer did not clear and refill between the two saves"


def _check_add_refused_on_submit_focuses_close(
    page: Page, live_server: pytest_django.live_server_helper.LiveServer
) -> None:
    """A list that filled up while its Add dialog was open refuses the submit
    with a message dialog. Focus used to land on that dialog's heading."""
    parent = make_stub(name="Filled meanwhile parent")
    modal = page.locator("#app-modal")
    page.goto(
        f"{live_server.url}/test-panel/framework/stubs/{parent.pk}/__tabs/entries_capped"
    )
    page.locator("[data-panel='entries_capped']").get_by_role(
        "link", name="Add stub entry"
    ).click()
    modal.get_by_label("Title").fill("Late")
    for title in ("One", "Two"):
        make_stub_entry(parent, title)

    modal.get_by_role("button", name="Add", exact=True).click()

    expect(modal.locator("#app-modal-body form")).to_have_count(0)
    expect(modal.locator("footer button[x-on\\:click=cancel]")).to_be_focused()
    page.keyboard.press("Escape")
    expect(modal).to_be_hidden()


def _check_footer_layout(
    page: Page, live_server: pytest_django.live_server_helper.LiveServer, tab: str
) -> None:
    """Every entry's Edit and Remove sit side by side under its title and
    detail, starting at the title's left edge, each as wide as its label, at
    the same offset on every entry whether or not it has a detail."""
    parent = make_stub(name=f"Footer parent {tab}")
    entries_and_details = {
        "Nomsa Dlamini": "Mother, 082 555 0101",
        "Pieter van Wyk": "Neighbour, 083 555 0142",
        "Aisha": "",
    }
    for title, detail in entries_and_details.items():
        make_stub_entry(parent, title, detail)

    page.goto(f"{live_server.url}/test-panel/framework/stubs/{parent.pk}/__tabs/{tab}")

    page.wait_for_load_state("networkidle")

    for viewport in QA_VIEWPORTS:
        width = viewport["width"]
        resize_viewport(page, viewport)
        entries = page.locator("li[data-editable-list-entry]:visible")
        if tab == "entries_table" and entries.count() == 0:
            # A wide container shows the table: the pair stays on one line in the last cell.
            for title in entries_and_details:
                edit_box = page.get_by_role("link", name=f"Edit {title}").bounding_box()
                remove_box = page.get_by_role(
                    "link", name=f"Remove {title}"
                ).bounding_box()
                assert edit_box is not None
                assert remove_box is not None
                assert edit_box["y"] == pytest.approx(remove_box["y"], abs=1), (
                    f"Edit and Remove of {title} not on one line in the table at {width}px"
                )
            continue
        assert entries.count() == len(entries_and_details), (
            f"Wrong visible entry count at {width}px on {tab}"
        )
        offsets: set[int] = set()
        for title, detail in entries_and_details.items():
            entry = entries.filter(has=page.get_by_role("link", name=f"Edit {title}"))
            title_box = entry.get_by_text(title, exact=True).bounding_box()
            text_box = (
                entry.get_by_text(detail, exact=True).bounding_box()
                if detail
                else title_box
            )
            edit_box = entry.get_by_role("link", name=f"Edit {title}").bounding_box()
            remove_box = entry.get_by_role(
                "link", name=f"Remove {title}"
            ).bounding_box()
            entry_box = entry.bounding_box()
            assert title_box is not None
            assert text_box is not None
            assert edit_box is not None
            assert remove_box is not None
            assert entry_box is not None
            assert edit_box["y"] == pytest.approx(remove_box["y"], abs=1), (
                f"Edit and Remove of {title} not on one line at {width}px on {tab}"
            )
            gap_under_text = edit_box["y"] - (text_box["y"] + text_box["height"])
            assert 8 <= gap_under_text <= 16, (
                f"Buttons of {title} not 8-16px under the text at {width}px on {tab}"
            )
            assert edit_box["x"] == pytest.approx(title_box["x"], abs=1), (
                f"Edit of {title} not at the title's left edge at {width}px on {tab}"
            )
            assert remove_box["x"] > edit_box["x"] + edit_box["width"], (
                f"Remove of {title} not beside Edit at {width}px on {tab}"
            )
            for name, box in (("Edit", edit_box), ("Remove", remove_box)):
                label_width = _label_width(
                    entry.get_by_role("link", name=f"{name} {title}")
                )
                assert box["width"] == pytest.approx(label_width, abs=1), (
                    f"{name} of {title} wider than its label at {width}px on {tab}"
                )
            offsets.add(round(edit_box["x"] - entry_box["x"]))
        assert len(offsets) == 1, (
            f"Button offsets differ between entries at {width}px on {tab}"
        )


def _label_width(button: Locator) -> float:
    """The width the button takes when sized to its own label and padding.

    A button laid out at this width is not stretched by its row, whatever
    the width of the font the browser picked for the label.
    """
    label_width: float = button.evaluate(
        """(el) => {
            const style = el.style.cssText;
            el.style.cssText +=
                ";flex:none!important;width:max-content!important"
                + ";min-width:0!important;max-width:none!important";
            const labelWidth = el.getBoundingClientRect().width;
            el.style.cssText = style;
            return labelWidth;
        }"""
    )
    return label_width
