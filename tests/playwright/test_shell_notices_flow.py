"""Browser flows for shell notices and the page callout that draws each one."""

from __future__ import annotations

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import FloatRect, Locator, Page, expect
from pytest_django.fixtures import SettingsWrapper

from django.contrib.sites.models import Site

from tests.playwright.assertions import assert_canvas_holds_only_boxes
from tests.playwright.helpers import (
    QA_VIEWPORTS,
    assert_no_horizontal_overflow,
    resize_viewport,
    sign_in_as_staff,
)

pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]

_SECTION_PATH = "/test-panel/tabbed/tabbed"


TONES = ("error", "warning", "info", "success")


def _box(locator: Locator) -> FloatRect:
    box = locator.bounding_box()
    assert box is not None
    return box


def test_notice_shows_under_the_page_heading(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
    settings: SettingsWrapper,
) -> None:
    settings.PANEL_FRAMEWORK_SHELL_NOTICES = (
        "tests.shell_notice_providers.reconnect_notice"
    )
    page.goto(f"{live_server.url}{_SECTION_PATH}")
    notices = page.locator("#shell-notices")
    banner = notices.get_by_role("status").filter(
        has_text="Mailbox needs reconnecting."
    )
    link = notices.get_by_role("link", name="Reconnect")

    for viewport in QA_VIEWPORTS:
        resize_viewport(page, viewport)
        width = viewport["width"]
        expect(banner).to_be_visible()
        expect(link).to_have_attribute("href", _SECTION_PATH)
        expect(banner.get_by_role("link")).to_have_count(0)
        text_box = _box(banner.get_by_text("Mailbox needs reconnecting."))
        link_box = _box(link)
        title_box = _box(page.get_by_role("heading", level=1))
        assert _box(banner)["y"] >= title_box["y"] + title_box["height"], (
            f"the notice is not under the heading at {width}px"
        )
        if width < 768:
            assert link_box["y"] >= text_box["y"] + text_box["height"], (
                f"the button is not under the text at {width}px"
            )
        else:
            card_box = _box(notices.locator("[data-panel-box]"))
            right_gap = (card_box["x"] + card_box["width"]) - (
                link_box["x"] + link_box["width"]
            )
            assert right_gap <= 32, f"the button is not at the right at {width}px"
            assert link_box["y"] < text_box["y"] + text_box["height"], (
                f"the button is not beside the text at {width}px"
            )
        assert_no_horizontal_overflow(page)
        assert_canvas_holds_only_boxes(page)


def test_merged_notices_list_their_items_most_severe_first(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
    settings: SettingsWrapper,
) -> None:
    settings.PANEL_FRAMEWORK_SHELL_NOTICES = (
        "tests.shell_notice_providers.two_problem_notices"
    )
    page.goto(f"{live_server.url}{_SECTION_PATH}")
    notices = page.locator("#shell-notices")
    mailboxes = notices.get_by_role("status").filter(
        has_text="5 mailboxes have stopped syncing"
    )
    imports = notices.get_by_role("status").filter(has_text="2 imports have failed")
    items = mailboxes.get_by_role("listitem")

    for viewport in QA_VIEWPORTS:
        resize_viewport(page, viewport)
        width = viewport["width"]
        expect(items).to_have_count(5)
        assert _box(mailboxes)["y"] < _box(imports)["y"], (
            f"the error is not above the warning at {width}px"
        )
        boxes = [_box(item) for item in items.all()]
        if width < 768:
            assert len({box["x"] for box in boxes}) == 1, (
                f"the list is not one column at {width}px"
            )
            assert len({box["y"] for box in boxes}) == len(boxes), (
                f"two items share a line at {width}px"
            )
        else:
            assert boxes[1]["x"] > boxes[0]["x"], (
                f"the list does not run across the page at {width}px"
            )
            assert boxes[1]["y"] == boxes[0]["y"], (
                f"the first two items are not on one row at {width}px"
            )
        assert_no_horizontal_overflow(page)
        assert_canvas_holds_only_boxes(page)


def test_each_page_callout_tone_has_its_own_left_edge(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    sign_in_as_staff(page, live_server)
    page.goto(f"{live_server.url}/test-panel/components/")
    edges: dict[str, str] = {}
    for tone in TONES:
        card = page.locator(f"#callout-page-{tone} [data-panel-box]").first
        expect(card).to_be_visible()
        left, top, width = card.evaluate(
            """el => {
                const style = getComputedStyle(el);
                return [
                    style.borderLeftColor,
                    style.borderTopColor,
                    style.borderLeftWidth,
                ];
            }"""
        )
        assert left != top, f"the {tone} left edge is the plain border colour"
        assert width == "4px", f"the {tone} left edge is {width}"
        edges[tone] = left

    assert len(set(edges.values())) == len(TONES), f"tones share an edge: {edges}"
