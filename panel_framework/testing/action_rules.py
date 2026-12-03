"""Action rules that hold for any set of panel actions.

A host project gathers its own `PanelAction` subclasses and passes them in, so
no function names a host module.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable

from panel_framework.actions import PanelAction

__all__ = ["ADD_VERBS", "add_actions_not_in_header", "subclasses_of"]

#: The first words of an add/create action's label.
ADD_VERBS: tuple[str, ...] = ("Add", "Create", "Register", "Import", "New")


def subclasses_of(base: type[PanelAction]) -> list[type[PanelAction]]:
    """Every subclass of `base`, at any depth, in a stable order."""
    found: list[type[PanelAction]] = []
    pending = list(base.__subclasses__())
    while pending:
        cls = pending.pop(0)
        if cls not in found:
            found.append(cls)
            pending.extend(cls.__subclasses__())
    return sorted(found, key=lambda cls: f"{cls.__module__}.{cls.__qualname__}")


def add_actions_not_in_header(
    actions: Iterable[type[PanelAction]],
    verbs: Collection[str] = ADD_VERBS,
    exempt: Collection[str] = (),
) -> list[str]:
    """The panel-level actions whose label starts with an add verb but that
    render in the footer: a panel's add/create action sets
    `renders_in_header`. A row action (`renders_in_footer = False`) is
    outside the rule, and so is a class named in `exempt` by its dotted path."""
    offenders: list[str] = []
    for cls in actions:
        path = f"{cls.__module__}.{cls.__qualname__}"
        label = cls.label if isinstance(cls.label, str) else ""
        first_word = label.split(" ", 1)[0]
        if (
            first_word in verbs
            and cls.renders_in_footer
            and not cls.renders_in_header
            and path not in exempt
        ):
            offenders.append(f"{path} ({label!r})")
    return offenders
