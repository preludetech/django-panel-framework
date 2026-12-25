"""Browser flow for a modified click on a link that loads into the page."""

from __future__ import annotations

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Locator, Page, Request, expect

from django.contrib.sites.models import Site

from tests.helpers import make_stub
from tests.playwright.helpers import (
    NAVIGATION_LOADING,
    NAVIGATION_PENDING,
    panel_path,
    sign_in_as_staff,
)

# transaction=True: the live server reads the rows on another connection.
pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]


def _check_opens_in_a_new_page(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    link: Locator,
    path: str,
    step: str,
) -> None:
    """Ctrl-click `link`, which leads to `path`."""
    address = page.url
    fetched: list[str] = []

    def record(request: Request) -> None:
        if "hx-request" in request.headers:
            fetched.append(request.url)

    page.on("request", record)

    with page.context.expect_page() as new_page_info:
        link.click(modifiers=["Control"])
    new_page = new_page_info.value
    expect(new_page, f"{step}: the new page").to_have_url(live_server.url + path)
    new_page.close()

    expect(page, f"{step}: the page stays").to_have_url(address)
    expect(page.locator(NAVIGATION_PENDING), f"{step}: pending").to_have_count(0)
    expect(page.locator(NAVIGATION_LOADING), f"{step}: loading").to_have_count(0)
    assert fetched == [], f"{step}: the page fetched it too"
    page.remove_listener("request", record)


def test_modified_click_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    stub = make_stub(name="Alpha")
    sign_in_as_staff(page, live_server)
    record_path = panel_path("framework", f"stubs/{stub.pk}")

    page.goto(live_server.url + record_path)
    _check_opens_in_a_new_page(
        page,
        live_server,
        page.get_by_role("navigation", name="Stub sections").get_by_role(
            "link", name="Details"
        ),
        panel_path("framework", f"stubs/{stub.pk}/__tabs/details"),
        "tab",
    )
    _check_opens_in_a_new_page(
        page,
        live_server,
        page.get_by_role("navigation", name="Sections").get_by_role(
            "link", name="Stub base"
        ),
        panel_path("framework", "stub-base"),
        "sidebar item",
    )

    page.goto(live_server.url + panel_path("framework", "stubs"))
    _check_opens_in_a_new_page(
        page,
        live_server,
        page.get_by_role("link", name="Alpha", exact=True),
        record_path,
        "record link",
    )
