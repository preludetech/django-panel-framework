"""Declared table filters: a table's own narrowing controls, applied on top
of its search and sort.

Filters follow `PanelAction`'s shape: class attributes hold configuration
that never varies per declaration, `__init__` holds what does.
"""

from __future__ import annotations

import sys
from collections.abc import Mapping
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Literal

from django.core.exceptions import FieldDoesNotExist
from django.db.models import Field, QuerySet
from django.http import HttpRequest
from django.utils import timezone
from django.utils.formats import date_format

__all__ = [
    "BooleanFilter",
    "ChoiceFilter",
    "DateRangeFilter",
    "NumberRangeFilter",
    "PeriodFilter",
    "RelatedChoiceFilter",
    "TableFilter",
    "TextFilter",
    "ToggleFilter",
]


class TableFilter:
    """One control in a table's toolbar: a key, a label, and the lookup its
    values narrow the queryset by.

    `always_shown` decides whether the filter renders as a pill with no
    value set, or only appears once applied (via a link) or opened from
    "Add filter". `default` is the selection used whenever the request's own
    selection is empty: the parameter absent, empty, or holding no valid
    value. A filter with a default therefore always has a selection, so its
    chip has no remove control and "Clear all" returns it to the default.
    """

    always_shown: bool = False
    #: How the toolbar and the mobile sheet render this filter's choices:
    #: "chips" for a toggle group, "select" for a <select>,
    #: "grouped_checklist" for a checkbox per choice under the headings
    #: `get_groups` returns, for a filter with many values. Only the
    #: control; `multiple` decides how many values the filter holds. "text"
    #: and "range" are free input: the person types a value, so the filter has
    #: no choices and always renders.
    widget: Literal["chips", "select", "grouped_checklist", "text", "range"] = "chips"
    #: Whether several values may be selected at once. A single-select filter
    #: replaces its selection on toggle and keeps only the first valid value
    #: from the query string.
    multiple: bool = True

    def __init__(
        self,
        key: str,
        label: str,
        *,
        lookup: str = "",
        always_shown: bool = False,
        default: tuple[str, ...] = (),
    ) -> None:
        self.key = key
        self.label = label
        self.lookup = lookup
        self.always_shown = always_shown
        self.default = default

    def get_choices(self, request: HttpRequest) -> list[tuple[str, str]]:
        """Every value this filter accepts, as `(value, label)` pairs."""
        raise NotImplementedError

    def get_groups(
        self, request: HttpRequest
    ) -> list[tuple[str, list[tuple[str, str]]]]:
        """The choices under headings, for the grouped checklist widget: one
        unnamed group holding every choice unless a filter says otherwise."""
        return [("", self.get_choices(request))]

    def validate(
        self,
        values: list[str],
        request: HttpRequest,
        choices: list[tuple[str, str]] | None = None,
    ) -> list[str]:
        """The subset of `values` this filter accepts.

        A value that isn't one of `get_choices`' own is dropped rather than
        raising, since it reaches here straight from the query string and may
        be guessed, stale, or scoped to a request that no longer applies.
        `choices` is this request's `get_choices` result when the caller
        already has it, so a filter whose choices come from a query is not
        asked again.
        """
        if choices is None:
            choices = self.get_choices(request)
        allowed = {value for value, _ in choices}
        kept = [value for value in values if value in allowed]
        return kept if self.multiple else kept[:1]

    def chip_text(self, values: list[str], labels: list[str]) -> str:
        """The text of this filter's applied chip: the label alone when the
        selected choices' labels read the same, else the label and them.
        `values` is the validated selection and `labels` the labels of the
        choices it selects, empty for a free-input filter."""
        joined_labels = ", ".join(labels)
        if joined_labels == self.label:
            return self.label
        return f"{self.label}: {joined_labels}"

    def toggled(self, values: list[str], value: str) -> list[str]:
        """The selection a choice link for `value` leads to: `value` removed
        if selected, appended if not; for a single-select filter, `value`
        alone."""
        if not self.multiple:
            return [value]
        if value in values:
            return [existing for existing in values if existing != value]
        return [*values, value]

    def apply(
        self, request: HttpRequest, queryset: QuerySet, values: list[str]
    ) -> QuerySet:
        """`queryset` narrowed to `values`. The request is there for a filter
        whose narrowing depends on who is asking or on the page's scope."""
        return queryset.filter(**{f"{self.lookup}__in": values})


