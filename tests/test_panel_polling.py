"""Panel polling: the marker, the 204, the in-place render and the prompt."""

from __future__ import annotations

import lxml.html
import pytest

from django.contrib.sites.models import Site
from django.http import HttpResponse, StreamingHttpResponse

from panel_framework.checks import poll_seconds_errors
from panel_framework.panels import Panel, poll_marker_digest
from panel_framework.views import ListViewConfig
from tests.helpers import make_stub
from tests.stub_panels import (
    OWN_POLL_CONTEXT_CONFIG,
    POLL_CONFIG,
    POLL_LIST_CONFIG,
    POLL_SEQUENCE_CONFIG,
    ROW_MARKER_POLL_CONFIG,
    CountingRows,
    StubPollTablePanel,
)
from tests.view_helpers import call_view, make_request

pytestmark = pytest.mark.django_db

REGION_ID = "polled-table"
PROMPT_ID = "polled-table-poll-prompt"


def _poll(marker: str | None, **query: str) -> HttpResponse | StreamingHttpResponse:
    request = make_request(
        "stub-poll",
        htmx=True,
        hx_target=REGION_ID,
        poll_marker=marker,
        data=query,
    )
    return call_view(request, "stub-poll", config=POLL_CONFIG)


def _page(response: HttpResponse | StreamingHttpResponse) -> lxml.html.HtmlElement:
    return lxml.html.fromstring(response.content.decode())


def _region_marker() -> str:
    region = _page(_poll(None)).cssselect(f"#{REGION_ID}")[0]
    return region.get("data-poll-marker")


def _row_keys(region: lxml.html.HtmlElement) -> set[str]:
    return {
        button.get("data-row-key")
        for button in region.cssselect("button[data-row-key]")
    }


def _full_page_section() -> lxml.html.HtmlElement:
    response = call_view(make_request("stub-poll"), "stub-poll", config=POLL_CONFIG)
    return _page(response).cssselect('section[x-data="panelPoller"]')[0]


def _make_stubs(count: int) -> None:
    for number in range(count):
        make_stub(name=f"Stub {number}")


def test_the_marker_is_the_same_while_the_first_page_is_unchanged(
    mock_site_context: Site,
) -> None:
    _make_stubs(3)

    first = _region_marker()
    second = _region_marker()

    assert first == second


def test_the_marker_changes_when_a_row_is_added(mock_site_context: Site) -> None:
    _make_stubs(3)
    before = _region_marker()

    make_stub(name="Newest")

    assert _region_marker() != before


def test_the_marker_changes_under_a_filter(mock_site_context: Site) -> None:
    _make_stubs(3)
    unfiltered = _region_marker()

    filtered = _page(_poll(None, **{"polled-kind": "b"})).cssselect(f"#{REGION_ID}")[0]

    assert filtered.get("data-poll-marker") != unfiltered


def _row_marker_region_marker() -> str:
    request = make_request("stub-poll-row-marker", hx_target=REGION_ID)
    response = call_view(request, "stub-poll-row-marker", config=ROW_MARKER_POLL_CONFIG)
    region = _page(response).cssselect(f"#{REGION_ID}")[0]
    return region.get("data-poll-marker")


def test_a_row_marker_leaves_the_poll_marker_unchanged_when_no_row_changed(
    mock_site_context: Site,
) -> None:
    _make_stubs(3)

    assert _row_marker_region_marker() == _row_marker_region_marker()


def test_the_poll_marker_changes_when_a_first_page_row_changes_in_place(
    mock_site_context: Site,
) -> None:
    stubs = [make_stub(name=f"Stub {number}") for number in range(3)]
    before = _row_marker_region_marker()

    newest = stubs[-1]
    newest.kind = "b"
    newest.save()

    assert _row_marker_region_marker() != before


def test_the_default_row_marker_leaves_the_poll_marker_unchanged_by_an_in_place_change(
    mock_site_context: Site,
) -> None:
    stubs = [make_stub(name=f"Stub {number}") for number in range(3)]
    before = _region_marker()

    newest = stubs[-1]
    newest.kind = "b"
    newest.save()

    assert _region_marker() == before


def test_an_unchanged_marker_gets_204(mock_site_context: Site) -> None:
    _make_stubs(3)

    response = _poll(_region_marker())

    assert response.status_code == 204


def test_an_unchanged_marker_gets_an_empty_body(mock_site_context: Site) -> None:
    _make_stubs(3)

    response = _poll(_region_marker())

    assert response.content == b""


