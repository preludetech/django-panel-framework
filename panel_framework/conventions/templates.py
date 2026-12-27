"""Reads a host's templates for the buttons its hand-written actions cells show."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

from django.template import engines
from django.template.backends.base import BaseEngine
from django.template.backends.django import DjangoTemplates

from panel_framework.conventions.source import is_host_path

__all__ = ["Button", "Cell", "host_templates", "read_cell"]

# Template code. It stops at its first closing mark, so a tag that never closes
# cannot be split up in exponentially many ways.
_CODE = r"\{%(?:(?!%\}).)*%\}|\{\{(?:(?!\}\}).)*\}\}"
# A quoted value. Quotes inside template code do not end it.
_QUOTED = "|".join(
    rf"{quote}(?:[^{quote}{{]|{_CODE}|(?!{_CODE})\{{)*{quote}" for quote in "\"'"
)
# The inside of a tag. A `>` in a quoted value or in template code does not end it.
_TAG_BODY = rf"""(?:{_CODE}|{_QUOTED}|\{{(?![%{{])|[^>"'{{])*"""

_COMMENTS = re.compile(
    r"\{%\s*comment\b.*?\{%\s*endcomment\s*%\}|\{#[^\n]*?#\}|<!--.*?-->", re.DOTALL
)
# Menus hold what is not a visible button, and `<noscript>` holds a menu's copy.
_HIDDEN_BLOCKS = re.compile(
    r"<(c-panel-dropdown-menu|c-panel-action-menu|noscript)(?![\w-])"
    rf"{_TAG_BODY}(?:(?<=/)>|(?<!/)>.*?</\1\s*>)",
    re.DOTALL,
)
_CELL = re.compile(r"<c-(?:data-table-actions|panel-button-table-cell)(?![\w-])")
_TOKEN = re.compile(
    r"\{%-?\s*(?P<branch>if|elif|else|endif)(?!\w).*?%\}"
    r"|(?P<button><(?:c-panel-button-table-cell|c-panel-button|c-modal-trigger|button)"
    rf"(?![\w-]){_TAG_BODY}>)"
    r"|(?P<tag>\{%.*?%\})",
    re.DOTALL,
)
_DIRECT_NAME = re.compile(r"\brow_action_urls\.(\w+)")
_WITH_TAG = re.compile(r"\{%-?\s*with\s")
_WITH_BINDING = re.compile(r"(\w+)=row_action_urls\.(\w+)")
_AS_BINDING = re.compile(
    r"""\brow_action_urls\s+["'](\w+)["'].*?\sas\s+(\w+)\s*-?%\}""", re.DOTALL
)
# The parts of a tag that are evaluated, where a variable's name means the variable.
_EXPRESSION = re.compile(
    r"""\{\{.*?\}\}|\{%.*?%\}|\s:[\w.-]+=(?:"[^"]*"|'[^']*')""", re.DOTALL
)


@dataclass(frozen=True)
class Button:
    line: int
    #: The row actions the button's tag names, through `row_action_urls`.
    action_names: tuple[str, ...]


@dataclass(frozen=True)
class Cell:
    #: The buttons outside every menu, in order.
    buttons: tuple[Button, ...]
    #: How many of them can show at once: the branches of one `if` never add up.
    most_shown: int


@dataclass
class _If:
    """The buttons counted in one `if`, or in the whole template."""

    current: int = 0
    branches: list[int] = field(default_factory=list)


def _blank(match: re.Match[str]) -> str:
    """Spaces in place of the match, its newlines kept so that line numbers hold."""
    return re.sub(r"[^\n]", " ", match.group())


def _names(tag: str, bindings: dict[str, str]) -> tuple[str, ...]:
    expressions = " ".join(_EXPRESSION.findall(tag))
    through_variables = [
        name
        for variable, name in bindings.items()
        if re.search(rf"(?<![\w.]){variable}(?!\w)", expressions)
    ]
    return tuple(dict.fromkeys([*_DIRECT_NAME.findall(tag), *through_variables]))


def read_cell(template: str) -> Cell | None:
    """The buttons of an actions cell, or None for a template that is not one."""
    uncommented = _COMMENTS.sub(_blank, template)
    if not _CELL.search(uncommented):
        return None
    visible = _HIDDEN_BLOCKS.sub(_blank, uncommented)
    buttons: list[Button] = []
    bindings: dict[str, str] = {}
    open_ifs = [_If()]
    for token in _TOKEN.finditer(visible):
        text = token.group()
        match token.lastgroup:
            case "button":
                line = visible.count("\n", 0, token.start()) + 1
                buttons.append(Button(line, _names(text, bindings)))
                open_ifs[-1].current += 1
            case "tag":
                if _WITH_TAG.match(text):
                    bindings.update(_WITH_BINDING.findall(text))
                elif binding := _AS_BINDING.search(text):
                    bindings[binding[2]] = binding[1]
            case "branch" if token["branch"] == "if":
                open_ifs.append(_If())
            case "branch" if len(open_ifs) > 1:
                block = open_ifs[-1]
                block.branches.append(block.current)
                block.current = 0
                if token["branch"] == "endif":
                    open_ifs.pop()
                    open_ifs[-1].current += max(block.branches)
    return Cell(tuple(buttons), open_ifs[0].current)


def _directories(backend: BaseEngine) -> Iterator[str | Path]:
    yield from backend.template_dirs
    if isinstance(backend, DjangoTemplates):
        # A project that lists its own loaders turns APP_DIRS off, so the app
        # directories are known only to the loaders.
        for loader in backend.engine.template_loaders:
            if hasattr(loader, "get_dirs"):
                yield from loader.get_dirs()


def host_templates() -> list[Path]:
    """Every `*.html` under the template engines' directories that is the host's."""
    found = {
        path.resolve()
        for backend in engines.all()
        for directory in _directories(backend)
        for path in Path(directory).rglob("*.html")
    }
    return sorted(path for path in found if path.is_file() and is_host_path(path))
