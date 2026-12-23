"""The entry stream: a panel's rows in time order, the newest pages at once."""

from __future__ import annotations

from datetime import UTC, datetime

import lxml.html
import pytest

from django.core.exceptions import ImproperlyConfigured
from django.http import HttpResponse, StreamingHttpResponse

from tests.stub_panels import (
    STREAM_CONFIG,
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
