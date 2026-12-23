"""Shell-notice callables the tests name in PANEL_FRAMEWORK_SHELL_NOTICES."""

from __future__ import annotations

from collections.abc import Sequence

from django.http import HttpRequest
from django.urls import reverse

from panel_framework.shell_notices import ShellNotice

NOT_CALLABLE = "not a callable"

#: What `supplied_notices` returns. A test replaces it.
SUPPLIED: Sequence[ShellNotice] = ()

MAILBOXES = (
    "amina@example.com",
    "pieter@example.com",
    "<sales>@example.com",
    "support@example.com",
    "thandi@example.com",
)


def supplied_notices(request: HttpRequest) -> Sequence[ShellNotice]:
    return SUPPLIED


def two_problem_notices(request: HttpRequest) -> Sequence[ShellNotice]:
    """Two failed imports, then five stopped mailboxes: the less severe comes first."""
    imports = [
        ShellNotice(
            "warning",
            f"{name} has failed.",
            problem="imports",
            item=name,
            several="{count} imports have failed",
        )
        for name in ("leads.csv", "members.csv")
    ]
    mailboxes = [
        ShellNotice(
            "error",
            f"{address} has stopped syncing.",
            "Reconnect",
            reverse("panel_framework_test:tabbed", kwargs={"path_string": "tabbed"}),
            problem="mailboxes",
            item=address,
            several="{count} mailboxes have stopped syncing",
        )
        for address in MAILBOXES
    ]
    return [*imports, *mailboxes]


def reconnect_notice(request: HttpRequest) -> Sequence[ShellNotice]:
    return [
        ShellNotice(
            "error",
            "Mailbox needs reconnecting.",
            "Reconnect",
            "/test-panel/tabbed/tabbed",
        )
    ]


def plain_notice(request: HttpRequest) -> Sequence[ShellNotice]:
    return [ShellNotice("info", "Maintenance tonight.")]
