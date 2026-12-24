"""Browser flows for a table refreshed around an open dialog: focus, and the
dirty-form guard over a region swapped inside it.

The stub views have no authentication, so the flow needs no login.
"""

from __future__ import annotations

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Locator, Page, expect

from django.contrib.sites.models import Site

from tests.helpers import make_stub, make_stub_child
from tests.playwright.helpers import QA_VIEWPORTS, HeldRoutes, sign_in_as_staff
from tests.stub_models import StubModel

pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]

_LIST_PATH = "/test-panel/framework/notes-stubs/"
_STORED_ROWS_PATH = "/test-panel/framework/stubs/{pk}/__tabs/onopenquery"


def _open_notes(page: Page, stub: StubModel) -> Locator:
    """Open the Notes dialog of one row and return its note field."""
    page.get_by_role("link", name=f"Notes {stub.name}").first.click()
    note = page.locator("#app-modal").get_by_label("Note")
    expect(note).to_be_visible()
    return note


def test_focus_returns_to_the_row_trigger_after_the_table_refreshes(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    """A refresh replaces the trigger that opened the dialog, whether a save
    closes it or the refresh happens behind it; focus lands on the same row's
    new trigger."""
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

    # A refresh behind the open dialog, then Escape.
    page.goto(f"{live_server.url}{_LIST_PATH}")
    trigger = page.get_by_role("link", name=f"Notes {first.name}").locator(
        "visible=true"
    )
    trigger.evaluate("(link) => { window.oldTrigger = link; }")

    _open_notes(page, first)
    page.evaluate("htmx.trigger(document.body, 'itemChanged')")
    page.wait_for_function("() => !window.oldTrigger.isConnected")
    page.keyboard.press("Escape")

    expect(page.locator("#app-modal")).to_be_hidden()
    expect(trigger).to_be_focused()

    # The dialog closes before the refresh comes back.
    trigger.evaluate("(link) => { window.oldTrigger = link; }")
    _open_notes(page, first)
    held = HeldRoutes(page, "**/notes-stubs*")
    page.evaluate("htmx.trigger(document.body, 'itemChanged')")
    held.wait_for_count(1)
    page.keyboard.press("Escape")
    expect(trigger).to_be_focused()
    held.release_all_and_stop_holding()
    page.wait_for_function("() => !window.oldTrigger.isConnected")

    expect(trigger).to_be_focused()


def test_focus_goes_to_the_group_toggle_when_the_row_trigger_is_gone(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    """In a table that fetches rows on opening, a trigger a refresh leaves no
    match for gives its focus to the toggle of the row it was in."""
    stub = make_stub(name="row-a")
    make_stub_child(stub)
    sign_in_as_staff(page, live_server)
    page.set_viewport_size(QA_VIEWPORTS[2])
    page.goto(f"{live_server.url}{_STORED_ROWS_PATH.format(pk=stub.pk)}")
    table = page.locator("#onopenquery-table table")
    trigger = table.get_by_role("link", name=f"Rename {stub.name}")
    trigger.evaluate("(link) => { window.oldTrigger = link; }")

    trigger.click()
    expect(page.locator("#app-modal").get_by_label("Name")).to_be_visible()
    # No link in the refreshed table has this address.
    page.evaluate("window.oldTrigger.setAttribute('href', '/gone')")
    page.evaluate("htmx.trigger(document.body, 'stubOnOpenChanged')")
    page.wait_for_function("() => !window.oldTrigger.isConnected")
    page.keyboard.press("Escape")

    toggle = table.get_by_role("button", name=str(stub), exact=True)
    expect(page.locator("#app-modal")).to_be_hidden()
    expect(toggle).to_be_focused()

    # The same when the dialog closes before the refresh comes back.
    trigger.evaluate("(link) => { window.oldTrigger = link; }")
    trigger.click()
    expect(page.locator("#app-modal").get_by_label("Name")).to_be_visible()
    held = HeldRoutes(page, "**/onopenquery**")
    page.evaluate("htmx.trigger(document.body, 'stubOnOpenChanged')")
    held.wait_for_count(1)
    page.keyboard.press("Escape")
    expect(trigger).to_be_focused()
    page.evaluate("window.oldTrigger.setAttribute('href', '/gone')")
    held.release_all_and_stop_holding()
    page.wait_for_function("() => !window.oldTrigger.isConnected")

    expect(toggle).to_be_focused()


def test_text_typed_in_any_form_of_the_dialog_is_guarded_until_its_region_is_replaced(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    """Text typed in a second form holds the dialog open, and a swap that
    brings that form back empty lets it close. Forms a script moves about are
    not an edit, while a form added or removed still counts, identical to
    another or not."""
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

    page.unroute("**/fake-region")
    region = "".join(
        f'<form><input name="extra" aria-label="{label}" value="{value}"></form>'
        for label, value in [("First", "one"), ("Second", "two")]
    )
    page.route(
        "**/fake-region",
        lambda route: route.fulfill(body=region, content_type="text/html"),
    )
    page.goto(f"{live_server.url}{_LIST_PATH}")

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
