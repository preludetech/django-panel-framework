"""Free-input filters: a text-contains filter and number and date ranges, with
the chips they show and the controls they render."""

from __future__ import annotations

from datetime import UTC, datetime

import lxml.html
import pytest

from django.contrib.sites.models import Site
from django.http import HttpRequest
from django.template.loader import render_to_string
from django.test import RequestFactory

from panel_framework.context import PanelContext
from panel_framework.filters import (
    ChoiceFilter,
    DateRangeFilter,
    NumberRangeFilter,
    TableFilter,
    TextFilter,
)
from panel_framework.panels import DataTablePanel
from panel_framework.tables import _toolbar_entry
from panel_framework.views import SectionConfigBase
from tests.helpers import make_stub
from tests.stub_panels import StubDataTable

_REQUEST = RequestFactory().get("/")

_TEXT = TextFilter("name", "Name", lookup="name")
_NUMBER = NumberRangeFilter("score", "Score", lookup="sat_score")
_DATE = DateRangeFilter("created", "Created", lookup="created_at__date")


class _FreeInputTable(StubDataTable):
    @staticmethod
    def get_filters() -> list[TableFilter]:
        return [_TEXT, _NUMBER, _DATE]


class _FreeInputPanel(DataTablePanel):
    title = "Free input"
    data_table = _FreeInputTable
    table_key = "stub"


def _rows(filter_: TableFilter, values: list[str]) -> list[str]:
    request = RequestFactory().get("/")
    rows = filter_.apply(request, _FreeInputTable.get_queryset(request), values)
    return sorted(row.name for row in rows)


def _render(data: dict[str, str]) -> lxml.html.HtmlElement:
    panel = _FreeInputPanel(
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


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        (["  ada  "], ["ada"]),
        ([""], []),
        (["   "], []),
        (["bad\x00value"], []),
        (["first", "second"], ["first"]),
        (["", "second"], ["second"]),
    ],
)
def test_text_filter_validate(values: list[str], expected: list[str]) -> None:
    assert _TEXT.validate(values, _REQUEST) == expected


@pytest.mark.django_db
def test_text_filter_matches_rows_containing_the_text_ignoring_case() -> None:
    make_stub(name="Ada Lovelace")
    make_stub(name="Grace Hopper")

    assert _rows(_TEXT, ["ADA"]) == ["Ada Lovelace"]


def test_text_filter_chip_quotes_the_text() -> None:
    assert _TEXT.chip_text(["ada"], []) == 'Name contains "ada"'


@pytest.mark.parametrize(
    ("filter_", "values", "expected"),
    [
        (_NUMBER, ["from:18", "to:30"], ["from:18", "to:30"]),
        (_NUMBER, ["to:30"], ["to:30"]),
        (_NUMBER, ["from:18"], ["from:18"]),
        (_NUMBER, ["to:30", "from:18"], ["from:18", "to:30"]),
        (_NUMBER, ["from:30", "to:18"], []),
        (_NUMBER, ["from:abc"], []),
        (_NUMBER, ["from:NaN"], []),
        (_NUMBER, ["from:Infinity"], []),
        (_NUMBER, ["18"], []),
        (_NUMBER, ["since:18"], []),
        (_NUMBER, ["from:18", "to:abc"], ["from:18"]),
        (_NUMBER, ["from:2.50"], ["from:2.5"]),
        (_NUMBER, ["from:1E+2"], ["from:100"]),
        (_NUMBER, ["from:18", "to:18"], ["from:18", "to:18"]),
        (
            _DATE,
            ["from:2027-01-01", "to:2027-02-01"],
            ["from:2027-01-01", "to:2027-02-01"],
        ),
        (_DATE, ["to:2027-02-01"], ["to:2027-02-01"]),
        (_DATE, ["from:2027-02-01", "to:2027-01-01"], []),
        (_DATE, ["from:2027-02-30"], []),
        (_DATE, ["from:soon"], []),
    ],
)
def test_range_filter_validate(
    filter_: TableFilter, values: list[str], expected: list[str]
) -> None:
    assert filter_.validate(values, _REQUEST) == expected


@pytest.mark.parametrize(
    ("filter_", "values", "expected"),
    [
        (_NUMBER, ["from:18", "to:30"], "Score: 18 to 30"),
        (_NUMBER, ["from:18"], "Score: from 18"),
        (_NUMBER, ["to:30"], "Score: up to 30"),
        (_DATE, ["from:2027-01-01"], "Created: from 2027-01-01"),
    ],
)
def test_range_filter_chip_text(
    filter_: TableFilter, values: list[str], expected: str
) -> None:
    assert filter_.chip_text(values, []) == expected


@pytest.mark.django_db
def test_number_range_keeps_rows_between_both_ends() -> None:
    make_stub(name="low", sat_score=10)
    make_stub(name="mid", sat_score=20)
    make_stub(name="high", sat_score=30)

    assert _rows(_NUMBER, ["from:15", "to:25"]) == ["mid"]


@pytest.mark.django_db
def test_number_range_with_only_an_upper_end_keeps_rows_at_or_below_it() -> None:
    make_stub(name="low", sat_score=10)
    make_stub(name="high", sat_score=30)

    assert _rows(_NUMBER, ["to:10"]) == ["low"]


def test_number_range_drops_an_end_too_large_for_a_float() -> None:
    assert _NUMBER.validate(["from:1e5000", "to:30"], _REQUEST) == ["to:30"]


