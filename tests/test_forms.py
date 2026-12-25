"""Tests for the framework's dialog forms."""

from __future__ import annotations

from typing import cast

import lxml.html
import pytest

from django import forms
from django.template.loader import render_to_string
from django.test import RequestFactory

from panel_framework.forms import REASON_LENGTH, ReasonForm, marked_label

CHOICES = [("moved", "Moved away"), ("other", "Other")]


def _choice_field(form: ReasonForm) -> forms.ChoiceField:
    return cast(forms.ChoiceField, form.fields["reason_choice"])


def test_a_subclass_can_override_the_label_and_help_text() -> None:
    class StubReasonForm(ReasonForm):
        reason_label = "Why?"
        reason_help_text = "Visible to admins."

    field = StubReasonForm().fields["reason"]

    assert field.label == "Why?"
    assert field.help_text == "Visible to admins."


def test_the_reason_field_is_optional_and_stripped() -> None:
    form = ReasonForm({"reason": "  Moved away  "})

    assert form.is_valid()
    assert form.cleaned_data["reason"] == "Moved away"
    assert ReasonForm({}).is_valid()


def test_a_reason_over_the_limit_is_invalid() -> None:
    assert ReasonForm({"reason": "x" * REASON_LENGTH}).is_valid()
    assert not ReasonForm({"reason": "x" * (REASON_LENGTH + 1)}).is_valid()


def test_a_subclass_can_set_the_longest_reason_it_takes() -> None:
    class ShortReasonForm(ReasonForm):
        reason_max_length = 10

    assert ShortReasonForm({"reason": "x" * 10}).is_valid()
    assert not ShortReasonForm({"reason": "x" * 11}).is_valid()
    assert ShortReasonForm().fields["reason"].widget.attrs["maxlength"] == "10"


def test_a_subclass_can_reword_each_label() -> None:
    class WordedForm(ReasonForm):
        reason_label = "a"
        reason_required_label = "b"
        reason_choice_label = "c"
        reason_choice_placeholder = "d"
        reason_detail_label = "e"
        reason_detail_required_label = "f"

    assert WordedForm().fields["reason"].label == "a"
    assert WordedForm(required=True).fields["reason"].label == "b"
    assert WordedForm(choices=CHOICES).fields["reason"].label == "e"
    assert WordedForm(required=True, choices=CHOICES).fields["reason"].label == "f"
    choice = _choice_field(WordedForm(choices=CHOICES))
    assert choice.label == "c"
    assert next(iter(choice.choices)) == ("", "d")


def test_the_choice_select_starts_with_an_empty_placeholder_option() -> None:
    choice = _choice_field(ReasonForm(choices=CHOICES))

    assert [value for value, _label in choice.choices] == ["", "moved", "other"]


@pytest.mark.parametrize("data", [{"reason": ""}, {"reason": "   "}, {}])
def test_a_required_reason_refuses_empty_whitespace_only_and_missing_text(
    data: dict[str, str],
) -> None:
    form = ReasonForm(data, required=True)

    assert not form.is_valid()
    assert "reason" in form.errors


@pytest.mark.parametrize("value", ["", "unknown"])
def test_an_empty_or_unknown_choice_is_a_field_error(value: str) -> None:
    form = ReasonForm({"reason_choice": value}, choices=CHOICES)

    assert not form.is_valid()
    assert "reason_choice" in form.errors


def test_a_listed_choice_is_cleaned() -> None:
    form = ReasonForm({"reason_choice": "moved"}, choices=CHOICES)

    assert form.is_valid()
    assert form.cleaned_data["reason_choice"] == "moved"


def test_no_field_renders_the_required_attribute_and_required_ones_are_aria_required() -> (
    None
):
    html = str(ReasonForm(required=True, choices=CHOICES))

    assert " required" not in html
    assert html.count('aria-required="true"') == 2
    assert "aria-required" not in str(ReasonForm())


class _TwoFieldForm(forms.Form):
    name = forms.CharField()
    nickname = forms.CharField()


class _HeadedForm(_TwoFieldForm):
    field_headings = {"nickname": "Extras"}


def _render_default_form(form: forms.Form) -> lxml.html.HtmlElement:
    html = render_to_string("panel_framework/partials/form.html", {"form": form})
    return lxml.html.fragment_fromstring(html, create_parent="div")


def test_the_default_form_renders_a_heading_before_the_named_field() -> None:
    document = _render_default_form(_HeadedForm())

    (heading,) = document.cssselect("[data-testid='form-heading']")
    next_input = heading.getnext().cssselect("input")[0]
    assert heading.tag == "h3"
    assert heading.text_content() == "Extras"
    assert next_input.get("name") == "nickname"


def test_the_default_form_renders_no_heading_without_field_headings() -> None:
    document = _render_default_form(_TwoFieldForm())

    assert document.cssselect("[data-testid='form-heading']") == []


class _MarkedForm(forms.Form):
    no_optional_marker = ("needed_later",)

    nickname = forms.CharField(label="Nickname", required=False)
    name = forms.CharField(label="Name")
    agreed = forms.BooleanField(label="Agreed", required=False)
    code = forms.CharField(label="Code", required=False, disabled=True)
    token = forms.CharField(label="Token", required=False, widget=forms.HiddenInput)
    needed_later = forms.CharField(label="Needed later", required=False)


def test_an_optional_field_is_marked_as_optional() -> None:
    assert marked_label(_MarkedForm()["nickname"]) == "Nickname (optional)"


@pytest.mark.parametrize("name", ["name", "agreed", "code", "token", "needed_later"])
def test_a_field_that_cannot_simply_stay_blank_keeps_its_bare_label(
    name: str,
) -> None:
    field = _MarkedForm()[name]

    assert marked_label(field) == field.label


def test_a_form_instance_can_name_the_fields_that_take_no_marker() -> None:
    form = _MarkedForm()
    form.no_optional_marker = ("nickname",)

    assert marked_label(form["nickname"]) == "Nickname"


def _label_texts(template_name: str, context: dict[str, object]) -> dict[str, str]:
    """The text of each `<label>` in the rendered template, by its `for`."""
    # `request` goes in the context, not to the renderer, so no context
    # processor runs and no query is made.
    html = render_to_string(
        template_name, {**context, "request": RequestFactory().get("/")}
    )
    return {
        label.get("for", ""): " ".join(label.text_content().split())
        for label in lxml.html.fromstring(html).iter("label")
    }


def test_a_form_field_marks_its_label_before_the_suffix() -> None:
    form = _MarkedForm()

    labels = _label_texts("panel_framework/partials/form.html", {"form": form})

    assert labels["id_nickname"] == f"Nickname (optional){form.label_suffix}"
    assert labels["id_name"] == f"Name{form.label_suffix}"
    assert labels["id_agreed"] == "Agreed"


def test_the_bulk_picker_marks_an_optional_field_in_its_label() -> None:
    labels = _label_texts(
        "panel_framework/partials/bulk_picker.html",
        {"form": _MarkedForm(), "action_url": "/run", "selection": None},
    )

    assert labels["id_nickname"] == "Nickname (optional)"
    assert labels["id_name"] == "Name"
