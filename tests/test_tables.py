"""Tests for data tables: query parsing, columns, region refreshes, filters, the
mobile card layout and the CSV export."""

from __future__ import annotations

import csv
import io
from collections.abc import Callable
from typing import Literal, cast
from unittest import mock

import lxml.html
import pytest

from django.contrib.sites.models import Site
from django.core.exceptions import ImproperlyConfigured
from django.core.paginator import Page, Paginator
from django.db.models import Model, QuerySet
from django.http import (
    Http404,
    HttpRequest,
    HttpResponse,
    QueryDict,
    StreamingHttpResponse,
)
from django.template.loader import render_to_string
from django.test import Client, RequestFactory
from django.urls import reverse
from django.utils import timezone

from panel_framework.context import PanelContext
from panel_framework.filters import ChoiceFilter, TableFilter
from panel_framework.panels import DataTablePanel
from panel_framework.tables import (
    FILTER_SEARCH_THRESHOLD,
    Column,
    DataTable,
    ExportColumn,
    TableQuery,
    list_page_links,
    page_links,
)
from panel_framework.views import (
    BaseViewConfig,
    ListViewConfig,
    NavGroup,
    SectionConfig,
    SectionConfigBase,
)
from tests.cotton_helpers import render_cotton
from tests.helpers import make_stub, make_stub_sortable
from tests.stub_panels import (
    POLL_CONFIG,
    StubChildRowsDataTable,
    StubChildRowsTablePanel,
    StubCompactTablePanel,
    StubDataTable,
    StubDataTablePanel,
    StubDetailDataTable,
    StubFilteredSequenceTablePanel,
    StubLeadingColumnChildRowsTablePanel,
    StubPlaceholderDataTable,
    StubPlaceholderTablePanel,
    StubPlainDataTable,
    StubSequenceDataTable,
    StubSequenceRow,
    StubSequenceTablePanel,
    StubSortableDataTable,
    StubTileDataTable,
)
from tests.view_helpers import bind_table_panel, call_view, fetch, make_request

pytestmark = pytest.mark.django_db


def test_parse_query_drops_nul_characters_from_the_search_term() -> None:
    request = RequestFactory().get("/", {"stub-q": "Ad\x00a"})

    query = StubDataTable.parse_query(request, "stub")

    assert query.search == "Ada"


def test_table_query_to_params_round_trips() -> None:
    request = RequestFactory().get("/", {"stub-page": "3", "stub-zzz": "nope"})

    query = StubDataTable.parse_query(request, "stub")

    assert query.to_params() == {"stub-page": ["3"]}


def test_invalid_sort_is_ignored() -> None:
    request = RequestFactory().get("/", {"stub-sort": "nope"})

    query = StubDataTable.parse_query(request, "stub")

    assert query.sort == ""


def test_column_derives_sort_field() -> None:
    column = Column("N", "t", text_attr="user.name", sortable=True)

    assert column.sort_field == "user__name"


def test_a_column_with_a_url_is_a_link() -> None:
    column = Column(
        header="Name",
        template_name="cotton/data-table-cells/link.html",
        text_attr="name",
        url_name="panel_framework_test:framework",
        url_path_template="stubs/{pk}",
    )

    assert column.is_link is True


def test_a_column_with_no_url_is_not_a_link() -> None:
    column = Column(
        header="Name", template_name="cotton/data-table-cells/text.html", attr="name"
    )

    assert column.is_link is False


def test_a_table_with_no_page_size_pages_at_the_declared_default(settings) -> None:
    """Ten rows is few enough that the pager sits on screen below the table."""
    del settings.PANEL_TABLE_PAGE_SIZE

    assert DataTable.get_page_size() == 10


def test_a_table_with_no_page_size_pages_at_the_projects_setting(settings) -> None:
    settings.PANEL_TABLE_PAGE_SIZE = 3

    assert DataTable.get_page_size() == 3


def test_a_table_that_sets_page_size_ignores_the_setting(settings) -> None:
    class SizedTable(DataTable):
        page_size = 7

    settings.PANEL_TABLE_PAGE_SIZE = 3

    assert SizedTable.get_page_size() == 7


# A table panel refreshes its region, never its whole frame.
#
# A sort, search or page click targets the panel's region id and gets back the
# region template alone. Any other request for the panel's URL gets the whole
# panel, frame and title included.


# Enough rows for a second page, whatever the page size.
_PAGE_SIZE = StubDataTable.get_page_size()
_ROWS = _PAGE_SIZE + 5


def _panel_path(stub_pk: object) -> str:
    return f"stubs/{stub_pk}/__tabs/default"


def _region_id() -> str:
    return "stub-table"


def test_a_request_targeting_the_region_gets_the_table_without_the_frame(
    mock_site_context: Site,
) -> None:
    stub = make_stub(name="row-x")

    html = fetch(
        _panel_path(stub.pk), htmx=True, hx_target=_region_id()
    ).content.decode()

    document = lxml.html.fromstring(html)
    assert document.cssselect(f"#{_region_id()}")
    assert "row-x" in document.text_content()
    assert document.xpath("descendant-or-self::section") == []
    title = StubDataTablePanel.title
    assert title not in [h2.text_content().strip() for h2 in document.iter("h2")]


def test_a_plain_get_keeps_the_frame(mock_site_context: Site) -> None:
    stub = make_stub(name="row-x")

    html = fetch(_panel_path(stub.pk)).content.decode()

    document = lxml.html.fromstring(html)
    assert document.cssselect('[data-panel="default"]')
    title = StubDataTablePanel.title
    assert title in [h2.text_content().strip() for h2 in document.iter("h2")]


def test_the_frame_refetches_its_own_region_on_the_stubs_declared_event(
    mock_site_context: Site,
) -> None:
    stub = make_stub(name="row-x")

    html = fetch(_panel_path(stub.pk)).content.decode()

    assert 'hx-trigger="itemChanged from:body"' in html
    assert f'hx-target="#{_region_id()}"' in html
    assert f'hx-get="/test-panel/framework/{_panel_path(stub.pk)}"' in html


@pytest.fixture
def table_header(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        StubDataTablePanel,
        "header_template_name",
        "panel_framework/test_table_header.html",
    )


_HEADER_SELECTOR = f"#{_region_id()}-header"


@pytest.mark.usefixtures("table_header")
def test_a_table_header_renders_above_the_region(mock_site_context: Site) -> None:
    stub = make_stub(name="row-x")

    html = fetch(_panel_path(stub.pk)).content.decode()

    assert html.index("stub-table-header") < html.index(f'id="{_region_id()}"')


@pytest.mark.usefixtures("table_header")
def test_a_table_header_in_a_page_render_is_not_out_of_band(
    mock_site_context: Site,
) -> None:
    """Out-of-band content in a page that htmx is swapping in has no target yet."""
    stub = make_stub(name="row-x")

    html = fetch(_panel_path(stub.pk), htmx=True, hx_target="main-content")

    (header,) = lxml.html.fromstring(html.content.decode()).cssselect(_HEADER_SELECTOR)
    assert "hx-swap-oob" not in header.attrib


@pytest.mark.usefixtures("table_header")
def test_a_region_response_replaces_the_table_header_out_of_band(
    mock_site_context: Site,
) -> None:
    stub = make_stub(name="row-x")

    html = fetch(_panel_path(stub.pk), htmx=True, hx_target=_region_id())

    (header,) = lxml.html.fromstring(html.content.decode()).cssselect(_HEADER_SELECTOR)
    assert header.get("hx-swap-oob") == "true"


@pytest.mark.usefixtures("table_header")
def test_a_region_response_renders_the_table_header_from_the_panels_context(
    mock_site_context: Site,
) -> None:
    stub = make_stub(name="row-x")
    make_stub(name="row-y")

    html = fetch(_panel_path(stub.pk), htmx=True, hx_target=_region_id())

    (header,) = lxml.html.fromstring(html.content.decode()).cssselect(_HEADER_SELECTOR)
    assert header.text_content().strip() == "2 in the header"


def test_a_region_response_without_a_table_header_has_none(
    mock_site_context: Site,
) -> None:
    stub = make_stub(name="row-x")

    html = fetch(_panel_path(stub.pk), htmx=True, hx_target=_region_id())

    assert f"{_region_id()}-header" not in html.content.decode()


def test_two_tables_page_independently(mock_site_context: Site) -> None:
    stubs = [make_stub(name=f"row-{i:02d}") for i in range(_ROWS)]

    html = fetch(
        f"stubs/{stubs[0].pk}/__tabs/pair", data={"a-page": "2"}
    ).content.decode()

    document = lxml.html.fromstring(html)
    (table_a,) = document.cssselect("#a-table")
    (table_b,) = document.cssselect("#b-table")
    assert f"row-{_PAGE_SIZE:02d}" in table_a.text_content()
    assert f"row-{_ROWS - 1:02d}" in table_a.text_content()
    assert "row-00" not in table_a.text_content()
    assert "row-00" in table_b.text_content()
    assert f"row-{_PAGE_SIZE - 1:02d}" in table_b.text_content()
    assert f"row-{_PAGE_SIZE:02d}" not in table_b.text_content()


def test_links_keep_other_tables_state(mock_site_context: Site) -> None:
    stubs = [make_stub(name=f"row-{i:02d}") for i in range(30)]

    html = fetch(
        f"stubs/{stubs[0].pk}/__tabs/pair", data={"b-page": "2", "extra": "1"}
    ).content.decode()

    document = lxml.html.fromstring(html)
    (table_a,) = document.cssselect("#a-table")
    page_links = [
        link
        for link in table_a.cssselect("a[href]")
        if "a-page=" in link.get("href", "")
    ]
    assert page_links
    for link in page_links:
        href = link.get("href")
        assert "b-page=2" in href
        assert "extra=1" in href


def test_region_response_sets_push_url_to_page_url(mock_site_context: Site) -> None:
    stubs = [make_stub(name=f"row-{i:02d}") for i in range(30)]
    pk = stubs[0].pk

    response = fetch(
        f"stubs/{pk}/__tabs/pair/__panels/a",
        data={"a-page": "2"},
        htmx=True,
        hx_target="a-table",
    )

    assert (
        response["HX-Push-Url"]
        == f"/test-panel/framework/stubs/{pk}/__tabs/pair?a-page=2"
    )
    document = lxml.html.fromstring(response.content.decode())
    (page_one_link,) = [
        link
        for link in document.cssselect("a[href]")
        if "a-page=1" in link.get("href", "") and link.text_content().strip() == "1"
    ]
    assert page_one_link.get("href").startswith(
        f"/test-panel/framework/stubs/{pk}/__tabs/pair"
    )
    assert page_one_link.get("hx-get").startswith(
        f"/test-panel/framework/stubs/{pk}/__tabs/pair/__panels/a"
    )


def _fetch_pair_region_a(
    pk: object, data: dict[str, str], current_url: str
) -> tuple[str, lxml.html.HtmlElement]:
    response = fetch(
        f"stubs/{pk}/__tabs/pair/__panels/a",
        data=data,
        htmx=True,
        hx_target="a-table",
        current_url=current_url,
    )
    return response["HX-Push-Url"], lxml.html.fromstring(response.content.decode())


def _a_page_link_hrefs(document: lxml.html.HtmlElement) -> list[str]:
    hrefs = [
        link.get("href")
        for link in document.cssselect("a[href]")
        if "a-page=" in link.get("href", "")
    ]
    assert hrefs
    return hrefs


