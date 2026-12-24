"""Browser flow for the file preview on the component reference page."""

from __future__ import annotations

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Page, Route, expect

from django.contrib.sites.models import Site
from django.template.loader import render_to_string

from tests.playwright.helpers import sign_in_as_staff

pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]


_PDF_ADDRESS = "**/test-panel/files/sample.pdf"
_FRAME_PAGE = "<!doctype html><title>PDF viewer</title><p>Stubbed viewer</p>"
_VIEWER_FORCED = (
    "Object.defineProperty(navigator, 'pdfViewerEnabled', "
    "{get: () => %s, configurable: true});"
)


def _open_reference(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    *,
    viewer_enabled: bool,
) -> list[str]:
    """Open the reference page with the viewer property forced and the PDF stubbed.

    Returns the list that collects every request made for the PDF.
    """
    requested: list[str] = []

    def answer(route: Route) -> None:
        requested.append(route.request.url)
        route.fulfill(content_type="text/html", body=_FRAME_PAGE)

    page.add_init_script(_VIEWER_FORCED % str(viewer_enabled).lower())
    page.route(_PDF_ADDRESS, answer)
    sign_in_as_staff(page, live_server)
    page.goto(f"{live_server.url}/test-panel/components/")
    return requested


def test_images_and_a_pdf_are_shown_in_place_or_say_they_cannot_be(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    _open_reference(page, live_server, viewer_enabled=True)

    loads = page.locator('#file-preview-default [data-example="loads"]')
    expect(loads.get_by_role("img", name="Blue rectangle")).to_be_visible()
    expect(loads.get_by_test_id("preview-failed")).to_be_hidden()
    expect(loads.get_by_role("link", name="Open in new tab")).to_be_visible()

    broken = page.locator('#file-preview-default [data-example="broken"]')
    expect(broken.get_by_test_id("preview-failed")).to_be_visible()
    expect(broken.get_by_role("img", name="Missing picture")).to_be_hidden()
    expect(broken.get_by_role("link", name="Open in new tab")).to_be_hidden()

    pdf = page.locator('#file-preview-default [data-example="pdf"]')
    expect(pdf.locator("iframe")).to_have_attribute(
        "src", "/test-panel/files/sample.pdf"
    )
    expect(pdf.frame_locator("iframe").get_by_text("Stubbed viewer")).to_be_visible()
    expect(pdf.get_by_test_id("preview-failed")).to_be_hidden()


def test_without_a_viewer_a_pdf_shows_the_notice_and_is_not_requested(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    requested = _open_reference(page, live_server, viewer_enabled=False)
    example = page.locator('#file-preview-default [data-example="pdf"]')

    expect(example.get_by_test_id("preview-failed")).to_be_visible()
    expect(example.locator("iframe")).to_be_hidden()
    expect(example.get_by_role("link", name="Open in new tab")).to_be_hidden()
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


def test_a_pdf_frame_shrinks_to_keep_the_dialog_controls_in_view(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    """The frame's fixed height used to push "Open in new tab" below the fold.

    The preview sits either straight in the dialog's body or in a lazy region.
    """
    _open_reference(page, live_server, viewer_enabled=True)
    dialog = page.locator("#app-modal")
    body = dialog.locator("[data-modal-scroll]:visible")
    frame = dialog.locator("iframe")
    link = dialog.get_by_role("link", name="Open in new tab")

    for in_region in (False, True):
        for name in (_SHORT_NAME, _LONG_NAME):
            page.set_viewport_size({"width": 1366, "height": 768})
            _open_preview_dialog(page, name, in_region=in_region)
            expect(frame).to_have_attribute("src", "/test-panel/files/sample.pdf")
            for width, height in _DIALOG_SIZES:
                case = (
                    f"{width}x{height}, {len(name)}-character name, "
                    f"lazy region {in_region}"
                )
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
        dialog.get_by_role("button", name="Close", exact=True).last.click()
        expect(dialog).to_be_hidden()