class ChoiceFilter(TableFilter):
    """A filter over a fixed, or per-request, set of choices."""

    def __init__(
        self,
        key: str,
        label: str,
        *,
        lookup: str = "",
        choices: list[tuple[str, str]] | None = None,
        always_shown: bool = False,
        default: tuple[str, ...] = (),
    ) -> None:
        super().__init__(
            key, label, lookup=lookup, always_shown=always_shown, default=default
        )
        self.choices = choices or []

    def get_choices(self, request: HttpRequest) -> list[tuple[str, str]]:
        return self.choices

    def apply(
        self, request: HttpRequest, queryset: QuerySet, values: list[str]
    ) -> QuerySet:
        """Narrow to rows whose field holds any of `values`, each value read as
        the field's own type. A boolean field takes `"true"` and `"false"` (any
        case) as well as Django's own spellings, which the query string would
        otherwise hand it as text it rejects."""
        field = _lookup_field(queryset, self.lookup)
        if field is None:
            return super().apply(request, queryset, values)
        return queryset.filter(
            **{f"{self.lookup}__in": [_field_value(field, value) for value in values]}
        )


def _lookup_field(queryset: QuerySet, lookup: str) -> Field | None:
    """The model field `lookup` ends at, following relations, or `None` when a
    segment is not a field (a transform, or no lookup at all)."""
    if not lookup:
        return None
    model = queryset.model
    field = None
    for name in lookup.split("__"):
        try:
            field = model._meta.get_field(name)
        except FieldDoesNotExist:
            return None
        model = field.related_model or model
    return field if isinstance(field, Field) and field.concrete else None


_BOOLEAN_SPELLINGS = {"true": True, "false": False}


def _field_value(field: Field, value: str) -> object:
    if field.get_internal_type() in ("BooleanField", "NullBooleanField"):
        spelled = _BOOLEAN_SPELLINGS.get(value.lower())
        if spelled is not None:
            return spelled
    return field.to_python(value)


class RelatedChoiceFilter(TableFilter):
    """A filter whose choices come from another model's rows.

    `get_queryset` must be scoped the same way `DataTable.get_queryset` is,
    so a value outside that scope is invisible to `get_choices` and
    `validate` drops it.
    """

    widget: Literal["chips", "select", "grouped_checklist", "text", "range"] = "select"

    def __init__(
        self,
        key: str,
        label: str,
        *,
        lookup: str = "",
        queryset: QuerySet | None = None,
        always_shown: bool = False,
        default: tuple[str, ...] = (),
    ) -> None:
        super().__init__(
            key, label, lookup=lookup, always_shown=always_shown, default=default
        )
        self._queryset = queryset

    def get_queryset(self, request: HttpRequest) -> QuerySet:
        if self._queryset is None:
            raise NotImplementedError
        return self._queryset

    def get_choices(self, request: HttpRequest) -> list[tuple[str, str]]:
        return [(str(obj.pk), str(obj)) for obj in self.get_queryset(request)]


class BooleanFilter(TableFilter):
    """A single on/off toggle: narrows when its parameter is present with
    value "1", and does nothing when absent."""

    def get_choices(self, request: HttpRequest) -> list[tuple[str, str]]:
        return [("1", self.label)]

    def apply(
        self, request: HttpRequest, queryset: QuerySet, values: list[str]
    ) -> QuerySet:
        if "1" in values:
            return queryset.filter(**{self.lookup: True})
        return queryset


class ToggleFilter(TableFilter):
    """A single on/off switch that narrows nothing itself. It switches
    something on that the table then reads from its own query state, where
    `BooleanFilter` narrows the queryset by a field."""

    def __init__(self, key: str, label: str) -> None:
        super().__init__(key, label)

    def get_choices(self, request: HttpRequest) -> list[tuple[str, str]]:
        return [("1", self.label)]

    def apply(
        self, request: HttpRequest, queryset: QuerySet, values: list[str]
    ) -> QuerySet:
        return queryset


class PeriodFilter(ChoiceFilter):
    """Rows whose `field` falls in the last N calendar days, today included,
    counted from midnight in the project's time zone: "Last 7 days" is today
    and the six days before it."""

    widget = "select"
    multiple = False

    def __init__(
        self,
        key: str,
        label: str,
        field: str,
        presets: Mapping[str, tuple[str, int]],
    ) -> None:
        """`presets` maps each URL value to its `(label, days)`."""
        super().__init__(
            key,
            label,
            lookup=field,
            choices=[(value, text) for value, (text, _days) in presets.items()],
        )
        self.field = field
        self.presets = presets

    def apply(
        self, request: HttpRequest, queryset: QuerySet, values: list[str]
    ) -> QuerySet:
        days = [self.presets[value][1] for value in values if value in self.presets]
        if not days:
            # A stale or hand-edited URL value must not hide every row.
            return queryset
        midnight = timezone.localtime(timezone.now()).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        start = midnight - timedelta(days=days[0] - 1)
        return queryset.filter(**{f"{self.field}__gte": start})


class TextFilter(TableFilter):
    """Rows whose `lookup` field contains the typed text, case ignored."""

    widget = "text"
    multiple = False

    def get_choices(self, request: HttpRequest) -> list[tuple[str, str]]:
        return []

    def validate(
        self,
        values: list[str],
        request: HttpRequest,
        choices: list[tuple[str, str]] | None = None,
    ) -> list[str]:
        # PostgreSQL rejects a NUL in a string, so one typed or sent by hand
        # would otherwise raise when the query runs.
        stripped = (value.strip() for value in values)
        return [value for value in stripped if value and "\x00" not in value][:1]

    def apply(
        self, request: HttpRequest, queryset: QuerySet, values: list[str]
    ) -> QuerySet:
        return queryset.filter(**{f"{self.lookup}__icontains": values[0]})

    def chip_text(self, values: list[str], labels: list[str]) -> str:
        return f'{self.label} contains "{values[0]}"'


