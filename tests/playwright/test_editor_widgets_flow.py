"""Browser flows for the editor's form controls, on the stub widgets tab and a
stub form whose first field is a group. The stub views have no authentication,
so the flows need no login.
"""

from __future__ import annotations

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Page, Request, expect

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
    form has it, a pick saves and clears the error, arrow keys save from the
    segmented control, the position picker and the slider, whose text follows
    a drag before anything is saved, an optional position is cleared by
    pressing it again, a required one is not. The count under a text box
    matches the server's, and is announced. A swatch and a custom colour save,
    and each is cleared by pressing it again on an optional field only."""
    banner = make_stub_banner()
    _open_tab(page, live_server, make_stub().pk, "widgets")
    group = page.get_by_role("group", name="Position:", exact=True)
    top_left = group.get_by_role("radio", name="Top left")
    error = page.locator("#id_position_error")

    held = HeldRoutes(page, "**/__tabs/widgets/__actions/edit")
    page.locator("#id_label").fill("Summer sale")
    held.wait_for_count(1)
    page.locator("#id_label").blur()
    held.release_all_and_stop_holding()

    expect(error).to_be_visible()
    expect(top_left).to_be_focused()
    expect(group).to_have_attribute("aria-describedby", "id_position_error")
    expect(top_left).to_have_attribute("aria-invalid", "true")

    group.locator("label").filter(has_text="Top centre").click()

    expect(page.locator("[data-live-status]")).to_have_text("Saved")
    expect(error).to_have_count(0)
    expect(group).not_to_have_attribute("aria-describedby", "id_position_error")
    expect(group.locator("[aria-invalid]")).to_have_count(0)
    banner.refresh_from_db()
    assert (banner.label, banner.position) == ("Summer sale", "top_centre")

    saves: list[Request] = []
    page.on(
        "request",
        lambda request: saves.append(request) if request.method == "POST" else None,
    )
    top_centre = group.get_by_role("radio", name="Top centre")
    top_centre.focus()
    with page.expect_response("**/__actions/edit"):
        page.keyboard.press("ArrowDown")
    middle_centre = group.get_by_role("radio", name="Middle centre")
    expect(middle_centre).to_be_checked()
    expect(middle_centre).to_be_focused()

    with page.expect_response("**/__actions/edit"):
        page.keyboard.press("ArrowLeft")
    middle_left = group.get_by_role("radio", name="Middle left")
    expect(middle_left).to_be_checked()
    # Past the edge, and on the picked cell of a required picker: neither saves.
    page.keyboard.press("ArrowLeft")
    page.keyboard.press("Space")
    group.locator("label").filter(has_text="Middle left").click()
    expect(middle_left).to_be_checked()
    expect(middle_left).to_be_focused()

    badge = page.get_by_role("group", name="Badge position")
    badge_top_left = badge.get_by_role("radio", name="Top left")
    badge_cell = badge.locator("label").filter(has_text="Top left")
    expect(badge_top_left).to_be_checked()
    with page.expect_response("**/__actions/edit"):
        badge_cell.click()
    expect(badge_top_left).not_to_be_checked()
    expect(badge_top_left).to_be_focused()
    with page.expect_response("**/__actions/edit"):
        page.keyboard.press("Space")
    expect(badge_top_left).to_be_checked()
    with page.expect_response("**/__actions/edit"):
        page.keyboard.press("Space")
    expect(badge_top_left).not_to_be_checked()
    expect(badge_top_left).to_be_focused()
    expect(page.locator("[data-live-status]")).to_have_text("Saved")
    # Two arrow moves, the clearing click, and Space twice.
    assert len(saves) == 5
    banner.refresh_from_db()
    assert (banner.position, banner.badge_position) == ("middle_left", "")

    page.reload()
    expect(middle_left).to_be_checked()
    expect(badge.get_by_role("radio", checked=True)).to_have_count(0)

    alignment = page.get_by_role("group", name="Alignment")
    alignment.get_by_role("radio", name="Left").focus()
    with page.expect_response("**/__actions/edit"):
        page.keyboard.press("ArrowRight")

    expect(alignment.get_by_role("radio", name="Centre")).to_be_checked()
    expect(page.locator("[data-live-status]")).to_have_text("Saved")
    banner.refresh_from_db()
    assert banner.alignment == "centre"

    size = page.get_by_role("slider", name="Text size")
    size_text = page.locator("output[for='id_text_size']")
    size.focus()
    with page.expect_response("**/__actions/edit"):
        page.keyboard.press("ArrowRight")
    expect(size_text).to_have_text("60 px")
    expect(size).to_have_attribute("aria-valuetext", "60 px")
    expect(page.locator("[data-live-status]")).to_have_text("Saved")

    size.scroll_into_view_if_needed()
    box = size.bounding_box()
    assert box is not None
    middle = box["y"] + box["height"] / 2
    saves.clear()
    page.mouse.move(box["x"] + box["width"] / 2, middle)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] - 1, middle, steps=5)
    expect(size_text).to_have_text("96 px")
    expect(size).to_have_attribute("aria-valuetext", "96 px")
    # Longer than a live form waits before it saves typing.
    page.wait_for_timeout(800)
    assert saves == []
    with page.expect_response("**/__actions/edit"):
        page.mouse.up()
    expect(page.locator("[data-live-status]")).to_have_text("Saved")
    banner.refresh_from_db()
    assert banner.text_size == 96

    # An emoji outside the basic plane, a line break, and outer spaces that
    # String.trim and Python's str.strip disagree about.
    body = page.get_by_role("textbox", name="Body")
    body_count = page.locator("[data-count]").filter(has_text="of 200")
    body_status = body.locator("xpath=..").get_by_role("status")
    with page.expect_response("**/__actions/edit"):
        body.fill("\x1c Hi \U0001f389\nthere\x85 ")
    expect(body_count).to_have_text("10 of 200 characters")
    expect(body_status).to_have_text("10 of 200 characters")
    expect(page.locator("[data-live-status]")).to_have_text("Saved")
    page.reload()
    expect(body_count).to_have_text("10 of 200 characters")

    background = page.get_by_role("group", name="Background colour")
    plum = background.get_by_role("radio", name="Plum")
    custom = background.get_by_role("radio", name="Custom", exact=True)
    custom_cell = background.locator(
        "label", has=page.get_by_role("radio", name="Custom", exact=True)
    )
    colour = background.get_by_label("Custom colour")
    saves.clear()

    background.get_by_role("radio", name="Ink").focus()
    with page.expect_response("**/__actions/edit"):
        page.keyboard.press("Space")
    with page.expect_response("**/__actions/edit"):
        page.keyboard.press("ArrowRight")
    expect(plum).to_be_checked()
    with page.expect_response("**/__actions/edit"):
        page.keyboard.press("Space")
    expect(plum).not_to_be_checked()
    expect(plum).to_be_focused()

    with page.expect_response("**/__actions/edit"):
        colour.fill("#1a2b3c")
    expect(custom).to_be_checked()
    with page.expect_response("**/__actions/edit"):
        custom_cell.click()
    expect(custom).not_to_be_checked()
    with page.expect_response("**/__actions/edit"):
        colour.fill("#2e7d8f")
    expect(custom).to_be_checked()
    custom.focus()
    with page.expect_response("**/__actions/edit"):
        page.keyboard.press("Space")
    expect(custom).not_to_be_checked()
    with page.expect_response("**/__actions/edit"):
        colour.fill("#3a5f0b")

    required = page.get_by_role("group", name="Text colour")
    ink = required.get_by_role("radio", name="Ink")
    ink.focus()
    page.keyboard.press("Space")
    required.locator("label").filter(has_text="Ink").click()
    expect(ink).to_be_checked()

    expect(page.locator("[data-live-status]")).to_have_text("Saved")
    # One save for each pick, clear and colour; none from the required picker.
    assert len(saves) == 8
    banner.refresh_from_db()
    assert (banner.background_colour, banner.text_colour) == ("#3a5f0b", "ink")

    page.reload()
    expect(custom).to_be_checked()
    expect(colour).to_have_value("#3a5f0b")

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