def test_region_request_takes_sibling_state_from_current_url(
    mock_site_context: Site,
) -> None:
    """Table a's links were rendered before table b moved to page 2, so they
    still say b-page=1; the browser's current URL has b's live state."""
    stubs = [make_stub(name=f"row-{i:02d}") for i in range(30)]
    pk = stubs[0].pk
    page_url = f"http://testserver/test-panel/framework/stubs/{pk}/__tabs/pair"

    push_url, document = _fetch_pair_region_a(
        pk,
        data={"a-page": "2", "b-page": "1"},
        current_url=f"{page_url}?a-page=1&b-page=2&extra=1",
    )

    assert "a-page=2" in push_url
    assert "b-page=2" in push_url
    assert "extra=1" in push_url
    assert "b-page=1" not in push_url
    for href in _a_page_link_hrefs(document):
        assert "b-page=2" in href
        assert "extra=1" in href


def test_event_refresh_keeps_own_state_from_current_url(
    mock_site_context: Site,
) -> None:
    """A refresh fired by an event carries no query, so the table used to fall
    back to page 1 in default order and push the bare URL. It keeps the
    state in the address bar and leaves the address bar alone."""
    stubs = [make_stub(name=f"row-{i:02d}") for i in range(30)]
    pk = stubs[0].pk
    page_path = f"/test-panel/framework/stubs/{pk}/__tabs/pair"

    response = fetch(
        f"stubs/{pk}/__tabs/pair/__panels/a",
        htmx=True,
        hx_target="a-table",
        event_refresh=True,
        current_url=f"http://testserver{page_path}?a-sort=-name&a-page=2&b-page=2",
    )

    assert response["HX-Replace-Url"] == "false"
    assert "HX-Push-Url" not in response
    document = lxml.html.fromstring(response.content.decode())
    for href in _a_page_link_hrefs(document):
        assert "a-sort=-name" in href
        assert "b-page=2" in href
    (table_a,) = document.cssselect("#a-table")
    assert "row-00" not in table_a.text_content()


@pytest.mark.parametrize(
    ("event_refresh", "poll_marker"),
    [(True, None), (False, "old")],
    ids=["event-refresh", "poll"],
)
def test_an_event_refresh_or_poll_sent_from_another_address_leaves_history_alone(
    mock_site_context: Site, event_refresh: bool, poll_marker: str | None
) -> None:
    """The reader may have gone elsewhere by the time either is answered, so it
    does not write its own page's address over theirs."""
    another_page = reverse("panel_framework_test:framework", args=["stubs"])
    request = make_request(
        "stub-poll",
        htmx=True,
        hx_target="polled-table",
        event_refresh=event_refresh,
        poll_marker=poll_marker,
        current_url=f"http://testserver{another_page}",
    )

    response = call_view(request, "stub-poll", config=POLL_CONFIG)

    assert response["HX-Replace-Url"] == "false"
    assert "HX-Push-Url" not in response


def test_reset_link_without_own_state_still_resets_the_table(
    mock_site_context: Site,
) -> None:
    """A link whose query is empty (Clear filters) returns the table to its
    default: only an event refresh takes the table's own state from the
    address bar."""
    stubs = [make_stub(name=f"row-{i:02d}") for i in range(30)]
    pk = stubs[0].pk
    page_path = f"/test-panel/framework/stubs/{pk}/__tabs/pair"

    response = fetch(
        f"stubs/{pk}/__tabs/pair/__panels/a",
        htmx=True,
        hx_target="a-table",
        current_url=f"http://testserver{page_path}?a-sort=-name&a-page=2&b-page=2",
    )

    assert response["HX-Push-Url"] == f"{page_path}?b-page=2"


def test_region_request_ignores_current_url_for_another_page(
    mock_site_context: Site,
) -> None:
    stubs = [make_stub(name=f"row-{i:02d}") for i in range(30)]
    pk = stubs[0].pk

    push_url, document = _fetch_pair_region_a(
        pk,
        data={"a-page": "2", "b-page": "1"},
        current_url=f"http://testserver/test-panel/framework/stubs/{pk}/__tabs/default?b-page=2",
    )

    assert "b-page=1" in push_url
    assert "b-page=2" not in push_url
    for href in _a_page_link_hrefs(document):
        assert "b-page=2" not in href


def test_region_response_replaces_history_when_url_is_unchanged(
    mock_site_context: Site,
) -> None:
    """A refresh that lands on the URL already in the address bar must not
    stack a duplicate history entry, nor touch history at all: any history
    update closes an open modal or quick view."""
    stubs = [make_stub(name=f"row-{i:02d}") for i in range(30)]
    pk = stubs[0].pk
    page_url = f"/test-panel/framework/stubs/{pk}/__tabs/pair"

    response = fetch(
        f"stubs/{pk}/__tabs/pair/__panels/a",
        data={"a-page": "2"},
        htmx=True,
        hx_target="a-table",
        current_url=f"http://testserver{page_url}?a-page=2",
    )

    assert response["HX-Replace-Url"] == "false"
    assert "HX-Push-Url" not in response


def test_region_response_treats_a_trailing_slash_as_the_same_url(
    mock_site_context: Site,
) -> None:
    stubs = [make_stub(name=f"row-{i:02d}") for i in range(30)]
    pk = stubs[0].pk
    page_url = f"/test-panel/framework/stubs/{pk}/__tabs/pair"

    response = fetch(
        f"stubs/{pk}/__tabs/pair/__panels/a",
        htmx=True,
        hx_target="a-table",
        current_url=f"http://testserver{page_url}/",
    )

    assert response["HX-Replace-Url"] == "false"
    assert "HX-Push-Url" not in response


def test_plain_get_renders_pushed_state(mock_site_context: Site) -> None:
    stubs = [make_stub(name=f"row-{i:02d}") for i in range(_ROWS)]
    pk = stubs[0].pk

    html = fetch(f"stubs/{pk}/__tabs/pair", data={"a-page": "2"}).content.decode()

    document = lxml.html.fromstring(html)
    (table_a,) = document.cssselect("#a-table")
    assert f"row-{_ROWS - 1:02d}" in table_a.text_content()
    assert "row-00" not in table_a.text_content()
    assert 'data-panel="a"' in html


def test_search_trigger_sets_replace_url(mock_site_context: Site) -> None:
    stub = make_stub(name="row-x")

    response = fetch(
        _panel_path(stub.pk),
        data={"stub-q": "row"},
        htmx=True,
        hx_target=_region_id(),
        hx_trigger="stub-search",
    )

    assert "HX-Push-Url" not in response
    assert (
        response["HX-Replace-Url"]
        == f"/test-panel/framework/{_panel_path(stub.pk)}?stub-q=row"
    )


def test_pagination_links_in_a_sorted_region_response_keep_the_sort(
    client: Client, mock_site_context: Site
) -> None:
    for i in range(StubDataTable.get_page_size() + 2):
        make_stub(name=f"row-{i:02d}")

    response = client.get(
        "/test-panel/framework/stubs/",
        {"stubs-sort": "name"},
        headers={"HX-Request": "true", "HX-Target": "stubs-table"},
    )

    document = lxml.html.fromstring(response.content.decode())
    (page_two_link,) = [
        link
        for link in document.cssselect("#stubs-table a[href]")
        if link.text_content().strip() == "2"
    ]
    assert "stubs-sort=name" in page_two_link.get("href")
    assert "stubs-page=2" in page_two_link.get("href")


def test_sort_link_resets_page(mock_site_context: Site) -> None:
    stubs = [make_stub(name=f"row-{i:02d}") for i in range(30)]

    html = fetch(
        f"stubs/{stubs[0].pk}/__tabs/pair", data={"a-page": "2"}
    ).content.decode()

    document = lxml.html.fromstring(html)
    (table_a,) = document.cssselect("#a-table")
    sort_links = [
        link
        for link in table_a.cssselect("a[href]")
        if "a-sort=-name" in link.get("href", "")
    ]
    assert sort_links
    for link in sort_links:
        assert "a-page" not in link.get("href")


def test_search_text_is_url_encoded(mock_site_context: Site) -> None:
    stub = make_stub(name="row-x")

    html = fetch(_panel_path(stub.pk), data={"stub-q": "a & b + c #"}).content.decode()

    document = lxml.html.fromstring(html)
    # The mobile sheet also carries the search text as a hidden input, so its
    # value round-trips through a "Show results" submit; select the visible
    # search box specifically.
    (search_input,) = document.cssselect("input[type='search'][name='stub-q']")
    assert search_input.get("value") == "a & b + c #"
    (sort_link,) = [
        link
        for link in document.cssselect("thead a[href]")
        if "stub-sort=-name" in link.get("href", "")
    ]
    href = sort_link.get("href")
    assert "stub-q=a" in href
    assert "%26" in href  # the encoded "&"
    assert "%2B" in href  # the encoded "+"
    assert "%23" in href  # the encoded "#"


class _NoSearchDataTable(StubDataTable):
    """The same rows and columns as StubDataTable, with no search box."""

    search_fields: list[str] = []


class _NoSearchTablePanel(DataTablePanel):
    title = "No search"
    data_table = _NoSearchDataTable
    table_key = "nosearch"


class _ExportOnlyDataTable(_NoSearchDataTable):
    """Nothing for the desktop toolbar but the export link: no search, no
    filters and no sort applied."""

    @staticmethod
    def get_filters() -> list[TableFilter]:
        return []

    @staticmethod
    def get_export_columns() -> list[ExportColumn]:
        return [ExportColumn("Name", "name")]


class _ExportOnlyTablePanel(DataTablePanel):
    title = "Export only"
    data_table = _ExportOnlyDataTable
    table_key = "exportonly"


class _SortOnlyNoSearchDataTable(_NoSearchDataTable):
    """Sortable, with no search, filters or export."""

    @staticmethod
    def get_filters() -> list[TableFilter]:
        return []

    @staticmethod
    def get_export_columns() -> list[ExportColumn]:
        return []


class _SortOnlyNoSearchTablePanel(DataTablePanel):
    title = "Sort only, no search"
    data_table = _SortOnlyNoSearchDataTable
    table_key = "sortnosearch"


def test_a_sort_only_table_keeps_its_sort_menu(
    mock_site_context: Site,
) -> None:
    """A table with no search, filters or export, only sortable columns, still
    renders the Sort menu."""
    panel = bind_table_panel(_SortOnlyNoSearchTablePanel)

    html = render_to_string(
        panel.region_template_name, panel.get_context_data(), request=panel.request
    )

    document = lxml.html.fromstring(html)
    assert document.cssselect("[role='menu'] a[role='menuitem'][href*='-sort=']")


class _CountingFilter(ChoiceFilter):
    """Counts `get_choices` calls, standing in for a filter whose choices
    come from a query."""

    calls = 0

    def get_choices(self, request: HttpRequest) -> list[tuple[str, str]]:
        type(self).calls += 1
        return [("a", "A"), ("b", "B")]


class _CountingDataTable(_NoSearchDataTable):
    @staticmethod
    def get_filters() -> list[TableFilter]:
        return [_CountingFilter("kind", "Kind", lookup="kind")]


class _CountingTablePanel(DataTablePanel):
    title = "Counting"
    data_table = _CountingDataTable
    table_key = "counting"


def test_a_filters_choices_are_fetched_once_per_request(
    mock_site_context: Site,
) -> None:
    _CountingFilter.calls = 0
    panel = bind_table_panel(_CountingTablePanel)

    panel.get_context_data()

    assert _CountingFilter.calls == 1


def test_a_table_without_search_fields_renders_no_search_input(
    mock_site_context: Site,
) -> None:
    panel = bind_table_panel(_NoSearchTablePanel)

    html = render_to_string(
        panel.region_template_name, panel.get_context_data(), request=panel.request
    )

    assert 'type="search"' not in html
    assert 'id="nosearch-table"' in html


