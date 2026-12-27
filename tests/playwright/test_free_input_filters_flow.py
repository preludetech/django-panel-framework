"""Browser flow for the free-input filters on the component reference page: a
number range and a date range applied, and refused while reversed, at the phone,
tablet and desktop widths.

The isolated test URLconf carries no allauth login page, so a `Client` signs in
server-side and its session cookie is added to this test's browser context only.
"""

from __future__ import annotations

import re

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Locator, Page, ViewportSize, expect

from django.contrib.sites.models import Site

from tests.playwright.helpers import (
    QA_VIEWPORTS,
    assert_no_horizontal_overflow,
    sign_in_as_staff,
)

pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]

# From `md` the toolbar shows the filters; below it a Filter button opens the sheet.
_TOOLBAR_MIN_WIDTH = 768
_REGION = "#data-table-free-input-filters-region"
# Every request a filter of that table sends names one of its parameters.
_PARAM = "freeinput-"


def _open_range(
    page: Page, viewport: ViewportSize, label: str
) -> tuple[Locator, Locator]:
    """Open the `label` filter from wherever the width offers it: its fieldset
    and the button that sends it."""
    region = page.locator(_REGION)
    if viewport["width"] >= _TOOLBAR_MIN_WIDTH:
        add_filter = region.get_by_test_id("add-filter")
        add_filter.locator("summary").first.click()
        add_filter.locator("summary", has_text=label).click()
        form = add_filter.locator("details", has_text=label).locator("form")
        return form.locator("fieldset"), form.get_by_role("button", name="Apply")
    region.get_by_role("button", name="Filter", exact=True).click()
    sheet = region.locator("dialog")
    return (
        sheet.locator("fieldset", has_text=label),
        sheet.get_by_role("button", name="Show results"),
    )


def _fill_range(fieldset: Locator, ends: tuple[str, str]) -> None:
    fieldset.get_by_label("From").fill(ends[0])
    fieldset.get_by_label("To").fill(ends[1])


def _apply_range(
    page: Page, viewport: ViewportSize, label: str, ends: tuple[str, str]
) -> None:
    fieldset, submit = _open_range(page, viewport, label)
    _fill_range(fieldset, ends)
    submit.click()


def _expect_whole_dates(fieldset: Locator) -> None:
    """Each date input is at least as wide as the browser draws a whole date, so
    no digit is hidden under its calendar button."""
    for end in ("From", "To"):
        width, needed = fieldset.get_by_label(end).evaluate(
            """input => {
                const width = input.getBoundingClientRect().width;
                const styled = input.style.width;
                input.style.width = "max-content";
                const needed = input.getBoundingClientRect().width;
                input.style.width = styled;
                return [width, needed];
            }"""
        )
        assert width >= needed, f"{end} is {width}px wide and a date needs {needed}px"


def _expect_no_error(fieldset: Locator) -> None:
    to = fieldset.get_by_label("To")
    expect(fieldset.locator("[data-range-error]")).to_be_hidden()
    expect(to).not_to_have_attribute("aria-invalid", re.compile(""))
    expect(to).not_to_have_attribute("aria-describedby", re.compile(""))


def _expect_refused(fieldset: Locator) -> None:
    to = fieldset.get_by_label("To")
    message = fieldset.locator("[data-range-error]")
    expect(message).to_be_visible()
    expect(to).to_have_attribute("aria-invalid", "true")
    expect(to).to_have_attribute("aria-describedby", message.get_attribute("id") or "")


def test_a_number_range_and_a_date_range_apply_at_each_viewport(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    sign_in_as_staff(page, live_server)
    region = page.locator(_REGION)

    for viewport in QA_VIEWPORTS:
        page.set_viewport_size(viewport)
        page.goto(f"{live_server.url}/test-panel/components/")

        _apply_range(page, viewport, "Pages", ("18", "30"))
        expect(
            region.get_by_text("Pages: 18 to 30").filter(visible=True).first
        ).to_be_visible()
        assert_no_horizontal_overflow(page)

        published, submit = _open_range(page, viewport, "Published")
        _fill_range(published, ("2027-01-01", "2027-02-01"))
        _expect_whole_dates(published)
        assert_no_horizontal_overflow(page)
        submit.click()
        expect(
            region.get_by_text("Published: 1 Jan 2027 to 1 Feb 2027")
            .filter(visible=True)
            .first
        ).to_be_visible()
        expect(
            region.get_by_text("Pages: 18 to 30").filter(visible=True).first
        ).to_be_visible()
        assert_no_horizontal_overflow(page)

        # Once applied, the toolbar offers the filter in a dropdown of its own.
        if viewport["width"] >= _TOOLBAR_MIN_WIDTH:
            region.locator("summary", has_text="Published:").click()
            _expect_whole_dates(region.locator("details[open] fieldset"))
            assert_no_horizontal_overflow(page)


@pytest.mark.parametrize(
    ("label", "reversed_ends", "chip"),
    [
        ("Pages", ("30", "18"), "Pages: 30 to 30"),
        (
            "Published",
            ("2027-02-01", "2027-01-01"),
            "Published: 1 Feb 2027 to 1 Feb 2027",
        ),
    ],
)
def test_a_reversed_range_is_refused_until_corrected_to_equal_ends(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
    label: str,
    reversed_ends: tuple[str, str],
    chip: str,
) -> None:
    sign_in_as_staff(page, live_server)
    region = page.locator(_REGION)
    sent: list[str] = []
    page.on("request", lambda request: sent.append(request.url))

    for viewport in QA_VIEWPORTS:
        page.set_viewport_size(viewport)
        page.goto(f"{live_server.url}/test-panel/components/")
        sent.clear()
        fieldset, submit = _open_range(page, viewport, label)
        _fill_range(fieldset, reversed_ends)
        _expect_no_error(fieldset)

        submit.click()

        _expect_refused(fieldset)
        expect(fieldset.get_by_label("To")).to_be_focused()
        assert_no_horizontal_overflow(page)

        fieldset.get_by_label("To").fill(reversed_ends[0])
        _expect_no_error(fieldset)
        submit.click()

        expect(region.get_by_text(chip).filter(visible=True).first).to_be_visible()
        assert len([url for url in sent if _PARAM in url]) == 1


def test_the_first_of_two_reversed_ranges_in_the_phone_sheet_takes_the_focus(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    sign_in_as_staff(page, live_server)
    page.set_viewport_size(QA_VIEWPORTS[0])
    page.goto(f"{live_server.url}/test-panel/components/")
    pages, submit = _open_range(page, QA_VIEWPORTS[0], "Pages")
    published = page.locator(_REGION).locator("dialog fieldset", has_text="Published")
    _fill_range(pages, ("30", "18"))
    _fill_range(published, ("2027-02-01", "2027-01-01"))

    submit.click()

    _expect_refused(pages)
    _expect_refused(published)
    expect(pages.get_by_label("To")).to_be_focused()


def test_a_range_applies_from_a_template_with_no_place_for_the_error(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    """A host's own copy of the filter's template may predate the message."""
    sign_in_as_staff(page, live_server)
    page.set_viewport_size(QA_VIEWPORTS[2])
    page.goto(f"{live_server.url}/test-panel/components/")
    pages, submit = _open_range(page, QA_VIEWPORTS[2], "Pages")
    pages.locator("[data-range-error]").evaluate("message => message.remove()")

    _fill_range(pages, ("18", "30"))
    submit.click()

    chip = page.locator(_REGION).get_by_text("Pages: 18 to 30").filter(visible=True)
    expect(chip.first).to_be_visible()
