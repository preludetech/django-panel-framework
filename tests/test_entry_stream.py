"""The entry stream: a panel's rows in time order, the newest pages at once."""

from __future__ import annotations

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


def _count(region: lxml.html.HtmlElement) -> list[str]:
    return [p.text for p in region.cssselect("[data-entry-count]")]


def _set_rows(monkeypatch: pytest.MonkeyPatch, rows: list[StubStreamRow]) -> None:
    monkeypatch.setattr(StubStreamPanel, "rows", rows)


def test_the_newest_page_shows_oldest_first() -> None:
    assert _names(_region()) == ["message-5", "message-6", "message-7"]


def test_each_entry_is_an_article_with_an_id_from_its_row_key() -> None:
    ids = [article.get("id") for article in _region().cssselect("ol > li > article")]

    assert ids == [f"{REGION_ID}-entry-{number}" for number in (5, 6, 7)]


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

    with pytest.raises(ImproperlyConfigured, match="row key"):
        _response()


def test_an_entry_is_named_by_the_row_label() -> None:
    [first, *_] = _region().cssselect("article[data-entry]")

    assert first.get("aria-label") == "message-5 at 09:05"


def test_an_entry_toggle_is_named_with_the_entry_label(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_rows(monkeypatch, make_stream_rows(1, more="The rest."))

    [button] = _region().cssselect("button[aria-expanded]")

    assert " ".join(button.text_content().split()) == "Show more message-0 at 09:00"


def test_the_box_is_a_focusable_region_named_by_the_panel_title() -> None:
    [box] = _region().cssselect("[data-entry-stream-box]")

    assert (box.get("role"), box.get("aria-label"), box.get("tabindex")) == (
        "region",
        "Stream",
        "0",
    )


def test_the_list_has_one_item_per_entry() -> None:
    assert len(_region().cssselect("ol > li")) == 3


@pytest.mark.parametrize(
    ("page", "oldest_shown", "shown"),
    [
        ("1", "message-5", 3),
        ("2", "message-2", 6),
        ("99", "message-0", 8),
        ("first", "message-5", 3),
        ("-2", "message-5", 3),
    ],
)
def test_the_page_number_says_how_many_pages_show(
    page: str, oldest_shown: str, shown: int
) -> None:
    names = _names(_region(**{"stream-page": page}))

    assert (names[0], names[-1], len(names)) == (oldest_shown, "message-7", shown)


@pytest.mark.parametrize(
    ("rows", "count"),
    [
        (8, ["Showing the newest 3 of 8 stub messages"]),
        (2, ["2 stub messages"]),
        (1, ["1 stub message"]),
        (0, []),
    ],
)
def test_the_count_says_how_much_of_the_stream_shows(
    monkeypatch: pytest.MonkeyPatch, rows: int, count: list[str]
) -> None:
    _set_rows(monkeypatch, make_stream_rows(rows))

    assert _count(_region()) == count


def test_an_empty_stream_shows_its_empty_message(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_rows(monkeypatch, [])

    region = _region()

    assert "No stub messages yet." in region.text_content()
    assert region.cssselect("[data-entry-stream-box]") == []


def test_a_filter_that_matches_nothing_offers_to_clear_it() -> None:
    region = _region(**{"stream-side": "c"})

    assert "No stub messages match." in region.text_content()
    assert "Clear filters" in region.text_content()


def test_load_older_asks_for_one_more_page_and_keeps_the_filter() -> None:
    [link] = _region(**{"stream-side": "a"}).cssselect("[data-entry-stream-older]")

    assert link.get("href").endswith("?stream-side=a&stream-page=2")
    assert link.get("hx-get").endswith("?stream-side=a&stream-page=2")
    assert link.get("hx-target") == f"#{REGION_ID}"
    assert link.get("hx-swap") == "outerHTML"


def test_there_is_no_load_older_link_when_everything_shows() -> None:
    assert _region(**{"stream-page": "3"}).cssselect("[data-entry-stream-older]") == []


def _filter_templates(region: lxml.html.HtmlElement) -> list[tuple[str, str]]:
    return [
        (template.get("data-entry-stream-filter"), template.get("data-text"))
        for template in region.cssselect("template[data-entry-stream-filter]")
    ]


@pytest.mark.parametrize(
    ("query", "text"),
    [({}, "Side"), ({"stream-side": "a"}, "Side: Side A")],
    ids=["no-value", "a-value"],
)
def test_each_filter_is_listed_with_the_text_its_button_shows(
    query: dict[str, str], text: str
) -> None:
    assert _filter_templates(_region(**query)) == [("side", text)]


def _row(number: int, at: datetime, side: str = "a") -> StubStreamRow:
    return StubStreamRow(number, at, f"message-{number}", side, "x")


def _article_of_side(
    monkeypatch: pytest.MonkeyPatch, side: str
) -> lxml.html.HtmlElement:
    _set_rows(monkeypatch, [_row(1, datetime(2026, 3, 2, 9, 0, tzinfo=UTC), side)])
    [article] = _region().cssselect("article[data-entry]")
    return article


@pytest.mark.parametrize(
    ("side", "placement"), [("a", "start"), ("b", "end"), ("c", "centre")]
)
def test_an_entry_carries_its_placement(
    monkeypatch: pytest.MonkeyPatch, side: str, placement: str
) -> None:
    article = _article_of_side(monkeypatch, side)

    assert article.get("data-placement") == placement


@pytest.mark.parametrize(
    ("side", "background"), [("a", "neutral"), ("b", "own"), ("c", "private")]
)
def test_an_entry_carries_its_background(
    monkeypatch: pytest.MonkeyPatch, side: str, background: str
) -> None:
    article = _article_of_side(monkeypatch, side)

    assert article.get("data-background") == background


def test_an_entry_is_on_the_start_side_by_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delattr(StubStreamPanel, "get_entry_placement")

    [article, *_] = _region().cssselect("article[data-entry]")

    assert article.get("data-placement") == "start"


def test_an_entry_has_a_neutral_background_by_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delattr(StubStreamPanel, "get_entry_background")

    [article, *_] = _region().cssselect("article[data-entry]")

    assert article.get("data-background") == "neutral"


def _day_dividers(region: lxml.html.HtmlElement) -> list[tuple[str, str, str]]:
    """Each divider as its date, its words and the id of the entry it precedes."""
    return [
        (
            divider.get("datetime"),
            divider.text_content().strip(),
            divider.getnext().get("id"),
        )
        for divider in region.cssselect("ol > li > time[data-entry-day]")
    ]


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
        ("2026-03-02", "Mon 2 Mar 2026", f"{REGION_ID}-entry-1"),
        ("2026-03-03", "Tue 3 Mar 2026", f"{REGION_ID}-entry-2"),
    ]


def test_a_day_has_one_divider_before_its_first_entry_shown() -> None:
    assert _day_dividers(_region()) == [
        ("2026-03-02", "Mon 2 Mar 2026", f"{REGION_ID}-entry-5")
    ]


def test_a_region_response_carries_the_panel_header_out_of_band() -> None:
    page = lxml.html.fromstring(f"<div>{_response(htmx=True).content.decode()}</div>")

    [header] = page.cssselect(f"#{REGION_ID}-header")

    assert header.get("hx-swap-oob") == "true"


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

    assert before and after != before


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


def test_the_region_names_the_oldest_entry_showing() -> None:
    assert _region().get("data-oldest-entry") == "2026-03-02T09:05:00+00:00 5 3"


def test_an_empty_stream_names_no_oldest_entry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_rows(monkeypatch, [])

    assert _region().get("data-oldest-entry") == ""


def test_a_new_entry_does_not_push_the_oldest_one_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_rows(monkeypatch, make_stream_rows(9))

    assert _continuing_names(_oldest_header(5)) == _messages(5, 6, 7, 8)


def test_more_than_a_page_of_new_entries_does_not_push_the_oldest_one_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_rows(monkeypatch, make_stream_rows(20))

    assert _continuing_names(_oldest_header(5)) == _messages(*range(5, 20))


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
        "yesterday",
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


def test_load_older_counts_from_what_is_showing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Pages of twenty, and 21 show on page 1: two pages would add only 19.
    monkeypatch.setattr(StubEntryStream, "page_size", 20)
    _set_rows(monkeypatch, make_stream_rows(70))

    region = _fragment(_continuing_response(_oldest_header(50, shown=20)))
    [link] = region.cssselect("[data-entry-stream-older]")
    [older, *_] = region.cssselect("[data-test-entry-name]")

    assert older.text == "message-50"
    assert link.get("hx-get").endswith("?stream-page=2")


def test_load_older_adds_at_least_a_page_after_an_arrival(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(StubEntryStream, "page_size", 20)
    _set_rows(monkeypatch, make_stream_rows(71))

    region = _fragment(_continuing_response(_oldest_header(50, shown=20)))
    [link] = region.cssselect("[data-entry-stream-older]")

    assert len(_names(region)) == 21
    assert link.get("hx-get").endswith("?stream-page=3")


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


@pytest.mark.parametrize(("showing", "read_end"), [(21, 41), (61, 81)])
def test_the_rows_showing_are_read_once(
    monkeypatch: pytest.MonkeyPatch, showing: int, read_end: int
) -> None:
    monkeypatch.setattr(StubEntryStream, "page_size", 20)
    counted = _CountedRows(make_stream_rows(200))

    def rows(panel: StubStreamPanel, request: HttpRequest) -> Sequence[object]:
        return counted

    monkeypatch.setattr(StubStreamPanel, "get_row_sequence", rows)

    names = _continuing_names(_oldest_header(200 - showing, shown=showing))

    assert (len(names), counted.reads) == (showing, [read_end])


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


def test_a_continuing_request_for_the_same_address_leaves_history_alone() -> None:
    response = _continuing_response(
        _oldest_header(5), current_url=f"http://testserver{_stream_url()}"
    )

    assert response["HX-Replace-Url"] == "false"


def test_a_filter_change_adds_a_history_step() -> None:
    response = _response(htmx=True, **{"stream-side": "a"})

    assert response["HX-Push-Url"].endswith("?stream-side=a")


@pytest.mark.parametrize(
    ("side", "message"),
    [("a", "Showing the newest 3 of 4 stub messages"), ("c", "No results")],
)
def test_a_filter_change_announces_the_count(side: str, message: str) -> None:
    fragment = _fragment(_response(htmx=True, **{"stream-side": side}))

    [announcer] = fragment.cssselect('[hx-swap-oob="innerHTML:#scope-announcer"]')

    assert announcer.text_content().strip() == message


def test_a_continuing_request_announces_nothing() -> None:
    content = _continuing_response(_oldest_header(5)).content.decode()

    assert "scope-announcer" not in content


def test_the_status_line_reads_the_noun_from_the_stream() -> None:
    [root] = _page().cssselect("[x-data=entryStream]")

    assert (root.get("data-noun"), root.get("data-noun-singular")) == (
        "stub messages",
        "stub message",
    )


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


@pytest.mark.parametrize("page", ["1", "2"])
@pytest.mark.usefixtures("polled")
def test_an_unchanged_poll_changes_nothing(page: str) -> None:
    query = {"stream-page": page}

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
