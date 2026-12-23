"""Notices the host shows under the page title on every shell page."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import cast

from django.core.exceptions import ImproperlyConfigured
from django.http import HttpRequest
from django.utils.module_loading import import_string

from panel_framework.callouts import CALLOUT_TONES, callout_tone
from panel_framework.config import config

__all__ = ["MergedShellNotice", "ShellNotice", "resolve_shell_notices"]

SETTING_NAME = "PANEL_FRAMEWORK_SHELL_NOTICES"


@dataclass(frozen=True)
class ShellNotice:
    """One line under the page title: a callout tone (`info`, `warning`, `error` or `success`),
    its text, and optionally a link with its label.

    Notices with the same `problem` are about the same thing and show as one:
    `item` names what this notice is about, and `several` is the heading over
    the items, with `{count}` standing for how many there are. Setting `problem`
    without both, or a `several` without `{count}`, raises `ValueError`.
    """

    tone: str
    text: str
    link_label: str | None = None
    link_url: str | None = None
    problem: str = ""
    item: str = ""
    several: str = ""

    def __post_init__(self) -> None:
        if self.problem and not (self.item and self.several):
            raise ValueError(
                f"A shell notice with problem {self.problem!r} needs item and several."
            )
        if self.several and "{count}" not in self.several:
            raise ValueError(f"several = {self.several!r} has no {{count}}.")


@dataclass(frozen=True)
class MergedShellNotice:
    """Two or more notices about one problem: a heading over their items."""

    tone: str
    title: str
    items: tuple[str, ...]
    link_label: str | None = None
    link_url: str | None = None


def _severity(tone: str) -> int:
    """The place of `tone` in the order of tones, where 0 is the most severe."""
    return CALLOUT_TONES.index(callout_tone(tone))


def _merge(group: list[ShellNotice]) -> ShellNotice | MergedShellNotice:
    """`group`, the notices about one problem, as the one notice that shows.

    The most severe gives the tone and the heading, the first of them on a tie.
    """
    if len(group) == 1:
        return group[0]
    # One card holds one button, so different links would leave an item without its own.
    if len({(notice.link_label, notice.link_url) for notice in group}) > 1:
        raise ImproperlyConfigured(
            f"{SETTING_NAME}: the notices with problem {group[0].problem!r} have "
            "different links."
        )
    lead = min(group, key=lambda notice: _severity(notice.tone))
    return MergedShellNotice(
        tone=lead.tone,
        # Not str.format: another brace in the host's wording must not raise.
        title=lead.several.replace("{count}", str(len(group))),
        items=tuple(notice.item for notice in group),
        link_label=lead.link_label,
        link_url=lead.link_url,
    )


def _one_per_problem(
    notices: Sequence[ShellNotice],
) -> list[ShellNotice | MergedShellNotice]:
    """One notice per problem, most severe first.

    Notices of equal tone keep their order, and a merged notice stands where the
    first of its group stood. A notice without a problem never merges.
    """
    groups: dict[str | int, list[ShellNotice]] = {}
    for position, notice in enumerate(notices):
        groups.setdefault(notice.problem or position, []).append(notice)
    return sorted(map(_merge, groups.values()), key=lambda shown: _severity(shown.tone))


def resolve_shell_notices(
    request: HttpRequest,
) -> list[ShellNotice | MergedShellNotice]:
    """The notices for `request`, or none when the setting is unset.

    Notices about one problem merge into one, and the most severe come first.
    Notices about one problem with different links raise `ImproperlyConfigured`.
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
    return _one_per_problem(notices)