def test_a_table_with_search_fields_renders_a_search_input(
    mock_site_context: Site,
) -> None:
    panel = bind_table_panel(StubDataTablePanel)

    html = render_to_string(
        panel.region_template_name, panel.get_context_data(), request=panel.request
    )

    assert 'type="search"' in html


def test_region_response_includes_announcement(mock_site_context: Site) -> None:
    stubs = [make_stub(name=f"row-{i:02d}") for i in range(_ROWS)]

    html = fetch(
        _panel_path(stubs[0].pk), htmx=True, hx_target=_region_id()
    ).content.decode()

    assert 'hx-swap-oob="innerHTML:#scope-announcer"' in html
    # The stub names Name as its default sort, so it reads as sorted from the start.
    assert f"Showing 1\u2013{_PAGE_SIZE} of {_ROWS}, sorted by Name" in html


def test_region_response_announcement_includes_sort(mock_site_context: Site) -> None:
    stubs = [make_stub(name=f"row-{i:02d}") for i in range(_ROWS)]

    html = fetch(
        _panel_path(stubs[0].pk),
        data={"stub-sort": "name"},
        htmx=True,
        hx_target=_region_id(),
    ).content.decode()

    assert f"Showing 1\u2013{_PAGE_SIZE} of {_ROWS}, sorted by Name" in html


def test_region_response_announcement_with_no_rows(mock_site_context: Site) -> None:
    stub = make_stub(name="row-x")

    html = fetch(
        _panel_path(stub.pk),
        data={"stub-q": "no-match"},
        htmx=True,
        hx_target=_region_id(),
    ).content.decode()

    assert "No results" in html


def test_plain_get_has_no_announcer_fragment(mock_site_context: Site) -> None:
    stub = make_stub(name="row-x")

    html = fetch(_panel_path(stub.pk)).content.decode()

    assert lxml.html.fromstring(html).cssselect("[hx-swap-oob]") == []


def test_search_form_hidden_inputs_carry_other_state(mock_site_context: Site) -> None:
    stub = make_stub(name="row-x")

    html = fetch(
        _panel_path(stub.pk), data={"stub-sort": "name", "b-page": "2"}
    ).content.decode()

    document = lxml.html.fromstring(html)
    (form,) = document.cssselect("#stub-search")
    names = [element.get("name") for element in form.cssselect("input[type='hidden']")]
    assert names.count("stub-sort") == 1
    assert "stub-q" not in names
    assert "stub-page" not in names
    assert "b-page" in names
    assert len(names) == len(set(names))


def test_invalid_filter_value_is_dropped(mock_site_context: Site) -> None:
    stub = make_stub(name="row-x")

    html = fetch(_panel_path(stub.pk), data={"stub-kind": "zzz"}).content.decode()

    assert "row-x" in html
    assert not lxml.html.fromstring(html).cssselect('a[aria-label*="Kind"]')


def test_filter_link_resets_page(mock_site_context: Site) -> None:
    stubs = [make_stub(name=f"row-{i:02d}") for i in range(30)]

    html = fetch(
        f"stubs/{stubs[0].pk}/__tabs/pair", data={"a-page": "2"}
    ).content.decode()

    document = lxml.html.fromstring(html)
    (table_a,) = document.cssselect("#a-table")
    filter_links = [
        link
        for link in table_a.cssselect("a[href]")
        if "a-kind=a" in link.get("href", "")
    ]
    assert filter_links
    for link in filter_links:
        assert "a-page" not in link.get("href")


def test_filter_links_keep_other_tables_state(mock_site_context: Site) -> None:
    stubs = [make_stub(name=f"row-{i:02d}") for i in range(30)]

    html = fetch(
        f"stubs/{stubs[0].pk}/__tabs/pair", data={"b-kind": "a"}
    ).content.decode()

    document = lxml.html.fromstring(html)
    (table_a,) = document.cssselect("#a-table")
    filter_links = [
        link
        for link in table_a.cssselect("a[href]")
        if "a-kind=" in link.get("href", "")
    ]
    assert filter_links
    for link in filter_links:
        assert "b-kind=a" in link.get("href")


def test_clear_all_keeps_search_and_sort(mock_site_context: Site) -> None:
    stub = make_stub(name="row-x", kind="a")

    html = fetch(
        _panel_path(stub.pk),
        data={"stub-sort": "name", "stub-q": "row", "stub-kind": "a"},
    ).content.decode()

    document = lxml.html.fromstring(html)
    (clear_link,) = document.cssselect("a[data-testid='filters-clear']")
    href = clear_link.get("href")
    assert "stub-sort=name" in href
    assert "stub-q=row" in href
    assert "stub-kind" not in href


def test_clear_all_is_absent_with_only_a_search(mock_site_context: Site) -> None:
    stub = make_stub(name="row-x", kind="a")

    html = fetch(_panel_path(stub.pk), data={"stub-q": "row"}).content.decode()

    document = lxml.html.fromstring(html)
    assert not document.cssselect("[data-testid='filters-clear']")


def test_search_input_keeps_its_id_and_name_and_has_a_label(
    mock_site_context: Site,
) -> None:
    panel = bind_table_panel(StubDataTablePanel)

    html = render_to_string(
        panel.region_template_name, panel.get_context_data(), request=panel.request
    )

    document = lxml.html.fromstring(html)
    (search_input,) = document.cssselect('input[type="search"]')
    assert search_input.get("id") == "stub-q"
    assert search_input.get("name") == "stub-q"
    assert document.cssselect('label[for="stub-q"]')


@pytest.mark.parametrize(
    ("panel_class", "placeholder"),
    [
        (StubDataTablePanel, DataTable.search_placeholder),
        (StubPlaceholderTablePanel, StubPlaceholderDataTable.search_placeholder),
    ],
)
def test_the_search_field_shows_its_tables_placeholder_and_is_named_search(
    mock_site_context: Site,
    panel_class: type[DataTablePanel],
    placeholder: str,
) -> None:
    panel = bind_table_panel(panel_class)

    html = render_to_string(
        panel.region_template_name, panel.get_context_data(), request=panel.request
    )

    document = lxml.html.fromstring(html)
    (search_input,) = document.cssselect('input[type="search"]')
    assert search_input.get("placeholder") == placeholder
    (label,) = document.cssselect(f'label[for="{search_input.get("id")}"]')
    assert label.text_content().strip() == "Search"


def test_a_table_with_nothing_for_a_toolbar_renders_no_toolbar_form(
    mock_site_context: Site,
) -> None:
    panel = bind_table_panel(_NoSearchTablePanel)

    html = render_to_string(
        panel.region_template_name, panel.get_context_data(), request=panel.request
    )

    document = lxml.html.fromstring(html)
    assert not document.cssselect("form#nosearch-search")
    assert not document.cssselect('input[type="search"]')


# Below md a table renders its rows as cards instead of a <table>, and its
# toolbar collapses to a search box, applied-filter chips and Filter/Sort
# buttons that open a shared filter-and-sort sheet.


def test_cards_render_primary_and_secondary_columns(mock_site_context: Site) -> None:
    make_stub(name="row-x", kind="a")

    html = fetch(_panel_path(make_stub(name="row-y", kind="b").pk)).content.decode()

    document = lxml.html.fromstring(html)
    (table,) = document.cssselect("#stub-table")
    cards = table.cssselect("ul li")
    assert cards
    card_texts = [card.text_content() for card in cards]
    assert any("row-x" in text and "Alpha" in text for text in card_texts)
    assert any("row-y" in text and "Beta" in text for text in card_texts)


def test_md_only_columns_are_omitted_from_cards(mock_site_context: Site) -> None:
    stub = make_stub(name="row-z", sat_score=4321)

    html = fetch(_panel_path(stub.pk)).content.decode()

    document = lxml.html.fromstring(html)
    (table,) = document.cssselect("#stub-table")
    (card,) = table.cssselect("ul li")
    assert "4321" not in card.text_content()
    (row,) = table.cssselect("table tbody tr")
    assert "4321" in row.text_content()


def test_card_template_override_is_used(mock_site_context: Site) -> None:
    stub = make_stub(name="row-custom")

    html = fetch(f"stubs/{stub.pk}/__tabs/cards").content.decode()

    document = lxml.html.fromstring(html)
    (table,) = document.cssselect("#cards-table")
    assert "Custom card for row-custom" in table.text_content()


def test_sheet_hidden_inputs_carry_other_state(mock_site_context: Site) -> None:
    stub = make_stub(name="row-00")

    html = fetch(
        f"stubs/{stub.pk}/__tabs/pair",
        data={"a-sort": "name", "a-page": "2", "a-kind": "a", "b-page": "2"},
    ).content.decode()

    document = lxml.html.fromstring(html)
    (table_a,) = document.cssselect("#a-table")
    (sheet,) = table_a.cssselect("dialog#a-sheet")
    hidden_names = [
        field.get("name") for field in sheet.cssselect('input[type="hidden"]')
    ]
    assert "a-sort" not in hidden_names
    assert "a-page" not in hidden_names
    assert "a-kind" not in hidden_names
    assert "b-page" in hidden_names


# The button that opens the filter sheet, and the one that opens the Sort menu.
_SHEET_TRIGGER = (
    ".//button[@type='button'][@*[name()='x-on:click']='toggle'][not(@aria-haspopup)]"
)
_SORT_MENU_TRIGGER = "button[aria-haspopup='menu']"


def test_filter_and_sort_buttons_render_only_when_declared(
    mock_site_context: Site,
) -> None:
    stub = make_stub(name="row-00")

    html = fetch(f"stubs/{stub.pk}/__tabs/pair").content.decode()

    document = lxml.html.fromstring(html)
    (table_a,) = document.cssselect("#a-table")
    (table_b,) = document.cssselect("#b-table")
    assert table_a.xpath(_SHEET_TRIGGER)
    assert table_a.cssselect(_SORT_MENU_TRIGGER)
    assert not table_b.xpath(_SHEET_TRIGGER)
    assert not table_b.cssselect(_SORT_MENU_TRIGGER)


def test_card_secondary_values_are_labelled_with_their_column_header(
    mock_site_context: Site,
) -> None:
    stub = make_stub(name="row-labelled", kind="a")

    html = fetch(_panel_path(stub.pk)).content.decode()

    document = lxml.html.fromstring(html)
    (table,) = document.cssselect("#stub-table")
    (card,) = table.cssselect("ul li")
    pairs = [
        (term.text_content().strip(), term.getnext().text_content().strip())
        for term in card.cssselect("dl dt")
    ]
    assert pairs == [("Kind", "Alpha")]
    assert "Name" not in card.text_content()


def test_card_primary_line_ends_with_a_decorative_open_page_icon(
    mock_site_context: Site,
) -> None:
    stub = make_stub(name="row-open-page", kind="a")

    html = fetch(_panel_path(stub.pk)).content.decode()

    document = lxml.html.fromstring(html)
    (table,) = document.cssselect("#stub-table")
    (card,) = table.cssselect("ul li")
    (primary_line,) = card.cssselect("[data-card-primary-line]")
    (decoration,) = primary_line.xpath("./*[last()][@aria-hidden='true']")
    assert decoration.cssselect("svg")
    assert "row-open-page" in primary_line.text_content()
    assert not card.xpath("./*[@aria-hidden='true']")


