"""Browser flow for a table refreshed around an open dialog: focus, the groups
a reader opened, and the dirty-form guard over a region swapped inside it.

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

_LIST_PATH = "/test-panel/framework/notes-stubs/"
_CHILD_ROWS_PATH = "/test-panel/framework/stubs/{pk}/__tabs/childrows"


def _open_notes(page: Page, stub: StubModel) -> Locator:
    """Open the Notes dialog of one row and return its note field."""
    page.get_by_role("link", name=f"Notes {stub.name}").first.click()
    note = page.locator("#app-modal").get_by_label("Note")
    expect(note).to_be_visible()
    return note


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


def test_focus_returns_to_the_row_trigger_when_the_table_refreshed_under_the_dialog(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    """A refresh behind an open dialog replaces its trigger; closing the
    dialog puts focus on the same row's new trigger."""
    stub = make_stub(name="row-a")
    page.goto(f"{live_server.url}{_LIST_PATH}")
    trigger = page.get_by_role("link", name=f"Notes {stub.name}").locator(
        "visible=true"
    )
    trigger.evaluate("(link) => { window.oldTrigger = link; }")

    _open_notes(page, stub)
    page.evaluate("htmx.trigger(document.body, 'itemChanged')")
    page.wait_for_function("() => !window.oldTrigger.isConnected")
    page.keyboard.press("Escape")

    expect(page.locator("#app-modal")).to_be_hidden()
    expect(trigger).to_be_focused()


def test_text_typed_in_any_form_of_the_dialog_is_guarded_until_its_region_is_replaced(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    """Text typed in a second form holds the dialog open, and a swap that
    brings that form back empty lets it close."""
    stub = make_stub(name="row-a")
    region = '<form id="second"><input name="extra" aria-label="Extra" value=""></form>'
    page.route(
        "**/fake-region",
        lambda route: route.fulfill(body=region, content_type="text/html"),
    )
    load_region = """() => htmx.ajax("GET", "/fake-region", {
        target: "#region", swap: "innerHTML",
    })"""
    page.goto(f"{live_server.url}{_LIST_PATH}")
    _open_notes(page, stub)
    page.evaluate(
        """() => document.getElementById("app-modal-body")
            .insertAdjacentHTML("beforeend", '<div id="region"></div>')"""
    )
    page.evaluate(load_region)
    modal = page.locator("#app-modal")
    extra = modal.get_by_label("Extra")

    extra.fill("typed")
    page.keyboard.press("Escape")
    keep = modal.get_by_role("button", name="Keep editing")
    expect(keep).to_be_visible()
    keep.click()

    page.evaluate(load_region)
    expect(extra).to_have_value("")
    page.keyboard.press("Escape")
    expect(modal).to_be_hidden()


def test_reordering_the_forms_of_a_dialog_is_not_an_edit(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    """Forms a script moves about used to read as edited, while a form added
    or removed still counts, identical to another or not."""
    stub = make_stub(name="row-a")
    region = "".join(
        f'<form><input name="extra" aria-label="{label}" value="{value}"></form>'
        for label, value in [("First", "one"), ("Second", "two")]
    )
    page.route(
        "**/fake-region",
        lambda route: route.fulfill(body=region, content_type="text/html"),
    )
    page.goto(f"{live_server.url}{_LIST_PATH}")
    modal = page.locator("#app-modal")
    keep = modal.get_by_role("button", name="Keep editing")

    def open_with_three_forms() -> Locator:
        """Open the dialog and give it two more forms; return its own field."""
        note = _open_notes(page, stub)
        page.evaluate(
            """() => document.getElementById("app-modal-body")
                .insertAdjacentHTML("beforeend", '<div id="region"></div>')"""
        )
        page.evaluate(
            """() => htmx.ajax("GET", "/fake-region", {
                target: "#region", swap: "innerHTML",
            })"""
        )
        expect(modal.get_by_label("Second")).to_be_visible()
        return note

    # Move the last form to the front, then have the dialog look again.
    note = open_with_three_forms()
    page.evaluate(
        """() => {
            const region = document.getElementById("region");
            region.prepend(region.lastElementChild);
        }"""
    )
    note.dispatch_event("input")
    page.keyboard.press("Escape")
    expect(modal).to_be_hidden()

    note = open_with_three_forms()
    page.evaluate("""() => document.getElementById("region").lastChild.remove()""")
    note.dispatch_event("input")
    page.keyboard.press("Escape")
    expect(keep).to_be_visible()
    keep.click()
    modal.get_by_role("button", name="Cancel").click()
    expect(modal).to_be_hidden()

    # A second copy of a form already there.
    note = _open_notes(page, stub)
    note.evaluate(
        "(field) => field.form.after(field.form.cloneNode(true))",
    )
    note.dispatch_event("input")
    page.keyboard.press("Escape")
    expect(keep).to_be_visible()
