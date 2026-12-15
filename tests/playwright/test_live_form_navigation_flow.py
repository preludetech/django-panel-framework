"""Browser flow for what the live form does when the user leaves the page.

The stub views have no authentication, so the flow needs no login.
"""

from __future__ import annotations

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Dialog, Page, expect

from django.contrib.sites.models import Site

from tests.helpers import make_stub
from tests.playwright.helpers import (
    QA_VIEWPORTS,
    assert_no_horizontal_overflow,
    resize_viewport,
)
from tests.stub_models import StubModel

pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]

SAVE_URL = "**/__areas/main/__actions/edit"
FAILED_TEXT = "Not saved. Check your connection."


def _stored(stub: StubModel) -> StubModel:
    stub.refresh_from_db()
    return stub


class Dialogs:
    """Every dialog the page raises. Each is dismissed (the user stays) unless
    `leave` is set, which a test uses to walk away from a page it is done with.
    """

    def __init__(self, page: Page) -> None:
        self.seen: list[Dialog] = []
        self.leave = False
        page.on("dialog", self._answer)

    def _answer(self, dialog: Dialog) -> None:
        self.seen.append(dialog)
        if self.leave:
            dialog.accept()
        else:
            dialog.dismiss()

    def types(self) -> list[str]:
        return [dialog.type for dialog in self.seen]


def _open_editor(page: Page, base: str, dialogs: Dialogs) -> None:
    dialogs.leave = True
    page.goto(f"{base}/editor")
    dialogs.leave = False
    dialogs.seen.clear()
    expect(page.locator("[data-live-status]")).to_have_text("")


def _type_at_end(page: Page, text: str) -> None:
    page.click("#id_name")
    page.keyboard.press("End")
    page.keyboard.type(text)


def _leave_the_page(page: Page) -> None:
    """Navigate away without waiting, as a link or the address bar would."""
    page.evaluate("window.location.assign('about:blank')")


def test_live_form_navigation_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    """One journey through leaving the editor: the browser asks while an edit
    is pending or the last save failed and not after "Saved", a tab click
    carries the typed text, and a tab click after a failed save asks first and
    stays when refused.
    """
    stub = make_stub(name="Nav Stub")
    base = f"{live_server.url}/test-panel/framework/stubs/{stub.pk}/__tabs"
    page.set_viewport_size({"width": 1920, "height": 1080})
    dialogs = Dialogs(page)

    _leaving_with_a_debounce_pending_asks_first(page, base, dialogs)
    _leaving_after_a_failed_save_asks_first(page, base, dialogs)
    _leaving_after_saved_does_not_ask(page, base, dialogs)
    _a_tab_click_after_typing_keeps_the_typed_text(page, stub, base, dialogs)
    _a_tab_click_after_a_failed_save_asks_and_stays_when_refused(page, base, dialogs)

    for viewport in QA_VIEWPORTS:
        resize_viewport(page, viewport)
        assert_no_horizontal_overflow(page)


def _leaving_with_a_debounce_pending_asks_first(
    page: Page, base: str, dialogs: Dialogs
) -> None:
    _open_editor(page, base, dialogs)
    _type_at_end(page, "a")

    with page.expect_event("dialog"):
        _leave_the_page(page)

    assert dialogs.types() == ["beforeunload"]
    assert page.url.endswith("/__tabs/editor")
    # The edit is still saved once the user stays.
    expect(page.locator("[data-live-status]")).to_have_text("Saved")


def _leaving_after_a_failed_save_asks_first(
    page: Page, base: str, dialogs: Dialogs
) -> None:
    _open_editor(page, base, dialogs)
    page.route(SAVE_URL, lambda route: route.abort())
    _type_at_end(page, "b")
    expect(page.locator("[data-live-status]")).to_have_text(FAILED_TEXT)

    with page.expect_event("dialog"):
        _leave_the_page(page)

    assert dialogs.types() == ["beforeunload"]
    assert page.url.endswith("/__tabs/editor")
    page.unroute(SAVE_URL)


def _leaving_after_saved_does_not_ask(page: Page, base: str, dialogs: Dialogs) -> None:
    _open_editor(page, base, dialogs)
    _type_at_end(page, "c")
    expect(page.locator("[data-live-status]")).to_have_text("Saved")

    _leave_the_page(page)

    page.wait_for_url("about:blank")
    assert dialogs.seen == []


def _a_tab_click_after_typing_keeps_the_typed_text(
    page: Page, stub: StubModel, base: str, dialogs: Dialogs
) -> None:
    _open_editor(page, base, dialogs)
    page.click("#id_name")
    page.keyboard.press("Control+A")
    page.keyboard.type("Typed before the tab")

    page.get_by_role("link", name="Details").click()

    expect(page.locator("#id_name")).to_have_count(0)
    expect(page.locator("[data-panel='details']").first).to_be_visible()
    assert _stored(stub).name == "Typed before the tab"
    assert dialogs.seen == []


def _a_tab_click_after_a_failed_save_asks_and_stays_when_refused(
    page: Page, base: str, dialogs: Dialogs
) -> None:
    _open_editor(page, base, dialogs)
    page.route(SAVE_URL, lambda route: route.abort())
    _type_at_end(page, "!")
    expect(page.locator("[data-live-status]")).to_have_text(FAILED_TEXT)

    with page.expect_event("dialog"):
        page.get_by_role("link", name="Details").click()

    assert dialogs.types() == ["confirm"]
    expect(page.locator("#id_name")).to_be_visible()
    assert page.url.endswith("/__tabs/editor")
    page.unroute(SAVE_URL)
