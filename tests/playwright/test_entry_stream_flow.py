"""Browser flow for an entry stream.

The stub stream view sits behind a login, so a `Client` signs in server-side
and its session cookie is added to the test's browser context only.
"""

from __future__ import annotations

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Browser, Locator, Page, expect

from django.contrib.sites.models import Site
from django.urls import reverse

from tests.playwright.assertions import assert_canvas_holds_only_boxes
from tests.playwright.helpers import (
    QA_VIEWPORTS,
    assert_no_horizontal_overflow,
    resize_viewport,
    sign_in_as_staff,
)
from tests.stub_panels import StubStreamPanel, make_stream_rows

pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]

_PATH = reverse("panel_framework_test:stream", kwargs={"path_string": "stub-stream"})
# Long enough that three entries are taller than the box at every viewport.
_LONG_TEXT = "A sentence that fills the line. " * 60 + "unbroken" * 40


def _box(page: Page) -> Locator:
    return page.locator("[data-entry-stream-box]")


def _expect_the_box_at_its_end(page: Page) -> None:
    """The box scrolls, and its newest entry's foot is the part on screen."""
    expect(_box(page).locator("article").last).to_contain_text("message-7")
    overflows, gap = _box(page).evaluate(
        """box => {
            const entries = box.querySelectorAll("article");
            const last = entries[entries.length - 1].getBoundingClientRect();
            return [
                box.scrollHeight > box.clientHeight,
                box.getBoundingClientRect().bottom - last.bottom,
            ];
        }"""
    )
    assert overflows, "the entries do not fill the box"
    assert 0 <= gap <= 24, f"the box is {gap}px away from its end"


def test_the_stream_opens_at_its_end(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(StubStreamPanel, "rows", make_stream_rows(8, _LONG_TEXT))
    sign_in_as_staff(page, live_server)
    page.goto(f"{live_server.url}{_PATH}")

    for viewport in QA_VIEWPORTS:
        resize_viewport(page, viewport)
        page.reload()

        _expect_the_box_at_its_end(page)
        assert_no_horizontal_overflow(page)
        assert_canvas_holds_only_boxes(page)


def _side_offsets(page: Page, placement: str) -> tuple[float, float]:
    """The space left and right of the newest entry of `placement`, in the list."""
    left, right = (
        _box(page)
        .locator(f"article[data-placement={placement}]")
        .last.evaluate(
            """article => {
                const list = article.closest("ol").getBoundingClientRect();
                const entry = article.getBoundingClientRect();
                return [entry.left - list.left, list.right - entry.right];
            }"""
        )
    )
    return left, right


def test_each_side_keeps_its_offset_on_a_phone(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(StubStreamPanel, "rows", make_stream_rows(8, _LONG_TEXT))
    sign_in_as_staff(page, live_server)
    resize_viewport(page, min(QA_VIEWPORTS, key=lambda viewport: viewport["width"]))
    page.goto(f"{live_server.url}{_PATH}")

    start_left, start_right = _side_offsets(page, "start")
    end_left, end_right = _side_offsets(page, "end")

    assert start_left < 1 and start_right > 8, "the start side is not offset"
    assert end_right < 1 and end_left > 8, "the end side is not offset"
    assert_no_horizontal_overflow(page)


def test_the_stream_works_without_javascript(
    browser: Browser,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(StubStreamPanel, "rows", make_stream_rows(8, _LONG_TEXT))
    context = browser.new_context(java_script_enabled=False)
    page = context.new_page()
    sign_in_as_staff(page, live_server)

    page.goto(f"{live_server.url}{_PATH}")
    _expect_the_box_at_its_end(page)

    page.get_by_role("link", name="Load older").click()

    expect(page).to_have_url(f"{live_server.url}{_PATH}?stream-page=2")
    expect(page.locator("article[data-entry]")).to_have_count(6)
    _expect_the_box_at_its_end(page)

    context.close()
