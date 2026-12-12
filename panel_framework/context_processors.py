"""Context processors a host lists in its template backend."""

from __future__ import annotations

from django.http import HttpRequest

from panel_framework.config import config

__all__ = ["shell_parent"]


def shell_parent(request: HttpRequest) -> dict[str, str]:
    """`{% extends %}` in shell/base.html reads the parent from the context,
    and only a context processor reaches every page that extends the shell,
    including host pages that never pass through panel_framework_view."""
    return {"panel_framework_shell_parent": config.PANEL_FRAMEWORK_SHELL_PARENT}
