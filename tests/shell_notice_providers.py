"""Shell-notice callables the tests name in PANEL_FRAMEWORK_SHELL_NOTICES."""

from __future__ import annotations

from collections.abc import Sequence

from django.http import HttpRequest

from panel_framework.shell_notices import ShellNotice

NOT_CALLABLE = "not a callable"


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
