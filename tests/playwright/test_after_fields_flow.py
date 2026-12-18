"""Browser flow for the reference page's after-fields example: a dialog whose
field refreshes only the region after the fields. The isolated test URLconf
carries no login page, so a staff session cookie is added to this browser context."""

from __future__ import annotations

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Page, expect

from django.contrib.sites.models import Site

from tests.playwright.helpers import sign_in_as_staff

pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]


def test_tabbing_out_of_the_field_updates_the_region_and_keeps_value_and_focus(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    sign_in_as_staff(page, live_server)
    page.goto(f"{live_server.url}/test-panel/components/")
    example = page.locator("#after-fields-dialog")
    region = example.locator("#app-modal-after-fields")
    topic = example.get_by_label("Topic")
    expect(region).to_contain_text('3 of 3 items match ""')

    topic.press_sequentially("report")
    topic.press("Tab")

    expect(region).to_contain_text('1 of 3 items match "report"')
    expect(topic).to_have_value("report")
    expect(example.get_by_label("Note")).to_be_focused()
    expect(example.locator("[data-error-summary]")).to_have_count(0)
