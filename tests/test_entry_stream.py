"""The entry stream: a panel's rows in time order, the newest pages at once."""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import overload

import lxml.html
import pytest

from django.core.exceptions import ImproperlyConfigured
from django.http import HttpRequest, HttpResponse, StreamingHttpResponse
from django.urls import reverse
from django.utils import timezone

from panel_framework.panels import OLDEST_ENTRY_HEADER
from tests.stub_panels import (
    STREAM_CONFIG,
    StubEntryStream,
    StubStreamPanel,
    StubStreamRow,
    make_stream_rows,
)
from tests.view_helpers import call_view, make_request

pytestmark = pytest.mark.django_db

REGION_ID = "stream-table"
# What a response writes into the page's live region.
_ANNOUNCEMENT = '[hx-swap-oob="innerHTML:#scope-announcer"]'


def _response(
    *, htmx: bool = False, **query: str
) -> HttpResponse | StreamingHttpResponse:
    request = make_request(
        "stub-stream",
        htmx=htmx,
        hx_target=REGION_ID if htmx else "",
        data=query,
    )
    return call_view(
        request,
        "stub-stream",
        config=STREAM_CONFIG,
        url_name="panel_framework_test:stream",
    )


def _page(*, htmx: bool = False, **query: str) -> lxml.html.HtmlElement:
    return lxml.html.fromstring(_response(htmx=htmx, **query).content.decode())


def _region(**query: str) -> lxml.html.HtmlElement:
    return _page(**query).get_element_by_id(REGION_ID)


def _names(region: lxml.html.HtmlElement) -> list[str]:
    return [p.text for p in region.cssselect("[data-test-entry-name]")]


def _numbers(text: str) -> list[str]:
    return re.findall(r"\d+", text)


def _filter_texts(region: lxml.html.HtmlElement) -> list[tuple[str, str]]:
    """Each filter's key with the text the region says its button shows."""
    return [
        (template.get("data-entry-stream-filter"), template.get("data-text"))
        for template in region.cssselect("template[data-entry-stream-filter]")
    ]


def _button_texts(region: lxml.html.HtmlElement) -> list[str]:
    """The text of each filter button in the toolbar."""
    return [
        " ".join(summary.text_content().split())
        for summary in region.cssselect("details > summary")
    ]


def _day_dividers(region: lxml.html.HtmlElement) -> list[tuple[str, str]]:
    """Each divider as its date and the id of the entry it precedes."""
    return [
        (divider.get("datetime"), divider.getnext().get("id"))
        for divider in region.cssselect("ol > li > time[data-entry-day]")
    ]


def _set_rows(monkeypatch: pytest.MonkeyPatch, rows: list[StubStreamRow]) -> None:
    monkeypatch.setattr(StubStreamPanel, "rows", rows)


def test_the_stream_opens_on_its_newest_page_oldest_first() -> None:
    region = _region()

    articles = region.cssselect("ol > li > article[data-entry]")
    [box] = region.cssselect("[data-entry-stream-box]")
    [(filter_key, filter_text)] = _filter_texts(region)
    assert _names(region) == ["message-5", "message-6", "message-7"]
    assert [article.get("id") for article in articles] == [
        f"{REGION_ID}-entry-{number}" for number in (5, 6, 7)
    ]
    assert articles[0].get("aria-label") == "message-5 at 09:05"
    assert _day_dividers(region) == [("2026-03-02", f"{REGION_ID}-entry-5")]
    assert (box.get("role"), box.get("aria-label"), box.get("tabindex")) == (
        "region",
        StubStreamPanel.title,
        "0",
    )
    assert region.get("data-oldest-entry") == "2026-03-02T09:05:00+00:00 5 3"
    assert filter_key == "side"
    assert filter_text in _button_texts(region)


def test_a_row_key_is_quoted_in_the_entry_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at = datetime(2026, 3, 2, 9, 0, tzinfo=UTC)
    _set_rows(monkeypatch, [StubStreamRow("app.model:1 2", at, "one", "a", "x")])

    [article] = _region().cssselect("article[data-entry]")

    assert article.get("id") == f"{REGION_ID}-entry-app.model:1%202"