@pytest.mark.django_db
def test_date_range_keeps_rows_between_both_ends_inclusive() -> None:
    make_stub(name="early", created_at=datetime(2027, 1, 1, 23, 0, tzinfo=UTC))
    make_stub(name="late", created_at=datetime(2027, 3, 1, 1, 0, tzinfo=UTC))

    assert _rows(_DATE, ["from:2027-01-01", "to:2027-01-01"]) == ["early"]


@pytest.mark.parametrize(
    ("filter_", "values", "side", "expected"),
    [
        (_NUMBER, ["from:18"], "from", 18),
        (_NUMBER, ["to:2.5"], "to", 2.5),
        (_NUMBER, ["from:18"], "to", None),
        (_DATE, ["to:2027-01-01"], "to", "2027-01-01"),
    ],
)
def test_range_lookup_bound(
    filter_: NumberRangeFilter | DateRangeFilter,
    values: list[str],
    side: str,
    expected: int | float | str | None,
) -> None:
    bound = filter_.lookup_bound(values, side)

    assert bound == expected
    assert type(bound) is type(expected)


def test_a_lone_to_end_survives_the_round_trip_through_the_url() -> None:
    request = RequestFactory().get("/", {"stub-score": "to:30"})

    query = _FreeInputTable.parse_query(request, "stub")

    assert query.filters["score"] == ["to:30"]


def test_a_range_from_after_its_to_is_dropped_from_the_url_state() -> None:
    request = RequestFactory().get("/", {"stub-score": ["from:30", "to:18"]})

    query = _FreeInputTable.parse_query(request, "stub")

    assert "score" not in query.filters


# Chips and the base rule


@pytest.mark.parametrize(
    ("values", "labels", "expected"),
    [
        (["a"], ["Alpha"], "Kind: Alpha"),
        (["a", "b"], ["Alpha", "Beta"], "Kind: Alpha, Beta"),
        (["1"], ["Kind"], "Kind"),
    ],
)
def test_choice_filter_chip_text(
    values: list[str], labels: list[str], expected: str
) -> None:
    filter_ = ChoiceFilter("kind", "Kind", choices=[("a", "Alpha")])

    assert filter_.chip_text(values, labels) == expected


def test_the_toolbar_entry_chip_text_is_the_filters_chip_text() -> None:
    request = RequestFactory().get("/", {"stub-score": ["from:18", "to:30"]})
    query = _FreeInputTable.parse_query(request, "stub")

    entry = _toolbar_entry(request, query, _NUMBER)

    assert entry["chip_text"] == "Score: 18 to 30"


def test_the_applied_filter_text_lists_a_free_input_chip() -> None:
    request: HttpRequest = RequestFactory().get("/", {"stub-name": "ada"})
    query = _FreeInputTable.parse_query(request, "stub")

    assert _FreeInputTable.applied_filter_text(request, query) == [
        'Name contains "ada"'
    ]


# Rendering


@pytest.mark.django_db
def test_free_input_filters_are_offered_from_add_filter_with_no_value_set(
    mock_site_context: Site,
) -> None:
    document = _render({})

    (add_filter,) = document.xpath(
        "//details[contains(., 'Add filter')][count(.//form) = 3]"
    )
    assert len(add_filter.cssselect("form")) == 3


@pytest.mark.django_db
def test_the_text_filter_renders_a_named_text_input_in_toolbar_and_sheet(
    mock_site_context: Site,
) -> None:
    document = _render({"stub-name": "ada"})

    inputs = document.cssselect("input[type='text'][name='stub-name']")
    assert [field.get("value") for field in inputs] == ["ada", "ada"]


@pytest.mark.django_db
def test_the_range_filter_renders_a_from_and_to_input_in_toolbar_and_sheet(
    mock_site_context: Site,
) -> None:
    document = _render({"stub-score": ["from:18", "to:30"]})

    from_inputs = document.cssselect("input[type='number'][data-range-input='from']")
    to_inputs = document.cssselect("input[type='number'][data-range-input='to']")
    assert [field.get("value") for field in from_inputs] == ["18", "18"]
    assert [field.get("value") for field in to_inputs] == ["30", "30"]


@pytest.mark.django_db
def test_the_date_range_filter_renders_date_inputs(mock_site_context: Site) -> None:
    document = _render({})

    assert len(document.cssselect("input[type='date'][data-range-input]")) == 4


@pytest.mark.django_db
def test_a_range_filters_hidden_inputs_carry_the_prefixed_ends(
    mock_site_context: Site,
) -> None:
    document = _render({"stub-score": ["from:18", "to:30"]})

    hidden = document.cssselect("input[type='hidden'][data-range-value]")
    score_values = [
        field.get("value") for field in hidden if field.get("name") == "stub-score"
    ]
    assert score_values == ["from:18", "to:30", "from:18", "to:30"]


@pytest.mark.django_db
def test_a_free_input_chip_shows_in_the_toolbar(mock_site_context: Site) -> None:
    document = _render({"stub-score": ["from:18", "to:30"]})

    assert "Score: 18 to 30" in document.text_content()


@pytest.mark.django_db
def test_a_free_input_form_carries_the_tables_other_state(
    mock_site_context: Site,
) -> None:
    document = _render({"stub-q": "ada"})

    (form,) = document.xpath(
        "//form[.//input[@name='stub-name']][not(ancestor::dialog)]"
    )
    carried = [
        (field.get("name"), field.get("value"))
        for field in form.cssselect("input[type='hidden']")
    ]
    assert ("stub-q", "ada") in carried
