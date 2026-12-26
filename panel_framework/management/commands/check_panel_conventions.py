"""List where the project breaks the conventions for row and header actions.

It reads code and templates, changes nothing and always exits 0.
"""

from __future__ import annotations

from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from panel_framework import conventions


def _shown_path(path: Path) -> str:
    """Relative to BASE_DIR where the file is under it."""
    base_dir = getattr(settings, "BASE_DIR", None)
    if base_dir is not None:
        base = Path(base_dir).resolve()
        if path.is_relative_to(base):
            return path.relative_to(base).as_posix()
    return path.as_posix()


class Command(BaseCommand):
    help = "List where the project breaks the conventions for row and header actions."

    def handle(self, *args: str, **options: object) -> None:
        problems = sorted(conventions.find_problems())
        if not problems:
            self.stdout.write("No problems found.")
            return
        for problem in problems:
            self.stdout.write(
                f"{_shown_path(problem.path)}:{problem.line}: {problem.message}"
            )
        self.stdout.write(
            "These are read from code, so one can be wrong where actions depend "
            "on conditions."
        )
        count = len(problems)
        self.stdout.write(f"{count} {'problem' if count == 1 else 'problems'} found.")
