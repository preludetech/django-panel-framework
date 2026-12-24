"""Tests for a table that fetches a group's rows when the group is opened."""

from __future__ import annotations

from typing import cast
from urllib.parse import parse_qs, urlsplit

import lxml.html
import pytest

from django.contrib.sites.models import Site
from django.core.exceptions import ImproperlyConfigured
from django.http import Http404, HttpResponse
from django.template.loader import render_to_string

from panel_framework.panels import DataTablePanel
from panel_framework.tables import group_digest
from tests.helpers import make_stub, make_stub_child
from tests.stub_models import StubGrandchild, StubModel
from tests.stub_panels import (
    StubCollapsedChildRowsTablePanel,
    StubOnOpenDataTable,
    StubOnOpenTablePanel,
)
from tests.test_tables import _bind_table_panel
from tests.view_helpers import call_view, make_request

pytestmark = pytest.mark.django_db

_HOST = "http://testserver"


def _tab_path(stub: StubModel, tab: str) -> str:
    return f"stubs/{stub.pk}/__tabs/{tab}"


def _tab_url(stub: StubModel, tab: str) -> str:
    return f"{_HOST}/test-panel/framework/{_tab_path(stub, tab)}"


def _region(
    stub: StubModel, tab: str, data: dict[str, str] | None = None
) -> lxml.html.HtmlElement:
    path = _tab_path(stub, tab)
    request = make_request(path, data=data, htmx=True, hx_target=f"{tab}-table")
    response = cast(HttpResponse, call_view(request, path))
    return lxml.html.fromstring(response.content.decode())


def _children(
    stub: StubModel, tab: str, digest: str, current_query: str = ""
) -> HttpResponse:
    path = _tab_path(stub, tab)
    request = make_request(
        path,
        data={f"{tab}-children": digest},
        htmx=True,
        current_url=f"{_tab_url(stub, tab)}?{current_query}",
    )
    return cast(HttpResponse, call_view(request, path))


def _fragment(response: HttpResponse, layout: str) -> list[lxml.html.HtmlElement]:
    """The rows one layout's template holds in a children response."""
    document = lxml.html.fromstring(f"<div>{response.content.decode()}</div>")
    (template,) = document.cssselect(f'template[data-child-rows="{layout}"]')
    return [child for child in template if child.tag in ("tr", "li")]


def _group_key(region: lxml.html.HtmlElement, label: str) -> str:
    (toggle,) = region.cssselect(f'tbody button[aria-label="{label}"]')
    return str(toggle.get("data-group-key"))


def test_the_first_response_holds_only_the_top_level_rows(
    mock_site_context: Site,
) -> None:
    region = _region(make_stub(), "onopen")

    assert len(region.cssselect("tbody tr")) == 7
    assert len(region.cssselect("ul > li")) == 7
    toggles = region.cssselect("button[data-row]")
    # Six groups in each of the two layouts; the leaf has none.
    assert len(toggles) == 12
    for toggle in toggles:
        assert toggle.get("aria-expanded") == "false"
        assert toggle.get("aria-controls") is None
        key = str(toggle.get("data-group-key"))
        assert len(key) == 16
        assert toggle.get("data-row") == f"onopen-table-group-{key}"
    (scope,) = region.cssselect("[data-child-rows-on-open]")
    assert str(scope.get("data-children-url")).endswith("/onopen?onopen-children=")
    assert len(scope.cssselect('[role="status"]')) == 1
    assert len(scope.cssselect("template[data-child-rows-status]")) == 2


def test_more_children_add_no_row_to_the_first_response(
    mock_site_context: Site,
) -> None:
    stub = make_stub()
    make_stub_child(stub)
    before = _region(stub, "onopenquery")

    for _ in range(3):
        StubGrandchild.objects.create(parent=make_stub_child(stub))
    after = _region(stub, "onopenquery")

    assert len(after.cssselect("tbody tr")) == len(before.cssselect("tbody tr")) == 1
    assert len(after.cssselect("ul > li")) == 1


def test_a_table_that_has_not_opted_in_holds_every_row(
    mock_site_context: Site,
) -> None:
    panel = _bind_table_panel(StubCollapsedChildRowsTablePanel)

    region = lxml.html.fromstring(
        render_to_string(
            panel.region_template_name,
            panel.get_context_data(),
            request=panel.request,
        )
    )

    assert len(region.cssselect("tbody tr")) == 7
    assert region.cssselect("[data-group-key], [data-child-rows-on-open]") == []
    for toggle in region.cssselect("tbody button[data-row]"):
        assert toggle.get("aria-expanded") == "true"
        assert toggle.get("aria-controls")


