"""Browser flow for a bulk action that asks for input first: what the user
types into its picker is never lost to the refresh that previews it.

The stub views have no authentication, so the flow needs no login. The
`bulk_picker` tab holds a table whose one bulk action, Extend, asks for Days
and a Reason.
"""

from __future__ import annotations

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Locator, Page, Request, expect

from django.contrib.sites.models import Site

from tests.helpers import make_stub
from tests.playwright.helpers import (
    QA_VIEWPORTS,
    HeldRoutes,
    assert_no_horizontal_overflow,
    resize_viewport,
)
from tests.stub_panels import StubExtendBulkAction

pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]

ACTION_URL = "**/__actions/stub_extend_bulk*"
TYPED_DURING_REFRESH = "Typed while the preview refreshed"
TYPED_AFTER_REFRESH = ", and after it"


def _is_refresh(request: Request) -> bool:
    return "refresh=1" in (request.post_data or "")


def _open_extend(page: Page, url: str) -> Locator:
    page.goto(url)
    page.locator("#bulkpicker-table input[name='keys']:visible").first.check()
    expect(page.get_by_role("status").filter(has_text="1 selected")).to_be_visible()
    # Where the bar has no room for it, the action sits under More.
    extend = page.get_by_role("button", name="Extend")
    more = page.get_by_role("button", name="More actions")
    expect(extend.or_(more)).to_be_visible()
    if not extend.is_visible():
        more.click()
        extend = page.get_by_role("menu", name="More actions").get_by_role(
            "menuitem", name="Extend"
        )
    extend.click()
    dialog = page.locator("#app-modal")
    expect(dialog).to_be_visible()
    return dialog


def test_bulk_picker_keeps_what_is_typed_through_its_refresh(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    """Leaving Days refreshes the preview. Text typed into Reason while that
    refresh is held stays, focus stays in Reason, and Confirm sends the
    reason as it is on screen. An invalid Days shows its error without
    taking focus out of Reason."""
    host = make_stub("Host")
    url = f"{live_server.url}/test-panel/framework/stubs/{host.pk}/__tabs/bulk_picker"

    for viewport in QA_VIEWPORTS:
        StubExtendBulkAction.reasons.clear()
        resize_viewport(page, viewport)
        dialog = _open_extend(page, url)
        assert_no_horizontal_overflow(page)
        days = dialog.get_by_label("Days")
        reason = dialog.get_by_label("Reason")

        # The held answer is the render of the moment the refresh was asked:
        # a Reason that is still empty.
        held = HeldRoutes(page, ACTION_URL, fetch=True, only=_is_refresh)
        days.fill("3")
        days.press("Tab")
        held.wait_for_count(1)
        expect(reason).to_be_focused()
        reason.press_sequentially(TYPED_DURING_REFRESH)
        held.release_all_and_stop_holding()

        expect(dialog.get_by_text("This will affect 1 stub model")).to_be_visible()
        expect(reason).to_have_value(TYPED_DURING_REFRESH)
        expect(reason).to_be_focused()
        reason.press_sequentially(TYPED_AFTER_REFRESH)
        expect(reason).to_have_value(TYPED_DURING_REFRESH + TYPED_AFTER_REFRESH)

        # Straight from typing to Confirm: no refresh has seen the last words.
        with page.expect_request(
            lambda request: "confirmed=1" in (request.post_data or "")
        ):
            dialog.get_by_role("button", name="Extend").click()
        expect(dialog.locator("#bulk-result-headline")).to_be_visible()
        assert StubExtendBulkAction.reasons == [
            TYPED_DURING_REFRESH + TYPED_AFTER_REFRESH
        ]

        # A Days the picker refuses shows its error under Days, and the
        # refresh that brought it leaves the user in Reason. Confirming it
        # answers with the same error and runs nothing. Leaving Reason for
        # Cancel fires one more refresh, which must not open the dialog again.
        StubExtendBulkAction.reasons.clear()
        dialog = _open_extend(page, url)
        days = dialog.get_by_label("Days")
        reason = dialog.get_by_label("Reason")
        days.fill("0")
        with page.expect_response(ACTION_URL):
            days.press("Tab")
        expect(
            dialog.get_by_text("Ensure this value is greater than or equal to 1.")
        ).to_be_visible()
        expect(reason).to_be_focused()
        reason.press_sequentially("Kept")
        expect(reason).to_have_value("Kept")
        assert_no_horizontal_overflow(page)
        with page.expect_response(
            lambda response: "confirmed=1" in (response.request.post_data or "")
        ) as confirmed:
            dialog.get_by_role("button", name="Extend").click()
        assert confirmed.value.status == 422
        expect(days).to_be_focused()
        expect(
            dialog.get_by_text("Ensure this value is greater than or equal to 1.")
        ).to_be_visible()
        expect(reason).to_have_value("Kept")
        reason.click()
        dialog.get_by_role("button", name="Cancel").click()
        expect(dialog).to_be_hidden()
        page.wait_for_load_state("networkidle")
        expect(dialog).to_be_hidden()
        assert StubExtendBulkAction.reasons == []
