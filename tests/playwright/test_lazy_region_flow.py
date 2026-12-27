"""Browser flow for the lazy region on the component reference page."""

from __future__ import annotations

import re
from collections.abc import Callable

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Page, Route, expect

from django.contrib.sites.models import Site

from tests.playwright.helpers import HeldRoutes, sign_in_as_staff

pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]

# A regex, because "?" has a special meaning in some versions of Playwright's globs.
_CONTENT_ADDRESS = re.compile(r"/test-panel/components/\?example=lazy-content$")


def _open_reference(
    page: Page, live_server: pytest_django.live_server_helper.LiveServer
) -> None:
    page.goto(f"{live_server.url}/test-panel/components/")


def test_a_region_shows_a_busy_skeleton_then_swaps_in_its_content(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    sign_in_as_staff(page, live_server)
    held = HeldRoutes(page, _CONTENT_ADDRESS)
    _open_reference(page, live_server)
    region = page.locator("#lazy-region-default [data-lazy-region]")

    expect(region.locator("[data-skeleton-line]").first).to_be_visible()
    expect(region).to_have_attribute("aria-busy", "true")

    held.wait_for_count(1)
    held.release(0)

    expect(region.locator("#lazy-region-content")).to_be_visible()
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


_FAILURES: dict[str, Callable[[Route], None]] = {
    "server error": _fail_with_status(500),
    "not found": _fail_with_status(404),
    "dropped connection": _drop_connection,
}


def test_a_region_whose_request_fails_shows_a_notice_and_does_not_reload(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    sign_in_as_staff(page, live_server)
    region = page.locator("#lazy-region-default [data-lazy-region]")

    for failure, handler in _FAILURES.items():
        page.route(_CONTENT_ADDRESS, handler)
        _open_reference(page, live_server)
        page.evaluate("window.stayedOnPage = true")

        expect(
            region.locator("[data-lazy-failure]"), f"no notice: {failure}"
        ).to_be_visible()
        expect(
            region.locator("[data-skeleton-line]").first,
            f"skeleton still shown: {failure}",
        ).to_be_hidden()
        expect(region, f"still busy: {failure}").to_have_attribute("aria-busy", "false")
        assert page.evaluate("window.stayedOnPage") is True, (
            f"the page reloaded: {failure}"
        )
        page.unroute(_CONTENT_ADDRESS, handler)
