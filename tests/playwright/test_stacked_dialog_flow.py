"""Browser flow for the dialog stacked above ``#app-modal``.

The stub rows each open a Notes dialog holding triggers for a second dialog.
The stub views have no authentication, so the flow needs no login.
"""

from __future__ import annotations

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Locator, Page, expect

from django.contrib.sites.models import Site

from tests.helpers import make_stub
from tests.stub_models import StubModel

pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]

_LIST_PATH = "/test-panel/framework/stacked-stubs/"
_CHILD_ROWS_PATH = "/test-panel/framework/stubs/{pk}/__tabs/childrows"


def _open_notes(page: Page, stub: StubModel) -> Locator:
    """Open the Notes dialog of one row and return its note field."""
    page.get_by_role("link", name=f"Notes {stub.name}").first.click()
    note = page.locator("#app-modal").get_by_label("Note")
    expect(note).to_be_visible()
    return note


def _open_stacked(page: Page, label: str) -> Locator:
    page.locator("#app-modal").get_by_role("link", name=label).click()
    stacked = page.locator("#app-modal-stacked")
    expect(stacked).to_be_visible()
    return stacked


def test_stacked_dialog_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    """A dialog opened from inside another leaves the first open, and Esc, the
    backdrop, the close control, a 204 and a 404 act on the stacked one only."""
    stub = make_stub(name="row-a")
    make_stub(name="row-b")
    parent = page.locator("#app-modal")
    stacked = page.locator("#app-modal-stacked")

    page.goto(f"{live_server.url}{_LIST_PATH}")
    note = _open_notes(page, stub)
    note.fill("Typed into the parent")

    # Both dialogs are open, each named by its own heading.
    opener = parent.get_by_role("link", name="Rename it")
    _open_stacked(page, "Rename it")
    expect(parent).to_be_visible()
    expect(page.get_by_role("dialog", name="Rename stub")).to_be_visible()
    expect(stacked.locator("#app-modal-stacked-body h2")).to_have_id(
        "app-modal-stacked-title"
    )
    expect(parent.locator("#app-modal-body h2")).to_have_id("app-modal-title")

    # Esc on a clean stacked dialog closes it and leaves the dirty parent as it
    # was, with no discard prompt, and focus goes back into the parent.
    page.keyboard.press("Escape")
    expect(stacked).to_be_hidden()
    expect(parent).to_be_visible()
    expect(parent.get_by_role("dialog", name="Discard changes?")).to_be_hidden()
    expect(note).to_have_value("Typed into the parent")
    expect(opener).to_be_focused()

    # Two Esc presses on a dirty stacked form show its prompt and leave the
    # parent alone.
    _open_stacked(page, "Rename it")
    stacked.get_by_label("Name").fill("dirty")
    page.keyboard.press("Escape")
    expect(stacked.get_by_role("button", name="Keep editing")).to_be_visible()
    page.keyboard.press("Escape")
    expect(stacked.get_by_role("button", name="Keep editing")).to_be_visible()
    expect(parent.get_by_role("button", name="Keep editing")).to_be_hidden()
    expect(note).to_be_visible()
    stacked.get_by_role("button", name="Keep editing").click()
    expect(stacked.get_by_label("Name")).to_have_value("dirty")

    # A 422 renders in the stacked dialog with its own ids.
    stacked.get_by_label("Name").fill("row-b")
    stacked.get_by_role("button", name="Save").click()
    expect(stacked.get_by_text("Another stub has this name.")).to_be_visible()
    expect(stacked.locator("#app-modal-stacked-body h2")).to_have_id(
        "app-modal-stacked-title"
    )
    expect(note).to_have_value("Typed into the parent")

    # The close control on a dirty form asks, and Discard closes the stacked
    # dialog only. The re-render took a fresh baseline, so it is edited again.
    stacked.get_by_label("Name").fill("row-b again")
    stacked.locator("header").get_by_role("button", name="Close").click()
    stacked.get_by_role("button", name="Discard").click()
    expect(stacked).to_be_hidden()
    expect(parent).to_be_visible()

    # A backdrop click on a dialog with no form closes it alone. The viewport
    # corner is clear of the centred dialog.
    _open_stacked(page, "Show info")
    page.mouse.click(5, 5)
    expect(stacked).to_be_hidden()
    expect(parent).to_be_visible()

    # A 204 closes only the stacked dialog and fires its events.
    _open_stacked(page, "Rename it")
    stacked.get_by_label("Name").fill("row-renamed")
    stacked.get_by_role("button", name="Save").click()
    expect(stacked).to_be_hidden()
    expect(parent).to_be_visible()
    expect(note).to_have_value("Typed into the parent")
    expect(opener).to_be_focused()
    assert StubModel.objects.filter(name="row-renamed").exists()

    # A 404 in the stacked dialog leaves the parent's content.
    _open_stacked(page, "Rename it")
    StubModel.objects.filter(pk=stub.pk).delete()
    stacked.get_by_label("Name").fill("anything")
    stacked.get_by_role("button", name="Save").click()
    expect(stacked.locator("[data-htmx-swap-error]")).to_be_visible()
    expect(parent).to_be_visible()
    expect(note).to_have_value("Typed into the parent")
    page.keyboard.press("Escape")
    expect(stacked).to_be_hidden()
    expect(parent).to_be_visible()


