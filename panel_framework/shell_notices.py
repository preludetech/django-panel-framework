"""Notices the host shows under the page title on every shell page."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import cast

from django.core.exceptions import ImproperlyConfigured
from django.http import HttpRequest
from django.utils.module_loading import import_string

from panel_framework.config import config

__all__ = ["ShellNotice", "resolve_shell_notices"]

SETTING_NAME = "PANEL_FRAMEWORK_SHELL_NOTICES"


@dataclass(frozen=True)
class ShellNotice:
    """One line under the page title: a callout tone (`info`, `warning`, `error` or `success`),
    its text, and optionally a link with its label."""

    tone: str
    text: str
    link_label: str | None = None
    link_url: str | None = None


def resolve_shell_notices(request: HttpRequest) -> list[ShellNotice]:
    """The notices for `request`, or none when the setting is unset.

    The callable is imported on each call, so a changed setting takes effect.
    A path that cannot be imported or is not callable raises `ImproperlyConfigured`.
    """
    path = config.PANEL_FRAMEWORK_SHELL_NOTICES
    if path is None:
        return []
    if not isinstance(path, str):
        raise ImproperlyConfigured(f"{SETTING_NAME} = {path!r} is not a dotted path.")
    try:
        provider = import_string(path)
    except ImportError as error:
        raise ImproperlyConfigured(
            f"{SETTING_NAME} = {path!r} cannot be imported."
        ) from error
    if not callable(provider):
        raise ImproperlyConfigured(f"{SETTING_NAME} = {path!r} is not callable.")
    notices = cast(Callable[[HttpRequest], Sequence[ShellNotice]], provider)(request)
    return list(notices)
