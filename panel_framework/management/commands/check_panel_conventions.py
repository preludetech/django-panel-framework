"""List where the project breaks the conventions for row and header actions.

It reads code and templates, changes nothing and always exits 0.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from panel_framework import conventions
from panel_framework.conventions import Problem


def _shown_path(path: Path) -> str:
    """Relative to BASE_DIR where the file is under it."""
    base_dir = getattr(settings, "BASE_DIR", None)
    if base_dir is not None:
        base = Path(base_dir).resolve()
        if path.is_relative_to(base):
            return path.relative_to(base).as_posix()
    return path.as_posix()


def report_lines(problems: Iterable[Problem]) -> list[str]:
    """The lines the command prints for these problems."""
    ordered = sorted(problems)
    if not ordered:
        return ["No problems found."]
    count = len(ordered)
    return [
        *(
            f"{_shown_path(problem.path)}:{problem.line}: {problem.message}"
            for problem in ordered
        ),
        "These are read from code, so one can be wrong where actions depend "
        "on conditions.",
        f"{count} {'problem' if count == 1 else 'problems'} found.",
    ]


class Command(BaseCommand):
    help = "List where the project breaks the conventions for row and header actions."

    def handle(self, *args: str, **options: object) -> None:
        for line in report_lines(conventions.find_problems()):
            self.stdout.write(line)