def test_a_dialog_opened_from_the_page_leaves_the_stacked_one_closed(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    """The first dialog opens and closes as it always did, and the stacked one
    stays out of the way."""
    stub = make_stub(name="row-a")
    page.goto(f"{live_server.url}{_LIST_PATH}")

    note = _open_notes(page, stub)
    expect(page.locator("#app-modal-stacked")).to_be_hidden()
    page.keyboard.press("Escape")

    expect(page.locator("#app-modal")).to_be_hidden()
    expect(note).to_be_hidden()


def test_child_row_groups_the_reader_toggled_survive_a_refresh_of_the_table(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    """A group the reader closed stays closed when the table's region is
    swapped for a fresh one."""
    stub = make_stub(name="row-a")
    page.goto(f"{live_server.url}{_CHILD_ROWS_PATH.format(pk=stub.pk)}")
    table = page.locator("#childrows-table table")
    outer = table.get_by_role("button", name="group", exact=True)
    grandchild = table.get_by_text("leaf-one")
    expect(grandchild).to_be_visible()

    outer.click()
    expect(grandchild).to_be_hidden()

    page.evaluate(
        """() => htmx.ajax("GET", window.location.href, {
            target: "#childrows-table", select: "#childrows-table", swap: "outerHTML",
        })"""
    )
    page.wait_for_function(
        "() => !document.querySelector('#childrows-table.htmx-swapping')"
    )

    expect(table.get_by_role("button", name="group", exact=True)).to_have_attribute(
        "aria-expanded", "false"
    )
    expect(table.get_by_text("leaf-one")).to_be_hidden()


def test_focus_returns_to_the_row_trigger_after_a_save_refreshes_the_table(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    """A save closes the dialog and refreshes the table, which replaces the
    trigger that opened it; focus lands on the same row's new trigger."""
    first = make_stub(name="row-a")
    make_stub(name="row-b")
    page.goto(f"{live_server.url}{_LIST_PATH}")

    note = _open_notes(page, first)
    note.fill("kept")
    page.evaluate(
        """() => {
            window.tableSwapped = false;
            document.body.addEventListener("htmx:afterSettle", (event) => {
                if (event.detail.target.hasAttribute("data-table-region")) {
                    window.tableSwapped = true;
                }
            });
        }"""
    )
    page.locator("#app-modal").get_by_role("button", name="Save").click()

    expect(page.locator("#app-modal")).to_be_hidden()
    page.wait_for_function("window.tableSwapped")
    expect(
        page.get_by_role("link", name=f"Notes {first.name}").locator("visible=true")
    ).to_be_focused()
