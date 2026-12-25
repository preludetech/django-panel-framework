"""The warning a host sees when it uses something the framework will remove."""

from __future__ import annotations


class PanelFrameworkDeprecationWarning(DeprecationWarning):
    """A part of the framework a host still uses is going to be removed."""
