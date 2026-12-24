"""A dialog the server renders open (JavaScript off) takes focus itself and
leaves the page behind it inert; the same dialogs over htmx are unchanged."""

from __future__ import annotations

from typing import cast

import lxml.html
import pytest

from django import forms
from django.contrib.sites.models import Site
from django.db.models import Model, QuerySet
from django.http import HttpRequest, HttpResponse
from django.template.loader import render_to_string

from panel_framework.actions import (
    ConfirmAction,
    FormPanelAction,
    PanelAction,
    ReasonMixin,
    changed_response,
    refusal_response,
)
from panel_framework.context import PanelContext
from panel_framework.views import ListViewConfig, NavGroup
from tests.helpers import make_stub
from tests.stub_models import StubModel
from tests.stub_panels import RecordingCapabilityConfig, StubDataTable
from tests.view_helpers import call_view, fetch, make_request

pytestmark = pytest.mark.django_db

PAGE_URL = "/test-panel/framework/focus-stubs"
RETURN_URL = PAGE_URL + "?focus_stubs-kind=a"
CONFIRM_PATH = "focus-stubs/__actions/archive"
REFUSING_PATH = "focus-stubs/__actions/refuse"
REASON_PATH = "focus-stubs/__actions/retire"
MESSAGE_PATH = "focus-stubs/__actions/explain"
FORM_PATH = "focus-stubs/__actions/note"


class _ArchiveAction(ConfirmAction):
    label = "Archive"
    action_name = "archive"
    row_param = "item"
    template_name = "panel_framework/test_confirm_dialog.html"

    def has_permission(self, ctx: PanelContext) -> bool:
        return True

    def get_row_queryset(self, ctx: PanelContext) -> QuerySet[Model]:
        return cast(QuerySet[Model], StubModel.objects.all())

    def handle_submit(self, ctx: PanelContext) -> HttpResponse:
        return changed_response({})


class _RefusingAction(_ArchiveAction):
    label = "Refuse"
    action_name = "refuse"

    def get_context_data(self, ctx: PanelContext) -> dict[str, object]:
        return {**super().get_context_data(ctx), "refusal": "It is in use."}


class _ReasonAction(ReasonMixin, _ArchiveAction):
    label = "Retire"
    action_name = "retire"
    template_name = "panel_framework/test_reason_dialog.html"
    reason_required = True

    def handle_confirmed_submit(self, ctx: PanelContext) -> HttpResponse:
        return changed_response({})


class _MessageAction(_ArchiveAction):
    label = "Explain"
    action_name = "explain"

    def handle_submit(self, ctx: PanelContext) -> HttpResponse:
        return refusal_response(ctx, title="Not archived", message="It is busy.")


class _NoteForm(forms.Form):
    note = forms.CharField()


class _NoteAction(FormPanelAction):
    label = "Note"
    action_name = "note"
    form_class = _NoteForm
    form_title = "Add a note"

    def has_permission(self, ctx: PanelContext) -> bool:
        return True

    def form_valid(self, ctx: PanelContext, form: forms.BaseForm) -> HttpResponse:
        return changed_response({})


class _FocusStubsConfig(RecordingCapabilityConfig, ListViewConfig):
    url_name = "focus-stubs"
    menu_label = "Focus stubs"
    model = StubModel
    list_view = StubDataTable
    table_key = "focus_stubs"
    instance_view = None

    @classmethod
    def get_actions(cls, request: HttpRequest) -> list[PanelAction]:
        return [
            _ArchiveAction(),
            _RefusingAction(),
            _ReasonAction(),
            _MessageAction(),
            _NoteAction(),
        ]


CONFIG = [NavGroup("Focus", [_FocusStubsConfig])]


def _dialog(
    path: str,
    *,
    method: str = "get",
    htmx: bool = False,
    data: dict[str, str] | None = None,
) -> lxml.html.HtmlElement:
    row = make_stub(name="Alpha", kind="a")
    body = {"item": str(row.pk), "next": RETURN_URL, **(data or {})}
    response = call_view(
        make_request(path, method=method, data=body, htmx=htmx), path, config=CONFIG
    )
    assert isinstance(response, HttpResponse)
    html = response.content.decode()
    if htmx:
        return lxml.html.fragment_fromstring(html, create_parent="div")
    return lxml.html.fromstring(html)


def _autofocused(document: lxml.html.HtmlElement) -> list[str]:
    """What carries `autofocus`: "summary" for an error summary, else the
    element's text or `name`. The hidden discard prompt is not a focus target."""
    return [
        "summary"
        if el.get("data-error-summary") is not None
        else el.text_content().strip() or el.get("name", "")
        for el in document.cssselect("[autofocus]")
        if not el.xpath("ancestor::*[@data-discard-prompt]")
    ]


def _autofocused_footer_variants(document: lxml.html.HtmlElement) -> list[str | None]:
    """The variant of each footer button that takes focus. The footer's own
    Cancel or Close is the secondary one; a confirm button is not."""
    return [
        el.get("data-variant")
        for el in document.cssselect("[data-modal-footer] [autofocus]")
        if not el.xpath("ancestor::*[@data-discard-prompt]")
    ]


def test_a_server_opened_confirm_focuses_cancel(mock_site_context: Site) -> None:
    document = _dialog(CONFIRM_PATH)

    assert _autofocused_footer_variants(document) == ["secondary"]
    assert len(_autofocused(document)) == 1


