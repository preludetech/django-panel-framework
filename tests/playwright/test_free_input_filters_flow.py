"""Browser flow for the free-input filters on the component reference page: a
number range and a date range applied at the phone, tablet and desktop widths.

The isolated test URLconf carries no allauth login page, so a `Client` signs in
server-side and its session cookie is added to this test's browser context only.
"""

from __future__ import annotations

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Page, ViewportSize, expect

from django.conf import settings
from django.contrib.sites.models import Site
from django.test import Client

from tests.helpers import make_staff_user
from tests.playwright.helpers import QA_VIEWPORTS, assert_no_horizontal_overflow

pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]

# From `md` the toolbar shows the filters; below it a Filter button opens the sheet.
_TOOLBAR_MIN_WIDTH = 768
_REGION = "#data-table-free-input-filters-region"


def _sign_in_as_staff(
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


def _apply_range(
    page: Page, viewport: ViewportSize, label: str, ends: tuple[str, str]
) -> None:
    """Fill the From and To of the `label` filter, from wherever the width offers it."""
    region = page.locator(_REGION)
    if viewport["width"] >= _TOOLBAR_MIN_WIDTH:
        add_filter = region.locator('details[class~="group/add"]')
        add_filter.locator("summary", has_text="Add filter").click()
        add_filter.locator("summary", has_text=label).click()
        form = add_filter.locator("details", has_text=label).locator("form")
        form.get_by_label("From").fill(ends[0])
        form.get_by_label("To").fill(ends[1])
        form.get_by_role("button", name="Apply").click()
    else:
        region.get_by_role("button", name="Filter", exact=True).click()
        sheet = region.locator("dialog")
        fieldset = sheet.locator("fieldset", has_text=label)
        fieldset.get_by_label("From").fill(ends[0])
        fieldset.get_by_label("To").fill(ends[1])
        sheet.get_by_role("button", name="Show results").click()


@pytest.mark.parametrize("viewport", QA_VIEWPORTS, ids=["phone", "tablet", "desktop"])
def test_a_number_range_and_a_date_range_apply_at_each_viewport(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
    viewport: ViewportSize,
) -> None:
    _sign_in_as_staff(page, live_server)
    page.set_viewport_size(viewport)
    page.goto(f"{live_server.url}/test-panel/components/")
    region = page.locator(_REGION)

    _apply_range(page, viewport, "Pages", ("18", "30"))
    expect(
        region.get_by_text("Pages: 18 to 30").filter(visible=True).first
    ).to_be_visible()
    assert_no_horizontal_overflow(page)

    _apply_range(page, viewport, "Published", ("2027-01-01", "2027-02-01"))
    expect(
        region.get_by_text("Published: 2027-01-01 to 2027-02-01")
        .filter(visible=True)
        .first
    ).to_be_visible()
    expect(
        region.get_by_text("Pages: 18 to 30").filter(visible=True).first
    ).to_be_visible()
    assert_no_horizontal_overflow(page)
