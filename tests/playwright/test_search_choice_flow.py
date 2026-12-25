"""Browser flows for the search choice field: a record picked with the keyboard
alone, at each QA viewport, and a search field that refreshes its form. The stub views have no authentication, so the flow
needs no login."""

from __future__ import annotations

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Locator, Page, expect

from django.contrib.sites.models import Site

from tests.helpers import make_stub
from tests.playwright.helpers import (
    QA_VIEWPORTS,
    assert_no_horizontal_overflow,
    resize_viewport,
)
from tests.stub_models import StubModel

pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]


def _check_results_are_readable(page: Page, tab_url: str) -> None:
    """The open list used to be clipped at the footer of a short dialog, which
    left about one result in view. Every one of five results is in view, with
    the field alone in the dialog and with it last under enough fields that the
    dialog scrolls, and the footer's buttons stay in view."""
    page.goto(tab_url)

    for viewport in ({"width": 1280, "height": 720}, {"width": 375, "height": 812}):
        resize_viewport(page, viewport)
        for trigger in ("Pick", "Pick after notes"):
            where = f"{trigger} at {viewport['width']}px"
            page.get_by_role("link", name=trigger, exact=True).and_(
                page.locator("[aria-haspopup='dialog']")
            ).click()
            dialog = page.locator("#app-modal")
            box = dialog.get_by_role("combobox")
            options = dialog.get_by_role("option")

            box.press_sequentially("ada")
            expect(options).to_have_count(5)
            for option in options.all():
                expect(option, where).to_be_in_viewport(ratio=1)
            for name in ("Cancel", "Save"):
                expect(
                    dialog.get_by_role("button", name=name, exact=True), where
                ).to_be_in_viewport(ratio=1)
            assert_no_horizontal_overflow(page)

            dialog.locator("#app-modal-title").click()
            expect(dialog.get_by_role("listbox"), where).to_be_hidden()
            dialog.get_by_role("button", name="Cancel", exact=True).click()
            discard = dialog.get_by_role("button", name="Discard")
            if discard.is_visible():
                discard.click()
            expect(dialog, where).to_be_hidden()


def test_search_choice_pick_and_read_results_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    """Type a term, Down twice, Enter and submit posts the second option's pk.

    Also proves the combobox attributes follow the highlight, that Escape
    closes the list without closing the dialog, that nothing overflows the
    viewport at phone, tablet and desktop widths, and that every result of a
    longer list is in view.
    """
    host = make_stub("Host")
    make_stub("Ada Lovelace")
    picked = make_stub("Ada Lovelace the second")
    tab_url = f"{live_server.url}/test-panel/framework/stubs/{host.pk}/__tabs/pick"
    page.goto(tab_url)

    for viewport in QA_VIEWPORTS:
        resize_viewport(page, viewport)
        assert_no_horizontal_overflow(page)
        page.get_by_role("link", name="Pick", exact=True).and_(
            page.locator("[aria-haspopup='dialog']")
        ).click()
        dialog = page.locator("#app-modal")
        expect(dialog).to_be_visible()
        box = dialog.get_by_role("combobox")
        listbox = dialog.get_by_role("listbox")
        options = dialog.get_by_role("option")
        hidden_pk = dialog.locator("input[name=parent]")

        expect(listbox).to_be_hidden()
        box.press_sequentially("ada")
        expect(options).to_have_count(2)
        expect(box).to_have_attribute("aria-expanded", "true")
        expect(dialog.locator("[x-text=announcement]")).to_have_text("2 results")

        box.press("Escape")
        expect(listbox).to_be_hidden()
        expect(dialog).to_be_visible()
        expect(box).to_have_attribute("aria-expanded", "false")

        box.fill("")
        box.press_sequentially("ada")
        expect(options).to_have_count(2)
        box.press("ArrowDown")
        box.press("ArrowDown")
        expect(box).to_have_attribute(
            "aria-activedescendant", options.nth(1).get_attribute("id") or ""
        )
        assert_no_horizontal_overflow(page)

        box.press("Enter")
        expect(box).to_have_value("Ada Lovelace the second")
        expect(hidden_pk).to_have_value(str(picked.pk))
        expect(listbox).to_be_hidden()

        with page.expect_request(lambda request: request.method == "POST") as submitted:
            box.press("Enter")
        assert f"parent={picked.pk}" in (submitted.value.post_data or "")
        expect(dialog).to_be_hidden()

    for number in range(3, 6):
        make_stub(f"Ada Lovelace {number}")
    _check_results_are_readable(page, tab_url)


def _open_pick_dialog(page: Page, tab_url: str, trigger: str) -> Locator:
    page.goto(tab_url)
    page.get_by_role("link", name=trigger).and_(
        page.locator("[aria-haspopup='dialog']")
    ).click()
    return page.locator("#app-modal")