def test_a_card_whose_primary_column_is_plain_text_draws_no_open_page_icon(
    mock_site_context: Site,
) -> None:
    """The icon promises a page to open; table b's name column is text."""
    stub = make_stub(name="row-plain", kind="a")

    html = fetch(f"stubs/{stub.pk}/__tabs/pair").content.decode()

    document = lxml.html.fromstring(html)
    (table,) = document.cssselect("#b-table")
    (card,) = table.cssselect("ul li")
    (primary_line,) = card.cssselect("[data-card-primary-line]")
    assert "row-plain" in primary_line.text_content()
    assert not primary_line.cssselect("svg")
    assert not primary_line.xpath("./*[@aria-hidden='true']")


def test_sheet_renders_reset_legends_and_footer_buttons(
    mock_site_context: Site,
) -> None:
    stub = make_stub(name="row-00")

    html = fetch(f"stubs/{stub.pk}/__tabs/pair").content.decode()

    document = lxml.html.fromstring(html)
    (sheet,) = document.cssselect("#a-table dialog#a-sheet")
    (reset,) = sheet.cssselect("a[href]")
    assert reset.get("href").rstrip("?").endswith(f"stubs/{stub.pk}/__tabs/pair")
    legends = sheet.cssselect("fieldset legend")
    # One per declared filter, so sorting has no fieldset of its own.
    assert [legend.text_content().strip() for legend in legends] == [
        "Kind",
        "Active only",
    ]
    assert not sheet.cssselect("input[type='radio']")
    assert sheet.cssselect("[data-modal-footer] button[type='button']")
    assert sheet.cssselect("[data-modal-footer] button[type='submit']")


def test_the_phone_sort_menu_lists_each_sortable_column_with_the_headers_link(
    mock_site_context: Site,
) -> None:
    """Sorting on a phone is a menu of columns, not a list of ascending and
    descending pairs; each entry carries the same URL as the column header,
    so choosing the active column flips its direction."""
    stub = make_stub(name="row-00")

    html = fetch(
        f"stubs/{stub.pk}/__tabs/pair", data={"a-sort": "name"}
    ).content.decode()

    document = lxml.html.fromstring(html)
    (table,) = document.cssselect("#a-table")
    items = table.cssselect("[role='menu'] a[role='menuitem'][href*='-sort=']")
    header_links = {
        a.text_content().strip(): a.get("href") for a in table.cssselect("thead th a")
    }
    assert [item.text_content().strip() for item in items] == list(header_links)
    assert [item.get("href") for item in items] == list(header_links.values())
    (active,) = [item for item in items if item.get("aria-current") == "true"]
    assert active.text_content().strip() == "Name"
    assert active.cssselect("svg[data-icon='sort_asc']")


def test_reset_in_the_sheet_keeps_the_sort(mock_site_context: Site) -> None:
    stub = make_stub(name="row-00")

    html = fetch(
        f"stubs/{stub.pk}/__tabs/pair", data={"a-sort": "-name", "a-kind": "a"}
    ).content.decode()

    document = lxml.html.fromstring(html)
    (reset,) = document.cssselect("#a-table dialog#a-sheet a[href]")
    assert "a-sort=-name" in reset.get("href")
    assert "a-kind" not in reset.get("href")


def test_the_sheet_is_named_by_its_title(mock_site_context: Site) -> None:
    stub = make_stub(name="row-00")

    html = fetch(f"stubs/{stub.pk}/__tabs/pair").content.decode()

    document = lxml.html.fromstring(html)
    (sheet,) = document.cssselect("dialog#a-sheet")
    assert sheet.get("aria-label")
    assert sheet.cssselect("h2")[0].text_content().strip() == sheet.get("aria-label")


def test_a_table_with_sort_but_no_filters_renders_a_sort_menu_and_no_sheet(
    mock_site_context: Site,
) -> None:
    stub = make_stub(name="row-00")

    html = fetch(f"stubs/{stub.pk}/__tabs/sortonly").content.decode()

    document = lxml.html.fromstring(html)
    assert not document.cssselect("dialog#sortonly-sheet")
    (table,) = document.cssselect("#sortonly-table")
    assert table.cssselect("[role='menu'] a[role='menuitem'][href*='-sort=']")
    assert not table.xpath(_SHEET_TRIGGER)


# A table that declares export columns serves a streamed, formula-safe CSV
# of its rows, honouring search, filters and sort but never pagination.


def _rows(response: HttpResponse | StreamingHttpResponse) -> list[list[str]]:
    assert isinstance(response, StreamingHttpResponse)
    body = b"".join(response.streaming_content).decode("utf-8")
    return list(csv.reader(io.StringIO(body.removeprefix("\ufeff"))))


def test_export_honours_search_filters_and_sort_without_pagination(
    mock_site_context: Site,
) -> None:
    kinds = ["b" if i % 3 else "a" for i in range(60)]
    stubs = [make_stub(name=f"row-{i:02d}", kind=kind) for i, kind in enumerate(kinds)]
    expected_names = sorted(
        (f"row-{i:02d}" for i, kind in enumerate(kinds) if kind == "b"),
        reverse=True,
    )
    assert len(expected_names) > 25  # more than one page, to prove paging is ignored

    response = fetch(
        _panel_path(stubs[0].pk),
        data={
            "stub-q": "row",
            "stub-kind": "b",
            "stub-sort": "-name",
            "stub-page": "2",
            "stub-export": "csv",
        },
    )

    header, *body = _rows(response)
    assert header == ["Name", "Kind"]
    assert [row[0] for row in body] == expected_names
    assert all(row[1] == "Beta" for row in body)


def test_formula_cells_escaped(mock_site_context: Site) -> None:
    stub = make_stub(name="=cmd", kind="a")

    response = fetch(_panel_path(stub.pk), data={"stub-export": "csv"})

    header, (name_cell, kind_cell) = _rows(response)
    assert header == ["Name", "Kind"]
    assert name_cell == "'=cmd"
    assert kind_cell == "Alpha"


def test_full_width_formula_cells_escaped(mock_site_context: Site) -> None:
    stub = make_stub(name="\uff1dcmd", kind="a")

    response = fetch(_panel_path(stub.pk), data={"stub-export": "csv"})

    _header, (name_cell, _kind_cell) = _rows(response)
    assert name_cell == "'\uff1dcmd"


def test_bom_and_headers(mock_site_context: Site) -> None:
    stub = make_stub(name="row-x", kind="a")

    response = fetch(_panel_path(stub.pk), data={"stub-export": "csv"})

    assert response["Content-Type"] == "text/csv; charset=utf-8"
    today = timezone.localdate().isoformat()
    expected_disposition = f'attachment; filename="stub-{today}.csv"'
    assert response["Content-Disposition"] == expected_disposition
    assert isinstance(response, StreamingHttpResponse)
    body = b"".join(response.streaming_content)
    assert body.startswith("\ufeff".encode())


class _ChunkRecordingTable(StubDataTable):
    """Records the names handed to each `prepare_export_rows` call."""

    chunks: list[list[str]] = []

    @classmethod
    def prepare_export_rows(cls, request: HttpRequest, rows: list[Model]) -> None:
        cls.chunks.append([vars(row)["name"] for row in rows])


class _ChunkRecordingPanel(StubDataTablePanel):
    data_table = _ChunkRecordingTable


class _ChunkRecordingConfig(BaseViewConfig):
    url_name = "export-chunks"
    menu_label = "Export chunks"
    panel = _ChunkRecordingPanel


def test_prepare_export_rows_is_called_once_for_a_small_export(
    mock_site_context: Site,
) -> None:
    for name in ("row-1", "row-2", "row-3"):
        make_stub(name=name)
    _ChunkRecordingTable.chunks = []

    response = _fetch_from(
        _ChunkRecordingConfig, "export-chunks", {"stub-export": "csv"}
    )

    _header, *body = _rows(response)
    assert _ChunkRecordingTable.chunks == [["row-1", "row-2", "row-3"]]
    assert [row[0] for row in body] == ["row-1", "row-2", "row-3"]


def test_prepare_export_rows_is_called_once_per_chunk_in_export_order(
    mock_site_context: Site,
) -> None:
    for number in range(1, 6):
        make_stub(name=f"row-{number}")
    _ChunkRecordingTable.chunks = []

    with mock.patch("panel_framework.views.EXPORT_CHUNK_SIZE", 2):
        response = _fetch_from(
            _ChunkRecordingConfig, "export-chunks", {"stub-export": "csv"}
        )
        _header, *body = _rows(response)

    assert _ChunkRecordingTable.chunks == [
        ["row-1", "row-2"],
        ["row-3", "row-4"],
        ["row-5"],
    ]
    assert [row[0] for row in body] == [f"row-{number}" for number in range(1, 6)]


def test_no_export_columns_is_404(mock_site_context: Site) -> None:
    stub = make_stub(name="row-x")
    child_path = f"stubs/{stub.pk}/__tabs/children"

    with pytest.raises(Http404):
        fetch(child_path, data={"children-export": "csv"})


def test_unknown_export_format_is_404(mock_site_context: Site) -> None:
    stub = make_stub(name="row-x")

    with pytest.raises(Http404):
        fetch(_panel_path(stub.pk), data={"stub-export": "xlsx"})


def test_export_link_of_a_stacked_table_serves_its_csv(
    mock_site_context: Site,
) -> None:
    stub = make_stub(name="row-x", kind="a")
    html = fetch(f"stubs/{stub.pk}/__tabs/pair").content.decode()
    document = lxml.html.fromstring(html)
    links = document.cssselect("#a-table a[href*='a-export=']")
    assert len({a.get("href") for a in links}) == 1
    assert all(a.cssselect("svg[data-icon='download']") for a in links)
    href = links[0].get("href").removeprefix("/test-panel/framework/")
    path_string, _, query = href.partition("?")

    response = fetch(path_string, data=dict(QueryDict(query).items()))

    header, *_body = _rows(response)
    assert header == ["Name", "Kind"]


@pytest.mark.django_db
def test_a_sort_keeps_the_default_ordering_behind_it_and_ends_on_pk(
    mock_site_context: Site,
) -> None:
    """Rows sharing a sort value would otherwise shuffle between pages."""

    class ScoreSortableTable(StubDataTable):
        @staticmethod
        def get_columns() -> list[Column]:
            return [
                Column(
                    header="SAT score",
                    template_name="cotton/data-table-cells/text.html",
                    attr="sat_score",
                    sortable=True,
                )
            ]

    request = RequestFactory().get("/", {"stub-sort": "-sat_score"})
    query = ScoreSortableTable.parse_query(request, "stub")

    rows = ScoreSortableTable.filter_queryset(
        request, ScoreSortableTable.get_queryset(request), query
    )

    assert rows.query.order_by == ("-sat_score", "name", "pk")


@pytest.mark.django_db
def test_a_sort_on_the_default_field_does_not_repeat_it(
    mock_site_context: Site,
) -> None:
    request = RequestFactory().get("/", {"stub-sort": "-name"})
    query = StubDataTable.parse_query(request, "stub")

    rows = StubDataTable.filter_queryset(
        request, StubDataTable.get_queryset(request), query
    )

    assert rows.query.order_by == ("-name", "pk")


# A table that names its default sort column shows that column as sorted
# before any sort is in the URL, so its first click flips the direction
# instead of repeating the order already on screen.


class _DefaultSortedDataTable(StubDataTable):
    default_sort = "name"

    @staticmethod
    def get_columns() -> list[Column]:
        return [
            *StubDataTable.get_columns(),
            Column(
                header="SAT score",
                template_name="cotton/data-table-cells/text.html",
                attr="sat_score",
                sortable=True,
            ),
        ]


class _DefaultSortedTablePanel(DataTablePanel):
    title = "Default sorted"
    data_table = _DefaultSortedDataTable
    table_key = "defsort"


