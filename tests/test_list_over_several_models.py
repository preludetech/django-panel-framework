"""A ListViewConfig over several models: one sequence table whose rows are
resolved through a RowKey and each model's scoped queryset."""

from __future__ import annotations

from collections.abc import Sequence
from typing import cast

import lxml.html
import pytest

from django.contrib.sites.models import Site
from django.core.exceptions import ImproperlyConfigured
from django.db.models import Model, QuerySet
from django.http import Http404, HttpRequest, HttpResponse

from panel_framework.actions import PostOnClickAction
from panel_framework.context import PanelContext
from panel_framework.row_keys import RowKey
from panel_framework.tables import Column, DataTable
from panel_framework.views import InstanceView, ListViewConfig, NavGroup
from tests.helpers import make_stub, make_stub_entry
from tests.stub_models import StubEntry, StubModel
from tests.stub_panels import StubDetailsPanel
from tests.view_helpers import call_view, make_request

pytestmark = pytest.mark.django_db


class _MixedTable(DataTable):
    noun = "records"
    noun_singular = "record"
    row_detail_template_name = "panel_framework/test_mixed_row_detail.html"

    @staticmethod
    def has_row_detail(row: object) -> bool:
        return isinstance(row, StubEntry)

    @staticmethod
    def get_columns() -> list[Column]:
        return [
            Column(
                header="Name",
                template_name="cotton/data-table-cells/link.html",
                text_attr="__str__",
                url_name="panel_framework_test:framework",
                url_path_template="mixed/{row_key}",
                card="primary",
            ),
        ]


class _TouchStubAction(PostOnClickAction):
    """Acts on stub rows only, not on entries."""

    action_name = "touch"
    row_param = "item"
    row_model = StubModel

    def get_row_queryset(self, ctx: PanelContext) -> QuerySet[Model]:
        return cast(QuerySet[Model], StubModel.objects.all())

    def perform(self, ctx: PanelContext) -> Model | None:
        return self.get_row_object(ctx)


class _MixedInstanceView(InstanceView):
    panel = StubDetailsPanel


class _MixedConfig(ListViewConfig):
    url_name = "mixed"
    menu_label = "Mixed"
    models = (StubModel, StubEntry)
    list_view = _MixedTable
    table_key = "mixed"
    instance_view = _MixedInstanceView

    @classmethod
    def get_row_sequence(cls, request: HttpRequest) -> Sequence[object]:
        return [
            *StubModel.objects.order_by("name"),
            *StubEntry.objects.order_by("title"),
        ]

    @classmethod
    def get_model_queryset(cls, request: HttpRequest, model: type[Model]) -> QuerySet:
        queryset = super().get_model_queryset(request, model)
        if model is StubEntry:
            return queryset.exclude(title__startswith="secret")
        return queryset

    @classmethod
    def authorise_instance(cls, request: HttpRequest, instance: Model) -> None:
        return None

    @classmethod
    def get_actions(cls, request: HttpRequest) -> list:
        return [_TouchStubAction()]


class _ForgetfulConfig(_MixedConfig):
    """Lists several models but never supplies their rows."""

    url_name = "forgetful"
    menu_label = "Forgetful"
    table_key = "forgetful"

    @classmethod
    def get_row_sequence(cls, request: HttpRequest) -> Sequence[object] | None:
        return super(_MixedConfig, cls).get_row_sequence(request)


class _SearchableTable(_MixedTable):
    search_fields = ["name"]


class _SearchableConfig(_MixedConfig):
    url_name = "searchable"
    menu_label = "Searchable"
    table_key = "searchable"
    list_view = _SearchableTable


CONFIG = [NavGroup("Mixed", [_MixedConfig, _ForgetfulConfig, _SearchableConfig])]


def _get(path_string: str, **request_kwargs: object) -> HttpResponse:
    response = call_view(
        make_request(path_string, **request_kwargs), path_string, CONFIG
    )
    assert isinstance(response, HttpResponse)
    return response


def _post(path_string: str, data: dict[str, str]) -> HttpResponse:
    response = call_view(
        make_request(path_string, method="post", data=data, htmx=True),
        path_string,
        CONFIG,
    )
    assert isinstance(response, HttpResponse)
    return response


def _rows(response: HttpResponse) -> list[str]:
    document = lxml.html.fromstring(response.content.decode())
    return [
        link.text_content().strip()
        for link in document.cssselect("table tbody a[href]")
    ]


