"""Reads a host's Python: which classes are its own, and with `ast`, which
action classes a function names."""

from __future__ import annotations

import ast
import inspect
import sys
from collections.abc import Callable, Iterator
from functools import cache
from importlib import import_module
from pathlib import Path
from types import ModuleType

from django.conf import settings

import panel_framework
from panel_framework.actions import PanelAction
from panel_framework.subclasses import subclasses_of
from panel_framework.views import ListTab

__all__ = [
    "FunctionNode",
    "class_location",
    "function_node",
    "host_classes",
    "is_host_path",
    "list_tab_functions",
    "named_actions",
]

type FunctionNode = ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda

_FRAMEWORK_DIRECTORY = Path(panel_framework.__file__).resolve().parent
_INSTALLED_DIRECTORIES = {"site-packages", "dist-packages"}
_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


def is_host_path(path: Path) -> bool:
    """Whether the file is the project's own, not an installed package's."""
    resolved = path.resolve()
    return not resolved.is_relative_to(_FRAMEWORK_DIRECTORY) and not (
        _INSTALLED_DIRECTORIES & set(resolved.parts)
    )


def _class_file(cls: type) -> Path | None:
    module = sys.modules.get(cls.__module__)
    filename = getattr(module, "__file__", None)
    return Path(filename).resolve() if filename else None


def host_classes[T](base: type[T]) -> list[type[T]]:
    """The host's subclasses of `base` that the URLconf's imports define."""
    import_module(settings.ROOT_URLCONF)
    return [
        cls
        for cls in subclasses_of(base)
        if (path := _class_file(cls)) is not None and is_host_path(path)
    ]


def class_location(cls: type) -> tuple[Path, int]:
    """The file and line that define `cls`."""
    path = _class_file(cls)
    if path is None:
        raise ValueError(f"{cls.__qualname__} is not defined in a file")
    try:
        line = inspect.getsourcelines(cls)[1]
    except OSError:
        # A class built by a call to `type()` has no `class` statement.
        line = 1
    return path, line


@cache
def _tree(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"))


def _functions(
    node: ast.AST, prefix: str = ""
) -> Iterator[tuple[str, ast.FunctionDef | ast.AsyncFunctionDef]]:
    """Every function below `node`, with the `__qualname__` Python gives it."""
    for child in ast.iter_child_nodes(node):
        if isinstance(child, _FUNCTIONS):
            yield f"{prefix}{child.name}", child
            yield from _functions(child, f"{prefix}{child.name}.<locals>.")
        elif isinstance(child, ast.ClassDef):
            yield from _functions(child, f"{prefix}{child.name}.")
        else:
            yield from _functions(child, prefix)


def function_node(function: Callable[..., object]) -> tuple[Path, FunctionNode] | None:
    """The file and statement that define `function`, or None for one that has
    no `def` in a file."""
    filename = function.__globals__.get("__file__")
    if filename is None:
        return None
    path = Path(filename).resolve()
    for qualname, node in _functions(_tree(path)):
        if qualname == function.__qualname__:
            return path, node
    return None


def _resolve(node: ast.expr, namespace: dict[str, object]) -> object:
    """What a name, or a name reached through modules, means at module level."""
    if isinstance(node, ast.Name):
        return namespace.get(node.id)
    if isinstance(node, ast.Attribute):
        owner = _resolve(node.value, namespace)
        if isinstance(owner, ModuleType):
            return vars(owner).get(node.attr)
    return None


def named_actions(
    function: FunctionNode, namespace: dict[str, object]
) -> set[type[PanelAction]]:
    """The action classes `function` names, through `namespace`. A name bound to
    a tuple or list of classes gives them all."""
    pending: list[ast.AST] = (
        [function.body] if isinstance(function, ast.Lambda) else list(function.body)
    )
    found: set[type[PanelAction]] = set()
    while pending:
        node = pending.pop()
        # An annotation names a type, not an action the function offers.
        if isinstance(node, ast.AnnAssign):
            pending.extend([node.value] if node.value else [])
            continue
        if isinstance(node, _FUNCTIONS):
            pending.extend(node.body)
            continue
        pending.extend(ast.iter_child_nodes(node))
        if not isinstance(node, ast.Name | ast.Attribute):
            continue
        value = _resolve(node, namespace)
        for each in value if isinstance(value, tuple | list) else (value,):
            if isinstance(each, type) and issubclass(each, PanelAction):
                found.add(each)
    return found - {PanelAction}


def _list_tab_calls(
    node: ast.AST,
    namespace: dict[str, object],
    scopes: tuple[dict[str, FunctionNode], ...],
) -> Iterator[FunctionNode]:
    if isinstance(node, ast.Module | ast.FunctionDef | ast.AsyncFunctionDef):
        nested = {
            child.name: child for child in node.body if isinstance(child, _FUNCTIONS)
        }
        scopes = (*scopes, nested)
    if isinstance(node, ast.Call) and _resolve(node.func, namespace) is ListTab:
        for keyword in node.keywords:
            if keyword.arg != "actions":
                continue
            if isinstance(keyword.value, ast.Lambda):
                yield keyword.value
            elif isinstance(keyword.value, ast.Name):
                for scope in reversed(scopes):
                    if keyword.value.id in scope:
                        yield scope[keyword.value.id]
                        break
    for child in ast.iter_child_nodes(node):
        yield from _list_tab_calls(child, namespace, scopes)


def list_tab_functions(module: ModuleType) -> list[tuple[Path, FunctionNode]]:
    """What the module's `ListTab(...)` calls pass as `actions`, where that is a
    lambda or a function defined in the module."""
    filename = getattr(module, "__file__", None)
    if filename is None:
        return []
    path = Path(filename).resolve()
    return [
        (path, function) for function in _list_tab_calls(_tree(path), vars(module), ())
    ]
