"""Browser flow for the reference page's after-fields example: a dialog whose
field refreshes only the region after the fields. The isolated test URLconf
carries no login page, so a staff session cookie is added to this browser context."""

from __future__ import annotations

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Locator, Page, expect

from django.contrib.sites.models import Site

from tests.playwright.helpers import sign_in_as_staff

pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]


def _open_example(
    page: Page, live_server: pytest_django.live_server_helper.LiveServer
) -> tuple[Locator, Locator]:
    """A freshly loaded after-fields example and its Topic field, once the
    region after the fields has rendered."""
    page.goto(f"{live_server.url}/test-panel/components/")
    example = page.locator("#after-fields-dialog")
    expect(example.locator("#app-modal-after-fields")).to_contain_text(
        '3 of 3 items match ""'
    )
    return example, example.get_by_label("Topic")


def test_after_fields_dialog_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    """Tabbing out updates the region, a pressed submit and Enter both post, and
    an invalid submit shows its error on a page without the modal host."""
    sign_in_as_staff(page, live_server)

    # Tabbing out updates the region and keeps the value and the focus order.
    example, topic = _open_example(page, live_server)
    region = example.locator("#app-modal-after-fields")
    topic.press_sequentially("report")
    topic.press("Tab")
    expect(region).to_contain_text('1 of 3 items match "report"')
    expect(topic).to_have_value("report")
    expect(example.get_by_label("Note")).to_be_focused()
    expect(example.locator("[data-error-summary]")).to_have_count(0)

    # Pressing the submit button straight from the field let the refreshed
    # region grow and move the button before the release, so the click was lost
    # and the form needed a second one.
    example, topic = _open_example(page, live_server)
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

    # Pressing Enter in the refreshing field sent only the region refresh and
    # swallowed the submit.
    example, topic = _open_example(page, live_server)
    topic.press_sequentially("report")
    with page.expect_request(lambda r: r.method == "POST", timeout=3000):
        topic.press("Enter")

    # A host's own reference shell need not hold #app-modal. The example's form
    # targeted it, so htmx found no target and sent nothing. This removes the
    # host from the page, so it stays the last step.
    example, topic = _open_example(page, live_server)
    page.evaluate("document.querySelector('#app-modal').remove()")
    # Spaces satisfy the browser's required check and fail the form's own.
    topic.fill("   ")
    example.get_by_role("button", name="Count", exact=True).click()
    expect(example.locator("[data-error-summary]")).to_be_visible()
    expect(example.locator("form")).to_have_count(1)
