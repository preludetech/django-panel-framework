"""A table can vary its columns and filters per request, and every request-time
read honours that, while the startup checks keep reading the static sets."""

from __future__ import annotations

from typing import cast

import pytest

from django.core.exceptions import ImproperlyConfigured
from django.core.paginator import Page
from django.db.models import QuerySet
from django.http import HttpRequest
from django.test import RequestFactory

from panel_framework.bulk_actions import BulkAction
from panel_framework.checks import filter_key_errors
from panel_framework.context import PanelContext
from panel_framework.filters import ChoiceFilter, TableFilter
from panel_framework.panels import DataTablePanel, table_region_context
from panel_framework.tables import Column, TableQuery
from panel_framework.views import SectionConfigBase
from tests.helpers import make_stub
from tests.stub_models import StubModel
from tests.stub_panels import StubDataTable, StubDataTablePanel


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


def test_a_sort_is_accepted_for_a_column_the_request_adds() -> None:
    query = _RequestAwareTable.parse_query(
        _request(extras="1", **{"stub-sort": "sat_score"}), "stub"
    )

    assert query.sort == "sat_score"


def test_a_sort_is_dropped_for_a_column_the_request_does_not_add() -> None:
    query = _RequestAwareTable.parse_query(
        _request(**{"stub-sort": "sat_score"}), "stub"
    )

    assert query.sort == ""


def test_a_filter_value_is_kept_for_a_filter_the_request_adds() -> None:
    query = _RequestAwareTable.parse_query(
        _request(extras="1", **{"stub-score": "10"}), "stub"
    )

    assert query.filters == {"score": ["10"]}


def test_a_filter_value_is_dropped_for_a_filter_the_request_does_not_add() -> None:
    query = _RequestAwareTable.parse_query(_request(**{"stub-score": "10"}), "stub")

    assert query.filters == {}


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
@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({}, ["Name", "Kind", "SAT score"]),
        ({"extras": "1"}, ["Name", "Kind", "SAT score", "Score"]),
    ],
)
def test_the_context_carries_the_request_columns(
    params: dict[str, str], expected: list[str]
) -> None:
    context = _context(_request(**params))

    assert [c.header for c in context["columns"]] == expected  # type: ignore[attr-defined]


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({}, ["kind", "active"]),
        ({"extras": "1"}, ["kind", "active", "score"]),
    ],
)
def test_the_context_carries_the_request_filters(
    params: dict[str, str], expected: list[str]
) -> None:
    context = _context(_request(**params))

    assert [entry["filter"].key for entry in context["toolbar"]] == expected  # type: ignore[attr-defined]


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("params", "expected"),
    [({}, 3), ({"extras": "1"}, 4)],
)
def test_the_table_colspan_counts_the_request_columns(
    params: dict[str, str], expected: int
) -> None:
    context = table_region_context(
        _RequestAwareTable,
        request=_request(**params),
        noun="stubs",
        entry_count="0 stubs",
        bulk_entries=[],
    )

    assert context["table_colspan"] == expected


def test_the_startup_check_reads_only_the_static_filters() -> None:
    class _BadOnRequestTable(_RequestAwareTable):
        @classmethod
        def get_request_filters(cls, request: HttpRequest) -> list[TableFilter]:
            return [ChoiceFilter("page", "Page", lookup="kind", choices=[("a", "A")])]

    class _BadOnRequestPanel(DataTablePanel):
        data_table = _BadOnRequestTable
        table_key = "bad_on_request"

    assert filter_key_errors(_BadOnRequestPanel) == []


def _bad_key_table(bad_key: str) -> type[_RequestAwareTable]:
    class _BadKeyTable(_RequestAwareTable):
        @classmethod
        def get_request_filters(cls, request: HttpRequest) -> list[TableFilter]:
            return [ChoiceFilter(bad_key, "Bad", lookup="kind", choices=[("a", "A")])]

    return _BadKeyTable


@pytest.mark.parametrize("bad_key", ["page", "Bad Key!"])
def test_parsing_a_query_with_an_invalid_request_filter_key_raises(
    bad_key: str,
) -> None:
    with pytest.raises(ImproperlyConfigured, match="declares a filter key"):
        _bad_key_table(bad_key).parse_query(_request(), "stub")


