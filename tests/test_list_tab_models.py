"""A tab of a section over several models that names its own model, its own
intro, and a header action that posts without a dialog."""

from __future__ import annotations

from collections.abc import Sequence
from typing import cast

import lxml.html
import pytest

from django.contrib.sites.models import Site
from django.db.models import QuerySet
from django.http import HttpRequest, HttpResponse

from panel_framework.actions import PostOnClickAction
from panel_framework.context import PanelContext
from panel_framework.tables import Column, DataTable
from panel_framework.views import ListTab, ListViewConfig, NavGroup
from tests.helpers import make_stub, make_stub_entry
from tests.stub_models import StubEntry, StubModel
from tests.view_helpers import call_view, make_request

pytestmark = pytest.mark.django_db


class _EntriesTable(DataTable):
    search_fields = ["title"]
    default_sort = "title"

    @staticmethod
    def get_queryset(request: HttpRequest) -> QuerySet:
        return cast(QuerySet, StubEntry.objects.order_by("title"))

    @staticmethod
    def get_columns() -> list[Column]:
        return [
            Column(
                header="Title",
                template_name="cotton/data-table-cells/text.html",
                attr="title",
                sortable=True,
                card="primary",
            ),
        ]


class _MixedTable(DataTable):
    noun = "records"
    noun_singular = "record"

    @staticmethod
    def get_columns() -> list[Column]:
        return [
            Column(
                header="Name",
                template_name="cotton/data-table-cells/text.html",
                attr="__str__",
                card="primary",
            ),
        ]


class _RefreshAction(PostOnClickAction):
    label = "Refresh now"
    action_name = "refresh"
    variant = "secondary"
    renders_in_footer = True
    renders_in_header = True

    def handle_submit(self, ctx: PanelContext) -> HttpResponse:
        return HttpResponse("refreshed")


class _TabbedMixedConfig(ListViewConfig):
    url_name = "tabbed-mixed"
    menu_label = "Tabbed mixed"
    models = (StubModel, StubEntry)
    intro_template_name = "panel_framework/test_intro.html"

    @classmethod
    def get_intro_context(cls, request: HttpRequest) -> dict[str, object]:
        return {"greeting": "Section intro"}

    @classmethod
    def get_row_sequence(cls, request: HttpRequest) -> Sequence[object]:
        return [
            *StubModel.objects.order_by("name"),
            *StubEntry.objects.order_by("title"),
        ]

    @classmethod
    def get_tabs(cls, request: HttpRequest) -> list[ListTab]:
        return [
            ListTab(
                name="mixed",
                label="Mixed",
                list_view=_MixedTable,
                table_key="mixed",
            ),
            ListTab(
                name="entries",
                label="Entries",
                list_view=_EntriesTable,
                table_key="entries",
                model=StubEntry,
                actions=lambda request: [_RefreshAction()],
                intro_template_name="panel_framework/test_tab_intro.html",
            ),
        ]


CONFIG = [NavGroup("Tabbed mixed", [_TabbedMixedConfig])]


def _get(path_string: str, **request_kwargs: object) -> HttpResponse:
    response = call_view(
        make_request(path_string, **request_kwargs), path_string, CONFIG
    )
    assert isinstance(response, HttpResponse)
    return response


def _page(response: HttpResponse) -> lxml.html.HtmlElement:
    return lxml.html.fromstring(response.content.decode())


def _cells(response: HttpResponse) -> list[str]:
    return [
        cell.text_content().strip()
        for cell in _page(response).cssselect("table tbody td")
    ]


def test_a_tab_with_a_model_lists_its_own_queryset(mock_site_context: Site) -> None:
    stub = make_stub("Alpha")
    make_stub_entry(stub, "Zed")
    make_stub_entry(stub, "Amy")

    response = _get("tabbed-mixed/__tab/entries")

    assert _cells(response) == ["Amy", "Zed"]


def test_a_tab_with_a_model_searches_its_own_rows(mock_site_context: Site) -> None:
    stub = make_stub("Alpha")
    make_stub_entry(stub, "Zed")
    make_stub_entry(stub, "Amy")

    response = _get("tabbed-mixed/__tab/entries", data={"entries-q": "Zed"})

    assert _cells(response) == ["Zed"]


def test_a_tab_without_a_model_keeps_the_sections_mixed_rows(
    mock_site_context: Site,
) -> None:
    stub = make_stub("Alpha")
    make_stub_entry(stub, "Zed")

    response = _get("tabbed-mixed")

    assert _cells(response) == ["Alpha", "Zed"]


def test_a_tabs_intro_replaces_the_sections(mock_site_context: Site) -> None:
    response = _get("tabbed-mixed/__tab/entries")

    page = _page(response)
    assert len(page.cssselect(".stub-tab-intro")) == 1
    assert not page.cssselect(".stub-intro")


def test_a_tabs_intro_renders_inside_the_tabs_card(
    mock_site_context: Site,
) -> None:
    response = _get("tabbed-mixed/__tab/entries")

    assert _page(response).cssselect("[data-panel-box] .stub-tab-intro")


def test_the_sections_intro_shows_on_a_tab_that_sets_none(
    mock_site_context: Site,
) -> None:
    response = _get("tabbed-mixed")

    page = _page(response)
    assert page.cssselect(".stub-intro")[0].text_content() == "Section intro"
    assert not page.cssselect(".stub-tab-intro")


def test_a_post_on_click_action_draws_a_button_in_a_tabs_page_header(
    mock_site_context: Site,
) -> None:
    response = _get("tabbed-mixed/__tab/entries")

    buttons = _page(response).cssselect("button[hx-post$='/__actions/refresh']")
    assert [" ".join(button.text_content().split()) for button in buttons] == [
        "Refresh now"
    ]


def test_the_header_button_posts_to_the_tabs_action_url(
    mock_site_context: Site,
) -> None:
    response = _get("tabbed-mixed/__tab/entries")

    button = _page(response).cssselect("button[hx-post$='/__actions/refresh']")[0]
    assert button.get("hx-post", "").endswith(
        "/tabbed-mixed/__tab/entries/__actions/refresh"
    )


def test_posting_to_the_header_action_runs_it(mock_site_context: Site) -> None:
    response = call_view(
        make_request(
            "tabbed-mixed/__tab/entries/__actions/refresh", method="post", htmx=True
        ),
        "tabbed-mixed/__tab/entries/__actions/refresh",
        CONFIG,
    )

    assert isinstance(response, HttpResponse)
    assert response.content == b"refreshed"
