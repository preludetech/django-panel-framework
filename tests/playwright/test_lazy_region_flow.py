"""Browser flow for the lazy region on the component reference page."""

from __future__ import annotations

from collections.abc import Callable

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Page, Route, expect

from django.conf import settings
from django.contrib.sites.models import Site
from django.test import Client

from tests.helpers import make_staff_user

pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]

_CONTENT_ADDRESS = "**/test-panel/lazy-content/"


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


def test_a_region_shows_a_skeleton_and_is_busy_until_its_content_arrives(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    held: list[Route] = []

    def hold(route: Route) -> None:
        held.append(route)

    page.route(_CONTENT_ADDRESS, hold)
    _open_reference(page, live_server)
    region = page.locator("#lazy-region-default [data-lazy-region]")

    expect(region.locator("[data-skeleton-line]").first).to_be_visible()
    expect(region).to_have_attribute("aria-busy", "true")


def test_a_region_swaps_in_its_content_and_clears_its_busy_state(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    page.route(
        _CONTENT_ADDRESS,
        lambda route: route.fulfill(
            content_type="text/html", body="<p>The content</p>"
        ),
    )
    _open_reference(page, live_server)
    region = page.locator("#lazy-region-default [data-lazy-region]")

    expect(region.get_by_text("The content")).to_be_visible()
    expect(region).to_have_attribute("aria-busy", "false")
    expect(region.locator("[data-skeleton-line]")).to_have_count(0)


def _fail_with_status(status: int) -> Callable[[Route], None]:
    def respond(route: Route) -> None:
        route.fulfill(
            status=status, content_type="text/html", body="<p>Server page</p>"
        )

    return respond


def _drop_connection(route: Route) -> None:
    route.abort()


@pytest.mark.parametrize(
    "handler",
    [_fail_with_status(500), _fail_with_status(404), _drop_connection],
    ids=["server error", "not found", "dropped connection"],
)
def test_a_region_whose_request_fails_shows_a_notice_and_hides_the_skeleton(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
    handler: Callable[[Route], None],
) -> None:
    page.route(_CONTENT_ADDRESS, handler)
    _open_reference(page, live_server)
    region = page.locator("#lazy-region-default [data-lazy-region]")

    expect(region.get_by_text("This could not be loaded")).to_be_visible()
    expect(region.locator("[data-skeleton-line]").first).to_be_hidden()
    expect(region).to_have_attribute("aria-busy", "false")


def test_a_region_whose_request_fails_does_not_reload_the_page(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    page.route(_CONTENT_ADDRESS, _fail_with_status(500))
    _open_reference(page, live_server)
    page.evaluate("window.stayedOnPage = true")
    region = page.locator("#lazy-region-default [data-lazy-region]")

    expect(region.get_by_text("This could not be loaded")).to_be_visible()
    assert page.evaluate("window.stayedOnPage") is True
