"""Browser flow for the tile pickers, on the stub widgets tab. The stub views
have no authentication, so the flow needs no login.
"""

from __future__ import annotations

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Page, Request, expect

from django.contrib.sites.models import Site

from tests.helpers import make_stub, make_stub_banner
from tests.playwright.helpers import (
    QA_VIEWPORTS,
    assert_no_horizontal_overflow,
    resize_viewport,
)

# transaction=True: the live server reads the rows on another connection.
pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]


def test_tile_picker_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    """Each pick and unpick saves once, in both modes, by keyboard and by mouse,
    and the picks are there after a reload."""
    banner = make_stub_banner(position="top_left")
    harbour, ridge = make_stub("Harbour"), make_stub("Ridge")
    page.goto(
        f"{live_server.url}/test-panel/framework/stubs/{harbour.pk}/__tabs/widgets"
    )
    single = page.get_by_role("group", name="Background (optional)")
    one = single.get_by_role("button", name="Harbour")
    other = single.get_by_role("button", name="Ridge")
    several = page.get_by_role("group", name="Gallery")
    first = several.get_by_role("button", name="Harbour")
    second = several.get_by_role("button", name="Ridge")
    saves: list[Request] = []
    page.on(
        "request",
        lambda request: saves.append(request) if request.method == "POST" else None,
    )

    with page.expect_response("**/__actions/edit"):
        one.click()
    expect(one).to_have_attribute("aria-pressed", "true")
    other.focus()
    with page.expect_response("**/__actions/edit"):
        page.keyboard.press("Enter")
    expect(other).to_have_attribute("aria-pressed", "true")
    expect(one).to_have_attribute("aria-pressed", "false")
    with page.expect_response("**/__actions/edit"):
        page.keyboard.press("Space")
    expect(other).to_have_attribute("aria-pressed", "false")
    with page.expect_response("**/__actions/edit"):
        one.click()

    with page.expect_response("**/__actions/edit"):
        first.click()
    with page.expect_response("**/__actions/edit"):
        second.click()
    expect(first).to_have_attribute("aria-pressed", "true")
    with page.expect_response("**/__actions/edit"):
        first.click()

    expect(first).to_have_attribute("aria-pressed", "false")
    expect(page.locator("[data-live-status]")).to_have_text("Saved")
    assert len(saves) == 7
    banner.refresh_from_db()
    assert banner.background == harbour
    assert list(banner.gallery.all()) == [ridge]

    page.reload()
    expect(one).to_have_attribute("aria-pressed", "true")
    expect(other).to_have_attribute("aria-pressed", "false")
    expect(second).to_have_attribute("aria-pressed", "true")
    expect(first).to_have_attribute("aria-pressed", "false")

    for viewport in QA_VIEWPORTS:
        resize_viewport(page, viewport)
        assert_no_horizontal_overflow(page)
