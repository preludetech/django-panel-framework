"""Browser flow for the search choice field: a record picked with the keyboard
alone, at each QA viewport. The stub views have no authentication, so the flow
needs no login."""

from __future__ import annotations

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Page, expect

from django.contrib.sites.models import Site

from tests.helpers import make_stub
from tests.playwright.helpers import (
    QA_VIEWPORTS,
    assert_no_horizontal_overflow,
    resize_viewport,
)

pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]


def test_search_choice_is_picked_with_the_keyboard_only(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    """Type a term, Down twice, Enter and submit posts the second option's pk.

    Also proves the combobox attributes follow the highlight, that Escape
    closes the list without closing the dialog, and that nothing overflows
    the viewport at phone, tablet and desktop widths.
    """
    host = make_stub("Host")
    make_stub("Ada Lovelace")
    picked = make_stub("Ada Lovelace the second")
    page.goto(f"{live_server.url}/test-panel/framework/stubs/{host.pk}/__tabs/pick")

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

        with page.expect_request(
            lambda request: request.method == "POST"
        ) as submitted:
            box.press("Enter")
        assert f"parent={picked.pk}" in (submitted.value.post_data or "")
        expect(dialog).to_be_hidden()
