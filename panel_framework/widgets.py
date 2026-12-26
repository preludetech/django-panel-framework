"""Form widgets the framework swaps in for Django's defaults."""

from __future__ import annotations

import os
from collections.abc import Mapping

from django import forms
from django.db import models
from django.db.models.fields import BLANK_CHOICE_DASH

__all__ = [
    "SEARCH_SUFFIX",
    "CountedTextInput",
    "CountedTextarea",
    "GridPosition",
    "PanelClearableFileInput",
    "PositionPicker",
    "SearchChoiceInput",
    "SegmentedControl",
    "SliderInput",
]

#: Appended to a search field's name to name its text box and the query
#: parameter that carries the term.
SEARCH_SUFFIX = "__search"


class PanelClearableFileInput(forms.ClearableFileInput):
    """A file input that names the current file without linking to it."""

    template_name = "panel_framework/widgets/clearable_file_input.html"
    use_fieldset = False
    clear_checkbox_label = "Remove"
    initial_text = "Current file:"

    def is_initial(self, value: object) -> bool:
        # Not `.url`: on private storage reading it signs a URL, and a
        # storage with no URL support raises.
        return bool(getattr(value, "name", ""))

    def get_context(
        self, name: str, value: object, attrs: dict[str, object] | None
    ) -> dict[str, object]:
        context = super().get_context(name, value, attrs)
        # The basename alone: the full name is the storage key.
        context["widget"]["current_file_name"] = (
            os.path.basename(getattr(value, "name", ""))
            if self.is_initial(value)
            else ""
        )
        # Django leaves the Remove tick in the attrs the file input
        # prints; it belongs on the checkbox alone.
        context["widget"]["checked"] = context["widget"]["attrs"].pop("checked", False)
        # Django builds the checkbox id from the field name alone, so two
        # forms on one page with the same field would share it. The file
        # input's id carries the form's prefix and auto_id.
        input_id = context["widget"]["attrs"].get("id")
        if input_id:
            context["widget"]["checkbox_id"] = f"{input_id}_clear"
        return context


class _DrawnRadioSelect(forms.RadioSelect):
    """A radio group drawn as a control of its own, which may leave choices out."""

    def use_required_attribute(self, initial: object) -> bool:
        # htmx would not post a form holding an unpicked required radio, so a
        # live form would stop saving; the server's error is the one report.
        return False

    def draws(self, option: dict[str, object]) -> bool:
        raise NotImplementedError

    def optgroups(
        self, name: str, value: list[str], attrs: dict[str, object] | None = None
    ) -> list[tuple[str | None, list[dict[str, object]], int | None]]:
        return [
            (group, [option for option in options if self.draws(option)], index)
            for group, options, index in super().optgroups(name, value, attrs)
        ]


class SegmentedControl(_DrawnRadioSelect):
    """A choice drawn as one joined row. Django's own "---------" choice is not
    drawn; an empty choice worded any other way is."""

    template_name = "panel_framework/widgets/segmented_control.html"

    def draws(self, option: dict[str, object]) -> bool:
        return not (
            option["value"] == "" and option["label"] == BLANK_CHOICE_DASH[0][1]
        )


class GridPosition(models.TextChoices):
    """One of nine places in a 3x3 grid, listed row by row."""

    TOP_LEFT = "top_left", "Top left"
    TOP_CENTRE = "top_centre", "Top centre"
    TOP_RIGHT = "top_right", "Top right"
    MIDDLE_LEFT = "middle_left", "Middle left"
    MIDDLE_CENTRE = "middle_centre", "Middle centre"
    MIDDLE_RIGHT = "middle_right", "Middle right"
    BOTTOM_LEFT = "bottom_left", "Bottom left"
    BOTTOM_CENTRE = "bottom_centre", "Bottom centre"
    BOTTOM_RIGHT = "bottom_right", "Bottom right"


class PositionPicker(_DrawnRadioSelect):
    """A `GridPosition` choice drawn as a 3x3 grid. The arrow keys move across
    the grid, and pressing the picked cell of an optional field clears it. No
    empty choice is drawn."""

    template_name = "panel_framework/widgets/position_picker.html"

    def draws(self, option: dict[str, object]) -> bool:
        return option["value"] != ""

    def value_omitted_from_data(
        self, data: Mapping[str, object], files: Mapping[str, object], name: str
    ) -> bool:
        # A cleared picker posts nothing, and Django would then keep a model
        # field's default over the empty value.
        return False