def test_a_group_fetches_its_direct_children_in_both_layouts(
    mock_site_context: Site,
) -> None:
    stub = make_stub()
    region = _region(stub, "onopen")
    key = _group_key(region, "beta")
    group_id = f"onopen-table-group-{key}"

    response = _children(stub, "onopen", key)

    rows = _fragment(response, "table")
    cards = _fragment(response, "cards")
    assert len(rows) == len(cards) == 2
    assert [row.get("data-parents") for row in [*rows, *cards]] == [group_id] * 4
    assert [card.get("id") for card in cards] == [
        f"{row.get('id')}-card" for row in rows
    ]
    ids = [element.get("id") for element in [*region.cssselect("[id]"), *rows, *cards]]
    assert len(set(ids)) == len(ids)
    (inner,) = rows[0].cssselect("button[data-row]")
    assert inner.get("aria-expanded") == "false"
    assert inner.get("aria-controls") is None


def test_a_group_holding_only_a_note_fetches_the_note(
    mock_site_context: Site,
) -> None:
    stub = make_stub()
    key = _group_key(_region(stub, "onopen"), "empty")

    response = _children(stub, "onopen", key)

    (row,) = _fragment(response, "table")
    assert len(row.cssselect("[data-test-row-template]")) == 1
    assert len(_fragment(response, "cards")) == 1


def test_a_fetched_group_is_looked_up_on_the_filtered_and_sorted_page(
    mock_site_context: Site,
) -> None:
    stubs = [make_stub(name=name) for name in ("a", "b", "c")]
    last = make_stub(name="d", is_active=False)
    for stub in (*stubs, last):
        make_stub_child(stub)
    # Sorted by name descending, "d" is on the first page of three.
    key = group_digest(f"StubModel-{last.pk}")
    by_name = "onopenquery-sort=-name"

    response = _children(stubs[0], "onopenquery", key, by_name)

    assert len(_fragment(response, "table")) == 1
    with pytest.raises(Http404):
        _children(stubs[0], "onopenquery", key)
    with pytest.raises(Http404):
        _children(
            stubs[0], "onopenquery", key, f"{by_name}&onopenquery-active=1"
        )


def test_a_fetched_row_links_back_to_the_page_as_a_refreshed_region_does(
    mock_site_context: Site,
) -> None:
    stub = make_stub()
    make_stub_child(stub)
    query = "onopenquery-sort=name"
    path = _tab_path(stub, "onopenquery")
    refresh = make_request(
        path,
        htmx=True,
        hx_target="onopenquery-table",
        current_url=f"{_tab_url(stub, 'onopenquery')}?{query}",
        event_refresh=True,
    )
    region = lxml.html.fromstring(
        cast(HttpResponse, call_view(refresh, path)).content.decode()
    )

    response = _children(
        stub, "onopenquery", group_digest(f"StubModel-{stub.pk}"), query
    )

    def return_url(element: lxml.html.HtmlElement) -> list[str]:
        (link,) = element.cssselect('a[aria-haspopup="dialog"]')
        return parse_qs(urlsplit(str(link.get("href"))).query)["next"]

    (row,) = _fragment(response, "table")
    assert return_url(row) == return_url(region.cssselect("tbody tr")[0])
    assert return_url(row) == [f"/test-panel/framework/{path}?{query}"]
    assert "HX-Push-Url" not in response.headers
    assert "HX-Replace-Url" not in response.headers


@pytest.mark.parametrize(
    ("tab", "digest"),
    [
        ("onopen", "0" * 16),
        ("onopen", group_digest("top-leaf")),
        ("childrows", group_digest("group")),
    ],
    ids=["unknown-key", "a-leaf", "a-table-that-has-not-opted-in"],
)
def test_a_children_request_that_names_no_group_is_not_found(
    mock_site_context: Site, tab: str, digest: str
) -> None:
    with pytest.raises(Http404):
        _children(make_stub(), tab, digest)


def test_a_panel_that_refuses_answers_its_children_as_it_answers_itself(
    mock_site_context: Site,
) -> None:
    stub = make_stub()
    path = _tab_path(stub, "refusedonopen")

    outcomes: list[object] = []
    for data in ({}, {"refusedonopen-children": group_digest("alpha")}):
        try:
            response = call_view(make_request(path, data=data, htmx=True), path)
        except Http404:
            outcomes.append(404)
        else:
            outcomes.append(response.status_code)

    assert outcomes[0] == outcomes[1]
    assert outcomes[0] != 200


@pytest.mark.parametrize(
    "attributes",
    [{"has_child_rows": False}, {"child_rows_collapsed": False}],
    ids=["without-child-rows", "starting-open"],
)
def test_rows_on_open_needs_collapsed_child_rows(
    mock_site_context: Site, attributes: dict[str, object]
) -> None:
    table = type("_Table", (StubOnOpenDataTable,), attributes)
    panel_class: type[DataTablePanel] = type(
        "_Panel", (StubOnOpenTablePanel,), {"data_table": table}
    )

    with pytest.raises(ImproperlyConfigured):
        _bind_table_panel(panel_class).get_context_data()