@pytest.mark.parametrize("bad_key", ["page", "Bad Key!"])
def test_listing_applied_filters_with_an_invalid_request_filter_key_raises(
    bad_key: str,
) -> None:
    with pytest.raises(ImproperlyConfigured, match="declares a filter key"):
        _bad_key_table(bad_key).applied_filter_text(_request(), TableQuery(key="stub"))


class _RecordFilterPanel(StubDataTablePanel):
    """Offers a filter whose one choice is the kind of the panel's own record."""

    #: One item for each call of `get_table_filters`.
    calls: list[None]

    def get_table_filters(self) -> list[TableFilter]:
        self.calls.append(None)
        record = cast(StubModel, self.instance)
        return [
            *super().get_table_filters(),
            ChoiceFilter(
                "own", "Own kind", lookup="kind", choices=[(record.kind, "Mine")]
            ),
        ]

    def get_bulk_actions(self) -> list[BulkAction]:
        return []


def _record_panel(**params: str) -> _RecordFilterPanel:
    panel = _RecordFilterPanel(
        PanelContext(
            request=_request(**params),
            instance=StubModel(kind="a"),
            base_url="/p",
            name="",
            config=SectionConfigBase,
            page_url="/p",
        )
    )
    panel.calls = []
    return panel


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("value", "selected", "shown"),
    [("a", ["a"], ["first"]), ("b", [], ["first", "second"])],
    ids=["the record's", "another"],
)
def test_a_panel_filter_is_built_from_its_record(
    value: str, selected: list[str], shown: list[str]
) -> None:
    make_stub(name="first", kind="a")
    make_stub(name="second", kind="b")
    panel = _record_panel(**{"stub-own": value})

    context = panel.get_context_data()

    entries = {entry["filter"].key: entry for entry in context["toolbar"]}  # type: ignore[attr-defined]
    assert entries["own"]["values"] == selected
    assert [row["object"].name for row in context["rows"]] == shown  # type: ignore[attr-defined]
    assert len(panel.calls) == 1


def test_a_panel_filter_is_listed_in_the_applied_filter_text() -> None:
    panel = _record_panel(**{"stub-own": "a"})

    text = StubDataTable.applied_filter_text(
        panel.request, panel.table_query, panel.get_table_filters()
    )

    assert text == ["Own kind: Mine"]


class _OldSignaturesTable(StubDataTable):
    """Overrides written before the table methods took `filters`."""

    @classmethod
    def parse_query(cls, request: HttpRequest, key: str) -> TableQuery:  # type: ignore[override]
        return super().parse_query(request, key)

    @classmethod
    def filter_queryset(  # type: ignore[override]
        cls, request: HttpRequest, queryset: QuerySet, query: TableQuery
    ) -> QuerySet:
        return super().filter_queryset(request, queryset, query)

    @classmethod
    def get_context(  # type: ignore[override]
        cls,
        request: HttpRequest,
        query: TableQuery,
        queryset: QuerySet,
        *,
        base_url: str,
        page_url: str,
        region_id: str,
        page_obj: Page | None = None,
        open_groups: frozenset[str] | None = frozenset(),
    ) -> dict[str, object]:
        return super().get_context(
            request,
            query,
            queryset,
            base_url=base_url,
            page_url=page_url,
            region_id=region_id,
            page_obj=page_obj,
            open_groups=open_groups,
        )


class _OldSignaturesPanel(StubDataTablePanel):
    data_table = _OldSignaturesTable

    def get_bulk_actions(self) -> list[BulkAction]:
        return []


@pytest.mark.django_db
def test_a_panel_with_no_filters_of_its_own_passes_none_to_its_table() -> None:
    make_stub(name="first", kind="a")
    make_stub(name="second", kind="b")
    panel = _OldSignaturesPanel(
        PanelContext(
            request=_request(**{"stub-kind": "a"}),
            instance=None,
            base_url="/p",
            name="",
            config=SectionConfigBase,
            page_url="/p",
        )
    )

    context = panel.get_context_data()

    assert [row["object"].name for row in context["rows"]] == ["first"]  # type: ignore[attr-defined]


@pytest.mark.parametrize("bad_key", ["page", "Bad Key!"])
def test_parsing_a_query_with_an_invalid_key_in_a_passed_list_raises(
    bad_key: str,
) -> None:
    filters: list[TableFilter] = [ChoiceFilter(bad_key, "Bad", choices=[("a", "A")])]

    with pytest.raises(ImproperlyConfigured, match="declares a filter key"):
        StubDataTable.parse_query(_request(), "stub", filters)
