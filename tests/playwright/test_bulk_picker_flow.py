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
from django.urls import reverse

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
    page.locator("#bulkpicker-table input[data-key]:visible").first.check()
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
    # Confirming while a refresh is on its way must not make htmx log an
    # error, as an aborted request does.
    htmx_errors: list[str] = []
    page.on(
        "console",
        lambda message: (
            htmx_errors.append(message.text)
            if message.type == "error" and "htmx:" in message.text
            else None
        ),
    )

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

        expect(dialog.get_by_role("heading", name="Extend by 3 days?")).to_be_visible()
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
        expect(dialog.locator("#id_days_error")).to_be_visible()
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
        expect(dialog.locator("#id_days_error")).to_be_visible()
        expect(reason).to_have_value("Kept")
        reason.click()
        dialog.get_by_role("button", name="Cancel").click()
        expect(dialog).to_be_hidden()
        page.wait_for_load_state("networkidle")
        expect(dialog).to_be_hidden()
        assert StubExtendBulkAction.reasons == []

        _change_days_while_a_refresh_is_held(page, url)
        _tab_out_of_the_fields_while_a_refresh_is_held(page, url)

    assert htmx_errors == []


def test_a_bulk_picker_takes_a_new_choice_after_a_failed_refresh(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    host = make_stub("Host")
    path = reverse(
        "panel_framework_test:framework",
        kwargs={"path_string": f"stubs/{host.pk}/__tabs/bulk_picker"},
    )
    url = f"{live_server.url}{path}"

    for viewport in QA_VIEWPORTS:
        resize_viewport(page, viewport)
        dialog = _open_extend(page, url)
        days = dialog.get_by_label("Days")
        failure = dialog.get_by_role("alert").filter(
            has_text="Could not show what changes. Try again."
        )

        page.route(ACTION_URL, lambda route: route.fulfill(status=500))
        days.fill("3")
        days.press("Tab")
        expect(failure).to_be_visible()
        assert_no_horizontal_overflow(page)

        page.unroute(ACTION_URL)
        days.fill("2")
        days.press("Tab")
        expect(dialog.get_by_role("heading", name="Extend by 2 days?")).to_be_visible()
        expect(failure).to_be_hidden()
        dialog.get_by_role("button", name="Cancel").click()
        expect(dialog).to_be_hidden()


def _change_days_while_a_refresh_is_held(page: Page, url: str) -> None:
    """Days changes while a refresh that carries the old Days is held. Once
    the refreshes settle, the title is worded from the Days on screen, the
    one Confirm sends."""
    dialog = _open_extend(page, url)
    days = dialog.get_by_label("Days")
    reason = dialog.get_by_label("Reason")
    days.fill("2")
    with page.expect_response(ACTION_URL):
        days.press("Tab")
    expect(dialog.get_by_role("heading", name="Extend by 2 days?")).to_be_visible()
    reason.press_sequentially("Late")

    held = HeldRoutes(page, ACTION_URL, fetch=True, only=_is_refresh)
    # Leaving Reason refreshes with Days 2. Days then changes to 1, and
    # leaving it asks for a second refresh while the first is held.
    days.click()
    held.wait_for_count(1)
    days.fill("1")
    days.press("Tab")
    held.release_all_and_stop_holding()

    expect(days).to_have_value("1")
    expect(reason).to_have_value("Late")
    expect(dialog.get_by_role("heading", name="Extend by 1 days?")).to_be_visible()
    page.wait_for_load_state("networkidle")
    expect(dialog.get_by_role("heading", name="Extend by 1 days?")).to_be_visible()
    dialog.get_by_role("button", name="Cancel").click()
    expect(dialog).to_be_hidden()


def _tab_out_of_the_fields_while_a_refresh_is_held(page: Page, url: str) -> None:
    """The dialog's buttons have no id or name of their own. Focus stays on the
    one Tab reached, or goes to the nearest control the answer still has."""
    dialog = _open_extend(page, url)
    reason = dialog.get_by_label("Reason")
    cancel = dialog.get_by_role("button", name="Cancel")
    dialog.get_by_label("Days").fill("2")

    held = HeldRoutes(page, ACTION_URL, fetch=True, only=_is_refresh)
    reason.fill("Late")
    reason.press("Tab")
    expect(cancel).to_be_focused()
    held.wait_for_count(1)
    held.release_all_and_stop_holding()
    expect(dialog.get_by_role("heading", name="Extend by 2 days?")).to_be_visible()
    page.wait_for_load_state("networkidle")
    expect(cancel).to_be_focused()

    held = HeldRoutes(page, ACTION_URL, fetch=True, only=_is_refresh)
    dialog.get_by_label("Days").fill("1")
    dialog.get_by_label("Days").press("Tab")
    held.wait_for_count(1)
    cancel.evaluate(
        """cancel => {
            const gone = document.createElement("button");
            gone.textContent = "Not in the answer";
            cancel.after(gone);
            gone.focus();
        }"""
    )
    held.release_all_and_stop_holding()
    expect(dialog.get_by_role("heading", name="Extend by 1 days?")).to_be_visible()
    expect(cancel).to_be_focused()
    cancel.press("Enter")
    expect(dialog).to_be_hidden()