def _header_states(html: str) -> dict[str, str]:
    """Each sortable header's text mapped to the sort its link applies."""
    document = lxml.html.fromstring(html)
    return {
        link.text_content().strip(): link.get("href")
        for link in document.cssselect("thead a[href]")
    }


def test_the_default_sort_counts_as_the_effective_sort_but_not_as_a_parameter() -> None:
    request = RequestFactory().get("/")

    query = _DefaultSortedDataTable.parse_query(request, "defsort")

    assert query.effective_sort == "name"
    assert query.sort == ""
    assert "defsort-sort" not in query.to_params()


def test_with_no_sort_the_default_column_links_to_descending(
    mock_site_context: Site,
) -> None:
    make_stub(name="row-x")
    panel = bind_table_panel(_DefaultSortedTablePanel)

    html = render_to_string(
        panel.region_template_name, panel.get_context_data(), request=panel.request
    )

    assert "defsort-sort=-name" in _header_states(html)["Name"]


def test_with_no_sort_another_column_still_links_to_ascending(
    mock_site_context: Site,
) -> None:
    make_stub(name="row-x")
    panel = bind_table_panel(_DefaultSortedTablePanel)

    html = render_to_string(
        panel.region_template_name, panel.get_context_data(), request=panel.request
    )

    assert "defsort-sort=sat_score" in _header_states(html)["SAT score"]


def test_with_no_sort_the_default_column_reads_as_sorted(
    mock_site_context: Site,
) -> None:
    make_stub(name="row-x")
    panel = bind_table_panel(_DefaultSortedTablePanel)

    html = render_to_string(
        panel.region_template_name, panel.get_context_data(), request=panel.request
    )

    document = lxml.html.fromstring(html)
    (sorted_header,) = document.cssselect("th[aria-sort='ascending']")
    assert "Name" in sorted_header.text_content()


def test_an_explicit_descending_sort_on_the_default_column_links_back_to_ascending(
    mock_site_context: Site,
) -> None:
    make_stub(name="row-x")
    panel = _DefaultSortedTablePanel(
        PanelContext(
            request=RequestFactory().get("/p", {"defsort-sort": "-name"}),
            instance=None,
            base_url="/p",
            name="",
            config=SectionConfigBase,
            page_url="/p",
        )
    )

    html = render_to_string(
        panel.region_template_name, panel.get_context_data(), request=panel.request
    )

    assert "defsort-sort=name" in _header_states(html)["Name"]


class _DefaultedFilterTable(StubDataTable):
    @staticmethod
    def get_filters() -> list[TableFilter]:
        return [
            ChoiceFilter(
                "kind",
                "Kind",
                lookup="kind",
                choices=[("a", "A"), ("b", "B")],
                default=("a",),
            )
        ]


def test_a_filters_default_applies_when_its_parameter_is_absent() -> None:
    request = RequestFactory().get("/")

    query = _DefaultedFilterTable.parse_query(request, "stub")

    assert query.filters == {"kind": ["a"]}


def test_a_filters_default_does_not_apply_when_its_parameter_is_present() -> None:
    request = RequestFactory().get("/", {"stub-kind": "b"})

    query = _DefaultedFilterTable.parse_query(request, "stub")

    assert query.filters == {"kind": ["b"]}


def test_a_filters_default_applies_when_its_parameter_is_empty() -> None:
    request = RequestFactory().get("/", {"stub-kind": ""})

    query = _DefaultedFilterTable.parse_query(request, "stub")

    assert query.filters == {"kind": ["a"]}


def test_a_filters_default_applies_when_none_of_its_values_are_valid() -> None:
    request = RequestFactory().get("/", {"stub-kind": "zzz"})

    query = _DefaultedFilterTable.parse_query(request, "stub")

    assert query.filters == {"kind": ["a"]}


def test_removing_a_defaulted_filter_drops_its_parameter() -> None:
    request = RequestFactory().get("/", {"stub-kind": "b"})
    query = _DefaultedFilterTable.parse_query(request, "stub")

    assert query.filter_changes("kind", [])["stub-kind"] is None
    assert query.clear_filters_changes(["kind"])["stub-kind"] is None


class _DefaultedFilterTablePanel(DataTablePanel):
    title = "Defaulted"
    data_table = _DefaultedFilterTable
    table_key = "stub"


def _render_defaulted_filter_table(
    data: dict[str, str],
    panel_class: type[DataTablePanel] = _DefaultedFilterTablePanel,
) -> lxml.html.HtmlElement:
    panel = panel_class(
        PanelContext(
            request=RequestFactory().get("/p", data),
            instance=None,
            base_url="/p",
            name="",
            config=SectionConfigBase,
            page_url="/p",
        )
    )
    html = render_to_string(
        panel.region_template_name, panel.get_context_data(), request=panel.request
    )
    return lxml.html.fromstring(html)


@pytest.mark.django_db
def test_a_defaulted_filters_chip_has_no_remove_control(
    mock_site_context: Site,
) -> None:
    document = _render_defaulted_filter_table({"stub-kind": "b"})

    assert document.xpath(".//*[contains(normalize-space(), 'Kind: B')]")
    assert not document.cssselect('a[aria-label*="Kind"]')


@pytest.mark.django_db
def test_clear_all_is_hidden_while_a_defaulted_filter_is_at_its_default(
    mock_site_context: Site,
) -> None:
    document = _render_defaulted_filter_table({})

    assert not document.cssselect("[data-testid='filters-clear']")


@pytest.mark.django_db
def test_clear_all_shows_once_a_defaulted_filter_leaves_its_default(
    mock_site_context: Site,
) -> None:
    document = _render_defaulted_filter_table({"stub-kind": "b"})

    (clear_link,) = document.cssselect("a[data-testid='filters-clear']")
    assert "stub-kind" not in clear_link.get("href")


class _NoChoicesFilterTable(StubDataTable):
    @staticmethod
    def get_filters() -> list[TableFilter]:
        return [
            ChoiceFilter(
                "kind",
                "Kind",
                lookup="kind",
                choices=[],
                default=("a",),
                always_shown=True,
            )
        ]


class _NoChoicesFilterTablePanel(DataTablePanel):
    title = "No choices"
    data_table = _NoChoicesFilterTable
    table_key = "stub"


@pytest.mark.django_db
def test_a_filter_with_no_choices_is_offered_nowhere(
    mock_site_context: Site,
) -> None:
    document = _render_defaulted_filter_table({}, _NoChoicesFilterTablePanel)

    text = " ".join(document.text_content().split())
    assert "Kind:" not in text
    assert not document.cssselect("[data-testid='add-filter']")
    assert not document.cssselect("[data-testid='filters-clear']")


def test_show_all_changes_selects_every_choice_of_each_defaulted_filter() -> None:
    request = RequestFactory().get("/", {"stub-page": "3"})
    query = _DefaultedFilterTable.parse_query(request, "stub")

    assert query.show_all_changes(_DefaultedFilterTable.get_filters()) == {
        "stub-kind": ["a", "b"],
        "stub-page": None,
        "stub-entry": None,
    }


@pytest.mark.django_db
def test_an_empty_page_under_a_default_filter_offers_to_show_every_row(
    mock_site_context: Site,
) -> None:
    make_stub(name="row-b", kind="b")

    document = _render_defaulted_filter_table({})

    (href,) = {
        link.get("href") for link in document.cssselect("a[data-testid='table-reset']")
    }
    assert "stub-kind=a" in href
    assert "stub-kind=b" in href


@pytest.mark.django_db
def test_an_empty_table_under_a_default_filter_is_still_first_use(
    mock_site_context: Site,
) -> None:
    document = _render_defaulted_filter_table({})

    assert len(document.cssselect("tbody td")) == 1
    assert not document.cssselect("[data-testid='table-reset']")


def test_removing_a_filter_without_a_default_drops_its_parameter() -> None:
    request = RequestFactory().get("/", {"stub-kind": "a"})
    query = StubDataTable.parse_query(request, "stub")

    assert query.filter_changes("kind", [])["stub-kind"] is None
    assert query.clear_filters_changes(["kind"])["stub-kind"] is None


class _EmptyStateDataTable(StubDataTable):
    empty_state_template_name = "panel_framework/test_empty_state.html"


class _EmptyStateTablePanel(DataTablePanel):
    title = "Empty state"
    data_table = _EmptyStateDataTable
    table_key = "emptystate"


def _render_empty_state_table() -> lxml.html.HtmlElement:
    panel = bind_table_panel(_EmptyStateTablePanel)
    html = render_to_string(
        panel.region_template_name, panel.get_context_data(), request=panel.request
    )
    return lxml.html.fromstring(html)


def test_an_empty_state_template_replaces_the_fixed_text_in_the_table(
    mock_site_context: Site,
) -> None:
    document = _render_empty_state_table()

    (cell,) = document.cssselect("table tbody td")
    assert cell.text_content().strip() == "Nothing here yet in emptystate-table."


def test_an_empty_state_template_replaces_the_fixed_text_in_the_cards(
    mock_site_context: Site,
) -> None:
    document = _render_empty_state_table()

    (card,) = document.cssselect("ul li")
    assert card.text_content().strip() == "Nothing here yet in emptystate-table."


class _SearchOnlyDataTable(StubDataTable):
    """A searchable table that declares no filters."""

    @staticmethod
    def get_filters() -> list[TableFilter]:
        return []


class _SearchOnlyTablePanel(DataTablePanel):
    title = "Search only"
    data_table = _SearchOnlyDataTable
    table_key = "searchonly"


def _render_no_results_reset(
    panel_class: type[DataTablePanel], query_string: str
) -> lxml.html.HtmlElement:
    panel = panel_class(
        PanelContext(
            request=RequestFactory().get(f"/p?{query_string}"),
            instance=None,
            base_url="/p",
            name="",
            config=SectionConfigBase,
            page_url="/p",
        )
    )
    html = render_to_string(
        panel.region_template_name, panel.get_context_data(), request=panel.request
    )
    return lxml.html.fromstring(html)


@pytest.mark.parametrize("query_string", ["", "searchonly-q=zzz"])
def test_a_table_that_words_no_message_names_its_rows(
    mock_site_context: Site, query_string: str
) -> None:
    document = _render_no_results_reset(_SearchOnlyTablePanel, query_string)

    noun = bind_table_panel(_SearchOnlyTablePanel).noun(RequestFactory().get("/p"))
    (cell,) = document.cssselect("tbody td")
    (card,) = document.cssselect("ul li")
    assert noun in cell.text_content()
    assert noun in card.text_content()


def test_a_table_drawn_without_a_panel_or_a_noun_still_says_something() -> None:
    html = render_cotton(
        "<c-data-table :empty_state_template_name='None'"
        " :searchable='False' :any_filter_set='False' />"
    )

    (cell,) = lxml.html.fromstring(html).cssselect("tbody td")
    assert cell.text_content().strip()


def test_a_search_with_no_results_on_a_table_without_filters_offers_to_drop_it(
    mock_site_context: Site,
) -> None:
    document = _render_no_results_reset(_SearchOnlyTablePanel, "searchonly-q=zzz")

    (reset,) = document.cssselect("tbody a[data-testid='table-reset']")
    assert "searchonly-q" not in reset.get("href")


def test_a_search_with_no_results_on_a_table_with_filters_offers_to_drop_it(
    mock_site_context: Site,
) -> None:
    document = _render_no_results_reset(StubDataTablePanel, "stub-q=zzz")

    (reset,) = document.cssselect("tbody a[data-testid='table-reset']")
    assert "stub-q" not in reset.get("href")


def test_an_empty_state_template_is_not_rendered_on_a_page_with_rows(
    mock_site_context: Site,
) -> None:
    make_stub(name="row-a")

    document = _render_empty_state_table()

    assert document.cssselect(".stub-empty-state") == []


