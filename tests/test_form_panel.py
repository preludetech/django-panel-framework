"""Tests for FormPanel: one form in a panel, its fields in the body and its
submit in the card footer."""

from __future__ import annotations

import json

import lxml.html
import pytest

from django import forms
from django.contrib.sites.models import Site
from django.core.exceptions import ImproperlyConfigured
from django.http import HttpResponse
from django.template.loader import render_to_string
from django.test import RequestFactory

from panel_framework.actions import (
    INLINE_FORM_TEMPLATE,
    EditAction,
    FormPanelAction,
    PanelAction,
    changed_response,
)
from panel_framework.context import PanelContext
from panel_framework.panels import FormPanel
from tests.helpers import make_stub
from tests.stub_panels import RecordingCapabilityConfig, _stub_live_form_class
from tests.view_helpers import fetch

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


class _LiveNamePanel(_NamePanel):
    live = True


class _FileForm(forms.Form):
    picture = forms.FileField()


class _FileFieldAction(_InlineNameAction):
    form_class = _FileForm


class _MessagingAction(EditAction):
    success_message = "Saved"
    renders_in_footer = False
    inline_form_id = "stub-name-form"
    template_name = INLINE_FORM_TEMPLATE

    def __init__(self) -> None:
        super().__init__(_stub_live_form_class(), "Rename", make_stub())

    def has_permission(self, ctx: PanelContext) -> bool:
        return True


class _EventAction(_InlineNameAction):
    success_events = ("name_changed",)


def _live_panel(action: type[FormPanelAction], events: tuple[str, ...] = ()) -> type:
    class _Panel(FormPanel):
        live = True
        refresh_events = events

        def get_actions(self) -> list[PanelAction]:
            return [action()]

    return _Panel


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


def _live_form_url(stub_pk: object) -> str:
    return f"stubs/{stub_pk}/__tabs/editor/__areas/main/__actions/edit"


def test_a_live_panel_carries_the_live_form_component_on_its_section() -> None:
    document = _render(_LiveNamePanel)

    (section,) = document.cssselect("section[data-panel]")
    assert section.get("x-data") == "liveForm"


def test_a_live_form_posts_on_the_save_event_with_a_hidden_live_field() -> None:
    document = _render(_LiveNamePanel)

    (form,) = document.cssselect("form")
    assert form.get("hx-trigger") == "liveSave"
    assert form.get("data-live-form") is not None
    assert form.cssselect("input[type='hidden'][name='live'][value='1']")


def test_a_live_form_queues_its_saves() -> None:
    document = _render(_LiveNamePanel)

    (form,) = document.cssselect("form")
    assert form.get("hx-sync") == "this:queue last"


def test_a_live_form_times_out_after_ten_seconds() -> None:
    document = _render(_LiveNamePanel)

    (form,) = document.cssselect("form")
    assert form.get("hx-request") == '{"timeout": 10000}'


def test_a_live_form_disables_nothing() -> None:
    document = _render(_LiveNamePanel)

    (form,) = document.cssselect("form")
    assert form.get("hx-disabled-elt") is None
    assert form.get("hx-indicator") is None


def test_a_live_form_does_not_refocus() -> None:
    document = _render(_LiveNamePanel)

    (form,) = document.cssselect("form")
    assert form.get("x-data") is None
    assert form.get("data-refocus-id") is None


def test_a_live_panels_save_button_is_inside_noscript() -> None:
    panel = _bind(_LiveNamePanel)
    html = render_to_string(
        panel.template_name, panel.get_context_data(), request=panel.request
    )

    # lxml leaves a <noscript>'s content as text, so the button is searched for
    # in the raw markup.
    before, noscript, after = html.partition("<noscript>")
    assert 'type="submit"' not in before
    assert 'type="submit"' in after.partition("</noscript>")[0]
    assert noscript


def test_a_live_panel_has_a_status_line() -> None:
    document = _render(_LiveNamePanel)

    assert document.cssselect("[data-live-status]")


