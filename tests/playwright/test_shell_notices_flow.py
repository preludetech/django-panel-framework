"""Browser flow for shell notices: the callout shows under the page title."""

from __future__ import annotations

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Page, ViewportSize, expect
from pytest_django.fixtures import SettingsWrapper

from django.contrib.sites.models import Site

from tests.playwright.assertions import assert_canvas_holds_only_boxes
from tests.playwright.helpers import (
    QA_VIEWPORTS,
    assert_no_horizontal_overflow,
    resize_viewport,
)

pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]

_SECTION_PATH = "/test-panel/tabbed/tabbed"


@pytest.mark.parametrize("viewport", QA_VIEWPORTS)
def test_notice_shows_under_the_page_heading(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
    settings: SettingsWrapper,
    viewport: ViewportSize,
) -> None:
    settings.PANEL_FRAMEWORK_SHELL_NOTICES = (
        "tests.shell_notice_providers.reconnect_notice"
    )
    resize_viewport(page, viewport)
    page.goto(f"{live_server.url}{_SECTION_PATH}")
    banner = page.get_by_role("status").filter(has_text="Mailbox needs reconnecting.")
    expect(banner).to_be_visible()
    expect(banner.get_by_role("link", name="Reconnect")).to_have_attribute(
        "href", _SECTION_PATH
    )
    banner_box = banner.bounding_box()
    title_box = page.get_by_role("heading", level=1).bounding_box()
    assert banner_box is not None
    assert title_box is not None
    assert banner_box["y"] >= title_box["y"] + title_box["height"]
    assert_no_horizontal_overflow(page)
    assert_canvas_holds_only_boxes(page)
