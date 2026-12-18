"""Viewport sizes and layout assertions shared by panel_framework's Playwright tests."""

from __future__ import annotations

import pytest_django.live_server_helper
from playwright.sync_api import Page, ViewportSize

from django.conf import settings
from django.test import Client

from tests.helpers import make_staff_user

# Phone, tablet and desktop widths a flow's layout checks run at.
QA_VIEWPORTS: tuple[ViewportSize, ...] = (
    {"width": 375, "height": 812},
    {"width": 768, "height": 1024},
    {"width": 1920, "height": 1080},
)

# Widths an editor layout is checked at: phone, tablet, a laptop where the
# shell's sidebar leaves room for two areas but not three, and a wide desktop.
LAYOUT_VIEWPORTS: tuple[ViewportSize, ...] = (
    {"width": 375, "height": 812},
    {"width": 768, "height": 1024},
    {"width": 1440, "height": 900},
    {"width": 1920, "height": 1080},
)


def sign_in_as_staff(
    page: Page, live_server: pytest_django.live_server_helper.LiveServer
) -> None:
    """Sign a staff user in server-side and add the session cookie to this
    page's browser context only. The isolated test URLconf carries no login page."""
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


def assert_no_horizontal_overflow(page: Page) -> None:
    """The document is no wider than its viewport, once layout has settled."""
    page.wait_for_function("document.documentElement.scrollWidth <= window.innerWidth")


def resize_viewport(page: Page, viewport: ViewportSize) -> None:
    """Resize the page and wait for the shell to apply the new breakpoint.

    The shell docks or undocks its navigation panel from a media-query
    change event that fires after the resize returns, and docking moves the
    content sideways. Measuring before that handler runs reads the old layout
    for some elements and the new one for others.
    """
    page.set_viewport_size(viewport)
    page.wait_for_function(
        """() => {
            const nav = document.querySelector("dialog[data-shell-navigation]");
            if (!nav || !window.Alpine) return true;
            const desktop = window.matchMedia("(min-width: 1024px)").matches;
            return Alpine.$data(nav).isMobile === !desktop;
        }"""
    )
