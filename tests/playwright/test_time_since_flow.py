"""Browser flow for the time since on the component reference page."""

from __future__ import annotations

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Page, expect

from django.conf import settings
from django.contrib.sites.models import Site
from django.test import Client

from tests.helpers import make_staff_user

pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]


def test_the_time_since_keeps_counting_while_the_page_stays_open(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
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
    page.clock.install()
    page.goto(f"{live_server.url}/test-panel/components/")
    example = page.locator("#time-since-default time")
    expect(example).to_have_text("3\xa0hours")

    page.clock.run_for("02:05:00")

    expect(example).to_have_text("5\xa0hours, 5\xa0minutes")
