"""Browser flow for the file preview on the component reference page."""

from __future__ import annotations

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Page, Route, expect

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


_PDF_ADDRESS = "**/test-panel/files/sample.pdf"
_FRAME_PAGE = "<!doctype html><title>PDF viewer</title><p>Stubbed viewer</p>"
_VIEWER_FORCED = (
    "Object.defineProperty(navigator, 'pdfViewerEnabled', "
    "{get: () => %s, configurable: true});"
)


def _pdf_example(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    *,
    viewer_enabled: bool,
) -> list[str]:
    """Open the reference page with the viewer property forced and the file stubbed.

    Returns the list that collects every request made for the file.
    """
    requested: list[str] = []

    def answer(route: Route) -> None:
        requested.append(route.request.url)
        route.fulfill(content_type="text/html", body=_FRAME_PAGE)

    page.add_init_script(_VIEWER_FORCED % str(viewer_enabled).lower())
    page.route(_PDF_ADDRESS, answer)
    _open_reference(page, live_server)
    return requested


def test_a_pdf_is_framed_when_the_browser_has_a_viewer(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    _pdf_example(page, live_server, viewer_enabled=True)
    example = page.locator('#file-preview-default [data-example="pdf"]')

    expect(example.locator("iframe")).to_have_attribute(
        "src", "/test-panel/files/sample.pdf"
    )
    expect(example.frame_locator("iframe").get_by_text("Stubbed viewer")).to_be_visible()
    expect(example.get_by_text(_FAILURE_TEXT)).to_be_hidden()


def test_a_pdf_shows_the_notice_when_the_browser_has_no_viewer(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    _pdf_example(page, live_server, viewer_enabled=False)
    example = page.locator('#file-preview-default [data-example="pdf"]')

    expect(example.get_by_text(_FAILURE_TEXT)).to_be_visible()
    expect(example.locator("iframe")).to_be_hidden()
    expect(example.get_by_role("link", name="Open in new tab")).to_be_hidden()


def test_a_pdf_is_not_requested_when_the_browser_has_no_viewer(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    requested = _pdf_example(page, live_server, viewer_enabled=False)
    expect(
        page.locator('#file-preview-default [data-example="pdf"]').get_by_text(
            _FAILURE_TEXT
        )
    ).to_be_visible()

    page.wait_for_load_state("networkidle")

    assert requested == []
