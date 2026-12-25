"""Browser flows for a list's table: the refresh an event makes and a row
button that posts on click.

The stub views have no authentication, so the flow needs no login.
"""

from __future__ import annotations

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Page, expect

from django.contrib.sites.models import Site

from tests.helpers import make_stub

pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]

_LIST_PATH = "/test-panel/framework/detail-list-stubs/"


def test_a_refresh_event_leaves_each_row_detail_as_it_was(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    make_stub(name="row-a", kind="a")
    make_stub(name="row-b", kind="a")
    page.goto(f"{live_server.url}{_LIST_PATH}")
    table = page.get_by_role("table")
    opened = table.get_by_role("button", name="More about row-a")
    closed = table.get_by_role("button", name="More about row-b")
    opened.click()
    opened.evaluate("(button) => { window.oldToggle = button; }")

    page.evaluate("htmx.trigger(document.body, 'itemChanged')")
    page.wait_for_function("() => !window.oldToggle.isConnected")

    expect(opened).to_have_attribute("aria-expanded", "true")
    expect(table.get_by_text("Detail for row-a")).to_be_visible()
    expect(closed).to_have_attribute("aria-expanded", "false")
    expect(table.get_by_text("Detail for row-b")).to_be_hidden()


def test_a_refused_row_post_opens_the_message_dialog(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    make_stub(name="row-a")
    page.goto(f"{live_server.url}{_LIST_PATH}")

    page.get_by_role("table").get_by_role("button", name="Stop row-a").click()

    modal = page.locator("#app-modal")
    expect(modal).to_be_visible()
    expect(modal.get_by_text("It is running.")).to_be_visible()
