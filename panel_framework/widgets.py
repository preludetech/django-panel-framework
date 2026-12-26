"""Form widgets the framework swaps in for Django's defaults."""

from __future__ import annotations

import os

from django import forms
from django.db.models.fields import BLANK_CHOICE_DASH

__all__ = [
    "SEARCH_SUFFIX",
    "PanelClearableFileInput",
    "SearchChoiceInput",
    "SegmentedControl",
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


class SegmentedControl(forms.RadioSelect):
    """A choice drawn as one joined row. Django's own "---------" choice is not
    drawn; an empty choice worded any other way is."""

    template_name = "panel_framework/widgets/segmented_control.html"

    def use_required_attribute(self, initial: object) -> bool:
        # htmx would not post a form holding an unpicked required radio, so a
        # live form would stop saving; the server's error is the one report.
        return False

    def optgroups(
        self, name: str, value: list[str], attrs: dict[str, object] | None = None
    ) -> list[tuple[str | None, list[dict[str, object]], int | None]]:
        dash = BLANK_CHOICE_DASH[0][1]
        groups = []
        for group, options, index in super().optgroups(name, value, attrs):
            drawn = [
                option
                for option in options
                if not (option["value"] == "" and option["label"] == dash)
            ]
            groups.append((group, drawn, index))
        return groups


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
