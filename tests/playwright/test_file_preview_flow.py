"""Browser flow for the file preview on the component reference page."""

from __future__ import annotations

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Page, expect

from django.conf import settings
from django.contrib.sites.models import Site
from django.test import Client

from tests.helpers import make_staff_user

pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]

_FAILURE_TEXT = "This file cannot be shown here. Download it instead."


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


def test_an_image_that_loads_shows_no_notice_and_offers_a_new_tab(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    _open_reference(page, live_server)
    example = page.locator('#file-preview-default [data-example="loads"]')

    expect(example.get_by_role("img", name="Blue rectangle")).to_be_visible()
    expect(example.get_by_text(_FAILURE_TEXT)).to_be_hidden()
    expect(example.get_by_role("link", name="Open in new tab")).to_be_visible()


def test_an_image_that_fails_shows_the_notice_and_no_new_tab_link(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    _open_reference(page, live_server)
    example = page.locator('#file-preview-default [data-example="broken"]')

    expect(example.get_by_text(_FAILURE_TEXT)).to_be_visible()
    expect(example.get_by_role("img", name="Missing picture")).to_be_hidden()
    expect(example.get_by_role("link", name="Open in new tab")).to_be_hidden()
