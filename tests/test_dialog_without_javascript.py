"""A dialog's URL followed as a plain link: the page it came from, with the
dialog open over it and Cancel and close leading back."""

from __future__ import annotations

from typing import cast

import lxml.html
import pytest

from django.contrib.sites.models import Site
from django.core.exceptions import PermissionDenied
from django.db.models import Model, QuerySet
from django.http import Http404, HttpRequest, HttpResponse

from panel_framework.actions import ConfirmAction, PanelAction, changed_response
from panel_framework.context import PanelContext
from panel_framework.views import ListViewConfig, NavGroup
from tests.helpers import make_stub
from tests.stub_models import StubModel
from tests.stub_panels import RecordingCapabilityConfig, StubDataTable
from tests.view_helpers import call_view, make_request

pytestmark = pytest.mark.django_db

PAGE_URL = "/test-panel/framework/confirm-stubs"
PAGE_QUERY = "?confirm_stubs-kind=a&confirm_stubs-sort=-name"


class _ArchiveAction(ConfirmAction):
    label = "Archive"
    action_name = "archive"
    row_param = "item"
    template_name = "panel_framework/test_confirm_dialog.html"
    allowed = True

    def has_permission(self, ctx: PanelContext) -> bool:
        return self.allowed

    def get_row_queryset(self, ctx: PanelContext) -> QuerySet[Model]:
        return cast(QuerySet[Model], StubModel.objects.all())

    def handle_confirmed_submit(self, ctx: PanelContext) -> HttpResponse:
        return changed_response({})


class _NoTemplateAction(PanelAction):
    label = "Ping"
    action_name = "ping"

    def has_permission(self, ctx: PanelContext) -> bool:
        return True


class _ConfirmStubsConfig(RecordingCapabilityConfig, ListViewConfig):
    url_name = "confirm-stubs"
    menu_label = "Confirm stubs"
    model = StubModel
    list_view = StubDataTable
    table_key = "confirm_stubs"
    instance_view = None

    @classmethod
    def get_actions(cls, request: HttpRequest) -> list[PanelAction]:
        return [_ArchiveAction(), _NoTemplateAction()]


CONFIG = [NavGroup("Confirm", [_ConfirmStubsConfig])]


@pytest.fixture(autouse=True)
def _allow_archive(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_ArchiveAction, "allowed", True)


def _get_dialog(
    next_value: str | None = PAGE_URL + PAGE_QUERY,
    *,
    item: object | None = None,
    **request_kwargs: object,
) -> HttpResponse:
    row = item if item is not None else make_stub(name="Alpha", kind="a")
    data = {"item": str(getattr(row, "pk", row))}
    if next_value is not None:
        data["next"] = next_value
    path = "confirm-stubs/__actions/archive"
    response = call_view(
        make_request(path, data=data, **request_kwargs), path, config=CONFIG
    )
    assert isinstance(response, HttpResponse)
    return response


def _document(response: HttpResponse) -> lxml.html.HtmlElement:
    return lxml.html.fromstring(response.content.decode())


def _links_back(document: lxml.html.HtmlElement) -> list[str]:
    return [
        el.get("href")
        for el in document.cssselect("#app-modal a")
        if el.get("aria-label") == "Close" or el.text_content().strip() == "Cancel"
    ]


def test_a_plain_get_of_a_confirm_url_renders_the_page_with_the_dialog_open(
    mock_site_context: Site,
) -> None:
    response = _get_dialog()
    document = _document(response)

    assert response.status_code == 200
    assert document.cssselect("html")
    assert document.cssselect("#app-modal[open][data-server-open] #stub-confirm-body")


def test_the_table_under_the_dialog_is_filtered_and_sorted_from_next(
    mock_site_context: Site,
) -> None:
    make_stub(name="Beta", kind="b")
    make_stub(name="Zulu", kind="a")

    document = _document(_get_dialog())

    names = [
        text
        for el in document.cssselect("#main-content td a")
        if (text := el.text_content().strip())
    ]
    assert names == ["Zulu", "Alpha"]


def test_close_and_cancel_link_to_next(mock_site_context: Site) -> None:
    document = _document(_get_dialog())

    assert _links_back(document) == [PAGE_URL + PAGE_QUERY] * 2


def test_the_dialog_form_posts_next_back(mock_site_context: Site) -> None:
    document = _document(_get_dialog())

    (field,) = document.cssselect("#app-modal form input[name='next']")
    assert field.get("value") == PAGE_URL + PAGE_QUERY


def test_cancel_with_an_off_site_next_links_to_the_page(
    mock_site_context: Site,
) -> None:
    document = _document(_get_dialog("https://evil.example/confirm-stubs"))

    assert _links_back(document) == [PAGE_URL] * 2


def test_a_triggers_under_the_dialogs_page_carry_the_return_url_not_the_action_url(
    mock_site_context: Site,
) -> None:
    document = _document(_get_dialog())

    hrefs = [
        el.get("href")
        for el in document.cssselect("#main-content a[aria-haspopup='dialog']")
    ]
    assert hrefs
    assert all("next=%2Ftest-panel%2Fframework%2Fconfirm-stubs%3F" in h for h in hrefs)


def test_an_htmx_get_of_the_same_url_returns_the_fragment(
    mock_site_context: Site,
) -> None:
    response = _get_dialog(htmx=True, hx_target="app-modal-body")
    document = _document(response)

    assert not document.cssselect("html")
    assert document.cssselect("#stub-confirm-body")
    assert not document.cssselect("input[name='next']")
    assert not document.cssselect("footer a")


def test_the_response_varies_on_the_htmx_headers(mock_site_context: Site) -> None:
    vary = _get_dialog()["Vary"]

    assert {"HX-Request", "HX-Target", "HX-History-Restore-Request"} <= {
        name.strip() for name in vary.split(",")
    }


def test_a_history_restore_request_gets_the_full_page(mock_site_context: Site) -> None:
    response = _get_dialog(htmx=True, restore=True)

    assert _document(response).cssselect("#app-modal[open][data-server-open]")


def test_a_plain_get_the_user_may_not_make_is_forbidden(
    mock_site_context: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_ArchiveAction, "allowed", False)

    with pytest.raises(PermissionDenied):
        _get_dialog()


def test_a_plain_get_of_a_missing_row_is_not_found(mock_site_context: Site) -> None:
    with pytest.raises(Http404):
        _get_dialog(item=999999)


def test_an_action_with_no_template_stays_a_405(mock_site_context: Site) -> None:
    path = "confirm-stubs/__actions/ping"

    response = call_view(make_request(path), path, config=CONFIG)

    assert response.status_code == 405
