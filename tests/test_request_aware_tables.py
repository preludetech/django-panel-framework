"""A table can vary its columns and filters per request, and every request-time
read honours that, while the startup checks keep reading the static sets."""

from __future__ import annotations

import pytest

from django.core.exceptions import ImproperlyConfigured
from django.http import HttpRequest
from django.test import RequestFactory

from panel_framework.checks import filter_key_errors
from panel_framework.filters import ChoiceFilter, TableFilter
from panel_framework.panels import DataTablePanel, table_region_context
from panel_framework.tables import Column, TableQuery
from tests.helpers import make_stub
from tests.stub_panels import StubDataTable


def _wants_extras(request: HttpRequest) -> bool:
    return "extras" in request.GET


class _RequestAwareTable(StubDataTable):
    """Adds a sortable Score column and a Score filter when `?extras` is sent."""

    @classmethod
    def get_request_columns(cls, request: HttpRequest) -> list[Column]:
        columns = cls.get_columns()
        if _wants_extras(request):
            columns = [
                *columns,
                Column(
                    header="Score",
                    template_name="cotton/data-table-cells/text.html",
                    attr="sat_score",
                    sortable=True,
                ),
            ]
        return columns

    @classmethod
    def get_request_filters(cls, request: HttpRequest) -> list[TableFilter]:
        filters = cls.get_filters()
        if _wants_extras(request):
            filters = [
                *filters,
                ChoiceFilter(
                    "score",
                    "Score",
                    lookup="sat_score",
                    choices=[("10", "Ten"), ("20", "Twenty")],
                ),
            ]
        return filters


def _request(**params: str) -> HttpRequest:
    return RequestFactory().get("/", params)


def _context(request: HttpRequest) -> dict[str, object]:
    query = _RequestAwareTable.parse_query(request, "stub")
    queryset = _RequestAwareTable.filter_queryset(
        request, _RequestAwareTable.get_queryset(request), query
    )
    return _RequestAwareTable.get_context(
        request,
        query,
        queryset,
        base_url="/",
        page_url="/",
        region_id="stub-region",
    )


def test_a_sort_is_accepted_only_for_a_column_the_request_adds() -> None:
    with_extras = _RequestAwareTable.parse_query(
        _request(extras="1", **{"stub-sort": "sat_score"}), "stub"
    )
    without_extras = _RequestAwareTable.parse_query(
        _request(**{"stub-sort": "sat_score"}), "stub"
    )

    assert with_extras.sort == "sat_score"
    assert without_extras.sort == ""


def test_a_filter_value_is_kept_only_for_a_filter_the_request_adds() -> None:
    with_extras = _RequestAwareTable.parse_query(
        _request(extras="1", **{"stub-score": "10"}), "stub"
    )
    without_extras = _RequestAwareTable.parse_query(
        _request(**{"stub-score": "10"}), "stub"
    )

    assert with_extras.filters == {"score": ["10"]}
    assert without_extras.filters == {}


@pytest.mark.django_db
def test_a_request_added_filter_narrows_the_queryset() -> None:
    make_stub(name="ten", sat_score=10)
    make_stub(name="twenty", sat_score=20)
    request = _request(extras="1", **{"stub-score": "20"})
    query = _RequestAwareTable.parse_query(request, "stub")

    rows = _RequestAwareTable.filter_queryset(
        request, _RequestAwareTable.get_queryset(request), query
    )

    assert [row.name for row in rows] == ["twenty"]


def test_a_request_added_filter_is_listed_in_the_applied_filter_text() -> None:
    request = _request(extras="1", **{"stub-score": "10"})
    query = _RequestAwareTable.parse_query(request, "stub")

    assert _RequestAwareTable.applied_filter_text(request, query) == ["Score: Ten"]


@pytest.mark.django_db
def test_the_context_carries_the_request_columns_and_filters() -> None:
    plain = _context(_request())
    extras = _context(_request(extras="1"))

    assert [c.header for c in plain["columns"]] == ["Name", "Kind", "SAT score"]  # type: ignore[attr-defined]
    assert [c.header for c in extras["columns"]] == [  # type: ignore[attr-defined]
        "Name",
        "Kind",
        "SAT score",
        "Score",
    ]
    assert [entry["filter"].key for entry in plain["toolbar"]] == ["kind", "active"]  # type: ignore[attr-defined]
    assert [entry["filter"].key for entry in extras["toolbar"]] == [  # type: ignore[attr-defined]
        "kind",
        "active",
        "score",
    ]


@pytest.mark.django_db
def test_the_table_colspan_counts_the_request_columns() -> None:
    plain = table_region_context(
        _RequestAwareTable,
        request=_request(),
        noun="stubs",
        entry_count="0 stubs",
        bulk_entries=[],
    )
    extras = table_region_context(
        _RequestAwareTable,
        request=_request(extras="1"),
        noun="stubs",
        entry_count="0 stubs",
        bulk_entries=[],
    )

    assert extras["table_colspan"] == plain["table_colspan"] + 1  # type: ignore[operator]


def test_the_startup_check_reads_only_the_static_filters() -> None:
    class _BadOnRequestTable(_RequestAwareTable):
        @classmethod
        def get_request_filters(cls, request: HttpRequest) -> list[TableFilter]:
            return [ChoiceFilter("page", "Page", lookup="kind", choices=[("a", "A")])]

    class _BadOnRequestPanel(DataTablePanel):
        data_table = _BadOnRequestTable
        table_key = "bad_on_request"

    assert filter_key_errors(_BadOnRequestPanel) == []


@pytest.mark.parametrize("bad_key", ["page", "Bad Key!"])
def test_a_request_filter_with_an_invalid_key_raises(bad_key: str) -> None:
    class _BadKeyTable(_RequestAwareTable):
        @classmethod
        def get_request_filters(cls, request: HttpRequest) -> list[TableFilter]:
            return [ChoiceFilter(bad_key, "Bad", lookup="kind", choices=[("a", "A")])]

    request = _request()

    with pytest.raises(ImproperlyConfigured, match="declares a filter key"):
        _BadKeyTable.parse_query(request, "stub")
    with pytest.raises(ImproperlyConfigured, match="declares a filter key"):
        _BadKeyTable.applied_filter_text(request, TableQuery(key="stub"))
