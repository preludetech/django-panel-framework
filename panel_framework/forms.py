"""Forms the framework's dialogs render."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass

from django import forms
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db.models import Model, QuerySet
from django.forms import BoundField
from django.utils.html import format_html

from panel_framework.tiles import Tile
from panel_framework.widgets import (
    HEX_COLOUR,
    NOTHING_TO_CHOOSE,
    SearchChoiceInput,
    Swatch,
    SwatchPicker,
    TileMultiplePicker,
    TilePicker,
)

__all__ = [
    "REASON_LENGTH",
    "ReasonForm",
    "SearchCallable",
    "SearchChoiceField",
    "SearchResults",
    "SwatchField",
    "TileChoiceField",
    "TileMultipleChoiceField",
    "marked_label",
]

#: The longest reason a dialog accepts unless its form says otherwise.
REASON_LENGTH = 500


def marked_label(field: BoundField) -> str:
    """The field's label, saying when it can stay blank. `field.label` itself
    stays bare, since error lines use it.

    A form names in `no_optional_marker`, on its class or an instance, the
    fields that are not `required` yet are refused blank in some cases."""
    if (
        field.field.required
        or field.field.disabled
        or field.is_hidden
        or field.widget_type == "checkbox"
        or field.name in getattr(field.form, "no_optional_marker", ())
    ):
        return field.label
    return format_html("{} (optional)", field.label)


class ReasonForm(forms.Form):
    """The reason a confirm dialog asks for: free text, optionally required,
    optionally with a choice from a list ahead of it. A host subclass sets the
    `reason_*_label` and `reason_help_text` attributes to word the fields its
    own way, and `reason_max_length` to the length of the column it stores
    reasons in. When a choice is offered, the text field is the details that
    go with it."""

    reason_label = "Reason"
    reason_required_label = "Reason"
    reason_choice_label = "Reason"
    reason_choice_placeholder = "Choose a reason"
    reason_detail_label = "Details"
    reason_detail_required_label = "Details"
    reason_help_text = ""
    reason_max_length = REASON_LENGTH
    # The browser must not block the submit: the server's field error is the
    # one place a missing reason is reported.
    use_required_attribute = False

    def __init__(
        self,
        data: Mapping[str, str] | None = None,
        *,
        required: bool = False,
        choices: Sequence[tuple[str, str]] = (),
    ) -> None:
        super().__init__(data)
        if choices:
            self.fields["reason_choice"] = forms.ChoiceField(
                choices=[("", self.reason_choice_placeholder), *choices],
                label=self.reason_choice_label,
                widget=forms.Select(attrs={"aria-required": "true"}),
            )
        self.fields["reason"] = forms.CharField(
            required=required,
            max_length=self.reason_max_length,
            strip=True,
            label=self._text_label(required=required, has_choices=bool(choices)),
            help_text=self.reason_help_text,
            widget=forms.TextInput(attrs={"aria-required": "true"})
            if required
            else None,
        )

    def _text_label(self, *, required: bool, has_choices: bool) -> str:
        if has_choices:
            return (
                self.reason_detail_required_label
                if required
                else self.reason_detail_label
            )
        return self.reason_required_label if required else self.reason_label


# Both QuerySet parameters are written out: with QuerySet[M] alone, mypy leaks M into
# every QuerySet a host that imports this module checks.
type SearchCallable[M: Model] = Callable[[QuerySet[M, M], str], QuerySet[M, M]]


@dataclass(frozen=True)
class SearchResults:
    """What a search for a term found: the options to show, whether more rows
    matched than are shown, and whether the term was long enough to search."""

    options: list[tuple[str, str]]
    more: bool
    searched: bool


class SearchChoiceField(forms.ModelChoiceField):
    """Picks one row of `queryset` by typing. The search callable narrows the
    field's own queryset, so a result can never be a row the field would
    refuse on submit.

    `search_with` names other fields of the same form whose current values
    travel with a search. The form that answers the search is bound to them and
    not validated, so its `__init__` can read them to narrow `search`."""

    widget = SearchChoiceInput

    def __init__(
        self,
        queryset: QuerySet,
        *,
        search: SearchCallable,
        max_results: int = 20,
        min_term_length: int = 2,
        no_results_message: str = "No matches.",
        search_with: tuple[str, ...] = (),
        **kwargs: object,
    ) -> None:
        super().__init__(queryset, **kwargs)
        self.search = search
        self.max_results = max_results
        self.min_term_length = min_term_length
        self.widget.min_term_length = min_term_length
        self.no_results_message = no_results_message
        self.search_with = search_with

    def search_results(self, term: str) -> SearchResults:
        """At most `max_results` options, and whether more matched. Spaces around the
        term are dropped, as the table search drops them."""
        term = term.strip()
        if len(term) < self.min_term_length:
            return SearchResults(options=[], more=False, searched=False)
        rows = list(self.search(self.queryset, term)[: self.max_results + 1])
        return SearchResults(
            options=[
                (str(self.prepare_value(row)), self.label_from_instance(row))
                for row in rows[: self.max_results]
            ],
            more=len(rows) > self.max_results,
            searched=True,
        )

    def get_bound_field(
        self, form: forms.BaseForm, field_name: str
    ) -> forms.BoundField:
        """Hand the widget the chosen row's label. A form deep-copies its
        fields, so the field here is the one whose queryset the form may have
        scoped; the widget never holds a field of its own."""
        bound_field = super().get_bound_field(form, field_name)
        self.widget.selected_label = self._label_of(bound_field.value())
        return bound_field

    def _label_of(self, value: object) -> str:
        """The label of the row `value` names, or empty for a value that names
        no row of the queryset."""
        if value in self.empty_values:
            return ""
        key = self.to_field_name or "pk"
        try:
            row = self.queryset.get(**{key: value})
        except (ObjectDoesNotExist, ValueError, TypeError, ValidationError):
            return ""
        return self.label_from_instance(row)


class SwatchField(forms.CharField):
    """Picks one of `swatches`, cleaning to its key, or with `allow_custom` any
    colour, cleaning to a lowercase "#rrggbb". A form may set `swatches` on its
    own instance of the field, since a palette can differ between scopes. The
    form's initial value stays a choice when it is no longer offered."""

    widget = SwatchPicker
    default_error_messages = {"invalid_choice": "Choose one of the colours."}

    def __init__(
        self,
        swatches: Iterable[Swatch],
        *,
        allow_custom: bool = False,
        **kwargs: object,
    ) -> None:
        super().__init__(**kwargs)
        self.swatches = swatches
        self.allow_custom = allow_custom
        self.widget.allow_custom = allow_custom

    @property
    def swatches(self) -> tuple[Swatch, ...]:
        return self._swatches

    @swatches.setter
    def swatches(self, swatches: Iterable[Swatch]) -> None:
        self._swatches = self.widget.swatches = tuple(swatches)

    def clean(self, value: object) -> str:
        value = super().clean(value)
        if value in self.empty_values:
            return value
        if any(swatch.key == value for swatch in self.swatches):
            return value
        if value == self.widget.unoffered:
            return value
        if self.allow_custom and HEX_COLOUR.fullmatch(value):
            return value.lower()
        raise ValidationError(
            self.error_messages["invalid_choice"], code="invalid_choice"
        )

    def get_bound_field(self, form: forms.BaseForm, field_name: str) -> BoundField:
        # The picker lets a pick be cleared only when the field is optional,
        # which a form may have changed since the field was built.
        self.widget.is_required = self.required
        self.widget.stored = form.get_initial_for_field(self, field_name) or ""
        return super().get_bound_field(form, field_name)


