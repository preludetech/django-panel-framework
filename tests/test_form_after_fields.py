"""A form dialog's region after its fields, which a field's change refreshes alone."""

from __future__ import annotations

from typing import cast

import lxml.html
import pytest

from django import forms
from django.db.models import Model, QuerySet
from django.http import Http404, HttpRequest, HttpResponse
from django.test import RequestFactory

from panel_framework.actions import (
    REFRESH_SUBMIT_NAME,
    FormPanelAction,
    changed_response,
)
from panel_framework.context import PanelContext
from tests.helpers import make_staff_user, make_stub
from tests.stub_models import StubModel
from tests.stub_panels import (
    RecordingCapabilityConfig,
    StubCountAction,
    StubMixedScopeAction,
)

pytestmark = pytest.mark.django_db

REGION = "#app-modal-after-fields"


class _RowCountAction(StubCountAction):
    action_name = "row_count"
    row_param = "item"

    def get_row_queryset(self, ctx: PanelContext) -> QuerySet[Model]:
        return cast(QuerySet[Model], StubModel.objects.filter(is_active=True))


class _PlainForm(forms.Form):
    name = forms.CharField()


class _DialogScopeAction(FormPanelAction):
    label = "Dialog scope"
    action_name = "dialog_scope"
    form_class = _PlainForm
    form_title = "Dialog scope"
    refresh_on_change = ("name",)

    def has_permission(self, ctx: PanelContext) -> bool:
        return True

    def form_valid(self, ctx: PanelContext, form: forms.BaseForm) -> HttpResponse:
        return changed_response({})


def _ctx(request: HttpRequest) -> PanelContext:
    return PanelContext(
        request=request,
        instance=None,
        base_url="/test",
        name="",
        config=RecordingCapabilityConfig,
    )


def _get(
    action: FormPanelAction, query: dict[str, str], trigger_name: str = ""
) -> lxml.html.HtmlElement:
    extra = {"HTTP_HX_TRIGGER_NAME": trigger_name} if trigger_name else {}
    request = RequestFactory().get("/", query, **extra)
    request.user = make_staff_user()
    response = action.render_fragment(_ctx(request))
    return lxml.html.fromstring(f"<div>{response.content.decode()}</div>")


def _post(action: FormPanelAction, data: dict[str, str]) -> lxml.html.HtmlElement:
    request = RequestFactory().post("/", data)
    request.user = make_staff_user()
    response = action.handle_submit(_ctx(request))
    return lxml.html.fromstring(f"<div>{response.content.decode()}</div>")


def test_the_region_renders_on_open_with_the_hooks_context() -> None:
    make_stub("Ada")

    document = _get(StubCountAction(), {})

    text = document.cssselect(f"{REGION} [data-match-count]")[0].text_content()
    assert text == '1 stubs match "".'


def test_the_region_follows_the_last_field_inside_the_form() -> None:
    document = _get(StubCountAction(), {})

    assert document.xpath(
        "//form//input[@name='note']/following::*[@id='app-modal-after-fields']"
    )


def test_the_region_announces_changes_politely() -> None:
    document = _get(StubCountAction(), {})

    assert document.cssselect(REGION)[0].get("aria-live") == "polite"


def test_an_invalid_refresh_builds_the_region_from_typed_values() -> None:
    make_stub("Ada Lovelace")
    make_stub("Ada Byron")

    document = _get(StubCountAction(), {"name": "ada", "note": ""})

    text = document.cssselect(f"{REGION} [data-match-count]")[0].text_content()
    assert text == '2 stubs match "ada".'


def test_a_refresh_with_an_invalid_form_shows_no_field_error() -> None:
    document = _get(StubCountAction(), {"name": ""})

    assert not document.cssselect("[aria-invalid='true']")
    assert not document.cssselect("[data-error-summary]")


def test_a_refresh_keeps_the_typed_value_in_the_field() -> None:
    document = _get(StubCountAction(), {"name": "ada"})

    assert document.cssselect("input[name='name']")[0].get("value") == "ada"


def test_the_refresh_field_targets_the_region_only() -> None:
    document = _get(StubCountAction(), {})

    (field,) = document.cssselect("input[name='name']")
    assert field.get("hx-target") == REGION
    assert field.get("hx-select") == REGION
    assert field.get("hx-swap") == "outerHTML"


