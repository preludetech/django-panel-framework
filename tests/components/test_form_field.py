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
    assert "flex" in row.get("class", "").split()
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
