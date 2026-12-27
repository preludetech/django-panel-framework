"""A dialog's form posted by the browser itself: a success goes back to the page
or on to the action's own target, and a refusal shows the page with the dialog
open again."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import cast

import lxml.html
import pytest

from django import forms
from django.contrib import messages
from django.contrib.messages.storage.fallback import FallbackStorage
from django.contrib.sites.models import Site
from django.db.models import Model, QuerySet
from django.http import HttpRequest, HttpResponse
from django.template.loader import render_to_string
from django.test import RequestFactory

from panel_framework.actions import (
    ConfirmAction,
    FormPanelAction,
    PanelAction,
    changed_response,
    current_page_within,
    navigation_response,
    refusal_response,
)
from panel_framework.context import PanelContext
from panel_framework.events import build_hx_trigger
from panel_framework.panels import FormPanel
from panel_framework.views import BaseViewConfig, ListViewConfig, NavGroup
from tests.helpers import make_stub
from tests.stub_models import StubModel
from tests.stub_panels import STUB_CONFIG, RecordingCapabilityConfig, StubDataTable
from tests.view_helpers import call_view, card_message, make_request

pytestmark = pytest.mark.django_db

PAGE_URL = "/test-panel/framework/submit-stubs"
RETURN_URL = PAGE_URL + "?submit_stubs-kind=a&submit_stubs-sort=-name"
ARCHIVE_PATH = "submit-stubs/__actions/archive"
NOTE_PATH = "submit-stubs/__actions/note"


class _ArchiveAction(ConfirmAction):
    """A confirm whose confirmed submit answers with `respond`."""

    label = "Archive"
    action_name = "archive"
    row_param = "item"
    template_name = "panel_framework/test_confirm_dialog.html"
    respond: Callable[[PanelContext], HttpResponse] = staticmethod(
        lambda ctx: changed_response({})
    )
    runs: list[int] = []

    def has_permission(self, ctx: PanelContext) -> bool:
        return True

    def get_row_queryset(self, ctx: PanelContext) -> QuerySet[Model]:
        return cast(QuerySet[Model], StubModel.objects.all())

    def handle_submit(self, ctx: PanelContext) -> HttpResponse:
        self.runs.append(1)
        return self.respond(ctx)


class _NoteForm(forms.Form):
    note = forms.CharField()
    colour = forms.CharField(required=False)


class _NoteAction(FormPanelAction):
    label = "Note"
    action_name = "note"
    form_class = _NoteForm
    form_title = "Add a note"
    refresh_on_change = ("colour",)

    def has_permission(self, ctx: PanelContext) -> bool:
        return True

    def form_valid(self, ctx: PanelContext, form: forms.BaseForm) -> HttpResponse:
        return changed_response({})


class _SubmitStubsConfig(RecordingCapabilityConfig, ListViewConfig):
    url_name = "submit-stubs"
    menu_label = "Submit stubs"
    model = StubModel
    list_view = StubDataTable
    table_key = "submit_stubs"
    instance_view = None

    @classmethod
    def get_actions(cls, request: HttpRequest) -> list[PanelAction]:
        return [_ArchiveAction(), _NoteAction()]


class _InlineNameForm(forms.Form):
    name = forms.CharField()


class _InlineNameAction(FormPanelAction):
    label = "Rename"
    action_name = "rename"
    form_class = _InlineNameForm
    template_name = "panel_framework/partials/inline_record_form.html"
    renders_in_footer = False
    autofocus_first_field = False
    inline_form_id = "stub-name-form"

    def has_permission(self, ctx: PanelContext) -> bool:
        return True

    def form_valid(self, ctx: PanelContext, form: forms.BaseForm) -> HttpResponse:
        return changed_response({})


class _DialogNameAction(_InlineNameAction):
    label = "Rename in a dialog"
    action_name = "rename_in_dialog"
    template_name = FormPanelAction.template_name
    renders_in_footer = True
    inline_form_id = ""


class _InlinePagePanel(FormPanel):
    title = "Name"

    def get_actions(self) -> list[PanelAction]:
        return [_DialogNameAction(), _InlineNameAction()]


class _InlinePageConfig(RecordingCapabilityConfig, BaseViewConfig):
    url_name = "inline-page"
    menu_label = "Inline page"
    panel = _InlinePagePanel


CONFIG = [NavGroup("Submit", [_SubmitStubsConfig, _InlinePageConfig])]


@pytest.fixture(autouse=True)
def _reset_archive(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_ArchiveAction, "runs", [])
    monkeypatch.setattr(
        _ArchiveAction, "respond", staticmethod(lambda ctx: changed_response({}))
    )


def _respond_with(
    monkeypatch: pytest.MonkeyPatch, response: Callable[[PanelContext], HttpResponse]
) -> None:
    monkeypatch.setattr(_ArchiveAction, "respond", staticmethod(response))


def _with_headers(**headers: str) -> Callable[[PanelContext], HttpResponse]:
    def respond(ctx: PanelContext) -> HttpResponse:
        response = HttpResponse(status=200)
        for name, value in headers.items():
            response[name.replace("_", "-")] = value
        return response

    return respond


def _post(
    path: str,
    data: dict[str, str],
    *,
    next_value: str | None = RETURN_URL,
    config: list[NavGroup] = CONFIG,
    **kw: object,
) -> HttpResponse:
    body = dict(data)
    if next_value is not None:
        body["next"] = next_value
    response = call_view(
        make_request(path, method="post", data=body, **kw), path, config=config
    )
    assert isinstance(response, HttpResponse)
    return response


def _archive(next_value: str | None = RETURN_URL, **kw: object) -> HttpResponse:
    row = make_stub(name="Alpha", kind="a")
    return _post(
        ARCHIVE_PATH,
        {"item": str(row.pk), "confirmed": "1"},
        next_value=next_value,
        **kw,
    )


def _document(response: HttpResponse) -> lxml.html.HtmlElement:
    return lxml.html.fromstring(response.content.decode())


def test_a_plain_post_that_changes_something_redirects_to_next(
    mock_site_context: Site,
) -> None:
    response = _archive()

    assert (response.status_code, response["Location"]) == (303, RETURN_URL)


def test_a_plain_post_redirect_varies_on_the_htmx_headers(
    mock_site_context: Site,
) -> None:
    vary = _archive()["Vary"]

    assert {"HX-Request", "HX-Target", "HX-History-Restore-Request"} <= {
        name.strip() for name in vary.split(",")
    }


def test_a_plain_post_that_navigates_redirects_to_the_target(
    mock_site_context: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    _respond_with(monkeypatch, lambda ctx: navigation_response("/framework/stubs/7"))

    response = _archive()

    assert (response.status_code, response["Location"]) == (303, "/framework/stubs/7")


def test_a_plain_post_with_a_bare_string_location_redirects_there(
    mock_site_context: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    _respond_with(monkeypatch, _with_headers(HX_Location="/framework/stubs/8"))

    response = _archive()

    assert (response.status_code, response["Location"]) == (303, "/framework/stubs/8")


def test_a_location_object_with_no_path_redirects_to_next(
    mock_site_context: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    _respond_with(monkeypatch, _with_headers(HX_Location=json.dumps({"swap": "none"})))

    response = _archive()

    assert (response.status_code, response["Location"]) == (303, RETURN_URL)


def test_a_plain_post_with_an_hx_redirect_redirects_there(
    mock_site_context: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    _respond_with(monkeypatch, _with_headers(HX_Redirect="/framework/stubs/9"))

    response = _archive()

    assert (response.status_code, response["Location"]) == (303, "/framework/stubs/9")


def test_a_close_modal_event_among_others_redirects_to_next(
    mock_site_context: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    header = build_hx_trigger({"itemChanged": ["1"]}, close_modal=True)
    _respond_with(monkeypatch, _with_headers(HX_Trigger=header))

    response = _archive()

    assert (response.status_code, response["Location"]) == (303, RETURN_URL)


def test_a_bare_close_modal_trigger_header_redirects_to_next(
    mock_site_context: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    _respond_with(monkeypatch, _with_headers(HX_Trigger="closeModal, other"))

    response = _archive()

    assert (response.status_code, response["Location"]) == (303, RETURN_URL)


def test_a_plain_post_with_an_off_site_next_redirects_to_the_page(
    mock_site_context: Site,
) -> None:
    response = _archive("https://evil.example/submit-stubs")

    assert (response.status_code, response["Location"]) == (303, PAGE_URL)


def test_a_plain_post_runs_the_action_once(mock_site_context: Site) -> None:
    _archive()

    assert _ArchiveAction.runs == [1]


def test_a_plain_posts_success_message_shows_on_the_page_it_redirects_to(
    mock_site_context: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_ArchiveAction, "success_message", "Archived Alpha.")
    _respond_with(monkeypatch, lambda ctx: _ArchiveAction().success_response(ctx, None))
    row = make_stub(name="Alpha", kind="a")
    post = make_request(
        ARCHIVE_PATH,
        method="post",
        data={"item": str(row.pk), "confirmed": "1", "next": RETURN_URL},
    )
    post.session = {}
    post._messages = FallbackStorage(post)

    redirect = call_view(post, ARCHIVE_PATH, config=CONFIG)
    messages.get_messages(post).update(redirect)
    landing = make_request("submit-stubs")
    landing.session = post.session
    landing.COOKIES = {name: cookie.value for name, cookie in redirect.cookies.items()}
    landing._messages = FallbackStorage(landing)
    page = _document(call_view(landing, "submit-stubs", config=CONFIG))

    assert redirect["Location"] == RETURN_URL
    assert [
        card_message(card)
        for card in page.cssselect("#toast-region-polite [data-toast-level]")
    ] == ["Archived Alpha."]


def test_an_htmx_post_gets_the_response_unchanged(mock_site_context: Site) -> None:
    response = _archive(htmx=True, hx_target="app-modal-body")

    assert response.status_code == 204
    assert response["HX-Trigger"] == build_hx_trigger({}, close_modal=True)
    assert "Location" not in response


def test_an_invalid_form_post_answers_422_with_the_page(
    mock_site_context: Site,
) -> None:
    response = _post(NOTE_PATH, {"note": ""})

    assert response.status_code == 422
    assert _document(response).cssselect("html #main-content")


def test_the_invalid_form_shows_its_errors_inside_the_open_dialog(
    mock_site_context: Site,
) -> None:
    document = _document(_post(NOTE_PATH, {"note": ""}))

    assert document.cssselect("#app-modal[open][data-server-open] [role=alert]")
    assert document.cssselect("#app-modal input[name='note'][aria-invalid='true']")


def test_the_page_under_an_invalid_form_is_filtered_from_next(
    mock_site_context: Site,
) -> None:
    make_stub(name="Beta", kind="b")
    make_stub(name="Zulu", kind="a")
    make_stub(name="Alpha", kind="a")

    document = _document(_post(NOTE_PATH, {"note": ""}))

    names = [
        text
        for el in document.cssselect("#main-content td a")
        if (text := el.text_content().strip())
    ]
    assert names == ["Zulu", "Alpha"]


def _header_and_footer_links(document: lxml.html.HtmlElement) -> list[str]:
    return [
        el.get("href")
        for el in document.cssselect(
            "#app-modal header a[href], #app-modal [data-modal-footer] a[href]"
        )
    ]


def test_an_invalid_form_links_close_and_cancel_back_to_next(
    mock_site_context: Site,
) -> None:
    document = _document(_post(NOTE_PATH, {"note": ""}))

    assert _header_and_footer_links(document) == [RETURN_URL] * 2


def test_the_dialog_form_posts_plainly_and_carries_next_and_a_csrf_token(
    mock_site_context: Site,
) -> None:
    document = _document(_post(NOTE_PATH, {"note": ""}))

    (form,) = document.cssselect("#app-modal form")
    assert (form.get("method"), form.get("action")) == (
        "post",
        f"{PAGE_URL}/__actions/note",
    )
    assert form.cssselect("input[name='csrfmiddlewaretoken']")
    assert [el.get("value") for el in form.cssselect("input[name='next']")] == [
        RETURN_URL
    ]


def test_a_refused_submit_answers_422_with_a_message_dialog_over_the_page(
    mock_site_context: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    _respond_with(
        monkeypatch,
        lambda ctx: refusal_response(ctx, title="Not archived", message="It is busy."),
    )

    response = _archive()
    document = _document(response)

    assert response.status_code == 422
    assert document.cssselect("#app-modal[open][data-server-open]")
    assert "It is busy." in document.cssselect("#app-modal")[0].text_content()


def test_a_message_dialogs_close_and_close_button_link_to_next(
    mock_site_context: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    _respond_with(
        monkeypatch,
        lambda ctx: refusal_response(ctx, title="Not archived", message="It is busy."),
    )

    document = _document(_archive())

    assert _header_and_footer_links(document) == [RETURN_URL] * 2


def test_add_another_answers_200_with_the_page_and_the_status_sentence(
    mock_site_context: Site,
) -> None:
    response = _post(
        "stubs/__actions/create_item",
        {"name": "Fresh", "kind": "a", "action": "add_another"},
        next_value="/test-panel/framework/stubs",
        config=STUB_CONFIG,
    )
    document = _document(response)

    assert response.status_code == 200
    assert StubModel.objects.filter(name="Fresh").exists()
    (status,) = document.cssselect("#app-modal [data-status-message]")
    assert "Fresh" in status.text_content()


def test_an_invalid_post_leaves_an_inline_form_on_the_page_unbound(
    mock_site_context: Site,
) -> None:
    response = _post(
        "inline-page/__actions/rename_in_dialog",
        {"name": ""},
        next_value="/test-panel/framework/inline-page",
    )
    document = _document(response)

    assert response.status_code == 422
    (inline,) = document.cssselect("#main-content form#stub-name-form")
    assert not inline.cssselect("[role=alert]:not([hidden])")
    assert not inline.cssselect("[aria-invalid='true']")


def test_a_return_url_naming_a_refresh_field_leaves_the_dialog_form_unbound(
    mock_site_context: Site,
) -> None:
    next_value = RETURN_URL + "&note=from-the-page&colour=red"

    document = _document(_post(NOTE_PATH, {"note": ""}, next_value=next_value))

    (note,) = document.cssselect("#app-modal input[name='note']")
    assert note.get("value") in (None, "")
    assert note.get("aria-invalid") == "true"


def test_the_current_page_within_a_root_reads_a_valid_next_without_a_header() -> None:
    request = RequestFactory().post("/", {"next": PAGE_URL + "/7?x=1"})

    assert current_page_within(request, PAGE_URL) == PAGE_URL + "/7"


def test_the_current_page_within_a_root_can_keep_the_query_of_next() -> None:
    request = RequestFactory().post("/", {"next": PAGE_URL + "/7?x=1"})

    page = current_page_within(request, PAGE_URL, keep_query=True)

    assert page == PAGE_URL + "/7?x=1"


def test_the_current_page_within_a_root_ignores_an_off_root_next() -> None:
    request = RequestFactory().post("/", {"next": "/elsewhere/7"})

    assert current_page_within(request, PAGE_URL) == PAGE_URL


def test_the_current_page_within_a_root_still_prefers_the_htmx_header() -> None:
    request = RequestFactory().post(
        "/",
        {"next": PAGE_URL + "/7"},
        headers={"HX-Current-URL": f"http://testserver{PAGE_URL}/8"},
    )

    assert current_page_within(request, PAGE_URL) == PAGE_URL + "/8"


@pytest.mark.parametrize(
    ("next_value", "expected"),
    [(PAGE_URL + "/7?x=1", PAGE_URL + "/7?x=1"), ("", PAGE_URL)],
)
def test_a_dialog_opened_at_its_own_address_leads_back_to_the_page_under_it(
    next_value: str, expected: str
) -> None:
    current = f"http://testserver{PAGE_URL}/7/__actions/archive?next=x"
    request = RequestFactory().post(
        "/", {"next": next_value}, headers={"HX-Current-URL": current}
    )

    assert current_page_within(request, PAGE_URL, keep_query=True) == expected


def test_the_form_dialog_without_a_return_url_adds_only_its_post_attributes() -> None:
    request = RequestFactory().get("/")
    context = {
        "form": _NoteForm(),
        "form_title": "Add a note",
        "action_url": "/p/__actions/note",
        "submit_buttons": [{"label": "Save", "variant": "primary"}],
    }

    document = lxml.html.fromstring(
        render_to_string("panel_framework/modal/form.html", context, request=request)
    )

    (form,) = document.cssselect("form")
    assert (form.get("method"), form.get("action")) == ("post", "/p/__actions/note")
    assert form.cssselect("input[name='csrfmiddlewaretoken']")
    assert not form.cssselect("input[name='next']")
    assert not document.cssselect("a")
