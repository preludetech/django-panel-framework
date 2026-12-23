"""The shell notices a host supplies: callouts under the page title."""

from __future__ import annotations

from collections.abc import Callable

import lxml.html
import pytest
from pytest_django.fixtures import SettingsWrapper

from django.core.exceptions import ImproperlyConfigured
from django.urls import reverse

from panel_framework.shell_notices import (
    MergedShellNotice,
    ShellNotice,
    resolve_shell_notices,
)
from tests import shell_notice_providers
from tests.view_helpers import fetch, make_request

RECONNECT = "tests.shell_notice_providers.reconnect_notice"
PLAIN = "tests.shell_notice_providers.plain_notice"
SUPPLIED = "tests.shell_notice_providers.supplied_notices"
TWO_PROBLEMS = "tests.shell_notice_providers.two_problem_notices"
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


def _mailbox(
    item: str,
    tone: str = "warning",
    several: str = "{count} mailboxes have stopped syncing",
    link_label: str = "Reconnect",
    link_url: str = "/mailboxes",
) -> ShellNotice:
    return ShellNotice(
        tone,
        f"{item} has stopped syncing.",
        link_label,
        link_url,
        problem="mailboxes",
        item=item,
        several=several,
    )


def _import(item: str, tone: str = "warning") -> ShellNotice:
    return ShellNotice(
        tone,
        f"{item} has failed.",
        problem="imports",
        item=item,
        several="{count} imports have failed",
    )


Resolve = Callable[..., list[ShellNotice | MergedShellNotice]]


@pytest.fixture
def resolve(settings: SettingsWrapper, monkeypatch: pytest.MonkeyPatch) -> Resolve:
    """What the shell shows when the host supplies the given notices."""
    settings.PANEL_FRAMEWORK_SHELL_NOTICES = SUPPLIED

    def resolve_supplied(
        *notices: ShellNotice,
    ) -> list[ShellNotice | MergedShellNotice]:
        monkeypatch.setattr(shell_notice_providers, "SUPPLIED", notices)
        return resolve_shell_notices(make_request(PATH))

    return resolve_supplied


def test_the_only_notice_about_a_problem_stays_as_the_host_wrote_it(
    resolve: Resolve,
) -> None:
    assert resolve(_mailbox("a@example.com")) == [_mailbox("a@example.com")]


def test_a_notice_without_a_problem_comes_back_unchanged(resolve: Resolve) -> None:
    notice = ShellNotice("info", "Maintenance tonight.")
    assert resolve(notice, notice) == [notice, notice]


def test_notices_about_one_problem_merge_into_one(resolve: Resolve) -> None:
    shown = resolve(_mailbox("b@example.com"), _mailbox("a@example.com"))
    assert shown == [
        MergedShellNotice(
            "warning",
            "2 mailboxes have stopped syncing",
            ("b@example.com", "a@example.com"),
            "Reconnect",
            "/mailboxes",
        )
    ]


def test_each_problem_merges_on_its_own(resolve: Resolve) -> None:
    shown = resolve(
        _mailbox("a@example.com"),
        _import("leads.csv"),
        _mailbox("b@example.com"),
        _import("members.csv"),
    )
    assert [notice.items for notice in shown] == [
        ("a@example.com", "b@example.com"),
        ("leads.csv", "members.csv"),
    ]


def test_other_braces_in_the_merged_heading_are_kept(resolve: Resolve) -> None:
    several = "{count} mailboxes in {team} have stopped"
    [shown] = resolve(
        _mailbox("a@example.com", several=several),
        _mailbox("b@example.com", several=several),
    )
    assert shown.title == "2 mailboxes in {team} have stopped"


@pytest.mark.parametrize(
    ("first", "second", "tone", "title"),
    [
        ("warning", "error", "error", "2 second"),
        ("error", "warning", "error", "2 first"),
        ("error", "error", "error", "2 first"),
    ],
    ids=["later-more-severe", "earlier-more-severe", "tie"],
)
def test_the_most_severe_notice_gives_the_tone_and_heading(
    resolve: Resolve, first: str, second: str, tone: str, title: str
) -> None:
    [shown] = resolve(
        _mailbox("a@example.com", first, several="{count} first"),
        _mailbox("b@example.com", second, several="{count} second"),
    )
    assert (shown.tone, shown.title) == (tone, title)


