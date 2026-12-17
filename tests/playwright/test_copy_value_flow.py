"""Browser flow for the copy control on the component reference page."""

from __future__ import annotations

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Page, expect

from django.conf import settings
from django.contrib.sites.models import Site
from django.test import Client

from tests.helpers import make_staff_user

pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]

_READ_CLIPBOARD = "() => navigator.clipboard.readText()"
_REMOVE_CLIPBOARD = (
    "() => Object.defineProperty(navigator, 'clipboard', { value: undefined })"
)


def _open_reference(
    page: Page, live_server: pytest_django.live_server_helper.LiveServer
) -> None:
    staff_client = Client()
    staff_client.force_login(make_staff_user())
    page.context.add_cookies(
        [
            {
                "name": settings.SESSION_COOKIE_NAME,
                "value": staff_client.cookies[settings.SESSION_COOKIE_NAME].value,
                "url": live_server.url,
            }
        ]
    )
    page.goto(f"{live_server.url}/test-panel/components/")


def test_copy_puts_the_value_on_the_clipboard_and_announces_it(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    page.context.grant_permissions(
        ["clipboard-read", "clipboard-write"], origin=live_server.url
    )
    _open_reference(page, live_server)
    example = page.locator("#copy-value-default")

    example.get_by_role("button", name="Copy Example key").click()

    expect(example.get_by_role("status")).to_have_text("Copied")
    assert page.evaluate(_READ_CLIPBOARD) == "pk_live_example_value"


def test_without_a_clipboard_the_value_is_selected_and_nothing_is_announced(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    _open_reference(page, live_server)
    page.evaluate(_REMOVE_CLIPBOARD)
    example = page.locator("#copy-value-default")

    example.get_by_role("button", name="Copy Example key").click()

    selected = example.get_by_role("textbox", name="Example key").evaluate(
        "el => el.value.slice(el.selectionStart, el.selectionEnd)"
    )
    assert selected == "pk_live_example_value"
    expect(example.get_by_role("status")).to_have_text("")