class _TileFieldMixin(forms.Field):
    """What the tile choice fields share. A subclass says what each row's tile
    shows; `label_from_instance` names it."""

    def __init__(
        self,
        queryset: QuerySet,
        *,
        empty_message: str = NOTHING_TO_CHOOSE,
        **kwargs: object,
    ) -> None:
        super().__init__(queryset, **kwargs)
        self.empty_message = empty_message

    def get_tile(self, obj: Model) -> Tile:
        raise NotImplementedError

    def get_bound_field(self, form: forms.BaseForm, field_name: str) -> BoundField:
        # A form deep-copies its fields, so only this copy knows the queryset
        # and `required` the form may have changed.
        self.widget.get_tile = self.get_tile
        self.widget.empty_message = self.empty_message
        self.widget.is_required = self.required
        return super().get_bound_field(form, field_name)


class TileChoiceField(_TileFieldMixin, forms.ModelChoiceField):
    """Picks one row of `queryset` by its picture."""

    widget = TilePicker

    def __init__(self, queryset: QuerySet, **kwargs: object) -> None:
        super().__init__(queryset, **kwargs)
        # No blank tile: unpicking is how the field is emptied.
        self.empty_label = None


class TileMultipleChoiceField(_TileFieldMixin, forms.ModelMultipleChoiceField):
    """Picks several rows of `queryset` by their pictures."""

    widget = TileMultiplePicker