def _check_picking_re_renders_the_dialog(
    page: Page, tab_url: str, picked: StubModel
) -> None:
    """A search field in refresh_on_change still searches as the user types, and
    picking an option re-renders the dialog with the pick kept."""
    dialog = _open_pick_dialog(page, tab_url, "Pick and preview")
    box = dialog.get_by_role("combobox")

    box.press_sequentially("ada")
    expect(dialog.get_by_role("option")).to_have_count(1)
    box.press("ArrowDown")
    box.press("Enter")

    expect(dialog.locator("[data-picked]")).to_have_text("Picked Ada Lovelace")
    expect(box).to_have_value("Ada Lovelace")
    expect(box).to_be_focused()
    expect(dialog.locator("input[name=parent]")).to_have_value(str(picked.pk))


def _check_leaving_an_emptied_field_re_renders_once(page: Page, tab_url: str) -> None:
    """Emptying a picked search box used to send no refresh, so what depended on
    the old pick stayed on screen. Typing over a pick refreshes only on leaving
    the field, and a field with nothing picked never does."""
    dialog = _open_pick_dialog(page, tab_url, "Pick and preview")
    box = dialog.get_by_role("combobox")
    options = dialog.get_by_role("option")
    picked_line = dialog.locator("[data-picked]")
    hidden_pk = dialog.locator("input[name=parent]")
    refreshes: list[str] = []
    page.on(
        "request",
        lambda request: (
            refreshes.append(request.url)
            if "parent=" in request.url and "parent__search=" not in request.url
            else None
        ),
    )

    def pick() -> None:
        box.press_sequentially("ada")
        expect(options).to_have_count(1)
        box.press("ArrowDown")
        box.press("Enter")
        expect(picked_line).to_have_text("Picked Ada Lovelace")

    box.press_sequentially("zz")
    box.press("Tab")
    expect(box).not_to_be_focused()
    assert refreshes == [], "a field with nothing picked refreshed"

    box.fill("")
    pick()
    refreshes.clear()
    box.press("ControlOrMeta+a")
    box.press("Delete")
    box.press("Tab")
    expect(picked_line).to_have_count(0)
    expect(box).to_have_value("")
    expect(hidden_pk).to_have_value("")
    assert len(refreshes) == 1, f"emptying the box: {refreshes}"

    pick()
    refreshes.clear()
    box.press("ControlOrMeta+a")
    box.press_sequentially("lov")
    expect(options).to_have_count(1)
    # A window losing focus blurs the box while it stays the active element.
    box.dispatch_event("blur")
    expect(box).to_be_focused()
    expect(box).to_have_value("lov")
    expect(options).to_be_visible()
    assert box.evaluate("el => el.selectionStart") == 3
    assert refreshes == [], "typing over a pick refreshed before leaving"

    box.press("Tab")
    expect(picked_line).to_have_count(0)
    expect(box).to_have_value("")
    assert len(refreshes) == 1, f"leaving with unpicked text: {refreshes}"


def _check_focus_stays_when_a_refresh_hides_the_field(page: Page, tab_url: str) -> None:
    """Tab out of an emptied search box moves to a field that the refresh then
    turns into a hidden input. Focus used to fall to the page body, outside the
    dialog."""
    dialog = _open_pick_dialog(page, tab_url, "Pick and keep")
    box = dialog.get_by_role("combobox", name="Parent")
    keep = dialog.get_by_role("combobox", name="Keep")

    box.press_sequentially("ada")
    expect(dialog.get_by_role("option", name="Ada Lovelace")).to_have_count(1)
    box.press("ArrowDown")
    box.press("Enter")
    expect(keep).to_be_visible()

    box.press("ControlOrMeta+a")
    box.press("Delete")
    box.press("Tab")

    expect(keep).to_have_count(0)
    expect(box).to_be_focused()


def test_a_search_field_that_refreshes_the_form_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    host = make_stub("Host")
    picked = make_stub("Ada Lovelace")
    tab_url = f"{live_server.url}/test-panel/framework/stubs/{host.pk}/__tabs/pick"

    _check_picking_re_renders_the_dialog(page, tab_url, picked)
    _check_leaving_an_emptied_field_re_renders_once(page, tab_url)
    _check_focus_stays_when_a_refresh_hides_the_field(page, tab_url)


def test_a_search_narrowed_by_another_field_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    """The search sends the other field as the dialog holds it, before any save."""
    host = make_stub("Host")
    make_stub("Ada Alpha", kind="a")
    make_stub("Ada Beta", kind="b")
    tab_url = f"{live_server.url}/test-panel/framework/stubs/{host.pk}/__tabs/pick"
    dialog = _open_pick_dialog(page, tab_url, "Pick by kind")
    box = dialog.get_by_role("combobox", name="Parent")
    options = dialog.get_by_role("listbox").get_by_role("option")

    for label, match in (("Kind B", "Ada Beta"), ("Kind A", "Ada Alpha")):
        replaced = box.element_handle()
        dialog.get_by_label("Kind").select_option(label=label)
        page.wait_for_function("box => !box.isConnected", arg=replaced)
        box.press_sequentially("ada")
        expect(options).to_have_text([match])
