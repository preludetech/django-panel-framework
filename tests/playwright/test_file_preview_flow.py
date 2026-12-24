"""Browser flow for the file preview on the component reference page."""

from __future__ import annotations

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Page, Route, expect

from django.conf import settings
from django.contrib.sites.models import Site
from django.template.loader import render_to_string
from django.test import Client

from tests.helpers import make_staff_user

pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]

_FAILURE_TEXT = "This file cannot be shown here. Download it instead."


def _open_reference(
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
    page.goto(f"{live_server.url}/test-panel/components/")


def test_an_image_that_loads_shows_no_notice_and_offers_a_new_tab(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    _open_reference(page, live_server)
    example = page.locator('#file-preview-default [data-example="loads"]')

    expect(example.get_by_role("img", name="Blue rectangle")).to_be_visible()
    expect(example.get_by_text(_FAILURE_TEXT)).to_be_hidden()
    expect(example.get_by_role("link", name="Open in new tab")).to_be_visible()


def test_an_image_that_fails_shows_the_notice_and_no_new_tab_link(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    _open_reference(page, live_server)
    example = page.locator('#file-preview-default [data-example="broken"]')

    expect(example.get_by_text(_FAILURE_TEXT)).to_be_visible()
    expect(example.get_by_role("img", name="Missing picture")).to_be_hidden()
    expect(example.get_by_role("link", name="Open in new tab")).to_be_hidden()


_PDF_ADDRESS = "**/test-panel/files/sample.pdf"
_FRAME_PAGE = "<!doctype html><title>PDF viewer</title><p>Stubbed viewer</p>"
_VIEWER_FORCED = (
    "Object.defineProperty(navigator, 'pdfViewerEnabled', "
    "{get: () => %s, configurable: true});"
)


def _pdf_example(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    *,
    viewer_enabled: bool,
) -> list[str]:
    """Open the reference page with the viewer property forced and the file stubbed.

    Returns the list that collects every request made for the file.
    """
    requested: list[str] = []

    def answer(route: Route) -> None:
        requested.append(route.request.url)
        route.fulfill(content_type="text/html", body=_FRAME_PAGE)

    page.add_init_script(_VIEWER_FORCED % str(viewer_enabled).lower())
    page.route(_PDF_ADDRESS, answer)
    _open_reference(page, live_server)
    return requested


def test_a_pdf_is_framed_when_the_browser_has_a_viewer(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    _pdf_example(page, live_server, viewer_enabled=True)
    example = page.locator('#file-preview-default [data-example="pdf"]')

    expect(example.locator("iframe")).to_have_attribute(
        "src", "/test-panel/files/sample.pdf"
    )
    expect(
        example.frame_locator("iframe").get_by_text("Stubbed viewer")
    ).to_be_visible()
    expect(example.get_by_text(_FAILURE_TEXT)).to_be_hidden()


def test_a_pdf_shows_the_notice_when_the_browser_has_no_viewer(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    _pdf_example(page, live_server, viewer_enabled=False)
    example = page.locator('#file-preview-default [data-example="pdf"]')

    expect(example.get_by_text(_FAILURE_TEXT)).to_be_visible()
    expect(example.locator("iframe")).to_be_hidden()
    expect(example.get_by_role("link", name="Open in new tab")).to_be_hidden()


def test_a_pdf_is_not_requested_when_the_browser_has_no_viewer(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    requested = _pdf_example(page, live_server, viewer_enabled=False)
    expect(
        page.locator('#file-preview-default [data-example="pdf"]').get_by_text(
            _FAILURE_TEXT
        )
    ).to_be_visible()

    page.wait_for_load_state("networkidle")

    assert requested == []


_DIALOG_ADDRESS = "**/test-panel/preview-dialog/"
_REGION_ADDRESS = "**/test-panel/preview-content/"
_SHORT_NAME = "Quote.pdf"
# Long enough to wrap the title onto two lines in a wide dialog, more when narrow.
_LONG_NAME = (
    "Signed quote for the annual maintenance and support agreement, including "
    "the revised payment schedule and the two additional sites requested after "
    "the meeting, final version for countersignature.pdf"
)
_DIALOG_SIZES = (
    (1366, 768),
    (1440, 900),
    (1280, 720),
    (1920, 1080),
    (768, 1024),
    (375, 812),
)


def _open_preview_dialog(page: Page, name: str, *, in_region: bool) -> None:
    """Load a PDF preview dialog for ``name`` into the shared dialog."""
    dialog_html = render_to_string(
        "test_file_preview_dialog.html",
        {
            "name": name,
            "region_url": "/test-panel/preview-content/" if in_region else "",
        },
    )
    preview_html = render_to_string("test_file_preview.html", {"name": name})
    page.unroute(_DIALOG_ADDRESS)
    page.unroute(_REGION_ADDRESS)
    page.route(
        _DIALOG_ADDRESS,
        lambda route: route.fulfill(content_type="text/html", body=dialog_html),
    )
    page.route(
        _REGION_ADDRESS,
        lambda route: route.fulfill(content_type="text/html", body=preview_html),
    )
    page.evaluate(
        "htmx.ajax('GET', '/test-panel/preview-dialog/',"
        " {target: '#app-modal-body', swap: 'innerHTML'})"
    )


@pytest.mark.parametrize("in_region", [False, True], ids=["body", "lazy-region"])
def test_a_pdf_frame_shrinks_to_keep_the_dialog_controls_in_view(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
    in_region: bool,
) -> None:
    """The frame's fixed height used to push "Open in new tab" below the fold."""
    _pdf_example(page, live_server, viewer_enabled=True)
    dialog = page.locator("#app-modal")
    body = dialog.locator("[data-modal-scroll]:visible")
    frame = dialog.locator("iframe")
    link = dialog.get_by_role("link", name="Open in new tab")

    for name in (_SHORT_NAME, _LONG_NAME):
        _open_preview_dialog(page, name, in_region=in_region)
        expect(frame).to_have_attribute("src", "/test-panel/files/sample.pdf")
        for width, height in _DIALOG_SIZES:
            case = f"{width}x{height}, {len(name)}-character name"
            page.set_viewport_size({"width": width, "height": height})
            for control in (
                link,
                dialog.get_by_role("button", name="Close", exact=True).last,
                dialog.get_by_role("link", name="Download"),
            ):
                expect(control, case).to_be_in_viewport(ratio=1)
            overflow = body.evaluate("el => el.scrollHeight - el.clientHeight")
            assert overflow <= 0, f"the body scrolls by {overflow}px at {case}"
            box = frame.bounding_box()
            assert box is not None, case
            assert box["height"] >= 192, f"{case}: {box}"
        dialog.get_by_role("button", name="Close", exact=True).last.click()
        expect(dialog).to_be_hidden()

    # Too short for a readable frame: it keeps its minimum and the body scrolls.
    page.set_viewport_size({"width": 1280, "height": 360})
    _open_preview_dialog(page, _SHORT_NAME, in_region=in_region)
    expect(frame).to_have_attribute("src", "/test-panel/files/sample.pdf")
    expect(frame).to_have_css("height", "192px")
    link.scroll_into_view_if_needed()
    expect(link).to_be_in_viewport(ratio=1)
    frame_box, link_box = frame.bounding_box(), link.bounding_box()
    assert frame_box is not None
    assert link_box is not None
    assert link_box["y"] >= frame_box["y"] + frame_box["height"]
