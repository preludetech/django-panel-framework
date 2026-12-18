"""Browser flow for the polled menu count in the sidebar.

The counted page and its count fragment sit behind a login, so a `Client`
signs in server-side and its session cookie is added to this test's browser
context only. Clearing the cookies later is the logout.
"""

from __future__ import annotations

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Page, Request, expect

from django.conf import settings
from django.contrib.sites.models import Site
from django.test import Client

from tests.helpers import make_staff_user

pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]

_PAGE_PATH = "/test-panel/counted/stub-counted"
_COUNT_PATH = "/test-panel/counted-count/"
# The count is polled every second, so a change shows within a few of them.
_SHOWS_WITHIN_MS = 6000
_QUIET_MS = 3500


class _CountRequests:
    """The requests the page has sent to the count endpoint."""

    def __init__(self, page: Page) -> None:
        self.count = 0
        page.on("request", self._seen)

    def _seen(self, request: Request) -> None:
        if request.url.endswith(_COUNT_PATH):
            self.count += 1


def _sign_in(
    page: Page, live_server: pytest_django.live_server_helper.LiveServer
) -> None:
    client = Client()
    client.force_login(make_staff_user())
    page.context.add_cookies(
        [
            {
                "name": settings.SESSION_COOKIE_NAME,
                "value": client.cookies[settings.SESSION_COOKIE_NAME].value,
                "url": live_server.url,
            }
        ]
    )


def test_menu_count_poll_after_logout_leaves_the_tab_alone(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    """A menu count poll answered 401 with HX-Redirect after logout used to
    send the whole tab to the login page."""
    _sign_in(page, live_server)
    page.goto(f"{live_server.url}{_PAGE_PATH}")
    count = page.locator('[x-data="refreshTimer"]')
    expect(count, "the count loads on page load").to_have_text(
        "3", timeout=_SHOWS_WITHIN_MS
    )
    url = page.url
    requests = _CountRequests(page)

    page.context.clear_cookies()
    page.wait_for_timeout(_QUIET_MS)
    sent = requests.count
    page.wait_for_timeout(_QUIET_MS)

    assert page.url == url, "the tab navigated away after logout"
    assert requests.count == sent, "the count kept polling after logout"
    expect(count, "the count was swapped for the response").to_have_text("3")
