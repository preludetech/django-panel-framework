"""Form widgets the framework swaps in for Django's defaults."""

from __future__ import annotations

import os
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass

from django import forms
from django.db import models
from django.db.models.fields import BLANK_CHOICE_DASH
from django.forms.models import ModelChoiceIteratorValue

from panel_framework.tiles import Tile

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
    "Swatch",
    "SwatchPicker",
    "TileMultiplePicker",
    "TilePicker",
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


class _ClearableRadioSelect(_DrawnRadioSelect):
    """A drawn radio group whose pick can be cleared by pressing it again."""

    def value_omitted_from_data(
        self, data: Mapping[str, object], files: Mapping[str, object], name: str
    ) -> bool:
        # A cleared picker posts nothing, and Django would then keep a model
        # field's default over the empty value.
        return False


class PositionPicker(_ClearableRadioSelect):
    """A `GridPosition` choice drawn as a 3x3 grid. The arrow keys move across
    the grid, and pressing the picked cell of an optional field clears it. No
    empty choice is drawn."""

    template_name = "panel_framework/widgets/position_picker.html"

    def draws(self, option: dict[str, object]) -> bool:
        return option["value"] != ""


#: What a tile picker with no choices says unless it is told otherwise.
NOTHING_TO_CHOOSE = "Nothing to choose from yet"


class _TilePickerMixin(forms.widgets.ChoiceWidget):
    """What the tile pickers share. `get_tile` is read from a model choice's row,
    or from the value of a fixed choice."""

    template_name = "panel_framework/widgets/tile_picker.html"

    def __init__(
        self,
        attrs: dict[str, object] | None = None,
        choices: Iterable[tuple[object, str]] = (),
        *,
        get_tile: Callable[..., Tile] = lambda choice: Tile(""),
        empty_message: str = NOTHING_TO_CHOOSE,
    ) -> None:
        super().__init__(attrs, choices)
        self.get_tile = get_tile
        self.empty_message = empty_message

    def use_required_attribute(self, initial: object) -> bool:
        # htmx would not post a form holding an unpicked required radio, so a
        # live form would stop saving; the server's error is the one report.
        return False

    def value_omitted_from_data(
        self, data: Mapping[str, object], files: Mapping[str, object], name: str
    ) -> bool:
        # A picker with nothing picked posts nothing, and Django would then keep
        # a model field's default over the empty value.
        return False

    def optgroups(
        self, name: str, value: list[str], attrs: dict[str, object] | None = None
    ) -> list[tuple[str | None, list[dict[str, object]], int | None]]:
        groups = []
        for group, options, index in super().optgroups(name, value, attrs):
            # No blank tile: unpicking is how the field is emptied.
            options = [option for option in options if option["value"] != ""]
            for option in options:
                choice = option["value"]
                option["tile"] = self.get_tile(
                    choice.instance
                    if isinstance(choice, ModelChoiceIteratorValue)
                    else choice
                )
            if options:
                groups.append((group, options, index))
        return groups

    def get_context(
        self, name: str, value: object, attrs: dict[str, object] | None
    ) -> dict[str, object]:
        context = super().get_context(name, value, attrs)
        # The inputs are not on show, so the first button takes the focus.
        context["widget"]["autofocus"] = context["widget"]["attrs"].pop(
            "autofocus", False
        )
        for _, options, _ in context["widget"]["optgroups"]:
            for option in options:
                option["attrs"].pop("autofocus", None)
        context["widget"]["empty_message"] = self.empty_message
        return context


class TilePicker(_TilePickerMixin, forms.RadioSelect):
    """Picks one choice by its picture. Pressing the picked tile of an optional
    field unpicks it."""


class TileMultiplePicker(_TilePickerMixin, forms.CheckboxSelectMultiple):
    """Picks several choices by their pictures."""


#: A colour written as "#rrggbb".
HEX_COLOUR = re.compile(r"#[0-9a-fA-F]{6}")

