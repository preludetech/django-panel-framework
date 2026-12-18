"""Browser flow for a form dialog whose field refreshes only the region after
the fields. The stub views have no authentication, so the flow needs no login."""

from __future__ import annotations

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Page, expect

from django.contrib.sites.models import Site

from tests.helpers import make_stub

pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]


def test_tabbing_out_of_the_field_updates_the_region_and_keeps_value_and_focus(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    host = make_stub("Host")
    make_stub("Ada Lovelace")
    make_stub("Ada Byron")
    page.goto(f"{live_server.url}/test-panel/framework/stubs/{host.pk}/__tabs/count")
    page.get_by_role("link", name="Count", exact=True).and_(
        page.locator("[aria-haspopup='dialog']")
    ).click()
    dialog = page.locator("#app-modal")
    region = dialog.locator("#app-modal-after-fields")
    name = dialog.get_by_label("Name")
    expect(region).to_contain_text('3 stubs match ""')

    name.press_sequentially("ada")
    name.press("Tab")

    expect(region).to_contain_text('2 stubs match "ada"')
    expect(name).to_have_value("ada")
    expect(dialog.get_by_label("Note")).to_be_focused()
    expect(dialog.locator("[data-error-summary]")).to_have_count(0)
