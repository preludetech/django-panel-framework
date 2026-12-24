"""Browser flow for the copy control on the component reference page."""

from __future__ import annotations

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Page, expect

from django.contrib.sites.models import Site

from tests.playwright.helpers import sign_in_as_staff

pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]

_READ_CLIPBOARD = "() => navigator.clipboard.readText()"
_REMOVE_CLIPBOARD = (
    "() => Object.defineProperty(navigator, 'clipboard', { value: undefined })"
)


def test_copying_announces_it_and_without_a_clipboard_selects_the_value(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    page.context.grant_permissions(
        ["clipboard-read", "clipboard-write"], origin=live_server.url
    )
    sign_in_as_staff(page, live_server)
    page.goto(f"{live_server.url}/test-panel/components/")
    example = page.locator("#copy-value-default")
    copy = example.get_by_role("button", name="Copy Example key")

    copy.click()

    expect(example.get_by_role("status")).to_have_text("Copied")
    assert page.evaluate(_READ_CLIPBOARD) == "pk_live_example_value"

    # Without a clipboard the value is selected and nothing is announced. The
    # reload clears the first announcement.
    page.reload()
    page.evaluate(_REMOVE_CLIPBOARD)

    copy.click()

    selected = example.get_by_role("textbox", name="Example key").evaluate(
        "el => el.value.slice(el.selectionStart, el.selectionEnd)"
    )
    assert selected == "pk_live_example_value"
    expect(example.get_by_role("status")).to_have_text("")