def test_a_row_without_a_key_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    at = datetime(2026, 3, 2, 9, 0, tzinfo=UTC)
    _set_rows(monkeypatch, [StubStreamRow("", at, "one", "a", "x")])

    with pytest.raises(ImproperlyConfigured, match="StubStreamPanel"):
        _response()


def test_an_entry_toggle_is_named_with_the_entry_label(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_rows(monkeypatch, make_stream_rows(1, more="The rest."))

    [button] = _region().cssselect("button[data-entry-toggle]")

    assert button.text_content().strip().endswith("message-0 at 09:00")


def test_an_entry_toggle_ends_in_the_dropdown_chevron_like_a_disclosure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_rows(monkeypatch, make_stream_rows(1, more="The rest."))

    [button] = _region().cssselect("button[data-entry-toggle]")

    assert button.xpath(".//svg/@data-icon") == ["dropdown"]
    assert "panel-btn" not in button.get("class").split()


@pytest.mark.parametrize(
    ("page", "shown", "older_links"),
    [("2", 6, 1), ("99", 8, 0), ("first", 3, 1), ("-2", 3, 1)],
)
def test_the_page_number_says_how_many_pages_show(
    page: str, shown: int, older_links: int
) -> None:
    region = _region(**{"stream-page": page})

    names = _names(region)
    assert (len(names), names[-1]) == (shown, "message-7")
    assert len(region.cssselect("[data-entry-stream-older]")) == older_links


@pytest.mark.parametrize(
    ("rows", "numbers", "noun"),
    [
        (8, ["3", "8"], "stub messages"),
        (2, ["2"], "stub messages"),
        (1, ["1"], "stub message"),
    ],
)
def test_the_count_says_how_much_of_the_stream_shows(
    monkeypatch: pytest.MonkeyPatch, rows: int, numbers: list[str], noun: str
) -> None:
    _set_rows(monkeypatch, make_stream_rows(rows))

    [count] = _region().cssselect("[data-entry-count]")

    assert _numbers(count.text) == numbers
    assert count.text.endswith(noun)


def test_an_empty_stream_shows_only_its_empty_message(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_rows(monkeypatch, [])

    region = _region()

    assert StubEntryStream.empty_message in region.text_content()
    assert region.cssselect("[data-entry-stream-box], [data-entry-count]") == []
    assert region.get("data-oldest-entry") == ""


@pytest.mark.parametrize(("searchable", "boxes"), [(True, ["hello"]), (False, [])])
def test_only_a_searchable_stream_has_a_search_box_holding_the_search(
    monkeypatch: pytest.MonkeyPatch, searchable: bool, boxes: list[str]
) -> None:
    monkeypatch.setattr(StubEntryStream, "searchable", searchable)

    region = _region(**{"stream-q": "hello"})

    inputs = region.cssselect("input[type=search][name=stream-q]")
    assert [box.get("value") for box in inputs] == boxes


def test_a_filtered_view_keeps_its_filter_when_it_loads_older() -> None:
    region = _region(**{"stream-side": "a"})

    [link] = region.cssselect("[data-entry-stream-older]")
    [(_, filter_text)] = _filter_texts(region)
    assert link.get("href").endswith("?stream-side=a&stream-page=2")
    assert link.get("hx-get").endswith("?stream-side=a&stream-page=2")
    assert link.get("hx-target") == f"#{REGION_ID}"
    assert link.get("hx-swap") == "outerHTML"
    assert "Side A" in filter_text
    assert filter_text in _button_texts(region)


def _row(number: int, at: datetime, side: str = "a") -> StubStreamRow:
    return StubStreamRow(number, at, f"message-{number}", side, "x")


def test_each_entry_carries_its_placement_and_background(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at = datetime(2026, 3, 2, 9, 0, tzinfo=UTC)
    _set_rows(
        monkeypatch,
        [
            _row(1, at, "a"),
            _row(2, at + timedelta(minutes=1), "b"),
            _row(3, at + timedelta(minutes=2), "c"),
        ],
    )

    articles = _region().cssselect("article[data-entry]")

    assert [
        (article.get("data-placement"), article.get("data-background"))
        for article in articles
    ] == [("start", "neutral"), ("end", "own"), ("centre", "private")]


def test_an_entry_is_neutral_on_the_start_side_by_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delattr(StubStreamPanel, "get_entry_placement")
    monkeypatch.delattr(StubStreamPanel, "get_entry_background")

    # Of side "b", which the stub's own methods place and colour otherwise.
    [article, *_] = _region().cssselect("article[data-entry]")

    assert article.get("data-placement") == "start"
    assert article.get("data-background") == "neutral"


def test_a_divider_starts_each_day_of_the_current_time_zone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Two hours ahead of UTC, so local midnight falls at 22:00 UTC.
    _set_rows(
        monkeypatch,
        [
            _row(1, datetime(2026, 3, 2, 21, 59, tzinfo=UTC)),
            _row(2, datetime(2026, 3, 2, 22, 1, tzinfo=UTC)),
        ],
    )

    with timezone.override("Africa/Johannesburg"):
        region = _region()

    assert _day_dividers(region) == [
        ("2026-03-02", f"{REGION_ID}-entry-1"),
        ("2026-03-03", f"{REGION_ID}-entry-2"),
    ]


def test_a_row_on_an_older_loaded_page_moves_the_poll_marker(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(StubStreamPanel, "poll_seconds", 1)
    before = _region(**{"stream-page": "2"}).get("data-poll-marker")
    monkeypatch.setattr(
        StubStreamPanel,
        "get_poll_row_marker",
        lambda self, row: "read" if row.pk == 2 else "",
    )

    after = _region(**{"stream-page": "2"}).get("data-poll-marker")

    assert before
    assert after != before


def _oldest_header(minute: int, key: str = "", shown: int = 3) -> str:
    """The header of a page whose oldest entry is `minute` minutes past nine."""
    at = datetime(2026, 3, 2, 9, 0, tzinfo=UTC) + timedelta(minutes=minute)
    return f"{at.isoformat()} {key or minute} {shown}"


def _continuing_response(
    token: str,
    *,
    current_url: str = "",
    poll_marker: str | None = None,
    **query: str,
) -> HttpResponse | StreamingHttpResponse:
    """A region request that says which oldest entry its page is showing."""
    request = make_request(
        "stub-stream",
        htmx=True,
        hx_target=REGION_ID,
        data=query,
        current_url=current_url,
        poll_marker=poll_marker,
    )
    request.META[f"HTTP_{OLDEST_ENTRY_HEADER.upper().replace('-', '_')}"] = token
    return call_view(
        request,
        "stub-stream",
        config=STREAM_CONFIG,
        url_name="panel_framework_test:stream",
    )


def _fragment(
    response: HttpResponse | StreamingHttpResponse,
) -> lxml.html.HtmlElement:
    return lxml.html.fromstring(f"<div>{response.content.decode()}</div>")


def _continuing_names(token: str, **query: str) -> list[str]:
    return _names(_fragment(_continuing_response(token, **query)))


def _messages(*numbers: int) -> list[str]:
    return [f"message-{number}" for number in numbers]


@pytest.mark.parametrize("total", [9, 20], ids=["within-a-page", "more-than-a-page"])
def test_new_entries_do_not_push_the_oldest_one_out(
    monkeypatch: pytest.MonkeyPatch, total: int
) -> None:
    _set_rows(monkeypatch, make_stream_rows(total))

    assert _continuing_names(_oldest_header(5)) == _messages(*range(5, total))


def test_an_entry_sharing_the_oldest_ones_instant_does_not_join(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows = make_stream_rows(8)
    shared = _row(100, rows[5].at)
    _set_rows(monkeypatch, [*rows[:5], rows[5], shared, *rows[6:]])
    # The sort is stable, so the row listed later is the older one.
    monkeypatch.setattr(
        StubStreamPanel,
        "get_row_sequence",
        lambda self, request: list(reversed(StubStreamPanel.rows)),
    )

    names = _continuing_names(_oldest_header(5, key="100"))

    assert names == _messages(100, 6, 7)


def test_an_entry_sharing_the_oldest_ones_instant_does_not_leave(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows = make_stream_rows(8)
    shared = _row(100, rows[5].at)
    _set_rows(monkeypatch, [*rows, shared])

    # Four show: the page is of three, and the shared instant holds two.
    names = _continuing_names(_oldest_header(5, key="100", shown=4))

    assert names == _messages(100, 5, 6, 7)


def test_a_deleted_oldest_entry_is_not_replaced_by_older_ones(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows = make_stream_rows(9)
    _set_rows(monkeypatch, [row for row in rows if row.pk != 5])

    assert _continuing_names(_oldest_header(5)) == _messages(6, 7, 8)


def test_an_oldest_entry_whose_time_changed_keeps_what_was_showing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows = make_stream_rows(8)
    moved = _row(5, rows[5].at + timedelta(hours=1))
    _set_rows(monkeypatch, [*rows[:5], moved, *rows[6:]])

    assert _continuing_names(_oldest_header(5)) == _messages(6, 7, 5)


@pytest.mark.parametrize(
    "token",
    [
        "",
        "yesterday 5 3",
        "2026-03-02T09:00:00 0 3",
        "2026-03-02T09:00:00+00:00 0 -1",
        "2026-03-02T09:00:00+00:00 0 many",
    ],
)
def test_an_unusable_token_shows_the_pages_asked_for(token: str) -> None:
    assert _continuing_names(token) == _messages(5, 6, 7)


def test_a_huge_count_in_a_token_reads_no_further_than_the_stream() -> None:
    names = _continuing_names(_oldest_header(5, shown=10**30))

    assert names == _messages(5, 6, 7)


def test_two_pages_hold_every_entry_once_when_one_arrives_between_them(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token = _region().get("data-oldest-entry")
    _set_rows(monkeypatch, make_stream_rows(9))

    names = _continuing_names(token, **{"stream-page": "2"})

    assert names == _messages(3, 4, 5, 6, 7, 8)


@pytest.mark.parametrize(("total", "shown", "older_page"), [(70, 20, 2), (71, 21, 3)])
def test_load_older_adds_at_least_a_page_to_what_is_showing(
    monkeypatch: pytest.MonkeyPatch, total: int, shown: int, older_page: int
) -> None:
    # Pages of twenty. With an arrival 21 show on page 1, so page 2 would add
    # only 19.
    monkeypatch.setattr(StubEntryStream, "page_size", 20)
    _set_rows(monkeypatch, make_stream_rows(total))

    region = _fragment(_continuing_response(_oldest_header(50, shown=20)))

    [link] = region.cssselect("[data-entry-stream-older]")
    names = _names(region)
    assert (names[0], len(names)) == ("message-50", shown)
    assert link.get("hx-get").endswith(f"?stream-page={older_page}")


class _CountedRows(Sequence[StubStreamRow]):
    """Rows newest first, noting where each slice of them ends."""

    def __init__(self, rows: list[StubStreamRow]) -> None:
        self.rows = sorted(rows, key=lambda row: row.at, reverse=True)
        self.reads: list[int] = []

    def __len__(self) -> int:
        return len(self.rows)

    @overload
    def __getitem__(self, index: int) -> StubStreamRow: ...
    @overload
    def __getitem__(self, index: slice) -> list[StubStreamRow]: ...
    def __getitem__(self, index: int | slice) -> StubStreamRow | list[StubStreamRow]:
        if isinstance(index, slice):
            self.reads.append(index.stop)
        return self.rows[index]


def test_the_rows_showing_are_read_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """Arrivals can take what shows well past the pages the address asks for."""
    monkeypatch.setattr(StubEntryStream, "page_size", 20)
    counted = _CountedRows(make_stream_rows(200))

    def rows(panel: StubStreamPanel, request: HttpRequest) -> Sequence[object]:
        return counted

    monkeypatch.setattr(StubStreamPanel, "get_row_sequence", rows)

    names = _continuing_names(_oldest_header(139, shown=61))

    assert (len(names), counted.reads) == (61, [81])


def _stream_url(query: str = "") -> str:
    path = reverse("panel_framework_test:stream", kwargs={"path_string": "stub-stream"})
    return f"{path}{query}"


def test_a_continuing_request_for_another_address_replaces_it() -> None:
    response = _continuing_response(
        _oldest_header(5),
        current_url=f"http://testserver{_stream_url()}",
        **{"stream-page": "2"},
    )

    assert response["HX-Replace-Url"].endswith("?stream-page=2")
    assert "HX-Push-Url" not in response


def test_a_poll_sent_from_another_address_leaves_history_alone() -> None:
    another_page = reverse("panel_framework_test:framework", args=["stubs"])

    response = _continuing_response(
        _oldest_header(5),
        current_url=f"http://testserver{another_page}",
        poll_marker="old",
    )

    assert response["HX-Replace-Url"] == "false"
    assert "HX-Push-Url" not in response


def test_a_continuing_request_for_the_same_address_leaves_history_alone() -> None:
    response = _continuing_response(
        _oldest_header(5), current_url=f"http://testserver{_stream_url()}"
    )

    assert response["HX-Replace-Url"] == "false"
    assert not _fragment(response).cssselect(_ANNOUNCEMENT), "it was announced"


def test_a_filter_change_starts_a_new_view() -> None:
    response = _response(htmx=True, **{"stream-side": "a"})

    fragment = _fragment(response)
    [header] = fragment.cssselect(f"#{REGION_ID}-header")
    [announcement] = fragment.cssselect(_ANNOUNCEMENT)
    [count] = fragment.cssselect("[data-entry-count]")
    assert response["HX-Push-Url"].endswith("?stream-side=a")
    assert header.get("hx-swap-oob") == "true"
    assert _numbers(announcement.text) == ["3", "4"]
    assert announcement.text == count.text


def test_a_filter_that_matches_nothing_says_so_and_offers_to_clear_it() -> None:
    fragment = _fragment(_response(htmx=True, **{"stream-side": "c"}))

    [announcement] = fragment.cssselect(_ANNOUNCEMENT)
    message = fragment.xpath(
        ".//p[normalize-space()=$text]", text=StubEntryStream.empty_no_results
    )[0]
    [clear] = message.getparent().cssselect("a[data-clear-filters]")
    assert "stream-side" not in clear.get("hx-get")
    assert announcement.text.strip(), "the empty result was not announced"


@pytest.mark.parametrize(
    "query",
    [
        {"stream-q": "nothing", "stream-side": "a", "stream-page": "2"},
        {"stream-q": "nothing"},
    ],
)
def test_clearing_a_stream_drops_the_search_and_every_filter(
    query: dict[str, str],
) -> None:
    region = _region(**query)

    toolbar_links = region.cssselect("a[data-testid=filters-clear]")
    reset_links = region.cssselect("dialog#stream-sheet a[hx-get]")
    empty_links = region.cssselect("a[data-testid=table-reset]")
    links = [*toolbar_links, *reset_links, *empty_links]
    assert (len(toolbar_links), len(reset_links)) == (2, 1)
    assert [link.get("hx-get").partition("?")[2] for link in links] == [""] * 4
    assert empty_links[0].text_content() == toolbar_links[0].text_content()


def _poll(
    shown: lxml.html.HtmlElement, **query: str
) -> HttpResponse | StreamingHttpResponse:
    """A poll from a page showing the region `shown`."""
    return _continuing_response(
        shown.get("data-oldest-entry", ""),
        poll_marker=shown.get("data-poll-marker"),
        **query,
    )


def _continuing_region(token: str, **query: str) -> lxml.html.HtmlElement:
    fragment = _fragment(_continuing_response(token, **query))
    return fragment.cssselect(f"#{REGION_ID}")[0]


@pytest.fixture
def polled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(StubStreamPanel, "poll_seconds", 1)


@pytest.mark.usefixtures("polled")
def test_an_unchanged_poll_of_a_widened_view_changes_nothing() -> None:
    query = {"stream-page": "2"}

    response = _poll(_region(**query), **query)

    assert response.status_code == 204


@pytest.mark.usefixtures("polled")
def test_an_unchanged_poll_after_an_arrival_changes_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token = _region().get("data-oldest-entry", "")
    _set_rows(monkeypatch, make_stream_rows(9))

    response = _poll(_continuing_region(token))

    assert response.status_code == 204


@pytest.mark.usefixtures("polled")
def test_an_unchanged_poll_with_entries_sharing_an_instant_changes_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at = datetime(2026, 3, 2, 9, 0, tzinfo=UTC)
    _set_rows(monkeypatch, [_row(number, at) for number in range(5)])

    response = _poll(_region())

    assert response.status_code == 204


@pytest.mark.parametrize("query", [{"stream-side": "a"}, {"stream-page": "2"}])
@pytest.mark.usefixtures("polled")
def test_a_changed_poll_of_a_narrowed_or_widened_view_gets_the_region(
    monkeypatch: pytest.MonkeyPatch, query: dict[str, str]
) -> None:
    shown = _region(**query)
    _set_rows(monkeypatch, make_stream_rows(9))

    response = _poll(shown, **query)

    assert "HX-Retarget" not in response
    assert _fragment(response).cssselect(f"#{REGION_ID}")


def test_the_new_entries_button_is_labelled_with_the_panel_prompt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(StubStreamPanel, "poll_prompt_label", "New stubs")

    [button] = _region().cssselect("[data-entry-stream-new]")

    assert button.text_content().strip() == "New stubs"


def _targets(region: lxml.html.HtmlElement) -> list[str]:
    return [article.get("id") for article in region.cssselect("[data-entry-target]")]


def test_a_target_beyond_the_first_page_shows_with_a_page_of_older_entries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_rows(monkeypatch, make_stream_rows(20))

    region = _region(**{"stream-entry": "8"})

    assert _names(region) == _messages(*range(5, 20))
    assert _targets(region) == [f"{REGION_ID}-entry-8"]


def test_a_key_with_no_position_opens_at_the_newest_page() -> None:
    region = _region(**{"stream-entry": "999"})

    assert _names(region) == _messages(5, 6, 7)
    assert _targets(region) == []


def test_a_continuing_request_keeps_the_target_marked_and_asks_no_position(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(panel: StubStreamPanel, row_key: str) -> int | None:
        raise AssertionError("a position was asked")

    monkeypatch.setattr(StubStreamPanel, "get_row_position", refuse)

    region = _continuing_region(_oldest_header(3), **{"stream-entry": "4"})

    assert _names(region) == _messages(3, 4, 5, 6, 7)
    assert _targets(region) == [f"{REGION_ID}-entry-4"]


def test_no_link_or_form_of_a_target_view_keeps_the_target(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_rows(monkeypatch, make_stream_rows(20))

    region = _region(**{"stream-side": "a", "stream-q": "Hello", "stream-entry": "14"})

    links = [
        link.get("hx-get")
        for link in region.cssselect("a[hx-get]:not([data-entry-target-link])")
    ]
    hidden = region.cssselect("input[type=hidden][name=stream-entry]")
    assert region.cssselect("[data-entry-stream-older]"), "no older link"
    assert region.cssselect("a[data-testid=filters-clear]"), "no clear link"
    assert region.cssselect("a[data-filter-option]"), "no filter link"
    assert [link for link in links if "stream-entry" in link] == []
    assert hidden == []


def test_the_link_to_a_target_entry_names_only_the_target() -> None:
    region = _region(**{"stream-side": "a", "stream-q": "Hello", "stream-page": "2"})

    link = region.cssselect("a[data-entry-target-link]")[0]
    assert link.get("href").partition("?")[2] == "stream-entry=0"
    assert link.get("hx-get").partition("?")[2] == "stream-entry=0"
    assert link.get("hx-target") == f"#{REGION_ID}"
    assert link.cssselect(".sr-only")[0].text == "message-0 at 09:00"