def test_a_new_marker_on_the_first_page_renders_the_region_in_place(
    mock_site_context: Site,
) -> None:
    _make_stubs(3)
    stale = _region_marker()
    make_stub(name="Brand new row")

    response = _poll(stale)

    assert "Brand new row" in response.content.decode()


def test_an_in_place_render_carries_the_new_marker(mock_site_context: Site) -> None:
    _make_stubs(3)
    stale = _region_marker()
    make_stub(name="Brand new row")

    region = _page(_poll(stale)).cssselect(f"#{REGION_ID}")[0]

    assert region.get("data-poll-marker") != stale


def test_a_new_marker_on_page_two_gets_only_the_prompt(
    mock_site_context: Site,
) -> None:
    _make_stubs(5)
    stale = _region_marker()
    make_stub(name="Brand new row")

    response = _poll(stale, **{"polled-page": "2"})

    assert StubPollTablePanel.poll_prompt_label in response.content.decode()


def test_a_prompt_response_retargets_the_prompt_slot(mock_site_context: Site) -> None:
    _make_stubs(5)
    stale = _region_marker()
    make_stub(name="Brand new row")

    response = _poll(stale, **{"polled-page": "2"})

    assert response["HX-Retarget"] == f"#{PROMPT_ID}"


def test_a_prompt_response_holds_no_table(mock_site_context: Site) -> None:
    _make_stubs(5)
    stale = _region_marker()
    make_stub(name="Brand new row")

    response = _poll(stale, **{"polled-page": "2"})

    assert _page(response).cssselect("table") == []


def test_a_new_marker_under_a_filter_gets_the_prompt(mock_site_context: Site) -> None:
    _make_stubs(3)

    response = _poll("stale", **{"polled-kind": "a"})

    assert response["HX-Retarget"] == f"#{PROMPT_ID}"


def test_a_request_without_a_marker_renders_the_region(
    mock_site_context: Site,
) -> None:
    _make_stubs(3)

    response = _poll(None, **{"polled-page": "2"})

    assert _page(response).cssselect(f"#{REGION_ID}") != []


def test_the_panel_section_carries_the_poller_component(
    mock_site_context: Site,
) -> None:
    section = _full_page_section()

    assert section.get("x-data") == "panelPoller"


def test_the_panel_section_carries_the_poll_interval(
    mock_site_context: Site,
) -> None:
    section = _full_page_section()

    assert section.get("data-poll-seconds") == str(StubPollTablePanel.poll_seconds)


def test_the_panel_renders_a_status_line_from_load(
    mock_site_context: Site,
) -> None:
    section = _full_page_section()

    status = section.cssselect('[role="status"][aria-live="polite"]')

    assert len(status) == 1


def test_the_panel_renders_an_empty_prompt_slot_from_load(
    mock_site_context: Site,
) -> None:
    section = _full_page_section()

    assert section.cssselect(f"#{PROMPT_ID}")[0].text_content().strip() == ""


def test_each_row_toggle_carries_its_row_key(mock_site_context: Site) -> None:
    stub = make_stub(name="Keyed row")

    region = _page(_poll(None)).cssselect(f"#{REGION_ID}")[0]

    assert _row_keys(region) == {f"panel_framework.stubmodel:{stub.pk}"}


def test_a_panel_without_poll_seconds_renders_no_poller(
    mock_site_context: Site,
) -> None:
    response = call_view(make_request("stubs"), "stubs")

    assert "panelPoller" not in response.content.decode()


def _own_poll_context_page() -> lxml.html.HtmlElement:
    request = make_request("stub-own-poll-context")
    return _page(
        call_view(request, "stub-own-poll-context", config=OWN_POLL_CONTEXT_CONFIG)
    )


def test_a_panels_own_poll_seconds_context_key_does_not_start_the_poller(
    mock_site_context: Site,
) -> None:
    page = _own_poll_context_page()

    assert page.cssselect('[x-data="panelPoller"], [data-poll-prompt]') == []


def test_a_panels_own_poll_marker_context_key_is_not_the_regions_marker(
    mock_site_context: Site,
) -> None:
    page = _own_poll_context_page()

    assert page.cssselect("[data-poll-marker]") == []


@pytest.mark.parametrize("seconds", [0, -5, 1.5, True, "5"])
def test_a_poll_seconds_that_is_not_a_positive_integer_raises_e012(
    seconds: object,
) -> None:
    polled = type("BadPoll", (Panel,), {"poll_seconds": seconds})

    errors = poll_seconds_errors(polled)

    assert [error.id for error in errors] == ["panel_framework.E012"]


