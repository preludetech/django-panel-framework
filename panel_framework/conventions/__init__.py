"""Where a project breaks the conventions for row and header actions.

The rules read classes and templates, never a request. Each takes what to read
and returns its problems.
"""

from __future__ import annotations

import ast
import inspect
import sys
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from functools import partialmethod
from pathlib import Path

from django.apps import apps

from panel_framework.action_placement import MAX_ROW_BUTTONS
from panel_framework.actions import PanelAction
from panel_framework.conventions.source import (
    FunctionNode,
    class_location,
    function_node,
    host_classes,
    list_tab_functions,
    named_actions,
)
from panel_framework.conventions.templates import Cell, host_templates, read_cell
from panel_framework.panels import Panel
from panel_framework.views import InstanceView, ListViewConfig

__all__ = [
    "Problem",
    "counts_as_destructive",
    "crowded_cells",
    "crowded_headers",
    "find_problems",
    "undeclared_destructive_actions",
    "visible_destructive_buttons",
]


@dataclass(frozen=True, order=True)
class Problem:
    path: Path
    line: int
    message: str


def _destructive_is_undeclared(action_class: type[PanelAction]) -> bool:
    """Whether the action confirms in the error tone and leaves `destructive`
    at `PanelAction`'s default."""
    return getattr(action_class, "confirm_variant", None) == "error" and not any(
        "destructive" in vars(klass)
        for klass in action_class.__mro__
        if klass is not PanelAction
    )


def counts_as_destructive(action_class: type[PanelAction]) -> bool:
    """Declared destructive, or confirming in the error tone without saying."""
    return action_class.destructive or _destructive_is_undeclared(action_class)


def _cells(templates: Iterable[Path]) -> Iterator[tuple[Path, Cell]]:
    for path in templates:
        cell = read_cell(path.read_text(encoding="utf-8", errors="replace"))
        if cell is not None:
            yield path, cell


def crowded_cells(templates: Iterable[Path]) -> list[Problem]:
    """The actions cells that can show too many buttons at once."""
    return [
        Problem(
            path,
            cell.buttons[0].line,
            f"actions cell can show {cell.most_shown} buttons at once; a row shows "
            f"at most {MAX_ROW_BUTTONS}, so put the others in a menu",
        )
        for path, cell in _cells(templates)
        if cell.most_shown > MAX_ROW_BUTTONS
    ]


def _app_of(path: Path, app_dirs: Sequence[Path]) -> Path | None:
    """The innermost of `app_dirs` that holds `path`."""
    holding = [directory for directory in app_dirs if path.is_relative_to(directory)]
    return max(holding, key=lambda directory: len(directory.parts), default=None)


def visible_destructive_buttons(
    templates: Iterable[Path],
    actions: Iterable[type[PanelAction]],
    app_dirs: Sequence[Path] | None = None,
) -> list[Problem]:
    """The buttons of actions cells, outside any menu, that name a destructive
    action. A name means the actions of the template's own app, or those of
    every app when its own has none of that name. `app_dirs` defaults to the
    installed apps' directories."""
    if app_dirs is None:
        app_dirs = [Path(config.path) for config in apps.get_app_configs()]
    app_dirs = [directory.resolve() for directory in app_dirs]
    by_name: dict[str, list[tuple[type[PanelAction], Path | None]]] = {}
    for action in actions:
        app = _app_of(class_location(action)[0], app_dirs)
        by_name.setdefault(action.action_name, []).append((action, app))

    def is_destructive(name: str, template_app: Path | None) -> bool:
        named = by_name.get(name, [])
        own = [
            (action, app)
            for action, app in named
            if template_app is not None and app == template_app
        ]
        return any(counts_as_destructive(action) for action, _ in own or named)

    problems: list[Problem] = []
    for path, cell in _cells(templates):
        template_app = _app_of(path.resolve(), app_dirs)
        for button in cell.buttons:
            destructive = [
                name
                for name in button.action_names
                if is_destructive(name, template_app)
            ]
            if destructive:
                problems.append(
                    Problem(
                        path,
                        button.line,
                        f'destructive action "{destructive[0]}" is a visible '
                        "button; put it in a menu",
                    )
                )
    return problems


