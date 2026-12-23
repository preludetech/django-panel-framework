"""The entry stream: a panel's rows in time order, the newest pages at once."""

from __future__ import annotations

from datetime import UTC, datetime

import lxml.html
import pytest

from django.core.exceptions import ImproperlyConfigured
from django.http import HttpResponse, StreamingHttpResponse
from django.utils import timezone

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