def test_an_empty_table_with_nothing_in_play_offers_no_reset(
    mock_site_context: Site,
) -> None:
    panel = bind_table_panel(StubDataTablePanel)

    html = render_to_string(
        panel.region_template_name, panel.get_context_data(), request=panel.request
    )

    document = lxml.html.fromstring(html)
    assert len(document.cssselect("tbody td")) == 1
    assert not document.cssselect("[data-testid='table-reset']")


def _rendered_table(data: dict[str, str] | None = None) -> lxml.html.HtmlElement:
    stub = make_stub(name="row-x")
    html = fetch(_panel_path(stub.pk), data=data or {}).content.decode()
    (table,) = lxml.html.fromstring(html).cssselect("#stub-table table")
    return table


def test_every_header_cell_has_column_scope(mock_site_context: Site) -> None:
    table = _rendered_table()

    headers = table.cssselect("thead th")
    assert headers
    assert all(th.get("scope") == "col" for th in headers)


def test_aria_sort_is_set_on_the_sorted_column_only(mock_site_context: Site) -> None:
    table = _rendered_table({"stub-sort": "-name"})

    sortable = [th for th in table.cssselect("thead th") if th.cssselect("a")]
    sorted_states = {th.text_content().strip(): th.get("aria-sort") for th in sortable}
    assert sorted_states["Name"] == "descending"
    assert [s for name, s in sorted_states.items() if name != "Name"] == ["none"] * (
        len(sortable) - 1
    )


def test_a_sort_links_text_is_its_column_header(mock_site_context: Site) -> None:
    table = _rendered_table()

    (name_link,) = [
        a for a in table.cssselect("thead th a") if a.text_content().strip() == "Name"
    ]
    icons = name_link.cssselect("svg")
    assert icons
    assert all(icon.xpath("ancestor::*[@aria-hidden='true']") for icon in icons)


def test_the_table_scrolls_in_a_labelled_focusable_region(
    mock_site_context: Site,
) -> None:
    table = _rendered_table()

    region = table.getparent()
    assert region.get("role") == "region"
    assert region.get("tabindex") == "0"
    assert region.get("aria-label")


def test_the_table_has_a_caption(mock_site_context: Site) -> None:
    table = _rendered_table()

    (caption,) = table.cssselect("caption")
    assert caption.text_content().strip()
    assert table.get("aria-labelledby") == caption.get("id")


class _NamedTablePanel(StubDataTablePanel):
    data_table = type("NamedStubDataTable", (StubDataTable,), {"noun": "widgets"})


def test_a_tables_noun_names_its_caption_and_region(mock_site_context: Site) -> None:
    assert bind_table_panel(_NamedTablePanel).get_context_data()["noun"] == "widgets"


def test_a_table_without_a_noun_is_named_after_its_model(
    mock_site_context: Site,
) -> None:
    context = bind_table_panel(StubDataTablePanel).get_context_data()

    assert (
        context["noun"]
        == StubDataTable.get_queryset(
            RequestFactory().get("/p")
        ).model._meta.verbose_name_plural
    )


def test_get_context_marks_each_row_with_the_has_row_detail_predicate(
    mock_site_context: Site,
) -> None:
    make_stub(name="row-a", kind="a")
    make_stub(name="row-b", kind="b")
    panel = bind_table_panel(StubDataTablePanel)
    query, queryset = panel.narrow(panel.request)

    context = StubDetailDataTable.get_context(
        panel.request,
        query,
        cast(QuerySet, queryset).order_by("name"),
        base_url="/p",
        page_url="/p",
        region_id="r",
    )

    rows = context["rows"]
    assert isinstance(rows, list)
    assert [(row["object"].name, row["has_row_detail"]) for row in rows] == [
        ("row-a", True),
        ("row-b", False),
    ]
    assert (
        context["row_detail_template_name"]
        == StubDetailDataTable.row_detail_template_name
    )


def test_get_context_has_no_row_detail_for_a_plain_table(
    mock_site_context: Site,
) -> None:
    make_stub(name="row-a", kind="a")
    panel = bind_table_panel(StubDataTablePanel)
    query, queryset = panel.narrow(panel.request)

    context = StubPlainDataTable.get_context(
        panel.request,
        query,
        queryset,
        base_url="/p",
        page_url="/p",
        region_id="r",
    )

    rows = context["rows"]
    assert isinstance(rows, list)
    assert [row["has_row_detail"] for row in rows] == [False]
    assert context["row_detail_template_name"] is None


class _OverriddenExportPanel(StubDataTablePanel):
    """Exports only "keep" rows, whatever the screen shows, and records each
    `before_export` call with the names it was handed."""

    calls: list[list[str]] = []

    def get_export_queryset(self, request: HttpRequest) -> QuerySet:
        return cast(QuerySet, self.get_queryset(request)).filter(
            name__startswith="keep"
        )

    def before_export(self, request: HttpRequest, rows: QuerySet) -> QuerySet:
        type(self).calls.append([row.name for row in rows])
        return rows.exclude(name__endswith="-dropped")


class _OverriddenExportPanelConfig(BaseViewConfig):
    url_name = "export-panel"
    menu_label = "Export panel"
    panel = _OverriddenExportPanel


def _fetch_from(
    config: SectionConfig, path: str, data: dict[str, str]
) -> HttpResponse | StreamingHttpResponse:
    return call_view(
        make_request(path, data=data), path, config=[NavGroup("Test", [config])]
    )


def test_an_overridden_export_queryset_still_honours_search_filters_and_sort(
    mock_site_context: Site,
) -> None:
    make_stub(name="keep-a", kind="a")
    make_stub(name="keep-c", kind="b")
    make_stub(name="keep-b", kind="b")
    make_stub(name="other-b", kind="b")
    make_stub(name="keep-nomatch", kind="a")

    response = _fetch_from(
        _OverriddenExportPanelConfig,
        "export-panel",
        {
            "stub-q": "keep-",
            "stub-kind": "b",
            "stub-sort": "-name",
            "stub-export": "csv",
        },
    )

    _header, *body = _rows(response)
    assert [row[0] for row in body] == ["keep-c", "keep-b"]


def test_before_export_runs_before_streaming_and_its_rows_are_streamed(
    mock_site_context: Site,
) -> None:
    make_stub(name="keep-1")
    make_stub(name="keep-2-dropped")
    _OverriddenExportPanel.calls = []

    response = _fetch_from(
        _OverriddenExportPanelConfig, "export-panel", {"stub-export": "csv"}
    )

    assert _OverriddenExportPanel.calls == [["keep-1", "keep-2-dropped"]]
    _header, *body = _rows(response)
    assert [row[0] for row in body] == ["keep-1"]
    assert len(_OverriddenExportPanel.calls) == 1


class _OverriddenExportListConfig(ListViewConfig):
    url_name = "export-list"
    menu_label = "Export list"
    list_view = StubDataTable
    table_key = "stubs"
    before_export_calls: list[list[str]] = []

    @classmethod
    def get_export_queryset(cls, request: HttpRequest) -> QuerySet:
        return StubDataTable.get_queryset(request).filter(name__startswith="keep")

    @classmethod
    def before_export(cls, request: HttpRequest, rows: QuerySet) -> QuerySet:
        cls.before_export_calls.append([row.name for row in rows])
        return rows

    @classmethod
    def get_export_scope_slug(cls, request: HttpRequest) -> str:
        return "Acme Org"


def test_a_list_config_overrides_reach_the_export(mock_site_context: Site) -> None:
    make_stub(name="keep-1")
    make_stub(name="skip-1")
    _OverriddenExportListConfig.before_export_calls = []

    response = _fetch_from(
        _OverriddenExportListConfig, "export-list", {"stubs-export": "csv"}
    )

    _header, *body = _rows(response)
    assert [row[0] for row in body] == ["keep-1"]
    assert _OverriddenExportListConfig.before_export_calls == [["keep-1"]]
    today = timezone.localdate().isoformat()
    assert (
        response["Content-Disposition"]
        == f'attachment; filename="stubs-acme-org-{today}.csv"'
    )


def test_a_list_config_without_overrides_exports_the_lists_rows(
    mock_site_context: Site,
) -> None:
    class _PlainListConfig(ListViewConfig):
        url_name = "export-plain"
        menu_label = "Export plain"
        list_view = StubDataTable
        table_key = "stubs"

    make_stub(name="row-1")

    response = _fetch_from(_PlainListConfig, "export-plain", {"stubs-export": "csv"})

    _header, *body = _rows(response)
    assert [row[0] for row in body] == ["row-1"]
    today = timezone.localdate().isoformat()
    assert (
        response["Content-Disposition"] == f'attachment; filename="stubs-{today}.csv"'
    )


def _bind_sequence_panel(
    panel_class: type[DataTablePanel], query_string: str = ""
) -> DataTablePanel:
    return panel_class(
        PanelContext(
            request=RequestFactory().get(f"/p?{query_string}"),
            instance=None,
            base_url="/p",
            name="",
            config=SectionConfigBase,
            page_url="/p",
        )
    )


def _render_sequence_panel(
    panel_class: type[DataTablePanel] = StubSequenceTablePanel,
    query_string: str = "",
) -> lxml.html.HtmlElement:
    panel = _bind_sequence_panel(panel_class, query_string)
    html = render_to_string(
        panel.region_template_name, panel.get_context_data(), request=panel.request
    )
    return lxml.html.fromstring(html)


def test_a_sequence_table_renders_its_rows(mock_site_context: Site) -> None:
    document = _render_sequence_panel()

    names = [cell.text_content().strip() for cell in document.cssselect("tbody td")]
    assert names == [f"sequence-{index}" for index in range(5)]


def test_a_sequence_table_footer_counts_rows_with_its_noun(
    mock_site_context: Site,
) -> None:
    document = _render_sequence_panel()

    (count,) = document.cssselect("[data-entry-count]")
    assert count.text_content().strip() == "Showing 1\u20135 of 7 stub items"


def test_a_sequence_table_page_two_holds_the_rows_after_the_page_size(
    mock_site_context: Site,
) -> None:
    document = _render_sequence_panel(query_string="sequence-page=2")

    names = [cell.text_content().strip() for cell in document.cssselect("tbody td")]
    assert names == ["sequence-5", "sequence-6"]


class _EmptySequenceTablePanel(StubSequenceTablePanel):
    def get_row_sequence(self, request: HttpRequest) -> list[object]:
        return []


def test_an_empty_sequence_renders_the_empty_state(mock_site_context: Site) -> None:
    document = _render_sequence_panel(_EmptySequenceTablePanel)

    assert document.cssselect("[data-entry-count]") == []
    assert len(document.cssselect("tbody td")) == 1
    assert not document.cssselect("[data-testid='table-reset']")


@pytest.mark.parametrize("template_name", [DataTable.empty_state_template_name, None])
def test_an_empty_sequence_that_words_no_message_names_its_rows(
    mock_site_context: Site,
    monkeypatch: pytest.MonkeyPatch,
    template_name: str | None,
) -> None:
    monkeypatch.setattr(
        StubSequenceDataTable, "empty_state_template_name", template_name
    )

    document = _render_sequence_panel(_EmptySequenceTablePanel)

    (cell,) = document.cssselect("tbody td")
    assert StubSequenceDataTable.noun in cell.text_content()


def test_gathering_a_sequence_tables_context_runs_no_queries(
    mock_site_context: Site, django_assert_max_num_queries
) -> None:
    panel = _bind_sequence_panel(StubSequenceTablePanel)

    with django_assert_max_num_queries(0):
        panel.get_context_data()