class SliderInput(forms.NumberInput):
    """A number drawn as a slider, with its value and `unit` in words beside it.
    `min`, `max` and `step` come from the field. A slider cannot be empty, so
    give the field an initial value within its range."""

    input_type = "range"
    template_name = "panel_framework/widgets/slider_input.html"

    def __init__(self, unit: str = "", attrs: dict[str, object] | None = None) -> None:
        super().__init__(attrs)
        self.unit = unit

    def get_context(
        self, name: str, value: object, attrs: dict[str, object] | None
    ) -> dict[str, object]:
        context = super().get_context(name, value, attrs)
        shown = context["widget"]["value"]
        value_text = ""
        if shown is not None:
            value_text = f"{shown} {self.unit}" if self.unit else str(shown)
            context["widget"]["attrs"]["aria-valuetext"] = value_text
        context["widget"]["unit"] = self.unit
        context["widget"]["value_text"] = value_text
        return context


def _one_line_break(text: str) -> str:
    """A textarea submits CRLF, which would count each line break twice."""
    return text.replace("\r\n", "\n")


def _count_text(count: int, limit: int) -> str:
    over = count - limit
    if over <= 0:
        return f"{count} of {limit} characters"
    return (
        f"{over} {'character' if over == 1 else 'characters'} over the limit of {limit}"
    )


class _CountedText(forms.Widget):
    """What the counted text widgets share."""

    template_name = "panel_framework/widgets/counted_text.html"
    #: The template of the control the count sits under.
    control_template_name: str

    def __init__(self, limit: int, attrs: dict[str, object] | None = None) -> None:
        super().__init__(attrs)
        self.limit = limit

    def value_from_datadict(
        self, data: Mapping[str, object], files: Mapping[str, object], name: str
    ) -> object:
        value = super().value_from_datadict(data, files, name)
        return _one_line_break(value) if isinstance(value, str) else value

    def get_context(
        self, name: str, value: object, attrs: dict[str, object] | None
    ) -> dict[str, object]:
        context = super().get_context(name, value, attrs)
        count = len(_one_line_break(context["widget"]["value"] or "").strip())
        control_attrs = context["widget"]["attrs"]
        input_id = control_attrs.get("id")
        if input_id:
            limit_id = f"{input_id}_limit"
            described = control_attrs.get("aria-describedby")
            control_attrs["aria-describedby"] = (
                f"{described} {limit_id}" if described else limit_id
            )
            context["widget"]["limit_id"] = limit_id
        context["widget"]["control_template_name"] = self.control_template_name
        context["widget"]["limit"] = self.limit
        context["widget"]["over"] = count > self.limit
        context["widget"]["count_text"] = _count_text(count, self.limit)
        return context


class CountedTextInput(_CountedText, forms.TextInput):
    """A one-line text box with a count under it that warns past `limit`. It
    counts what `CharField` saves, without outer whitespace, and caps nothing.
    A form may set `limit` on its own widget."""

    control_template_name = forms.TextInput.template_name


class CountedTextarea(_CountedText, forms.Textarea):
    """`CountedTextInput` over several lines. A line break counts one."""

    control_template_name = forms.Textarea.template_name


class SearchChoiceInput(forms.Widget):
    """A text box that searches for a row and a hidden input that holds the
    chosen pk. The text box asks `search_url` for options as the user types;
    without a `search_url` it is a plain text box beside the pk."""

    template_name = "panel_framework/widgets/search_choice_input.html"
    use_fieldset = False

    #: The action URL the options come from, set by the action that renders
    #: the field.
    search_url = ""
    #: A selector for the inputs the search request must carry besides the
    #: text, such as the row a row-scoped action acts on.
    search_include = ""
    #: The chosen row's label, set by the field when it builds its bound field.
    selected_label = ""
    #: The shortest term the search answers, set by the field; the text box
    #: skips a request for anything shorter.
    min_term_length = 2
    #: Attributes for the hidden input, which holds the field's value and so is
    #: what fires `change` when a row is picked. `attrs` go on the text box.
    #: Assigned whole, never mutated: copies of the widget share the dict.
    value_attrs: dict[str, str] = {}

    @classmethod
    def listbox_id(cls, name: str) -> str:
        return f"{name}_search_listbox"

    def get_context(
        self, name: str, value: object, attrs: dict[str, object] | None
    ) -> dict[str, object]:
        context = super().get_context(name, value, attrs)
        context["widget"]["search_name"] = f"{name}{SEARCH_SUFFIX}"
        context["widget"]["listbox_id"] = self.listbox_id(name)
        context["widget"]["label"] = self.selected_label
        context["widget"]["search_url"] = self.search_url
        context["widget"]["search_include"] = self.search_include
        context["widget"]["min_term_length"] = self.min_term_length
        context["widget"]["value_attrs"] = self.value_attrs
        return context