_LARGEST_BOUND = Decimal(sys.float_info.max)


class _RangeFilter[Bound: (Decimal, date)](TableFilter):
    """Rows whose `lookup` field lies between a "from" and a "to" end, either
    of which may be left open. Subclasses say how an end is parsed, written
    and handed to the ORM."""

    widget = "range"
    #: The `type` of the From and To inputs.
    input_type: str = "text"
    #: Shown under the To field when From is later or larger than To.
    range_error: str

    def get_choices(self, request: HttpRequest) -> list[tuple[str, str]]:
        return []

    def parse_bound(self, raw: str) -> Bound | None:
        """The end `raw` writes, or `None` when it writes no valid end."""
        raise NotImplementedError

    def format_bound(self, bound: Bound) -> str:
        """The text of `bound` that travels in the URL and shows in the chip."""
        raise NotImplementedError

    def lookup_value(self, bound: Bound) -> int | float | str:
        """`bound` as the value the ORM lookup compares against."""
        raise NotImplementedError

    def validate(
        self,
        values: list[str],
        request: HttpRequest,
        choices: list[tuple[str, str]] | None = None,
    ) -> list[str]:
        # Each end travels as its own value under the one URL parameter,
        # prefixed, because blank values are dropped before validate and a lone
        # "to" would otherwise read as a "from".
        ends: dict[str, Bound] = {}
        for value in values:
            side, _, raw = value.partition(":")
            if side in ("from", "to") and (parsed := self.parse_bound(raw)) is not None:
                ends[side] = parsed
        if "from" in ends and "to" in ends and ends["from"] > ends["to"]:
            return []
        return [
            f"{side}:{self.format_bound(ends[side])}"
            for side in ("from", "to")
            if side in ends
        ]

    def lookup_bound(self, values: list[str], side: str) -> int | float | str | None:
        """The ORM value of the `side` end among validated `values`, or `None`
        when that end is open."""
        for value in values:
            prefix, _, raw = value.partition(":")
            if prefix == side and (bound := self.parse_bound(raw)) is not None:
                return self.lookup_value(bound)
        return None

    def apply(
        self, request: HttpRequest, queryset: QuerySet, values: list[str]
    ) -> QuerySet:
        for side, lookup in (("from", "gte"), ("to", "lte")):
            if (bound := self.lookup_bound(values, side)) is not None:
                queryset = queryset.filter(**{f"{self.lookup}__{lookup}": bound})
        return queryset

    def display_bound(self, raw: str) -> str:
        """The text of a validated end as the chip writes it."""
        return raw

    def chip_text(self, values: list[str], labels: list[str]) -> str:
        ends = {
            side: self.display_bound(raw)
            for side, raw in (value.split(":", 1) for value in values)
        }
        if "from" in ends and "to" in ends:
            return f"{self.label}: {ends['from']} to {ends['to']}"
        if "from" in ends:
            return f"{self.label}: from {ends['from']}"
        return f"{self.label}: up to {ends['to']}"


class NumberRangeFilter(_RangeFilter[Decimal]):
    """A numeric field between two typed numbers. The ORM gets an `int` or a
    `float`, never a `Decimal`, so a lookup into a JSON value compares numbers
    with numbers."""

    input_type = "number"
    range_error = "To must be greater than From."

    def parse_bound(self, raw: str) -> Decimal | None:
        try:
            bound = Decimal(raw.strip())
        except InvalidOperation:
            return None
        # A number a float can't hold is no end: handed on, a whole one becomes
        # an int too long for Python to write into the query.
        if not bound.is_finite() or abs(bound) > _LARGEST_BOUND:
            return None
        return bound

    def format_bound(self, bound: Decimal) -> str:
        return format(bound.normalize(), "f")

    def lookup_value(self, bound: Decimal) -> int | float:
        return int(bound) if bound == bound.to_integral_value() else float(bound)


class DateRangeFilter(_RangeFilter[date]):
    """A date field between two typed dates. The ORM gets a `YYYY-MM-DD`
    string, which a date column and a JSON text value both compare."""

    input_type = "date"
    range_error = "To must be after From."

    def parse_bound(self, raw: str) -> date | None:
        try:
            return date.fromisoformat(raw.strip())
        except ValueError:
            return None

    def format_bound(self, bound: date) -> str:
        return bound.isoformat()

    def lookup_value(self, bound: date) -> str:
        return bound.isoformat()

    def display_bound(self, raw: str) -> str:
        return date_format(date.fromisoformat(raw), "j M Y")
