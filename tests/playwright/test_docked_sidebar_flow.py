"""Browser flow for the docked navigation sidebar on a long page."""

from __future__ import annotations

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Page, expect

from django.contrib.sites.models import Site

from tests.helpers import make_stub

pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]

_LIST_PATH = "/test-panel/framework/stubs/"
_FOOTER_HEIGHT = 200


def test_the_docked_sidebar_stays_below_its_top_at_the_page_bottom(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
) -> None:
    """Scrolled to the bottom of a long page with a footer, the sticky sidebar
    used to be pushed up by the footer's height, under the site header. It now
    keeps its top and gets shorter, ending where the footer starts."""
    make_stub(name="row-00")
    page.set_viewport_size({"width": 1280, "height": 800})
    page.goto(live_server.url + _LIST_PATH)
    sidebar = page.locator("dialog[data-shell-navigation]")
    expect(sidebar).to_be_visible()
    page.evaluate(
        "height => {"
        " const spacer = document.createElement('div');"
        " spacer.style.height = '3000px';"
        " document.getElementById('interface-main').append(spacer);"
        " const footer = document.createElement('footer');"
        " footer.id = 'site-footer';"
        " footer.style.height = height + 'px';"
        " document.body.append(footer);"
        "}",
        _FOOTER_HEIGHT,
    )

    page.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
    page.evaluate("() => new Promise(requestAnimationFrame)")

    sidebar_top = sidebar.evaluate(
        "el => parseFloat(getComputedStyle(el).getPropertyValue('--sidebar-top')) || 0"
    )
    box = sidebar.bounding_box()
    footer_box = page.locator("#site-footer").bounding_box()
    assert box is not None
    assert footer_box is not None
    assert box["y"] >= sidebar_top - 0.5, "the sidebar slid above its sticky top"
    assert box["y"] + box["height"] <= footer_box["y"] + 0.5, (
        "the sidebar overlaps the footer"
    )


def test_the_docked_sidebar_fills_its_row_after_the_content_grows(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
) -> None:
    """Content that loaded after the page grew the grid without a scroll, so
    the sidebar kept the height it had worked out from the shorter grid and
    ended short of its row, scrolling its own body."""
    make_stub(name="row-00")
    page.set_viewport_size({"width": 1280, "height": 800})
    page.goto(live_server.url + _LIST_PATH)
    sidebar = page.locator("dialog[data-shell-navigation]")
    expect(sidebar).to_be_visible()

    page.evaluate(
        "() => {"
        " const block = document.createElement('div');"
        " block.style.height = '100px';"
        " document.getElementById('interface-main').append(block);"
        "}"
    )
    page.evaluate("() => new Promise(requestAnimationFrame)")

    grid_bottom = sidebar.evaluate(
        "el => el.parentElement.getBoundingClientRect().bottom"
    )
    box = sidebar.bounding_box()
    assert box is not None
    assert grid_bottom < 800, "the page must stay shorter than the viewport"
    assert box["y"] + box["height"] == pytest.approx(grid_bottom, abs=0.5)
    # A page that fits needs no gap: one worked out while its content was
    # still loading left the sidebar short of its row for a frame.
    assert (
        sidebar.evaluate(
            "el => getComputedStyle(el).getPropertyValue('--sidebar-bottom-gap')"
        )
        == "0px"
    )