def test_a_server_opened_confirm_with_a_refusal_focuses_the_error_summary(
    mock_site_context: Site,
) -> None:
    document = _dialog(REFUSING_PATH)

    assert _autofocused(document) == ["summary"]
    (summary,) = document.cssselect("#app-modal [data-error-summary]")
    assert summary.get("tabindex") == "-1"
    assert "It is in use." in summary.text_content()


def test_a_server_opened_confirm_with_a_reason_error_focuses_the_error_summary(
    mock_site_context: Site,
) -> None:
    document = _dialog(
        REASON_PATH, method="post", data={"confirmed": "1", "reason": ""}
    )

    assert _autofocused(document) == ["summary"]
    (summary,) = document.cssselect("#app-modal [data-error-summary]")
    assert summary.get("tabindex") == "-1"


def test_a_server_opened_form_with_errors_focuses_the_error_summary(
    mock_site_context: Site,
) -> None:
    document = _dialog(FORM_PATH, method="post", data={"note": ""})

    assert _autofocused(document) == ["summary"]
    (summary,) = document.cssselect("#app-modal [data-error-summary]")
    assert summary.get("tabindex") == "-1"


def test_a_server_opened_form_without_errors_focuses_the_first_field(
    mock_site_context: Site,
) -> None:
    document = _dialog(FORM_PATH)

    assert _autofocused(document) == ["note"]


def test_a_server_opened_message_focuses_close(mock_site_context: Site) -> None:
    document = _dialog(MESSAGE_PATH, method="post", data={"confirmed": "1"})

    assert _autofocused_footer_variants(document) == ["secondary"]
    assert len(_autofocused(document)) == 1


def test_an_htmx_confirm_still_focuses_cancel_and_has_no_page_to_make_inert(
    mock_site_context: Site,
) -> None:
    document = _dialog(CONFIRM_PATH, htmx=True)

    assert _autofocused_footer_variants(document) == ["secondary"]
    assert len(_autofocused(document)) == 1
    assert not document.cssselect("[inert]")


def test_an_htmx_confirm_with_a_refusal_leaves_the_error_summary_unmarked(
    mock_site_context: Site,
) -> None:
    document = _dialog(REFUSING_PATH, htmx=True)

    (summary,) = document.cssselect("[data-error-summary]")
    assert summary.get("autofocus") is None


def test_an_htmx_form_with_errors_leaves_the_error_summary_unmarked(
    mock_site_context: Site,
) -> None:
    document = _dialog(FORM_PATH, method="post", htmx=True, data={"note": ""})

    (summary,) = document.cssselect("[data-error-summary]")
    assert summary.get("autofocus") is None
    assert not _autofocused(document)


def test_an_htmx_form_without_errors_marks_only_the_first_field(
    mock_site_context: Site,
) -> None:
    document = _dialog(FORM_PATH, htmx=True)

    assert _autofocused(document) == ["note"]


def test_a_page_with_a_dialog_makes_the_main_area_and_navigation_inert(
    mock_site_context: Site,
) -> None:
    document = _dialog(CONFIRM_PATH)

    assert document.cssselect("main#interface-main[inert]")
    assert document.cssselect("dialog[data-shell-navigation][inert]")


def test_a_page_with_a_dialog_marks_the_app_modal_as_modal(
    mock_site_context: Site,
) -> None:
    document = _dialog(CONFIRM_PATH)

    assert document.cssselect("dialog#app-modal[open][aria-modal='true']")


def test_the_bulk_confirmation_page_makes_the_main_area_and_navigation_inert(
    mock_site_context: Site,
) -> None:
    stub = make_stub(name="row-x")
    path = f"stubs/{stub.pk}/__tabs/default/__actions/stub_bulk"

    response = fetch(path, method="post", data={"mode": "keys", "keys": [str(stub.pk)]})
    document = lxml.html.fromstring(response.content.decode())

    assert document.cssselect("main#interface-main[inert]")
    assert document.cssselect("dialog[data-shell-navigation][inert]")
    assert document.cssselect("dialog#app-modal[aria-modal='true']")


def test_a_page_with_no_dialog_is_neither_inert_nor_marked_modal(
    mock_site_context: Site,
) -> None:
    path = "focus-stubs"
    response = call_view(make_request(path), path, config=CONFIG)
    document = lxml.html.fromstring(response.content.decode())

    assert document.cssselect("main#interface-main")
    assert not document.cssselect("[inert]")
    assert not document.cssselect("[aria-modal]")


def _navigation_document(main: dict[str, str]) -> lxml.html.HtmlElement:
    html = render_to_string(
        "panel_framework/shell/navigation.html",
        {"main": main, "request": make_request("focus-stubs")},
    )
    return lxml.html.fromstring(f"<div>{html}</div>")


def test_the_standalone_navigation_dialog_is_inert_behind_a_server_opened_dialog(
    mock_site_context: Site,
) -> None:
    """navigation.html, included by a host's own shell, left its docked
    dialog focusable behind a dialog opened without JavaScript."""
    document = _navigation_document({"server_modal_html": "<p>dialog</p>"})

    assert document.cssselect("dialog[data-shell-navigation][inert]")


def test_the_standalone_navigation_dialog_is_not_inert_without_a_dialog(
    mock_site_context: Site,
) -> None:
    document = _navigation_document({})

    assert document.cssselect("dialog[data-shell-navigation]")
    assert not document.cssselect("[inert]")