# No swatch key may start with "#", and this is no hex, so it names Custom alone.
_CUSTOM_VALUE = "#custom"
_CUSTOM_SUFFIX = "__custom"


@dataclass(frozen=True)
class Swatch:
    """One named colour choice. The key is what is stored, so it may not read as
    a hex; the colour goes into a `style` attribute, so it may be nothing but
    "#rrggbb"."""

    key: str
    name: str
    colour: str

    def __post_init__(self) -> None:
        if not self.key or self.key.startswith("#"):
            raise ValueError(f"A swatch key cannot be {self.key!r}.")
        if not HEX_COLOUR.fullmatch(self.colour):
            raise ValueError(f"A swatch colour is #rrggbb, not {self.colour!r}.")


class SwatchPicker(_ClearableRadioSelect):
    """Named colours drawn as discs, with `allow_custom` also a Custom choice
    that takes the colour of a colour input. The value is a swatch key or a
    hex. Pressing the pick of an optional field again clears it. The colour
    input posts under its own name and counts only while Custom is picked."""

    template_name = "panel_framework/widgets/swatch_picker.html"
    #: The value the form started from, which `SwatchField` sets.
    stored: str = ""

    def __init__(
        self,
        swatches: Iterable[Swatch] = (),
        allow_custom: bool = False,
        attrs: dict[str, object] | None = None,
    ) -> None:
        super().__init__(attrs)
        self.swatches = tuple(swatches)
        self.allow_custom = allow_custom

    @property
    def unoffered(self) -> str:
        """The stored value when it is a choice no longer, else empty. It is
        drawn after the swatches, or a save of the form would wipe it."""
        if any(swatch.key == self.stored for swatch in self.swatches):
            return ""
        if self.allow_custom and self.stored.startswith("#"):
            return ""
        return self.stored

    def draws(self, option: dict[str, object]) -> bool:
        return True

    def optgroups(
        self, name: str, value: list[str], attrs: dict[str, object] | None = None
    ) -> list[tuple[str | None, list[dict[str, object]], int | None]]:
        choices = [(swatch.key, swatch.name) for swatch in self.swatches]
        if self.unoffered:
            choices.append((self.unoffered, self.unoffered))
        if self.allow_custom:
            choices.append((_CUSTOM_VALUE, "Custom"))
        self.choices = choices
        return super().optgroups(name, value, attrs)

    def create_option(
        self,
        name: str,
        value: str,
        label: str,
        selected: bool,
        index: int,
        subindex: int | None = None,
        attrs: dict[str, object] | None = None,
    ) -> dict[str, object]:
        option = super().create_option(
            name, value, label, selected, index, subindex, attrs
        )
        option["is_custom"] = value == _CUSTOM_VALUE
        option["is_unoffered"] = value == self.unoffered
        # A value that is no swatch has a colour only when it is a hex itself.
        option["colour"] = next(
            (swatch.colour for swatch in self.swatches if swatch.key == value),
            value if HEX_COLOUR.fullmatch(value) else None,
        )
        return option

    def format_value(self, value: object) -> list[str]:
        if self.allow_custom and isinstance(value, str) and value.startswith("#"):
            value = _CUSTOM_VALUE
        return super().format_value(value)

    def value_from_datadict(
        self, data: Mapping[str, object], files: Mapping[str, object], name: str
    ) -> object:
        value = data.get(name)
        if value == _CUSTOM_VALUE:
            return data.get(f"{name}{_CUSTOM_SUFFIX}") or _CUSTOM_VALUE
        return value

    def get_context(
        self, name: str, value: object, attrs: dict[str, object] | None
    ) -> dict[str, object]:
        context = super().get_context(name, value, attrs)
        is_hex = isinstance(value, str) and HEX_COLOUR.fullmatch(value)
        context["widget"]["allow_custom"] = self.allow_custom
        context["widget"]["custom_name"] = f"{name}{_CUSTOM_SUFFIX}"
        context["widget"]["custom_colour"] = value if is_hex else "#000000"
        return context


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