def test_one_table_lists_the_rows_of_both_models(mock_site_context: Site) -> None:
    stub = make_stub("Alpha")
    make_stub_entry(stub, "Entry one")

    assert _rows(_get("mixed")) == ["Alpha", "Entry one"]


def test_a_rows_link_carries_its_row_key(mock_site_context: Site) -> None:
    entry = make_stub_entry(make_stub(), "Entry one")
    document = lxml.html.fromstring(_get("mixed").content.decode())

    hrefs = [link.get("href") for link in document.cssselect("table tbody a[href]")]

    assert hrefs[-1].endswith(f"/mixed/{RowKey.of(entry)}")


def _instance_page_text(response: HttpResponse) -> str:
    document = lxml.html.fromstring(response.content.decode())
    return document.cssselect("[data-stub-details]")[0].text_content().strip()


def test_an_instance_page_opens_for_a_row_of_the_first_model(
    mock_site_context: Site,
) -> None:
    stub = make_stub("Alpha")

    response = _get(f"mixed/{RowKey.of(stub)}")

    assert _instance_page_text(response) == "Alpha"


def test_an_instance_page_opens_for_a_row_of_the_second_model(
    mock_site_context: Site,
) -> None:
    entry = make_stub_entry(make_stub("Alpha"), "Entry one")

    response = _get(f"mixed/{RowKey.of(entry)}")

    assert _instance_page_text(response) == "Entry one"


def test_row_detail_is_offered_only_for_the_rows_that_have_it(
    mock_site_context: Site,
) -> None:
    stub = make_stub("Alpha")
    make_stub_entry(stub, "Entry one")
    document = lxml.html.fromstring(_get("mixed").content.decode())

    details = document.cssselect("table [data-test-detail]")

    assert [detail.text_content().strip() for detail in details] == [
        "Detail for Entry one"
    ]


def test_a_row_action_limited_to_one_model_acts_on_that_models_row(
    mock_site_context: Site,
) -> None:
    stub = make_stub("Alpha")

    response = _post("mixed/__actions/touch", {"item": str(RowKey.of(stub))})

    assert response.status_code == 204


def test_a_row_action_limited_to_one_model_refuses_a_key_for_another(
    mock_site_context: Site,
) -> None:
    entry = make_stub_entry(make_stub("Alpha"), "Entry one")

    response = _post("mixed/__actions/touch", {"item": str(RowKey.of(entry))})

    assert response.status_code == 404


def test_a_row_action_limited_to_one_model_refuses_a_bare_pk(
    mock_site_context: Site,
) -> None:
    stub = make_stub("Alpha")

    response = _post("mixed/__actions/touch", {"item": str(stub.pk)})

    assert response.status_code == 404


@pytest.mark.parametrize(
    "key",
    [
        "not-a-key",
        "panel_framework.stubmodel:not-a-number",
        "panel_framework.stubmodel:999999",
        "panel_framework.stubchild:1",
        "auth.user:1",
        "panel_framework.stubmodel",
    ],
)
def test_a_key_that_names_no_listed_row_is_a_404(
    mock_site_context: Site, key: str
) -> None:
    make_stub("Alpha")

    with pytest.raises(Http404):
        _get(f"mixed/{key}")


def test_a_row_outside_its_models_scope_is_a_404(mock_site_context: Site) -> None:
    hidden = make_stub_entry(make_stub("Alpha"), "secret entry")

    with pytest.raises(Http404):
        _get(f"mixed/{RowKey.of(hidden)}")


def test_the_table_has_no_search_sort_export_or_selection_controls(
    mock_site_context: Site,
) -> None:
    make_stub_entry(make_stub("Alpha"), "Entry one")
    document = lxml.html.fromstring(_get("mixed").content.decode())

    controls = document.cssselect(
        "input[type=search], [aria-sort], [x-data=tableSelection], "
        "a[href*='-export='], input[type=checkbox]"
    )

    assert controls == []


def test_an_export_request_is_a_404(mock_site_context: Site) -> None:
    make_stub("Alpha")

    with pytest.raises(Http404):
        _get("mixed", data={"mixed-export": "csv"})


def test_a_list_over_several_models_must_supply_its_rows(
    mock_site_context: Site,
) -> None:
    with pytest.raises(ImproperlyConfigured, match="get_row_sequence"):
        _get("forgetful")


def test_a_list_over_several_models_cannot_be_searched(
    mock_site_context: Site,
) -> None:
    with pytest.raises(ImproperlyConfigured, match="search_fields"):
        _get("searchable")
