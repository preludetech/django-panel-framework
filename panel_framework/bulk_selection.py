"""Row selection: the rows a bulk-action POST names, resolved against its table."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from django.core.exceptions import ValidationError
from django.db.models import QuerySet
from django.http import HttpRequest

from panel_framework.panels import DataTablePanel


@dataclass(frozen=True)
class Selection:
    """The rows a bulk-action request names.

    "keys" names rows one by one. "all_matching" names every row the table's
    current search and filters match, across every page, minus `excluded`.
    """

    mode: Literal["keys", "all_matching"]
    keys: list[str] = field(default_factory=list)
    excluded: list[str] = field(default_factory=list)


def parse_selection(request: HttpRequest) -> Selection:
    """This bulk-action POST's own selection payload.

    An unrecognised or missing mode parses as "keys" with whatever keys (if
    any) came with it, so a malformed request falls through to the ordinary
    "zero selected" answer rather than a different error path.
    """
    mode: Literal["keys", "all_matching"] = (
        "all_matching" if request.POST.get("mode") == "all_matching" else "keys"
    )
    return Selection(
        mode=mode,
        keys=request.POST.getlist("keys"),
        excluded=request.POST.getlist("excluded"),
    )


def resolve_selection(
    panel: DataTablePanel, request: HttpRequest, selection: Selection
) -> QuerySet:
    """The rows `selection` names, scoped to `panel`.

    A key the model's primary-key field can't parse, or one outside the
    panel's own scope, drops out silently rather than raising: it reaches
    here straight from a form submission that may be stale or tampered with,
    and handlers must never see the raw keys or payload themselves.
    """

    def parsed(keys: list[str]) -> list[object]:
        pk_field = panel.get_queryset(request).model._meta.pk
        values: list[object] = []
        for key in keys:
            try:
                values.append(pk_field.to_python(key))
            except ValidationError:
                continue
        return values

    if selection.mode == "all_matching":
        # The bar put the table's own state into the action URL's query
        # string, so narrow() reads it from request.GET exactly as a render
        # or export would.
        _query, rows = panel.narrow(request)
        return rows.exclude(pk__in=parsed(selection.excluded))
    return panel.get_queryset(request).filter(pk__in=parsed(selection.keys))