def _names(document: lxml.html.HtmlElement) -> list[str]:
    return [cell.text_content().strip() for cell in document.cssselect("tbody td")]


def test_a_sequence_panel_narrows_its_rows_from_its_filters(
    mock_site_context: Site,
) -> None:
    document = _render_sequence_panel(
        StubFilteredSequenceTablePanel, "filtered-kind=b&filtered-visible=1"
    )

    assert _names(document) == ["b-0"]


def test_a_sequence_table_drops_a_filter_value_that_is_not_a_choice(
    mock_site_context: Site,
) -> None:
    panel = _bind_sequence_panel(StubFilteredSequenceTablePanel, "filtered-kind=zzz")

    assert panel.table_query.filters == {}


def test_a_sequence_table_shows_its_filters_in_the_toolbar(
    mock_site_context: Site,
) -> None:
    document = _render_sequence_panel(StubFilteredSequenceTablePanel, "filtered-kind=b")

    toolbar_text = " ".join(document.text_content().split())
    assert "Kind B" in toolbar_text
    assert document.cssselect("a[data-testid='filters-clear']")


def test_a_sequence_tables_filter_links_return_to_page_one(
    mock_site_context: Site,
) -> None:
    document = _render_sequence_panel(StubFilteredSequenceTablePanel, "filtered-page=2")

    filter_links = [
        link.get("href") for link in document.cssselect("a[href*='filtered-kind=']")
    ]
    assert filter_links
    assert not [href for href in filter_links if "filtered-page" in href]