def _own_method(
    cls: type, name: str
) -> tuple[Path, FunctionNode, dict[str, object]] | None:
    """The host's definition of `cls.name`, with the file and module namespace
    it sits in. None when the class gets it from the framework, or there is no
    `def` to read."""
    for klass in cls.__mro__:
        if name not in vars(klass):
            continue
        if klass.__module__.startswith("panel_framework."):
            return None
        # A partialmethod, a classmethod or a cached function wraps the one that
        # has the source.
        member = vars(klass)[name]
        if isinstance(member, partialmethod):
            member = member.func
        function = inspect.unwrap(getattr(member, "__func__", member))
        # A callable object or a builtin has no Python source of its own.
        if not inspect.isfunction(function):
            return None
        found = function_node(function)
        return None if found is None else (*found, function.__globals__)
    return None


def _only_filters_actions(function: FunctionNode, namespace: dict[str, object]) -> bool:
    """Whether a `get_header_actions` names no action and calls the method that
    does, so that it draws some of what `get_actions` offers."""
    return not named_actions(function, namespace) and any(
        isinstance(node, ast.Attribute)
        and node.attr in ("get_actions", "get_header_actions")
        for node in ast.walk(function)
    )


def _draws_as_primary_button(action: type[PanelAction]) -> bool:
    return (
        action.variant == "primary"
        and not action.destructive
        and action.show == "always"
    )


def _crowded_header(
    path: Path,
    function: FunctionNode,
    actions: Iterable[type[PanelAction]],
) -> Iterator[Problem]:
    primary = sorted(
        action.__name__ for action in actions if _draws_as_primary_button(action)
    )
    if len(primary) > 1:
        name = "lambda" if isinstance(function, ast.Lambda) else function.name
        yield Problem(
            path,
            function.lineno,
            f"{name} names {len(primary)} primary header actions "
            f"({', '.join(primary)}); a header has at most one",
        )


def crowded_headers(owners: Iterable[type]) -> list[Problem]:
    """The pages, list tabs and panels whose header can draw two primary
    buttons. `owners` are panels, list configs and instance views. A list tab's
    actions are read from the modules that define them."""
    problems: set[Problem] = set()
    modules: set[str] = set()
    for owner in owners:
        modules.add(owner.__module__)
        if issubclass(owner, InstanceView):
            method = _own_method(owner, "get_header_actions")
            if method is None or _only_filters_actions(method[1], method[2]):
                method = _own_method(owner, "get_actions")
        else:
            method = _own_method(owner, "get_actions")
        if method is None:
            continue
        path, function, namespace = method
        actions = named_actions(function, namespace)
        if issubclass(owner, ListViewConfig):
            actions = {action for action in actions if action.renders_in_footer}
        elif issubclass(owner, Panel):
            actions = {
                action
                for action in actions
                if action.renders_in_footer and action.renders_in_header
            }
        problems.update(_crowded_header(path, function, actions))
    for module_name in modules:
        module = sys.modules[module_name]
        for path, function in list_tab_functions(module):
            actions = {
                action
                for action in named_actions(function, vars(module))
                if action.renders_in_footer
            }
            problems.update(_crowded_header(path, function, actions))
    return sorted(problems)


def undeclared_destructive_actions(
    actions: Iterable[type[PanelAction]],
) -> list[Problem]:
    """The actions that confirm in the error tone and never say whether they
    are destructive."""
    return [
        Problem(
            *class_location(action),
            f"{action.__name__} confirms in the error tone and does not declare "
            "destructive; set it True, or False when nothing is removed",
        )
        for action in actions
        if _destructive_is_undeclared(action)
    ]


def find_problems() -> list[Problem]:
    """What every rule reports over the host's own classes and templates."""
    actions = host_classes(PanelAction)
    templates = host_templates()
    return [
        *crowded_cells(templates),
        *visible_destructive_buttons(templates, actions),
        *crowded_headers(
            [
                *host_classes(Panel),
                *host_classes(ListViewConfig),
                *host_classes(InstanceView),
            ]
        ),
        *undeclared_destructive_actions(actions),
    ]
