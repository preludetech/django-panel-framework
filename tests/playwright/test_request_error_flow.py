"""Browser flows for a request that fails: its message is the one message the
form or dialog shows, and the next request brings the others back.

The stub views have no authentication, so the flows need no login.
"""

from __future__ import annotations

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Locator, Page, Request, Route, expect

from django.contrib.sites.models import Site
from django.core.exceptions import ValidationError
from django.http import HttpResponse
from django.template.loader import render_to_string
from django.urls import reverse

from panel_framework.actions import ReasonForm
from panel_framework.panels import PanelContext
from tests.helpers import make_stub, make_stub_child
from tests.playwright.helpers import (
    QA_VIEWPORTS,
    HeldRoutes,
    assert_no_horizontal_overflow,
    resize_viewport,
)
from tests.stub_panels import StubRequiredReasonAction

pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]

_GENERIC_MESSAGE = "Your changes could not be saved. Try again."
_PICKER_MESSAGE = "Could not show what changes. Try again."
_BULK_MESSAGE = "This did not finish."
_REFUSAL = "It is in use."
_NOT_SAVED = "Not saved. Check your connection."


def _url(
    live_server: pytest_django.live_server_helper.LiveServer, path_string: str
) -> str:
    path = reverse(
        "panel_framework_test:framework", kwargs={"path_string": path_string}
    )
    return f"{live_server.url}{path}"


def _is_post(request: Request) -> bool:
    return request.method == "POST"


def _fail_posts(page: Page, pattern: str) -> None:
    """Answer each POST to `pattern` with a server error until it is unrouted.
    The GET that opens a form goes through."""

    def handle(route: Route) -> None:
        if _is_post(route.request):
            route.fulfill(status=500, body="Server error")
        else:
            route.fallback()

    page.route(pattern, handle)


def _assert_fits_every_viewport(page: Page) -> None:
    for viewport in QA_VIEWPORTS:
        resize_viewport(page, viewport)
        assert_no_horizontal_overflow(page)


