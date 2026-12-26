"""Browser flows for the editor's form controls, on the stub widgets tab and a
stub form whose first field is a group. The stub views have no authentication,
so the flows need no login.
"""

from __future__ import annotations

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Page, expect

from django.contrib.sites.models import Site

from tests.helpers import make_stub, make_stub_banner
from tests.playwright.helpers import (
    QA_VIEWPORTS,
    HeldRoutes,
    assert_no_horizontal_overflow,
    resize_viewport,
)

# transaction=True: the live server reads the rows on another connection.
pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]


def _open_tab(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    stub_pk: int,
    tab: str,
) -> None:
    page.goto(f"{live_server.url}/test-panel/framework/stubs/{stub_pk}/__tabs/{tab}")


def test_editor_widgets_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    """A live form with groups: a group's error takes focus when nothing in the
    form has it, a pick saves and clears the error, and an arrow key on the
    segmented control saves."""
    banner = make_stub_banner()
    _open_tab(page, live_server, make_stub().pk, "widgets")
    group = page.get_by_role("group", name="Position")
    top = group.get_by_role("radio", name="Top")
    bottom = group.get_by_role("radio", name="Bottom")
    error = page.locator("#id_position_error")

    held = HeldRoutes(page, "**/__tabs/widgets/__actions/edit")
    page.locator("#id_label").fill("Summer sale")
    held.wait_for_count(1)
    page.locator("#id_label").blur()
    held.release_all_and_stop_holding()

    expect(error).to_be_visible()
    expect(top).to_be_focused()
    expect(group).to_have_attribute("aria-describedby", "id_position_error")
    expect(top).to_have_attribute("aria-invalid", "true")

    bottom.check()

    expect(page.locator("[data-live-status]")).to_have_text("Saved")
    expect(error).to_have_count(0)
    expect(group).not_to_have_attribute("aria-describedby", "id_position_error")
    expect(group.locator("[aria-invalid]")).to_have_count(0)
    banner.refresh_from_db()
    assert (banner.label, banner.position) == ("Summer sale", "bottom")

    alignment = page.get_by_role("group", name="Alignment")
    alignment.get_by_role("radio", name="Left").focus()
    with page.expect_response("**/__actions/edit"):
        page.keyboard.press("ArrowRight")

    expect(alignment.get_by_role("radio", name="Centre")).to_be_checked()
    expect(page.locator("[data-live-status]")).to_have_text("Saved")
    banner.refresh_from_db()
    assert banner.alignment == "centre"

    for viewport in QA_VIEWPORTS:
        resize_viewport(page, viewport)
        assert_no_horizontal_overflow(page)


def test_a_dialogs_422_without_a_summary_puts_focus_in_the_group_in_error(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    _open_tab(page, live_server, make_stub().pk, "group_first")
    page.get_by_role("link", name="Choose", exact=True).click()
    dialog = page.locator("#app-modal")
    expect(dialog).to_be_visible()
    dialog.get_by_label("Note").focus()

    dialog.get_by_role("button", name="Save").click()

    expect(dialog.locator("#id_choice_error")).to_be_visible()
    expect(dialog.get_by_role("radio", name="Kind A")).to_be_focused()


def test_a_saved_inline_form_returns_focus_to_its_groups_picked_control(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    _open_tab(page, live_server, make_stub().pk, "group_first")
    form = page.locator("#stub-group-form")
    picked = form.get_by_role("radio", name="Kind B")
    picked.check()

    with page.expect_response("**/__actions/choose_inline"):
        page.locator("#stub-group-form-submit").click()

    expect(picked).to_be_focused()
