"""Browser flow for the requests of a dialog whose field refreshes it: a submit
and a newer refresh each win over a refresh that is still out.

The stub views have no authentication, so the flow needs no login.
"""

from __future__ import annotations

import re

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Locator, Page, Route, expect

from django.contrib.sites.models import Site

from tests.helpers import make_stub
from tests.stub_panels import StubCountAction

pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]


def _open_count_dialog(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    settle_delay: int = 20,
) -> Locator:
    stub = make_stub("Ada Lovelace")
    page.goto(f"{live_server.url}/test-panel/framework/stubs/{stub.pk}/__tabs/count")
    page.evaluate("delay => (htmx.config.defaultSettleDelay = delay)", settle_delay)
    page.get_by_role("link", name="Count", exact=True).last.click()
    modal = page.locator("#app-modal")
    expect(modal.get_by_label("Name")).to_be_focused()
    return modal


@pytest.mark.parametrize("settle_delay", [20, 600], ids=["settled", "settling"])
def test_a_submit_during_a_dialog_refresh_still_closes_the_dialog(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
    monkeypatch: pytest.MonkeyPatch,
    settle_delay: int,
) -> None:
    """The refresh answered while the save was out and replaced the form, so the
    save's close event was lost and the dialog stayed open over a finished save.
    htmx forgets a request sent before the dialog settled, so that one is a case."""
    monkeypatch.setattr(StubCountAction, "refresh_scope", "dialog")
    modal = _open_count_dialog(page, live_server, settle_delay)
    held: dict[str, Route] = {}

    def hold(route: Route) -> None:
        held[route.request.method] = route

    page.route("**/__actions/count**", hold)
    name = modal.get_by_label("Name")
    name.fill("ada")
    with page.expect_request(lambda r: r.method == "GET" and "name=ada" in r.url):
        name.press("Tab")
    expect(page.locator("#app-modal-body")).not_to_have_class(
        re.compile(r"htmx-settling")
    )
    # How the refresh ended: cancelled by the submit, or swapped over the form.
    page.evaluate(
        """() => {
            for (const type of ["htmx:sendAbort", "htmx:afterSettle"])
                document.addEventListener(type, () => (window.refreshEnd ??= type));
        }"""
    )
    with page.expect_request(lambda r: r.method == "POST"):
        modal.get_by_role("button", name="Save", exact=True).click()

    held["GET"].continue_()
    page.wait_for_function("window.refreshEnd")
    assert page.evaluate("window.refreshEnd") == "htmx:sendAbort"
    held["POST"].continue_()

    expect(modal).to_be_hidden()


def test_typing_during_a_dialog_refresh_survives_the_refresh(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The refresh replaces the whole dialog body with the values it was sent,
    so a field typed in while it was out went back to its old value, and the
    caret was lost with the replaced field."""
    monkeypatch.setattr(StubCountAction, "refresh_scope", "dialog")
    modal = _open_count_dialog(page, live_server)
    held: list[Route] = []
    page.route("**/__actions/count?*", lambda route: held.append(route))
    name = modal.get_by_label("Name")
    name.fill("ada")
    with page.expect_request(lambda r: r.method == "GET" and "name=ada" in r.url):
        name.press("Tab")
    note = modal.get_by_label("Note")
    expect(note).to_be_focused()
    note.press_sequentially("call")
    page.evaluate(
        """() => document.addEventListener(
            "htmx:afterSettle", () => (window.refreshSettled = true), { once: true })"""
    )

    held[0].continue_()
    page.wait_for_function("window.refreshSettled")

    expect(note).to_have_value("call")
    expect(name).to_have_value("ada")
    expect(note).to_be_focused()
    note.press_sequentially(" back")
    expect(note).to_have_value("call back")


def test_a_second_change_during_a_refresh_is_the_one_that_shows(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    modal = _open_count_dialog(page, live_server)
    held: list[Route] = []
    # Never answered, so only a refresh that replaces it can update the region.
    page.route("**/__actions/count?*name=ada&*", lambda route: held.append(route))
    name = modal.get_by_label("Name")
    name.fill("ada")
    with page.expect_request(lambda r: "name=ada&" in r.url):
        name.press("Tab")

    name.fill("grace")
    name.press("Tab")

    expect(modal.locator("[data-match-count]")).to_have_text('0 stubs match "grace".')


def test_changing_a_select_that_refreshes_the_dialog_raises_no_script_error(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Restoring focus after the refresh called setSelectionRange on the
    select, which has none, so a TypeError escaped and the rest of the swap
    handling did not run."""
    monkeypatch.setattr(StubCountAction, "refresh_scope", "dialog")
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    modal = _open_count_dialog(page, live_server)
    kind = modal.get_by_label("Kind")
    kind.focus()
    page.evaluate("window.oldKind = document.getElementById('id_kind')")
    kind.select_option("b")
    page.wait_for_function(
        "document.getElementById('id_kind') !== window.oldKind"
    )

    page.evaluate("0")
    assert errors == []
    expect(modal.get_by_label("Kind")).to_be_focused()
