"""The shell notices a host supplies: callouts under the page title."""

from __future__ import annotations

import lxml.html
import pytest
from pytest_django.fixtures import SettingsWrapper

from django.core.exceptions import ImproperlyConfigured

from panel_framework.shell_notices import ShellNotice, resolve_shell_notices
from tests.view_helpers import fetch, make_request

RECONNECT = "tests.shell_notice_providers.reconnect_notice"
PLAIN = "tests.shell_notice_providers.plain_notice"
PATH = "stubs"

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("mock_site_context")]
NOTICES = '//*[@id="main-content"]//*[@id="shell-notices"]'


def _html(**kwargs: object) -> str:
    return str(fetch(PATH, **kwargs).content, "utf-8")


def _notices(**kwargs: object) -> list[lxml.html.HtmlElement]:
    return lxml.html.fromstring(_html(**kwargs)).xpath(NOTICES)


def test_unset_setting_renders_no_notice() -> None:
    assert _notices() == []


@pytest.mark.parametrize(
    "request_kwargs",
    [{}, {"htmx": True, "hx_target": "main-content"}],
    ids=["full-page", "navigation"],
)
def test_the_notice_shows_once_in_the_page_content(
    settings: SettingsWrapper, request_kwargs: dict[str, object]
) -> None:
    settings.PANEL_FRAMEWORK_SHELL_NOTICES = RECONNECT
    [notices] = _notices(**request_kwargs)
    assert notices.xpath("string(.//p)").strip() == "Mailbox needs reconnecting."
    assert notices.xpath(".//a/@href") == ["/test-panel/tabbed/tabbed"]


def test_the_notice_sits_under_the_page_heading(settings: SettingsWrapper) -> None:
    settings.PANEL_FRAMEWORK_SHELL_NOTICES = RECONNECT
    [notices] = _notices()
    assert notices.xpath("preceding::h1")
    assert "panel-canvas" in notices.getparent().get("class").split()


def test_notice_without_a_link_renders_text_only(settings: SettingsWrapper) -> None:
    settings.PANEL_FRAMEWORK_SHELL_NOTICES = PLAIN
    [notices] = _notices()
    assert notices.text_content().strip() == "Maintenance tonight."
    assert notices.xpath(".//a") == []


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
    """An error callout is an alert by default, which would interrupt on every navigation."""
    settings.PANEL_FRAMEWORK_SHELL_NOTICES = RECONNECT
    [notices] = _notices()
    assert notices.xpath(".//@role") == ["status"]


def test_notice_link_button_is_small(settings: SettingsWrapper) -> None:
    settings.PANEL_FRAMEWORK_SHELL_NOTICES = RECONNECT
    [notices] = _notices()
    assert "panel-btn-sm" in notices.xpath("string(.//a/@class)").split()
