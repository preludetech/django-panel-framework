"""The status chip that page headers and badge columns draw."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class StatusBadge:
    """A status chip: a `panel-status-badge` tone and its label."""

    tone: str
    label: str
