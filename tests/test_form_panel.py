"""Tests for FormPanel: one form in a panel, its fields in the body and its
submit in the card footer."""

from __future__ import annotations

import lxml.html
import pytest

from django import forms
from django.core.exceptions import ImproperlyConfigured
from django.http import HttpResponse
from django.template.loader import render_to_string
from django.test import RequestFactory

from panel_framework.actions import (
    INLINE_FORM_TEMPLATE,
    FormPanelAction,
    PanelAction,
    changed_response,
)
from panel_framework.context import PanelContext
from panel_framework.panels import FormPanel
from tests.stub_panels import RecordingCapabilityConfig

pytestmark = pytest.mark.django_db


class _NameForm(forms.Form):
    name = forms.CharField()
    note = forms.CharField(required=False)


class _InlineNameAction(FormPanelAction):
    label = "Rename"
    action_name = "rename"
    form_class = _NameForm
    template_name = INLINE_FORM_TEMPLATE
    renders_in_footer = False
    autofocus_first_field = False
    inline_form_id = "stub-name-form"

    def has_permission(self, ctx: PanelContext) -> bool:
        return True

    def form_valid(self, ctx: PanelContext, form: forms.BaseForm) -> HttpResponse:
        return changed_response({})


class _RefusedInlineNameAction(_InlineNameAction):
    def has_permission(self, ctx: PanelContext) -> bool:
        return False


class _InlineActionWithoutAFormId(_InlineNameAction):
    inline_form_id = ""


class _DialogNameAction(_InlineNameAction):
    """The same form as a dialog: its trigger renders in the footer."""

    action_name = "rename_in_dialog"
    template_name = FormPanelAction.template_name
    renders_in_footer = True
    inline_form_id = ""


class _NamePanel(FormPanel):
    title = "Name"

    def get_actions(self) -> list[PanelAction]:
        return [_InlineNameAction()]


class _SavePicturePanel(_NamePanel):
    submit_label = "Save picture"
    submit_loading_text = "Uploading…"


class _SurroundedNamePanel(_NamePanel):
    template_name = "panel_framework/test_form_panel_blocks.html"


class _DialogFirstPanel(FormPanel):
    title = "Name"

    def get_actions(self) -> list[PanelAction]:
        return [_DialogNameAction(), _InlineNameAction()]


class _DialogOnlyPanel(FormPanel):
    def get_actions(self) -> list[PanelAction]:
        return [_DialogNameAction()]


class _RefusedActionPanel(FormPanel):
    def get_actions(self) -> list[PanelAction]:
        return [_RefusedInlineNameAction()]


class _NoFormIdPanel(FormPanel):
    def get_actions(self) -> list[PanelAction]:
        return [_InlineActionWithoutAFormId()]


def _bind(panel_class: type[FormPanel]) -> FormPanel:
    return panel_class(
        PanelContext(
            request=RequestFactory().get("/p"),
            instance=None,
            base_url="/p",
            name="name",
            config=RecordingCapabilityConfig,
        )
    )


def _render(panel_class: type[FormPanel]) -> lxml.html.HtmlElement:
    panel = _bind(panel_class)
    return lxml.html.fromstring(
        render_to_string(
            panel.template_name, panel.get_context_data(), request=panel.request
        )
    )


def test_the_form_renders_in_the_body_posting_to_its_action() -> None:
    document = _render(_NamePanel)

    (form,) = document.cssselect("form")
    assert form.get("id") == "stub-name-form"
    assert form.get("hx-post") == "/p/__actions/rename"
    assert form.get("action") == "/p/__actions/rename"
    assert form.get("hx-target") == "#stub-name-form"
    assert [field.get("name") for field in form.cssselect("input[type='text']")] == [
        "name",
        "note",
    ]


def test_the_fields_stack_in_one_capped_width_column() -> None:
    document = _render(_NamePanel)

    (fields,) = document.cssselect("form [data-form-fields]")
    classes = fields.get("class").split()
    assert "flex-col" in classes
    assert "max-w-md" in classes
    assert [
        [control.get("name") for control in field.cssselect("input")]
        for field in fields.cssselect(".form-field")
    ] == [["name"], ["note"]]


def test_the_submit_sits_in_the_panel_footer_and_names_the_form() -> None:
    document = _render(_NamePanel)

    (button,) = document.cssselect("button[type='submit']")
    assert button.get("form") == "stub-name-form"
    assert button.get("id") == "stub-name-form-submit"
    assert "Save" in button.text_content()
    assert button.cssselect("[data-loading-label='Saving…']")
    # The button is outside the form, in the card's footer.
    assert document.cssselect("form button") == []
    (form,) = document.cssselect("form")
    assert form.get("hx-disabled-elt") == "#stub-name-form-submit"
    assert form.get("hx-indicator") == "#stub-name-form-submit"


def test_the_submit_takes_the_panels_label_and_loading_text() -> None:
    document = _render(_SavePicturePanel)

    (button,) = document.cssselect("button[type='submit']")
    assert "Save picture" in button.text_content()
    assert button.cssselect("[data-loading-label='Uploading…']")


def test_a_subclass_template_puts_content_before_and_after_the_form() -> None:
    document = _render(_SurroundedNamePanel)

    (form,) = document.cssselect("form")
    (before,) = document.cssselect("[data-testid='before-form']")
    (after,) = document.cssselect("[data-testid='after-form']")
    assert form.getparent() is before.getparent() is after.getparent()
    siblings = list(form.getparent())
    assert siblings.index(before) < siblings.index(form) < siblings.index(after)


def test_the_form_is_the_first_inline_action_and_a_dialog_action_keeps_its_trigger() -> (
    None
):
    panel = _bind(_DialogFirstPanel)

    assert isinstance(panel.get_form_action(), _InlineNameAction)
    context = panel.get_context_data()
    assert context["form_id"] == "stub-name-form"
    assert [type(action) for action in context["actions"]] == [_DialogNameAction]


@pytest.mark.parametrize(
    "panel_class",
    [_DialogOnlyPanel, _RefusedActionPanel],
    ids=["no_inline_action", "inline_action_not_available"],
)
def test_a_form_panel_with_no_available_inline_form_action_is_misconfigured(
    panel_class: type[FormPanel],
) -> None:
    with pytest.raises(ImproperlyConfigured, match=panel_class.__name__):
        _bind(panel_class).get_context_data()


def test_an_inline_form_action_without_a_form_id_is_misconfigured() -> None:
    with pytest.raises(ImproperlyConfigured, match="inline_form_id"):
        _bind(_NoFormIdPanel).get_context_data()