def test_a_row_scoped_refresh_still_posts_its_row() -> None:
    row = make_stub("Host")

    document = _get(_RowCountAction(), {"item": str(row.pk), "name": "ho"})

    assert document.cssselect("input[type='hidden'][name='item']")[0].get(
        "value"
    ) == str(row.pk)


def test_a_row_scoped_refresh_for_a_missing_row_is_not_found() -> None:
    with pytest.raises(Http404):
        _get(_RowCountAction(), {"item": "0", "name": "ho"})


def test_an_action_without_the_options_has_no_region() -> None:
    document = _get(_DialogScopeAction(), {})

    assert not document.cssselect(REGION)


def test_an_action_without_the_options_refreshes_the_whole_dialog() -> None:
    document = _get(_DialogScopeAction(), {})

    (field,) = document.cssselect("input[name='name']")
    assert field.get("hx-target") == "#app-modal-body"
    assert field.get("hx-swap") == "innerHTML"
    assert field.get("hx-select") is None


def test_an_action_without_the_options_binds_nothing_on_an_invalid_refresh() -> None:
    document = _get(_DialogScopeAction(), {"name": ""})

    assert not document.cssselect("[aria-invalid='true']")


def test_the_noscript_refresh_keeps_the_typed_value() -> None:
    make_stub("Ada")

    document = _post(StubCountAction(), {"name": "ada", REFRESH_SUBMIT_NAME: "1"})

    assert document.cssselect("input[name='name']")[0].get("value") == "ada"


def test_the_noscript_refresh_renders_the_form_again() -> None:
    make_stub("Ada")

    document = _post(StubCountAction(), {"name": "ada", REFRESH_SUBMIT_NAME: "1"})

    assert document.cssselect("form")


def test_the_noscript_refresh_renders_the_region() -> None:
    make_stub("Ada")

    document = _post(StubCountAction(), {"name": "ada", REFRESH_SUBMIT_NAME: "1"})

    assert document.cssselect(f"{REGION} [data-match-count]")


def test_the_noscript_refresh_shows_no_error_summary() -> None:
    make_stub("Ada")

    document = _post(StubCountAction(), {"name": "ada", REFRESH_SUBMIT_NAME: "1"})

    assert not document.cssselect("[data-error-summary]")


def _field(document: lxml.html.HtmlElement, name: str) -> lxml.html.HtmlElement:
    return document.cssselect(f"[name='{name}']")[0]


def test_each_field_gets_the_attributes_of_its_own_scope() -> None:
    document = _get(StubMixedScopeAction(), {})

    assert _field(document, "kind").get("hx-target") == "#app-modal-body"
    assert _field(document, "kind").get("hx-select") is None
    assert _field(document, "name").get("hx-target") == REGION
    assert _field(document, "name").get("hx-select") == REGION
    assert _field(document, "extra").get("hx-get") is None


def test_the_hook_decides_per_request_which_fields_refresh() -> None:
    document = _get(StubMixedScopeAction(), {"with_extra": "1"})

    assert _field(document, "extra").get("hx-target") == REGION


def test_the_noscript_submits_follow_the_fields_the_hook_names() -> None:
    plain = _get(StubMixedScopeAction(), {})
    extended = _get(StubMixedScopeAction(), {"with_extra": "1"})

    assert len(plain.cssselect(f"button[name='{REFRESH_SUBMIT_NAME}']")) == 2
    assert len(extended.cssselect(f"button[name='{REFRESH_SUBMIT_NAME}']")) == 3


def test_a_request_from_an_after_fields_field_binds_the_invalid_form() -> None:
    make_stub("Ada")

    document = _get(
        StubMixedScopeAction(), {"name": "ada", "kind": ""}, trigger_name="name"
    )

    assert _field(document, "name").get("value") == "ada"
    assert not document.cssselect("[aria-invalid='true']")


def test_a_request_from_a_dialog_field_leaves_an_invalid_form_unbound() -> None:
    document = _get(
        StubMixedScopeAction(), {"name": "ada", "kind": ""}, trigger_name="kind"
    )

    assert _field(document, "name").get("value") is None


def test_a_request_from_a_dialog_field_binds_a_valid_form() -> None:
    document = _get(
        StubMixedScopeAction(), {"name": "ada", "kind": "b"}, trigger_name="kind"
    )

    assert _field(document, "name").get("value") == "ada"


def test_a_request_with_no_trigger_name_uses_the_class_scope() -> None:
    document = _get(StubMixedScopeAction(), {"name": "ada", "kind": ""})

    assert _field(document, "name").get("value") == "ada"
