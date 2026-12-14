"""A person cell in a data table next to wide sibling columns, in a browser."""

from __future__ import annotations

import pytest
from playwright.sync_api import Locator, Page, ViewportSize, expect
from pytest_django.live_server_helper import LiveServer

from tests.helpers import make_stub
from tests.playwright.helpers import (
    QA_VIEWPORTS,
    assert_no_horizontal_overflow,
    resize_viewport,
)

pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]

# Two desktop widths at which a table shows with room to spare for its siblings.
_TABLE_VIEWPORTS: tuple[ViewportSize, ...] = (
    {"width": 1024, "height": 800},
    {"width": 1280, "height": 800},
)
_LONG_EMAIL = "a.very.long.email.address.that.exceeds.any.sensible.floor@"


def _cut_off(locator: Locator) -> bool:
    return bool(locator.evaluate("el => el.scrollWidth - el.clientWidth > 1"))


def test_a_person_cell_keeps_room_for_a_name_and_email(
    live_server: LiveServer, page: Page
) -> None:
    stub = make_stub()
    page.goto(f"{live_server.url}/test-panel/framework/stubs/{stub.pk}/__tabs/people")
    table = page.locator("#people-table table")

    for viewport in (*QA_VIEWPORTS, *_TABLE_VIEWPORTS):
        resize_viewport(page, viewport)
        where = f"at {viewport['width']}x{viewport['height']}"
        assert_no_horizontal_overflow(page)
        if viewport["width"] < 768:
            expect(table, f"the table becomes cards {where}").to_be_hidden()
            continue
        expect(table).to_be_visible()
        name = table.get_by_text("Thabo Mokoena", exact=True)
        email = table.get_by_text("thabo.mokoena@mylearners.co.za", exact=True)
        long_email = table.get_by_text(_LONG_EMAIL, exact=False)
        if viewport in _TABLE_VIEWPORTS:
            assert not _cut_off(name), f"an ordinary name is cut off {where}"
            assert not _cut_off(email), f"an ordinary email is cut off {where}"
            assert _cut_off(long_email), f"a 60-character email is not cut {where}"