def test_a_sequence_emptied_by_its_filters_offers_to_clear_them(
    mock_site_context: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("tests.stub_panels.STUB_FILTERED_SEQUENCE_ROWS", [])

    document = _render_sequence_panel(StubFilteredSequenceTablePanel, "filtered-kind=b")

    assert "No stub items match." in document.text_content()
    (reset,) = document.cssselect("tbody a[data-testid='table-reset']")
    assert "filtered-kind" not in reset.get("href")


def test_a_filtered_sequence_tables_context_runs_no_queries(
    mock_site_context: Site, django_assert_max_num_queries
) -> None:
    panel = _bind_sequence_panel(StubFilteredSequenceTablePanel, "filtered-kind=b")

    with django_assert_max_num_queries(0):
        panel.get_context_data()


def _child_row_dicts(
    panel_class: type[DataTablePanel] = StubChildRowsTablePanel,
    query_string: str = "",
) -> list[dict[str, object]]:
    panel = _bind_sequence_panel(panel_class, query_string)
    return cast("list[dict[str, object]]", panel.get_context_data()["rows"])


def test_child_rows_flatten_depth_first_in_the_hooks_order() -> None:
    rows = _child_row_dicts()

    names = [cast(StubSequenceRow, row["object"]).name for row in rows]
    assert names == [
        "group",
        "inner-group",
        "leaf-one",
        "leaf-two",
        "middle-leaf",
        "note",
        "top-leaf",
    ]


def test_every_flattened_row_has_a_unique_row_id() -> None:
    rows = _child_row_dicts()

    ids = [row["row_id"] for row in rows]
    assert len(set(ids)) == len(ids)


def test_a_row_id_starts_with_the_region_id() -> None:
    panel = _bind_sequence_panel(StubChildRowsTablePanel)
    rows = cast("list[dict[str, object]]", panel.get_context_data()["rows"])

    assert str(rows[0]["row_id"]).startswith(f"{panel.region_id}-row-")


def test_each_row_carries_its_depth() -> None:
    rows = _child_row_dicts()

    assert [row["depth"] for row in rows] == [0, 1, 2, 2, 1, 1, 0]


def test_each_row_lists_every_ancestor_in_parent_ids() -> None:
    rows = _child_row_dicts()

    group, inner, leaf_one = rows[0], rows[1], rows[2]
    assert group["parent_ids"] == ()
    assert inner["parent_ids"] == (group["row_id"],)
    assert leaf_one["parent_ids"] == (group["row_id"], inner["row_id"])


def test_a_group_row_lists_only_its_direct_children() -> None:
    rows = _child_row_dicts()

    group, inner, middle_leaf, note = rows[0], rows[1], rows[4], rows[5]
    assert group["child_row_ids"] == [
        inner["row_id"],
        middle_leaf["row_id"],
        note["row_id"],
    ]


def test_a_leaf_row_has_no_child_row_ids() -> None:
    rows = _child_row_dicts()

    assert rows[6]["child_row_ids"] == []


_MANY_GROUPS: list[StubSequenceRow] = [
    StubSequenceRow(
        name="a",
        kind="a",
        children=(
            StubSequenceRow(name="a1", kind="a"),
            StubSequenceRow(name="a2", kind="a"),
        ),
    ),
    StubSequenceRow(
        name="b", kind="a", children=(StubSequenceRow(name="b1", kind="a"),)
    ),
    StubSequenceRow(name="c", kind="a"),
]


class _ManyGroupsTable(StubChildRowsDataTable):
    page_size = 2


class _ManyGroupsPanel(StubChildRowsTablePanel):
    data_table = _ManyGroupsTable

    def get_row_sequence(self, request: HttpRequest) -> list[StubSequenceRow]:
        return _MANY_GROUPS


def test_a_page_of_child_rows_ends_with_the_last_top_level_rows_last_descendant() -> (
    None
):
    rows = _child_row_dicts(_ManyGroupsPanel)

    names = [cast(StubSequenceRow, row["object"]).name for row in rows]
    assert names == ["a", "a1", "a2", "b", "b1"]


def test_the_entry_count_of_child_rows_is_the_top_level_count() -> None:
    panel = _bind_sequence_panel(_ManyGroupsPanel)

    page_obj = cast(Page, panel.get_context_data()["page_obj"])
    assert page_obj.paginator.count == 3


def test_get_child_rows_is_not_called_without_has_child_rows() -> None:
    calls: list[object] = []

    class _Table(StubSequenceDataTable):
        @staticmethod
        def get_child_rows(row: object) -> list[object]:
            calls.append(row)
            return []

    class _Panel(StubSequenceTablePanel):
        data_table = _Table

    _bind_sequence_panel(_Panel).get_context_data()

    assert calls == []


def test_a_table_without_child_rows_gives_each_row_no_row_id_or_relatives() -> None:
    rows = _child_row_dicts(StubSequenceTablePanel)

    assert rows[0]["depth"] == 0
    assert rows[0]["parent_ids"] == ()
    assert rows[0]["child_row_ids"] == []
    assert rows[0]["row_id"] == ""


def test_child_rows_with_a_row_detail_fail_loudly() -> None:
    class _Table(StubChildRowsDataTable):
        row_detail_template_name = "panel_framework/test_row_detail.html"

    class _Panel(StubChildRowsTablePanel):
        data_table = _Table

    with pytest.raises(ImproperlyConfigured, match="row detail"):
        _bind_sequence_panel(_Panel).get_context_data()


def test_each_row_carries_its_row_template_name() -> None:
    rows = _child_row_dicts()

    assert [row["row_template_name"] for row in rows] == [
        None,
        None,
        None,
        None,
        None,
        "panel_framework/test_row_template.html",
        None,
    ]


def test_a_table_that_names_no_row_templates_gives_every_row_none() -> None:
    rows = _child_row_dicts(StubSequenceTablePanel)

    assert {row["row_template_name"] for row in rows} == {None}


def test_the_context_has_no_leading_columns_when_the_primary_column_is_first() -> None:
    context = _bind_sequence_panel(StubChildRowsTablePanel).get_context_data()

    assert context["leading_columns"] == []
    assert context["row_template_colspan"] == 1


def test_the_columns_before_the_primary_one_are_the_leading_columns() -> None:
    context = _bind_sequence_panel(
        StubLeadingColumnChildRowsTablePanel
    ).get_context_data()

    leading = cast("list[Column]", context["leading_columns"])
    assert [column.header for column in leading] == ["Marker"]
    assert context["row_template_colspan"] == 2


def test_a_table_is_not_compact_by_default() -> None:
    context = _bind_sequence_panel(StubSequenceTablePanel).get_context_data()

    assert context["compact"] is False


def test_a_compact_table_puts_compact_in_the_context() -> None:
    context = _bind_sequence_panel(StubCompactTablePanel).get_context_data()

    assert context["compact"] is True


# Pagination links of a paged list that is not a data table.


def _list_page(number: int, pages: int = 3) -> Page:
    return Paginator(list(range(pages * 10)), 10).page(number)


def test_list_page_links_carry_the_page_number_in_the_page_parameter() -> None:
    links = list_page_links(_list_page(2))

    assert links["previous"] == {"number": 1, "changes": {"page": 1}}
    assert links["next"] == {"number": 3, "changes": {"page": 3}}
    assert links["pages"] == [
        {"number": 1, "changes": {"page": 1}, "current": False},
        {"number": 2, "changes": {"page": 2}, "current": True},
        {"number": 3, "changes": {"page": 3}, "current": False},
    ]


def test_list_page_links_carry_the_page_number_in_a_named_parameter() -> None:
    links = list_page_links(_list_page(1), param="courses-page")

    assert links["next"] == {"number": 2, "changes": {"courses-page": 2}}
    assert [
        link["changes"] for link in cast(list[dict[str, object]], links["pages"])
    ] == [
        {"courses-page": 1},
        {"courses-page": 2},
        {"courses-page": 3},
    ]


def test_list_page_links_have_no_previous_on_the_first_page_and_no_next_on_the_last() -> (
    None
):
    assert list_page_links(_list_page(1))["previous"] is None
    assert list_page_links(_list_page(3))["next"] is None


def test_list_page_links_elide_a_long_range_as_a_tables_links_do() -> None:
    page = _list_page(10, pages=20)
    query = StubDataTable.parse_query(RequestFactory().get("/"), "stub")

    list_pages = cast(list[dict[str, object]], list_page_links(page)["pages"])
    table_pages = cast(list[dict[str, object]], page_links(page, query)["pages"])

    assert [link["number"] for link in list_pages] == [
        link["number"] for link in table_pages
    ]
    gaps = [link for link in list_pages if link["number"] is None]
    assert gaps == [{"number": None, "changes": {}, "current": False}] * 2


def test_the_table_footer_renders_a_lists_links() -> None:
    page = _list_page(2)
    html = render_to_string(
        "panel_framework/partials/table_footer.html",
        {
            "entry_count": "30 courses",
            "page_obj": page,
            "base_url": "/p",
            "page_url": "/p",
            "region_id": "courses",
            "pagination": list_page_links(page, param="courses-page"),
            "flush": "true",
        },
        request=RequestFactory().get("/p", {"tab": "all"}),
    )

    footer = lxml.html.fromstring(html)
    (count,) = footer.cssselect("[data-entry-count]")
    assert count.text == "30 courses"
    hrefs = [link.get("href") for link in footer.cssselect("a[href]")]
    assert hrefs
    for href in hrefs:
        assert "courses-page=" in href
        assert "tab=all" in href


# The search field above a long filter's options.


def _long_filter_panel(
    count: int, widget: Literal["chips", "select", "grouped_checklist"] = "chips"
) -> type[DataTablePanel]:
    class _LongFilter(ChoiceFilter):
        def get_groups(
            self, request: HttpRequest
        ) -> list[tuple[str, list[tuple[str, str]]]]:
            return [("First", self.choices[:1]), ("Rest", self.choices[1:])]

    filter_ = _LongFilter(
        "kind",
        "Kind",
        lookup="kind",
        choices=[(f"k{number}", f"Kind {number}") for number in range(count)],
        always_shown=True,
    )
    filter_.widget = widget

    class _LongFilterTable(StubDataTable):
        @staticmethod
        def get_filters() -> list[TableFilter]:
            return [filter_]

    class _LongFilterTablePanel(DataTablePanel):
        title = "Long filter"
        data_table = _LongFilterTable
        table_key = "stub"

    return _LongFilterTablePanel


def _search_scopes(document: lxml.html.HtmlElement) -> list[lxml.html.HtmlElement]:
    return document.cssselect('[x-data="filterSearch"]')


@pytest.mark.django_db
def test_a_filter_with_more_choices_than_the_threshold_opens_with_a_search_field(
    mock_site_context: Site,
) -> None:
    document = _render_defaulted_filter_table(
        {}, _long_filter_panel(FILTER_SEARCH_THRESHOLD + 1)
    )

    (scope,) = _search_scopes(document)
    (search,) = scope.cssselect("input[data-filter-search]")
    assert document.cssselect("[data-filter-search]") == [search]
    assert search.get("type") == "search"
    assert search.get("aria-label") == "Search Kind"
    # Unnamed, so a filter form never submits what was typed.
    assert search.get("name") is None
    options = scope.cssselect("a[data-filter-option]")
    assert [option.get("data-label") for option in options] == [
        f"kind {number}" for number in range(FILTER_SEARCH_THRESHOLD + 1)
    ]
    assert scope.index(search) < scope.index(options[0])


@pytest.mark.django_db
@pytest.mark.parametrize("widget", ["chips", "select", "grouped_checklist"])
def test_a_filter_with_no_more_choices_than_the_threshold_has_no_search_field(
    mock_site_context: Site, widget: Literal["chips", "select", "grouped_checklist"]
) -> None:
    document = _render_defaulted_filter_table(
        {}, _long_filter_panel(FILTER_SEARCH_THRESHOLD, widget)
    )

    assert _search_scopes(document) == []
    assert document.cssselect("[data-filter-search]") == []
    assert "Kind 0" in document.text_content()


@pytest.mark.django_db
def test_a_long_grouped_checklist_is_searchable_in_the_toolbar_and_in_the_sheet(
    mock_site_context: Site,
) -> None:
    document = _render_defaulted_filter_table(
        {}, _long_filter_panel(FILTER_SEARCH_THRESHOLD + 1, "grouped_checklist")
    )

    toolbar_form, sheet_fieldset = _search_scopes(document)
    assert toolbar_form.tag == "form"
    assert sheet_fieldset.tag == "fieldset"
    assert sheet_fieldset.xpath("ancestor::dialog")
    for scope, group_tag in ((toolbar_form, "fieldset"), (sheet_fieldset, "details")):
        (search,) = scope.cssselect("input[data-filter-search]")
        assert search.get("aria-label") == "Search Kind"
        assert search.get("name") is None
        groups = scope.cssselect("[data-filter-group]")
        assert [group.tag for group in groups] == [group_tag, group_tag]
        assert [
            [
                option.get("data-label")
                for option in group.cssselect("[data-filter-option]")
            ]
            for group in groups
        ] == [
            ["kind 0"],
            [f"kind {number}" for number in range(1, FILTER_SEARCH_THRESHOLD + 1)],
        ]
        for option in scope.cssselect("[data-filter-option]"):
            assert option.tag == "label"
            assert option.cssselect("input[type='checkbox'][name='stub-kind']")


@pytest.mark.django_db
def test_a_search_fields_text_is_not_carried_by_the_filter_form(
    mock_site_context: Site,
) -> None:
    document = _render_defaulted_filter_table(
        {}, _long_filter_panel(FILTER_SEARCH_THRESHOLD + 1, "grouped_checklist")
    )

    for search in document.cssselect("[data-filter-search]"):
        (form,) = search.xpath("ancestor::form")
        assert search not in form.cssselect("[name]")


class _EndNoteDataTable(StubDataTable):
    page_size = 2

    @classmethod
    def get_end_note(
        cls, request: HttpRequest, query: TableQuery, page_obj: Page
    ) -> str:
        return "History starts on 1 May 2026."


class _EndNoteTablePanel(DataTablePanel):
    title = "End note"
    data_table = _EndNoteDataTable
    table_key = "endnote"


class _NoEndNoteTablePanel(DataTablePanel):
    title = "No end note"
    data_table = StubDataTable
    table_key = "noendnote"


def _render_end_note_table(
    panel_class: type[DataTablePanel], query_string: str = ""
) -> lxml.html.HtmlElement:
    panel = panel_class(
        PanelContext(
            request=RequestFactory().get(f"/p?{query_string}"),
            instance=None,
            base_url="/p",
            name="",
            config=SectionConfigBase,
            page_url="/p",
        )
    )
    html = render_to_string(
        panel.region_template_name, panel.get_context_data(), request=panel.request
    )
    return lxml.html.fromstring(html)


def test_a_table_has_no_end_note_by_default(mock_site_context: Site) -> None:
    make_stub(name="row-a")

    document = _render_end_note_table(_NoEndNoteTablePanel)

    assert document.cssselect('[data-testid="table-end-note"]') == []


def test_the_default_end_note_is_empty() -> None:
    end_note = DataTable.get_end_note(
        RequestFactory().get("/p"), mock.Mock(), mock.Mock()
    )

    assert end_note == ""


def test_an_end_note_shows_after_the_last_row_on_the_last_page(
    mock_site_context: Site,
) -> None:
    make_stub(name="row-a")
    make_stub(name="row-b")
    make_stub(name="row-c")

    document = _render_end_note_table(_EndNoteTablePanel, "endnote-page=2")

    (note,) = document.cssselect('[data-testid="table-end-note"]')
    assert note.text_content().strip() == "History starts on 1 May 2026."


def test_an_end_note_is_not_shown_on_an_earlier_page(mock_site_context: Site) -> None:
    make_stub(name="row-a")
    make_stub(name="row-b")
    make_stub(name="row-c")

    document = _render_end_note_table(_EndNoteTablePanel, "endnote-page=1")

    assert document.cssselect('[data-testid="table-end-note"]') == []


def test_an_end_note_shows_in_the_empty_state(mock_site_context: Site) -> None:
    document = _render_end_note_table(_EndNoteTablePanel)

    (note,) = document.cssselect('table [data-testid="table-end-note"]')
    assert note.text_content().strip() == "History starts on 1 May 2026."


def test_an_end_note_shows_under_the_no_results_message(
    mock_site_context: Site,
) -> None:
    document = _render_end_note_table(_EndNoteTablePanel, "endnote-q=zzz")

    (note,) = document.cssselect('table [data-testid="table-end-note"]')
    assert note.text_content().strip() == "History starts on 1 May 2026."


def test_every_row_is_reorderable_by_default() -> None:
    assert DataTable.is_row_reorderable(object()) is True


@pytest.mark.django_db
def test_a_reorderable_table_holds_every_row_on_one_page() -> None:
    for number in range(StubSortableDataTable.get_page_size() + 3):
        make_stub_sortable(f"row-{number}", number)
    request = RequestFactory().get("/")
    rows = StubSortableDataTable.get_queryset(request)
    query = StubSortableDataTable.parse_query(request, "sortables")

    page = StubSortableDataTable.get_rows(request, rows, query)

    assert len(page.object_list) == StubSortableDataTable.get_page_size() + 3
    assert page.paginator.num_pages == 1


@pytest.mark.django_db
def test_an_empty_reorderable_table_is_one_empty_page() -> None:
    request = RequestFactory().get("/")
    rows = StubSortableDataTable.get_queryset(request)
    query = StubSortableDataTable.parse_query(request, "sortables")

    page = StubSortableDataTable.get_rows(request, rows, query)

    assert list(page.object_list) == []
    assert page.paginator.num_pages == 1


@pytest.mark.parametrize(
    "changes",
    [
        lambda query: query.page_changes(2),
        lambda query: query.sort_changes(Column("name", "Name", sortable=True)),
        lambda query: query.filter_changes("kind", ["a"]),
        lambda query: query.all_rows_changes(),
        lambda query: query.clear_filters_changes(["kind"]),
        lambda query: query.clear_search_changes(),
        lambda query: query.show_all_changes(_DefaultedFilterTable.get_filters()),
    ],
    ids=[
        "page",
        "sort",
        "filter",
        "all-rows",
        "clear-filters",
        "clear-search",
        "show-all",
    ],
)
def test_every_change_of_a_query_drops_the_target_entry(
    changes: Callable[[TableQuery], dict[str, object]],
) -> None:
    assert changes(TableQuery(key="stub"))["stub-entry"] is None


def test_a_link_to_a_target_entry_drops_the_rest_of_the_query() -> None:
    query = TableQuery(key="stub", search="x", sort="name", page="3")

    assert query.target_changes("7", StubDataTable.get_filters()) == {
        "stub-q": None,
        "stub-sort": None,
        "stub-page": None,
        "stub-kind": None,
        "stub-active": None,
        "stub-entry": "7",
    }


def test_a_link_to_a_target_entry_widens_a_defaulted_filter() -> None:
    """Dropped, the filter would return to its default and could hide the entry."""
    request = RequestFactory().get("/", {"stub-kind": "b"})
    query = _DefaultedFilterTable.parse_query(request, "stub")

    changes = query.target_changes("7", _DefaultedFilterTable.get_filters())

    assert changes["stub-kind"] == ["a", "b"]


class _RowsFirstTileTable(StubTileDataTable):
    layouts = ("table", "tiles")


@pytest.mark.parametrize(
    ("table", "asked", "layout"),
    [
        (StubTileDataTable, "table", "table"),
        (StubTileDataTable, "tiles", ""),
        (_RowsFirstTileTable, "tiles", "tiles"),
        (StubTileDataTable, "grid", ""),
        (StubDataTable, "tiles", ""),
    ],
    ids=["second", "first", "second-of-table-first", "unknown", "unlisted"],
)
def test_parse_query_keeps_only_a_listed_layout_past_the_first(
    table: type[DataTable], asked: str, layout: str
) -> None:
    request = RequestFactory().get("/p", {"stub-layout": asked})

    assert table.parse_query(request, "stub").layout == layout


def test_the_links_and_forms_of_a_table_keep_its_layout(
    mock_site_context: Site,
) -> None:
    """The switch changes the layout and nothing else; every other link and the
    search form carry the layout along."""
    stub = make_stub(name="row-0")
    make_stub(name="row-1")
    make_stub(name="row-2")
    make_stub(name="row-3")
    state = {
        "tiles-q": "row",
        "tiles-sort": "-name",
        "tiles-page": "2",
        "tiles-layout": "table",
    }

    html = fetch(
        f"stubs/{stub.pk}/__tabs/tiles", data=state, htmx=True, hx_target="tiles-table"
    ).content.decode()

    document = lxml.html.fromstring(html)
    switch = document.cssselect("[data-layout-switch]")[0]
    tiles_link, table_link = switch.cssselect("a")
    assert [link.get("aria-current") for link in (tiles_link, table_link)] == [
        "false",
        "true",
    ]
    assert QueryDict(tiles_link.get("href").split("?")[1]).dict() == {
        "tiles-q": "row",
        "tiles-sort": "-name",
        "tiles-page": "2",
    }
    sort_links = document.cssselect("th a")
    page_one_links = document.cssselect("a[href*='tiles-page=1']")
    assert sort_links
    assert page_one_links
    assert all(
        "tiles-layout=table" in link.get("href") for link in sort_links + page_one_links
    )
    (hidden,) = document.cssselect("#tiles-search input[name='tiles-layout']")
    assert hidden.get("value") == "table"
