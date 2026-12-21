"""The shell notices a host supplies: banners above the page title."""

from __future__ import annotations

import pytest
from pytest_django.fixtures import SettingsWrapper

from django.core.exceptions import ImproperlyConfigured

from panel_framework.shell_notices import ShellNotice, resolve_shell_notices
from tests.view_helpers import fetch, make_request

RECONNECT = "tests.shell_notice_providers.reconnect_notice"
PLAIN = "tests.shell_notice_providers.plain_notice"
PATH = "stubs"

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("mock_site_context")]
OOB_WRAPPER = 'hx-swap-oob="true"'


def _html(**kwargs: object) -> str:
    return str(fetch(PATH, **kwargs).content, "utf-8")


def test_unset_setting_renders_no_notice() -> None:
    assert "Mailbox needs reconnecting." not in _html()


def test_full_page_shows_the_notice_with_its_link(settings: SettingsWrapper) -> None:
    settings.PANEL_FRAMEWORK_SHELL_NOTICES = RECONNECT
    html = _html()
    assert 'id="shell-notices" role="status"' in html
    assert "Mailbox needs reconnecting." in html
    assert 'href="/test-panel/tabbed/tabbed"' in html


def test_notice_sits_above_the_page_title(settings: SettingsWrapper) -> None:
    settings.PANEL_FRAMEWORK_SHELL_NOTICES = RECONNECT
    html = _html()
    assert html.index('id="shell-notices"') < html.index('id="page-title"')


def test_navigation_response_swaps_the_notice_out_of_band(
    settings: SettingsWrapper,
) -> None:
    settings.PANEL_FRAMEWORK_SHELL_NOTICES = RECONNECT
    html = _html(htmx=True, hx_target="main-content")
    assert OOB_WRAPPER in html
    assert "Mailbox needs reconnecting." in html


def test_navigation_response_clears_the_notice_when_none_apply() -> None:
    html = _html(htmx=True, hx_target="main-content")
    assert OOB_WRAPPER in html


def test_notice_without_a_link_renders_text_only(settings: SettingsWrapper) -> None:
    settings.PANEL_FRAMEWORK_SHELL_NOTICES = PLAIN
    html = _html()
    assert "Maintenance tonight." in html
    assert "Reconnect" not in html


def test_resolves_the_callable_to_notices(settings: SettingsWrapper) -> None:
    settings.PANEL_FRAMEWORK_SHELL_NOTICES = PLAIN
    assert resolve_shell_notices(make_request(PATH)) == [
        ShellNotice("info", "Maintenance tonight.")
    ]


@pytest.mark.parametrize(
    "path",
    [
        "tests.shell_notice_providers.missing",
        "tests.shell_notice_providers.NOT_CALLABLE",
    ],
)
def test_bad_path_raises_improperly_configured(
    settings: SettingsWrapper, path: str
) -> None:
    settings.PANEL_FRAMEWORK_SHELL_NOTICES = path
    with pytest.raises(ImproperlyConfigured):
        resolve_shell_notices(make_request(PATH))


def test_error_notice_is_announced_as_status_not_alert(
    settings: SettingsWrapper,
) -> None:
    """An error banner used to carry role="alert" inside the status wrapper."""
    settings.PANEL_FRAMEWORK_SHELL_NOTICES = RECONNECT
    html = _html()
    banner = html[html.index('id="shell-notices"') : html.index('id="page-title"')]
    assert 'role="alert"' not in banner
    assert banner.count('role="status"') == 2


def test_notice_link_button_is_small(settings: SettingsWrapper) -> None:
    """The banner's link button used to render full size (size="sm" is unknown)."""
    settings.PANEL_FRAMEWORK_SHELL_NOTICES = RECONNECT
    html = _html()
    banner = html[html.index('id="shell-notices"') : html.index('id="page-title"')]
    assert "panel-btn-sm" in banner


def test_notice_wrapper_shares_the_page_content_inset(
    settings: SettingsWrapper,
) -> None:
    """The banner wrapper used to have no horizontal inset, so it ran wider than the title."""
    settings.PANEL_FRAMEWORK_SHELL_NOTICES = RECONNECT
    html = _html()
    assert 'id="shell-notices" role="status" class="px-4 sm:px-6 lg:px-8"' in html