def test_a_failed_request_replaces_a_form_dialogs_error_summary(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    make_stub(name="Taken")
    action = _url(live_server, "stubs/__actions/create_item")
    page.goto(_url(live_server, "stubs"))
    page.get_by_role("link", name="Create Item").click()
    dialog = page.locator("#app-modal")
    add = dialog.get_by_role("button", name="Add", exact=True)
    alerts = dialog.locator("[data-panel-callout-form]:visible")
    summary = dialog.locator("[data-error-summary]")
    request_error = dialog.locator("[data-request-error]")

    dialog.get_by_label("Name").fill("Taken")
    add.click()
    expect(summary).to_be_focused()

    _fail_posts(page, action)
    add.click()

    expect(dialog.get_by_text(_GENERIC_MESSAGE)).to_be_visible()
    expect(alerts).to_have_count(1)
    expect(summary).to_be_hidden()
    expect(request_error).to_be_focused()
    _assert_fits_every_viewport(page)
    page.unroute(action)

    held = HeldRoutes(page, action, only=_is_post)
    add.click()
    held.wait_for_count(1)

    expect(summary).to_be_visible()
    expect(request_error).to_be_hidden()
    expect(alerts).to_have_count(1)
    held.release_all_and_stop_holding()


def test_add_and_add_another_still_counts_after_a_failed_request(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    parent = make_stub(name="Parent")
    tab = f"stubs/{parent.pk}/__tabs/entries_add_another"
    action = _url(live_server, f"{tab}/__actions/add_entry")
    page.goto(_url(live_server, tab))
    panel = page.locator("[data-panel='entries_add_another']")
    dialog = page.locator("#app-modal")
    status = dialog.get_by_role("status").filter(has_text="Added Alpha.")

    panel.get_by_role("link", name="Add stub entry").click()
    dialog.get_by_label("Title").fill("Alpha")
    dialog.get_by_role("button", name="Add and add another").click()
    expect(status).to_be_visible()

    _fail_posts(page, action)
    dialog.get_by_label("Title").fill("Beta")
    dialog.get_by_role("button", name="Add and add another").click()

    expect(dialog.get_by_role("alert")).to_have_text(_GENERIC_MESSAGE)
    expect(status).to_be_hidden()
    _assert_fits_every_viewport(page)
    page.unroute(action)

    held = HeldRoutes(page, action, only=_is_post)
    dialog.get_by_role("button", name="Add", exact=True).click()
    held.wait_for_count(1)

    expect(status).to_be_visible()
    expect(dialog.get_by_role("alert")).to_be_hidden()
    held.release_all_and_stop_holding()

    expect(dialog).to_be_hidden()
    expect(page.locator("#scope-announcer")).to_have_text("Added Beta.")


def test_a_bulk_dialog_with_a_picker_shows_one_request_error_at_a_time(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    host = make_stub("Host")
    tab = f"stubs/{host.pk}/__tabs/bulk_picker"
    action = _url(live_server, f"{tab}/__actions/stub_extend_bulk") + "*"
    page.goto(_url(live_server, tab))
    page.locator("#bulkpicker-table input[data-key]:visible").first.check()
    page.get_by_role("button", name="Extend").click()
    dialog = page.locator("#app-modal")
    alerts = dialog.get_by_role("alert")
    days = dialog.get_by_label("Days")
    expect(days).to_be_visible()

    _fail_posts(page, action)
    days.fill("3")
    days.press("Tab")

    expect(alerts).to_have_text(_PICKER_MESSAGE)

    dialog.get_by_role("button", name="Extend").click()

    expect(alerts).to_have_count(1)
    expect(alerts).to_contain_text(_BULK_MESSAGE)
    _assert_fits_every_viewport(page)


def test_two_requests_failing_in_flight_leave_one_message_in_a_bulk_dialog(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    host = make_stub("Host")
    tab = f"stubs/{host.pk}/__tabs/bulk_picker"
    action = _url(live_server, f"{tab}/__actions/stub_extend_bulk") + "*"
    page.goto(_url(live_server, tab))
    page.locator("#bulkpicker-table input[data-key]:visible").first.check()
    page.get_by_role("button", name="Extend").click()
    dialog = page.locator("#app-modal")
    days = dialog.get_by_label("Days")
    expect(days).to_be_visible()

    held = HeldRoutes(page, action, only=_is_post)
    days.fill("3")
    days.press("Tab")
    held.wait_for_count(1)
    dialog.get_by_role("button", name="Extend").click()
    held.wait_for_count(2)
    held.fail(0, 1)

    expect(dialog.get_by_text(_BULK_MESSAGE)).to_be_visible()
    expect(dialog.locator("[data-panel-callout-form]:visible")).to_have_count(1)
    _assert_fits_every_viewport(page)


def test_a_failed_request_replaces_a_confirm_dialogs_refusal(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(action: StubRequiredReasonAction, ctx: PanelContext) -> HttpResponse:
        context = {**action.get_context_data(ctx), "refusal": _REFUSAL}
        html = render_to_string(
            action.get_fragment_template_name(), context, request=ctx.request
        )
        return HttpResponse(html, status=422)

    monkeypatch.setattr(StubRequiredReasonAction, "handle_confirmed_submit", refuse)
    stub = make_stub(name="Refused")
    tab = f"stubs/{stub.pk}/__tabs/details"
    action = _url(live_server, f"{tab}/__actions/suspend_item")
    page.goto(_url(live_server, tab))
    page.get_by_role("link", name="Suspend Item").click()
    dialog = page.locator("#app-modal")
    confirm = dialog.get_by_role("button", name="Suspend Item")
    alerts = dialog.get_by_role("alert")
    refusal = alerts.filter(has_text=_REFUSAL)

    dialog.get_by_label("Reason").fill("Spam")
    confirm.click()
    expect(refusal).to_be_visible()

    _fail_posts(page, action)
    confirm.click()

    expect(alerts).to_have_text(_GENERIC_MESSAGE)
    expect(dialog.locator("[data-request-error]")).to_be_focused()
    expect(dialog).to_be_visible()
    _assert_fits_every_viewport(page)
    page.unroute(action)

    held = HeldRoutes(page, action, only=_is_post)
    confirm.click()
    held.wait_for_count(1)

    expect(dialog.locator("[data-request-error]")).to_be_hidden()
    expect(refusal).to_be_visible()
    held.release_all_and_stop_holding()


def test_a_replaced_error_summary_leaves_no_space_in_a_confirm_dialog(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def reject(form: ReasonForm) -> dict[str, object]:
        raise ValidationError(_REFUSAL)

    monkeypatch.setattr(ReasonForm, "clean", reject)
    stub = make_stub(name="Rejected")
    tab = f"stubs/{stub.pk}/__tabs/details"
    action = _url(live_server, f"{tab}/__actions/suspend_item")
    page.goto(_url(live_server, tab))
    page.get_by_role("link", name="Suspend Item").click()
    dialog = page.locator("#app-modal")
    confirm = dialog.get_by_role("button", name="Suspend Item")
    summary = dialog.locator("[data-error-summary]")
    reason = dialog.get_by_label("Reason")

    reason.fill("Spam")
    confirm.click()
    expect(summary).to_be_visible()

    _fail_posts(page, action)
    confirm.click()

    message = dialog.locator("[data-request-error]")
    expect(message).to_be_visible()
    expect(summary).to_be_hidden()
    expect(
        dialog.locator("#confirm-error"), "hidden summary's wrapper takes space"
    ).to_have_css("display", "none")
    _assert_fits_every_viewport(page)


def test_a_delete_dialogs_failed_request_keeps_what_it_will_also_delete(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    stub = make_stub(name="Parent")
    make_stub_child(stub)
    tab = f"stubs/{stub.pk}/__tabs/details"
    action = _url(live_server, f"{tab}/__actions/delete")
    page.goto(_url(live_server, tab))
    page.get_by_role("link", name="Delete", exact=True).click()
    dialog = page.locator("#app-modal")
    expect(dialog.get_by_role("listitem")).to_have_text("1 stub child")

    _fail_posts(page, action)
    dialog.get_by_role("button", name="Delete", exact=True).click()

    expect(dialog.get_by_role("alert")).to_have_text(_GENERIC_MESSAGE)
    expect(dialog.locator("[data-request-error]")).to_be_focused()
    expect(dialog.get_by_role("listitem")).to_be_visible()
    _assert_fits_every_viewport(page)


def test_an_inline_forms_request_error_shows_above_the_fields_in_view(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    stub = make_stub()
    tab = f"stubs/{stub.pk}/__tabs/upload"
    action = _url(live_server, f"{tab}/__actions/upload_inline")
    # Too short to hold the fields and the Save together.
    page.set_viewport_size({"width": 375, "height": 240})
    page.goto(_url(live_server, tab))
    form = page.locator("#stub-upload-form")
    title = form.get_by_label("Title")
    save = page.locator("#stub-upload-form-submit")
    title.fill("Notes")
    save.evaluate("button => button.scrollIntoView({ block: 'start' })")
    expect(title, "the title field is still on screen").not_to_be_in_viewport()

    _fail_posts(page, action)
    save.click()

    message = form.get_by_role("alert")
    expect(message).to_have_text(_GENERIC_MESSAGE)
    expect(message, "request error not in view").to_be_in_viewport(ratio=1)
    assert message.evaluate(_IS_UNCOVERED), "request error covered by the page"
    assert _top(message) < _top(title), "request error not above the fields"
    _assert_fits_every_viewport(page)


_IS_UNCOVERED = """element => {
    const box = element.getBoundingClientRect();
    const hit = document.elementFromPoint(
        box.left + box.width / 2, box.top + box.height / 2
    );
    return element.contains(hit);
}"""


def _top(locator: Locator) -> float:
    box = locator.bounding_box()
    assert box is not None, "element has no box"
    return box["y"]


def test_a_live_forms_failed_save_shows_only_in_its_status(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    stub = make_stub(name="Live")
    tab = f"stubs/{stub.pk}/__tabs/editor"
    action = _url(live_server, f"{tab}/__areas/main/__actions/edit")
    page.goto(_url(live_server, tab))
    name = page.locator("#id_name")
    status = page.locator("[data-live-status]")

    _fail_posts(page, action)
    name.click()
    page.keyboard.press("End")
    page.keyboard.type(" one")

    expect(status).to_have_text(_NOT_SAVED)
    expect(page.locator("#main-content").get_by_role("alert")).to_have_count(0)

    page.keyboard.type(" two")

    expect(name).to_have_value("Live one two")
    expect(name).to_be_focused()
    assert name.evaluate("input => input.selectionStart") == len("Live one two")
    _assert_fits_every_viewport(page)
