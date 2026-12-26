from collections.abc import Callable

import lxml.html
import pytest

from django import forms
from django.template.loader import render_to_string


class _FlagForm(forms.Form):
    name = forms.CharField()
    verified = forms.BooleanField(required=False, help_text="Checked by a person.")


def _modal(form: forms.Form) -> lxml.html.HtmlElement:
    return lxml.html.fromstring(
        render_to_string(
            "panel_framework/modal/form.html",
            {
                "form": form,
                "form_title": "Add",
                "action_url": "/x",
                "submit_buttons": [],
            },
        )
    )


def _field_error(form: forms.Form) -> str:
    return render_to_string(
        "panel_framework/partials/field_error.html",
        {"field": form["name"], "extra_class": "mt-1"},
    )


def _inline(form: forms.Form) -> lxml.html.HtmlElement:
    return lxml.html.fromstring(
        render_to_string(
            "panel_framework/partials/inline_record_form.html",
            {"form": form, "action_url": "/x", "form_id": "stub-form"},
        )
    )


@pytest.mark.parametrize("render", [_modal, _inline])
def test_a_checkbox_sits_before_its_label_on_one_row(
    render: Callable[[forms.Form], lxml.html.HtmlElement],
) -> None:
    document = render(_FlagForm())

    (checkbox,) = document.cssselect("input[name='verified']")
    row = checkbox.getparent()
    label = row.cssselect("label[for='id_verified']")
    assert label, "the label shares the checkbox's row"
    children = list(row)
    assert children.index(checkbox) < children.index(label[0])
    assert label[0].text_content().strip() == "Verified"


@pytest.mark.parametrize("render", [_modal, _inline])
def test_a_text_field_keeps_its_label_above(
    render: Callable[[forms.Form], lxml.html.HtmlElement],
) -> None:
    document = render(_FlagForm())

    (field,) = document.cssselect("input[name='name']")
    label = field.getprevious()
    assert label is not None
    assert label.tag == "label"
    assert label.get("for") == "id_name"


@pytest.mark.parametrize("render", [_modal, _inline])
def test_a_checkbox_keeps_its_help_text(
    render: Callable[[forms.Form], lxml.html.HtmlElement],
) -> None:
    document = render(_FlagForm())

    (help_text,) = document.cssselect("#id_verified_helptext")
    assert help_text.text_content().strip() == "Checked by a person."


def test_one_element_holds_a_field_errors_id_role_and_extra_class() -> None:
    fragment = lxml.html.fragment_fromstring(
        _field_error(_FlagForm({})), create_parent="body"
    )

    (error,) = fragment
    assert error.get("id") == "id_name_error"
    assert error.get("role") == "alert"
    assert error.get("class") == "mt-1"
    assert error.text_content().strip() == "This field is required."
    (callout,) = error.xpath(".//*[@data-tone='error']")
    assert callout.xpath(".//svg") == []


def test_a_field_without_an_error_renders_nothing() -> None:
    assert _field_error(_FlagForm()).strip() == ""


class _GroupForm(forms.Form):
    colour = forms.ChoiceField(
        choices=[("r", "Red"), ("b", "Blue")],
        widget=forms.RadioSelect,
        required=False,
        help_text="Used on the banner.",
    )
    sizes = forms.MultipleChoiceField(
        choices=[("s", "Small")], widget=forms.CheckboxSelectMultiple
    )
    days = forms.MultipleChoiceField(
        choices=[("m", "Monday")],
        widget=forms.CheckboxSelectMultiple,
        required=False,
    )
    title = forms.CharField()

    no_optional_marker = ("days",)


def _group(form: forms.Form, name: str) -> lxml.html.HtmlElement:
    (group,) = _inline(form).cssselect(f"fieldset[data-field-group='id_{name}']")
    return group


def test_a_group_field_is_a_fieldset_named_by_its_legend() -> None:
    group = _group(_GroupForm(), "colour")

    (legend,) = group.cssselect(":scope > legend")
    assert legend.text_content().startswith("Colour")
    assert group.get("aria-describedby") == "id_colour_helptext"
    assert group.get("id") is None
    assert len(group.cssselect("input[type='radio']")) == 2
    assert group.xpath("ancestor::div[1]//*[@id='id_colour_helptext']")


def test_a_group_in_error_is_described_by_its_help_and_its_error() -> None:
    form = _GroupForm({"colour": "nope"})

    group = _group(form, "colour")

    assert group.get("aria-describedby") == "id_colour_helptext id_colour_error"
    assert group.xpath("ancestor::div[1]//*[@id='id_colour_error']")
    assert group.cssselect("input[aria-describedby]") == []


def test_a_group_with_nothing_to_describe_it_names_no_description() -> None:
    assert _group(_GroupForm(), "sizes").get("aria-describedby") is None


@pytest.mark.parametrize(
    ("name", "marked"),
    [("colour", True), ("sizes", False), ("days", False)],
)
def test_a_legend_says_when_its_group_can_stay_blank(name: str, marked: bool) -> None:
    (legend,) = _group(_GroupForm(), name).cssselect(":scope > legend")

    assert ("(optional)" in legend.text_content()) is marked


def test_a_text_field_is_not_a_group() -> None:
    document = _inline(_GroupForm())

    (field,) = document.cssselect("input[name='title']")
    assert field.getprevious().tag == "label"
    assert not field.xpath("ancestor::fieldset")