def test_a_live_panel_has_a_status_region() -> None:
    document = _render(_LiveNamePanel)

    assert document.cssselect("[role='status'][data-live-status-region]")


def test_a_live_panel_has_a_retry_button_with_the_retry_icon_in_its_status() -> None:
    document = _render(_LiveNamePanel)

    button = document.cssselect("button[data-live-retry]")[0]
    assert button.get("x-on:click") == "retry"
    assert button.get("x-show") == "isFailed"
    retry_icon = lxml.html.fragment_fromstring(
        render_to_string("panel_framework/icons/retry.html"), create_parent="div"
    )
    drawn = {path.get("d") for path in button.cssselect("svg path")}
    assert drawn == {path.get("d") for path in retry_icon.cssselect("path")}


def test_a_panel_that_is_not_live_renders_the_submit_button_and_no_status() -> None:
    document = _render(_NamePanel)

    (section,) = document.cssselect("section[data-panel]")
    assert section.get("x-data") is None
    assert document.cssselect("button[type='submit']")
    assert document.cssselect("[data-live-status]") == []
    assert document.cssselect("form input[name='live']") == []


def test_a_valid_live_save_answers_204_with_the_actions_event(
    mock_site_context: Site,
) -> None:
    stub = make_stub()

    response = fetch(
        _live_form_url(stub.pk),
        method="post",
        data={"name": "Renamed", "kind": "b", "sat_score": "", "live": "1"},
        htmx=True,
    )

    assert response.status_code == 204
    assert "stubLiveSaved" in json.loads(response["HX-Trigger"])


def test_an_invalid_live_save_answers_422_with_the_live_form(
    mock_site_context: Site,
) -> None:
    stub = make_stub()

    response = fetch(
        _live_form_url(stub.pk),
        method="post",
        data={"name": "", "kind": "a", "sat_score": "", "live": "1"},
        htmx=True,
    )

    document = lxml.html.fromstring(response.content.decode())
    assert response.status_code == 422
    assert "This field is required." in response.content.decode()
    assert document.cssselect("form[data-live-form] input[name='live']")


def test_an_invalid_live_save_marks_the_field_invalid_with_its_error(
    mock_site_context: Site,
) -> None:
    stub = make_stub(name="Taken")
    other = make_stub(name="Other")

    response = fetch(
        _live_form_url(other.pk),
        method="post",
        data={"name": stub.name, "kind": "a", "sat_score": "", "live": "1"},
        htmx=True,
    )

    document = lxml.html.fromstring(response.content.decode())
    assert response.status_code == 422
    (field,) = document.cssselect("#id_name")
    assert field.get("aria-invalid") == "true"
    assert document.cssselect("#id_name_error")


def test_a_plain_live_save_redirects_back_to_the_page(
    mock_site_context: Site,
) -> None:
    stub = make_stub()

    response = fetch(
        _live_form_url(stub.pk),
        method="post",
        data={"name": "Renamed", "kind": "a", "sat_score": "", "live": "1"},
    )

    assert response.status_code == 303
    stub.refresh_from_db()
    assert stub.name == "Renamed"


def test_a_live_form_with_a_file_field_is_misconfigured() -> None:
    with pytest.raises(ImproperlyConfigured, match="cannot hold a file field"):
        _bind(_live_panel(_FileFieldAction)).get_context_data()


def test_a_live_edit_action_with_a_success_message_is_misconfigured() -> None:
    with pytest.raises(ImproperlyConfigured, match="must not set success_message"):
        _bind(_live_panel(_MessagingAction)).get_context_data()


def test_a_live_panel_refreshing_on_its_own_actions_event_is_misconfigured() -> None:
    panel_class = _live_panel(_EventAction, events=("name_changed",))

    with pytest.raises(ImproperlyConfigured, match="would replace itself"):
        _bind(panel_class).get_context_data()


def test_a_live_panel_refreshing_on_another_event_renders() -> None:
    panel_class = _live_panel(_EventAction, events=("other_changed",))

    assert _bind(panel_class).get_context_data()["live"] is True