def test_notices_are_ordered_most_severe_first(resolve: Resolve) -> None:
    """A tone that is not a callout tone counts as info."""
    shown = resolve(
        ShellNotice("success", "success"),
        ShellNotice("nonsense", "unknown"),
        ShellNotice("warning", "warning"),
        ShellNotice("info", "info"),
        ShellNotice("error", "error"),
    )
    assert [notice.text for notice in shown] == [
        "error",
        "warning",
        "unknown",
        "info",
        "success",
    ]


def test_notices_of_equal_tone_keep_the_host_order(resolve: Resolve) -> None:
    shown = resolve(
        ShellNotice("info", "first"),
        ShellNotice("error", "urgent"),
        ShellNotice("info", "second"),
    )
    assert [notice.text for notice in shown] == ["urgent", "first", "second"]


def test_a_merged_notice_takes_the_position_of_its_first_notice(
    resolve: Resolve,
) -> None:
    shown = resolve(
        _mailbox("a@example.com"),
        ShellNotice("warning", "Your plan ends soon."),
        _mailbox("b@example.com"),
    )
    assert [type(notice) for notice in shown] == [MergedShellNotice, ShellNotice]


@pytest.mark.parametrize(
    ("item", "several"),
    [("", "{count} failed"), ("a@example.com", "")],
    ids=["no-item", "no-several"],
)
def test_a_problem_without_its_merged_words_is_refused(item: str, several: str) -> None:
    with pytest.raises(ValueError, match="item"):
        ShellNotice("error", "Failed.", problem="p", item=item, several=several)


def test_a_problem_with_an_item_and_several_is_accepted() -> None:
    notice = ShellNotice(
        "error", "Failed.", problem="p", item="a", several="{count} failed"
    )
    assert notice.problem == "p"


def test_a_several_without_a_count_is_refused() -> None:
    with pytest.raises(ValueError, match="count"):
        ShellNotice("error", "Failed.", several="Some failed")


def test_a_several_with_a_count_is_accepted() -> None:
    notice = ShellNotice("error", "Failed.", several="{count} failed")
    assert notice.several == "{count} failed"


@pytest.mark.parametrize(
    "other_link",
    [{"link_label": "Retry"}, {"link_url": "/elsewhere"}],
    ids=["label", "url"],
)
def test_one_problem_with_different_links_raises_improperly_configured(
    resolve: Resolve, other_link: dict[str, str]
) -> None:
    with pytest.raises(ImproperlyConfigured, match="mailboxes"):
        resolve(_mailbox("a@example.com"), _mailbox("b@example.com", **other_link))


def _merged_card(settings: SettingsWrapper) -> lxml.html.HtmlElement:
    """The card for the five mailboxes, the more severe of the two problems."""
    settings.PANEL_FRAMEWORK_SHELL_NOTICES = TWO_PROBLEMS
    [notices] = _notices()
    mailboxes, _imports = notices.xpath(".//*[@data-panel-box]")
    return mailboxes


def test_a_merged_notice_renders_its_count_as_the_heading(
    settings: SettingsWrapper,
) -> None:
    card = _merged_card(settings)
    assert card.xpath("string(.//strong)") == "5 mailboxes have stopped syncing"


def test_a_merged_notice_renders_its_items_as_an_escaped_list(
    settings: SettingsWrapper,
) -> None:
    card = _merged_card(settings)
    assert [item.text_content() for item in card.xpath(".//ul/li")] == list(
        shell_notice_providers.MAILBOXES
    )


def test_a_merged_notice_renders_one_link(settings: SettingsWrapper) -> None:
    card = _merged_card(settings)
    assert card.xpath(".//a/@href") == [
        reverse("panel_framework_test:tabbed", kwargs={"path_string": "tabbed"})
    ]
