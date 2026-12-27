"""Browser flow for creating a scope from the switcher.

The isolated test URLconf has no login page, so a `Client` signs in
server-side and its session cookie is handed to the browser.
"""

from __future__ import annotations

import re
from typing import cast

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Page, ViewportSize, expect

from django.conf import settings
from django.contrib.auth.base_user import AbstractBaseUser
from django.contrib.sites.models import Site
from django.test import Client

from tests.helpers import add_member, make_staff_user, make_workspace
from tests.playwright.assertions import assert_canvas_holds_only_boxes
from tests.playwright.helpers import (
    QA_VIEWPORTS,
    assert_no_horizontal_overflow,
    resize_viewport,
)
from tests.stub_panels import ScopeCreationGate

pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]

_START_PATH = "/test-panel/workspaces/acme/stubs/"
# The navigation sheet docks from Tailwind's `lg` breakpoint; below it the
# switcher sits inside a sheet that closes when a tap in it sends a request.
_DOCKED_MIN_WIDTH = 1024


def _sign_in(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    user: AbstractBaseUser,
) -> None:
    client = Client()
    client.force_login(user)
    page.context.add_cookies(
        [
            {
                "name": settings.SESSION_COOKIE_NAME,
                "value": client.cookies[settings.SESSION_COOKIE_NAME].value,
                "url": live_server.url,
            }
        ]
    )


def _open_switcher(page: Page, viewport: ViewportSize) -> None:
    """Open the navigation sheet when the viewport has one, then the switcher."""
    if viewport["width"] < _DOCKED_MIN_WIDTH:
        page.get_by_role("button", name="Open navigation panel").click()
    page.get_by_role("button", name="Switch workspace").click()


@pytest.mark.parametrize(
    "viewport",
    QA_VIEWPORTS,
    ids=[f"{viewport['width']}px" for viewport in QA_VIEWPORTS],
)
def test_scope_switcher_create_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
    monkeypatch: pytest.MonkeyPatch,
    viewport: ViewportSize,
) -> None:
    """Open the create dialog from the switcher, cancel, create, then walk the menu.

    Proves focus returns to the switcher trigger after Escape (where the
    navigation sheet is closed by then, focus returns to the control that opens it),
    that a save lands in the new workspace's first section with the switcher
    naming it, and that the arrow keys reach the create item after the last
    option.
    """
    user = cast(AbstractBaseUser, make_staff_user())
    add_member(make_workspace("Acme"), user)
    monkeypatch.setattr(ScopeCreationGate, "allowed", True)
    monkeypatch.setattr(ScopeCreationGate, "creator", user)
    _sign_in(page, live_server, user)
    modal = page.locator("#app-modal")

    page.goto(f"{live_server.url}{_START_PATH}")
    resize_viewport(page, viewport)
    expect(page.locator("#scope-switcher")).to_have_count(1)

    # The create item is the last of the menu's items and opens the dialog.
    _open_switcher(page, viewport)
    page.get_by_role("menuitem", name="Create workspace").click()
    name_field = modal.get_by_label("Name")
    expect(name_field).to_be_visible()
    expect(page.locator("#app-modal-body")).not_to_have_class(
        re.compile(r"htmx-settling")
    )

    # Escape closes the dialog and focus goes back to where the user was.
    page.keyboard.press("Escape")
    expect(modal).to_be_hidden()
    if viewport["width"] >= _DOCKED_MIN_WIDTH:
        expect(page.get_by_role("button", name="Switch workspace")).to_be_focused()
    else:
        expect(page.locator("dialog[data-shell-navigation]")).to_be_hidden()
        expect(page.get_by_role("button", name="Open navigation panel")).to_be_focused()

    # Reopening inside the menu's 75ms leave transition leaves it hidden; a
    # person cannot open, cancel and reopen that fast.
    expect(page.locator("#scope-switcher [role='menu']")).to_be_hidden()

    # A save lands in the new workspace, and the switcher names it.
    _open_switcher(page, viewport)
    page.get_by_role("menuitem", name="Create workspace").click()
    name_field = modal.get_by_label("Name")
    expect(name_field).to_be_visible()
    expect(page.locator("#app-modal-body")).not_to_have_class(
        re.compile(r"htmx-settling")
    )
    name_field.fill("Beta Co")
    modal.get_by_role("button", name="Create", exact=True).click()
    expect(modal).to_be_hidden()
    expect(page).to_have_url(re.compile(r"/test-panel/workspaces/beta-co/stubs$"))
    expect(page.locator("#scope-switcher [title]")).to_have_text("Beta Co")
    assert_no_horizontal_overflow(page)

    # Arrow keys walk the options, then reach the create item.
    if viewport["width"] < _DOCKED_MIN_WIDTH:
        page.get_by_role("button", name="Open navigation panel").click()
    trigger = page.get_by_role("button", name="Switch workspace")
    trigger.focus()
    page.keyboard.press("ArrowDown")
    expect(page.get_by_role("menuitemradio", name="Beta Co")).to_be_focused()
    page.keyboard.press("ArrowDown")
    expect(page.get_by_role("menuitem", name="Create workspace")).to_be_focused()

    # In the sheet the menu is part of what scrolls, so a scroll leaves it open.
    if viewport["width"] < _DOCKED_MIN_WIDTH:
        moved = trigger.evaluate(
            """button => {
                const box = button.closest('.side-panel-body');
                box.style.maxHeight = '80px';
                const before = box.scrollTop;
                box.scrollTop = before > 0 ? 0 : 40;
                const moved = box.scrollTop !== before;
                return new Promise(done => requestAnimationFrame(
                    () => requestAnimationFrame(() => done(moved))
                ));
            }"""
        )
        assert moved, "the sheet had nothing to scroll"
        expect(trigger, "a scroll of the sheet closed the menu").to_have_attribute(
            "aria-expanded", "true"
        )


@pytest.mark.parametrize(
    "viewport",
    QA_VIEWPORTS,
    ids=[f"{viewport['width']}px" for viewport in QA_VIEWPORTS],
)
def test_create_only_landing_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
    monkeypatch: pytest.MonkeyPatch,
    viewport: ViewportSize,
) -> None:
    """A user with no workspace creates one from the interface root.

    Proves the landing holds only boxes and does not overflow, that it draws
    no switcher, and that a save loads the whole page inside the new
    workspace with the switcher naming it.
    """
    user = cast(AbstractBaseUser, make_staff_user())
    monkeypatch.setattr(ScopeCreationGate, "allowed", True)
    monkeypatch.setattr(ScopeCreationGate, "creator", user)
    _sign_in(page, live_server, user)
    modal = page.locator("#app-modal")

    page.goto(f"{live_server.url}/test-panel/workspaces/")
    resize_viewport(page, viewport)
    expect(page.get_by_test_id("scope-empty")).to_be_visible()
    expect(page.locator("#scope-switcher")).to_have_count(0)
    assert_canvas_holds_only_boxes(page)
    assert_no_horizontal_overflow(page)

    page.get_by_role("link", name="Create workspace").click()
    name_field = modal.get_by_label("Name")
    expect(name_field).to_be_visible()
    expect(page.locator("#app-modal-body")).not_to_have_class(
        re.compile(r"htmx-settling")
    )
    name_field.fill("First Co")
    modal.get_by_role("button", name="Create", exact=True).click()

    expect(page).to_have_url(re.compile(r"/test-panel/workspaces/first-co/stubs$"))
    expect(page.locator("#scope-switcher [title]")).to_have_text("First Co")
    assert_no_horizontal_overflow(page)