@pytest.mark.parametrize("seconds", [None, 1, 15])
def test_a_poll_seconds_of_none_or_a_positive_integer_raises_no_error(
    seconds: int | None,
) -> None:
    polled = type("GoodPoll", (Panel,), {"poll_seconds": seconds})

    assert poll_seconds_errors(polled) == []


def _fetch_sequence_page(
    marker: str | None = None,
) -> HttpResponse | StreamingHttpResponse:
    request = make_request(
        "stub-poll-sequence",
        htmx=True,
        hx_target="polledseq-table",
        poll_marker=marker,
    )
    return call_view(request, "stub-poll-sequence", config=POLL_SEQUENCE_CONFIG)


def test_a_polling_render_slices_the_row_sequence_once(mock_site_context: Site) -> None:
    CountingRows.slices.clear()

    _fetch_sequence_page()

    assert len(CountingRows.slices) == 1


def test_an_unchanged_poll_slices_the_row_sequence_once(
    mock_site_context: Site,
) -> None:
    marker = (
        _page(_fetch_sequence_page())
        .cssselect("#polledseq-table")[0]
        .get("data-poll-marker")
    )
    CountingRows.slices.clear()

    _fetch_sequence_page(marker)

    assert len(CountingRows.slices) == 1


LIST_REGION_ID = "polledlist-table"
LIST_PROMPT_ID = "polledlist-table-poll-prompt"


def _poll_list(
    marker: str | None, path: str = "stub-poll-list", **query: str
) -> HttpResponse | StreamingHttpResponse:
    request = make_request(
        path, htmx=True, hx_target=LIST_REGION_ID, poll_marker=marker, data=query
    )
    return call_view(request, path, config=POLL_LIST_CONFIG)


def _list_marker(path: str = "stub-poll-list") -> str:
    region = _page(_poll_list(None, path)).cssselect(f"#{LIST_REGION_ID}")[0]
    return region.get("data-poll-marker")


def test_a_list_section_with_poll_seconds_renders_the_poller(
    mock_site_context: Site,
) -> None:
    response = call_view(
        make_request("stub-poll-list"), "stub-poll-list", config=POLL_LIST_CONFIG
    )

    section = _page(response).cssselect('section[x-data="panelPoller"]')[0]

    assert section.get("data-poll-seconds") == "1"


def test_a_list_section_renders_its_poll_prompt_label(mock_site_context: Site) -> None:
    _make_stubs(3)

    response = _poll_list("stale", **{"polledlist-kind": "a"})

    assert "New listed stubs" in response.content.decode()


def test_a_list_section_without_poll_seconds_renders_no_poller(
    mock_site_context: Site,
) -> None:
    response = call_view(make_request("stubs"), "stubs")

    assert "data-poll-seconds" not in response.content.decode()


def test_a_list_section_with_an_unchanged_marker_gets_204(
    mock_site_context: Site,
) -> None:
    _make_stubs(3)

    response = _poll_list(_list_marker())

    assert response.status_code == 204


def test_a_new_row_swaps_into_the_list_on_page_one_with_no_filter(
    mock_site_context: Site,
) -> None:
    _make_stubs(3)
    stale = _list_marker()
    make_stub(name="Brand new row")

    response = _poll_list(stale)

    assert "Brand new row" in response.content.decode()


def test_a_new_marker_under_a_filter_on_a_list_section_gets_the_prompt(
    mock_site_context: Site,
) -> None:
    _make_stubs(3)

    response = _poll_list("stale", **{"polledlist-kind": "a"})

    assert response["HX-Retarget"] == f"#{LIST_PROMPT_ID}"


def test_the_default_list_marker_ignores_a_changed_name(
    mock_site_context: Site,
) -> None:
    stub = make_stub(name="Before")
    before = _list_marker()

    stub.name = "After"
    stub.save()

    assert _list_marker() == before


def test_an_overridden_list_marker_changes_when_a_shown_value_changes(
    mock_site_context: Site,
) -> None:
    stub = make_stub(name="Before")
    before = _list_marker("stub-poll-names-list")

    stub.name = "After"
    stub.save()

    assert _list_marker("stub-poll-names-list") != before


def test_poll_marker_digest_is_sixteen_hex_characters() -> None:
    assert len(poll_marker_digest(["a", "b"])) == 16


def test_poll_marker_digest_differs_for_different_parts() -> None:
    assert poll_marker_digest(["a", "b"]) != poll_marker_digest(["a", "c"])


def test_a_list_config_with_poll_seconds_zero_raises_e012() -> None:
    polled = type("BadListPoll", (ListViewConfig,), {"poll_seconds": 0})

    errors = poll_seconds_errors(polled)

    assert [error.id for error in errors] == ["panel_framework.E012"]
