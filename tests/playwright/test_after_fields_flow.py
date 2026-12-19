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


def test_submit_button_pressed_while_the_field_is_focused_still_posts(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    """Pressing the submit button straight from the field let the refreshed region
    grow and move the button before the release, so the click was lost and the form
    needed a second one."""
    sign_in_as_staff(page, live_server)
    page.goto(f"{live_server.url}/test-panel/components/")
    example = page.locator("#after-fields-dialog")
    topic = example.get_by_label("Topic")
    expect(example.locator("#app-modal-after-fields")).to_contain_text("3 of 3")

    topic.press_sequentially("report")
    button = example.get_by_role("button", name="Count", exact=True)
    box = button.bounding_box()
    assert box is not None
    with page.expect_request(lambda r: r.method == "POST", timeout=3000):
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        page.mouse.down()
        # Long enough for the refresh to answer and grow the region while the
        # button is still held down.
        page.wait_for_timeout(500)
        page.mouse.up()


def test_enter_in_the_field_posts_the_form(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    """Pressing Enter in the refreshing field sent only the region refresh and
    swallowed the submit."""
    sign_in_as_staff(page, live_server)
    page.goto(f"{live_server.url}/test-panel/components/")
    example = page.locator("#after-fields-dialog")
    topic = example.get_by_label("Topic")
    expect(example.locator("#app-modal-after-fields")).to_contain_text("3 of 3")

    topic.press_sequentially("report")
    with page.expect_request(lambda r: r.method == "POST", timeout=3000):
        topic.press("Enter")


def test_an_invalid_submit_shows_its_error_on_a_page_without_the_modal_host(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    """A host's own reference shell need not hold #app-modal. The example's form
    targeted it, so htmx found no target and sent nothing."""
    sign_in_as_staff(page, live_server)
    page.goto(f"{live_server.url}/test-panel/components/")
    page.evaluate("document.querySelector('#app-modal').remove()")
    example = page.locator("#after-fields-dialog")
    topic = example.get_by_label("Topic")
    expect(example.locator("#app-modal-after-fields")).to_contain_text("3 of 3")

    # Spaces satisfy the browser's required check and fail the form's own.
    topic.fill("   ")
    example.get_by_role("button", name="Count", exact=True).click()

    expect(example.locator("[data-error-summary]")).to_be_visible()
    expect(example.locator("form")).to_have_count(1)
