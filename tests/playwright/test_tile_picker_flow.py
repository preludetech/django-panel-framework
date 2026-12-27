"""Browser flow for the tile pickers, on the stub widgets tab. The stub views
have no authentication, so the flow needs no login.
"""

from __future__ import annotations

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Locator, Page, Request, expect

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
    the picks are there after a reload, and a pick keeps focus when the save is
    refused for another field."""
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

    # A save refused for another field redraws the form, and focus stays put.
    banner.position = ""
    banner.save()
    page.reload()
    first.focus()
    with page.expect_response("**/__actions/edit") as refused:
        page.keyboard.press("Space")
    assert refused.value.status == 422
    expect(page.locator("#id_position_error")).to_be_visible()
    expect(page.locator(".htmx-settling, .htmx-swapping")).to_have_count(0)
    expect(first).to_have_attribute("aria-pressed", "true")
    expect(first).to_be_focused()

    for viewport in QA_VIEWPORTS:
        resize_viewport(page, viewport)
        assert_no_horizontal_overflow(page)


def _look(tile: Locator) -> list[str]:
    return tile.evaluate(
        "el => [getComputedStyle(el).borderColor, getComputedStyle(el).backgroundColor]"
    )


@pytest.mark.browser_context_args(java_script_enabled=False)
def test_tile_picker_without_scripting(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    """With scripting off the native input alone shows the pick. The tile the
    server drew as picked used to keep its ring, tint and tick after the pick
    moved elsewhere."""
    banner = make_stub_banner(position="top_left")
    harbour, _ = make_stub("Harbour"), make_stub("Ridge")
    banner.background = harbour
    banner.save()
    page.goto(
        f"{live_server.url}/test-panel/framework/stubs/{harbour.pk}/__tabs/widgets"
    )
    single = page.get_by_role("group", name="Background (optional)")
    drawn_picked = single.get_by_role("button", name="Harbour")
    other = single.get_by_role("button", name="Ridge")

    single.get_by_role("radio", name="Ridge").check()

    expect(single.get_by_role("radio", name="Harbour")).not_to_be_checked()
    expect(drawn_picked.locator(":scope > [aria-hidden]")).to_be_hidden()
    assert _look(drawn_picked) == _look(other)
