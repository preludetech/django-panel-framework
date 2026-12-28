"""Browser flow for a dialog whose field error goes as soon as a field it
depends on changes.

The stub views have no authentication, so the flow needs no login.
"""

from __future__ import annotations

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Locator, Page, expect

from django.contrib.sites.models import Site

from tests.helpers import make_stub

pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]


def _submit(
    modal: Locator, *, label: str = "Desk", size: str = "tall", note: str = ""
) -> None:
    """Submit the open dialog with these values and wait for its errors."""
    modal.get_by_label("Label").fill(label)
    modal.get_by_label("Size").fill(size)
    modal.get_by_label("Note").fill(note)
    modal.get_by_role("button", name="Save", exact=True).click()
    expect(modal.locator("[data-error-summary]")).to_be_focused()


def test_an_error_goes_when_a_field_it_depends_on_changes(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    stub = make_stub("Ada Lovelace")
    page.goto(f"{live_server.url}/test-panel/framework/stubs/{stub.pk}/__tabs/count")
    page.get_by_role("link", name="Measure", exact=True).last.click()
    modal = page.locator("#app-modal")
    size = modal.get_by_label("Size")
    size_error = modal.locator("#id_size_error")
    label_error = modal.locator("#id_label_error")
    summary = modal.locator("[data-error-summary]")

    # A field the error does not depend on leaves it.
    _submit(modal)
    expect(size_error).to_be_visible()
    expect(summary).to_have_text("1 field to fix.")
    modal.get_by_label("Note").fill("by the door")
    expect(size_error).to_be_visible()

    # Another field's change clears it, and the summary goes with the last error.
    modal.get_by_label("Unit").select_option("in")
    expect(size_error).to_have_count(0)
    expect(summary).to_have_count(0)
    expect(size).not_to_have_attribute("aria-invalid", "true")
    expect(size).to_have_accessible_description("A whole number.")
    expect(size).to_have_value("tall")

    # Typing in the field itself clears it, before the field is left.
    _submit(modal)
    size.press("End")
    size.press_sequentially("e")
    expect(size_error).to_have_count(0)

    # Another field's error stays, and the summary counts only that one.
    # Spaces satisfy the browser's required check and fail the form's own.
    _submit(modal, label="   ")
    expect(summary).to_have_text("2 fields to fix.")
    size.fill("4")
    expect(size_error).to_have_count(0)
    expect(label_error).to_be_visible()
    expect(summary).to_have_text("1 field to fix.")
    # A second change has nothing left to clear.
    size.fill("40")
    expect(summary).to_have_text("1 field to fix.")

    # An error of the whole form keeps the summary.
    _submit(modal, note="refuse")
    expect(summary).to_contain_text("1 field to fix.")
    size.fill("4")
    expect(summary).to_have_text("This stub cannot be measured.")
