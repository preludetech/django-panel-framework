"""Render tests for the data table region's row detail: the toggle column,
the hidden detail rows, the spanning cells and the card toggle."""

from __future__ import annotations

from typing import cast

import lxml.html
import pytest

from django.contrib.sites.models import Site
from django.core.exceptions import ImproperlyConfigured
from django.db.models import Model
from django.template.loader import render_to_string
from django.test import Client, RequestFactory
from django.urls import reverse

from panel_framework.actions import PanelAction
from panel_framework.bulk_actions import BulkAction
from panel_framework.context import PanelContext
from panel_framework.panels import DataTablePanel
from panel_framework.row_keys import RowKey
from panel_framework.tables import ExportColumn
from tests.helpers import make_stub, make_stub_sortable
from tests.stub_models import StubSortable
from tests.stub_panels import (
    RecordingCapabilityConfig,
    StubArchiveBulkAction,
    StubBTablePanel,
    StubBulkAction,
    StubCardDataTable,
    StubChildRowsTablePanel,
    StubClassifyingBulkAction,
    StubCollapsedChildRowsTablePanel,
    StubCompactTablePanel,
    StubDataTablePanel,
    StubDetailDataTable,
    StubDetailSortableDataTable,
    StubDetailTablePanel,
    StubDiscardBulkAction,
    StubExportBulkAction,
    StubForbiddenBulkAction,
    StubLeadingColumnChildRowsTablePanel,
    StubPlainDataTable,
    StubPurgeBulkAction,
    StubRecordedBulkAction,
    StubReorderAction,
    StubSequenceTablePanel,
    StubSortableDataTable,
    StubSortableTablePanel,
    StubTopAlignedTablePanel,
)
from tests.test_tables import _bind_table_panel

pytestmark = pytest.mark.django_db


class _BulkDetailTablePanel(StubDetailTablePanel):
    def get_bulk_actions(self) -> list[BulkAction]:
        return [StubBulkAction()]


def _bulk_panel(actions: list[BulkAction]) -> type[DataTablePanel]:
    class _Panel(StubDetailTablePanel):
        def get_bulk_actions(self) -> list[BulkAction]:
            return actions

    return _Panel


_SEVEN_ACTIONS: list[BulkAction] = [
    StubBulkAction(),
    StubDiscardBulkAction(),
    StubArchiveBulkAction(),
    StubExportBulkAction(),
    StubRecordedBulkAction(),
    StubClassifyingBulkAction(),
    StubPurgeBulkAction(),
]
_FOUR_ACTIONS: list[BulkAction] = [
    StubBulkAction(),
    StubArchiveBulkAction(),
    StubExportBulkAction(),
    StubRecordedBulkAction(),
]


def _bar_labels(elements: list[lxml.html.HtmlElement]) -> list[str]:
    return [element.text_content().strip() for element in elements]


class _CardDetailDataTable(StubCardDataTable):
    row_detail_template_name = StubDetailDataTable.row_detail_template_name


class _CardDetailTablePanel(DataTablePanel):
    title = "Card detail"
    data_table = _CardDetailDataTable
    table_key = "carddetail"


def _render(panel_class: type[DataTablePanel]) -> lxml.html.HtmlElement:
    panel = _bind_table_panel(panel_class)
    html = render_to_string(
        panel.region_template_name, panel.get_context_data(), request=panel.request
    )
    return lxml.html.fromstring(html)


def test_the_header_opens_with_a_details_column(mock_site_context: Site) -> None:
    make_stub(name="row-a", kind="a")

    document = _render(StubDetailTablePanel)

    headers = document.cssselect("thead th")
    assert headers[0].text_content().strip() == "Details"


def test_a_row_with_a_detail_has_a_toggle_naming_its_hidden_detail_row(
    mock_site_context: Site,
) -> None:
    make_stub(name="row-a", kind="a")

    document = _render(StubDetailTablePanel)

    (data_row,) = document.cssselect("tbody tr:not([data-row-detail])")
    button = data_row.cssselect("td:first-child button")[0]
    detail_row = data_row.getnext()
    assert button.get("aria-expanded") == "false"
    assert detail_row.get("data-row-detail") is not None
    assert detail_row.get("hidden") is not None
    assert button.get("aria-controls") == detail_row.get("id")
    assert detail_row.cssselect("[data-test-detail]")[0].text_content() == (
        "Detail for row-a"
    )


def test_detail_rows_have_unique_ids(mock_site_context: Site) -> None:
    make_stub(name="row-a", kind="a")
    make_stub(name="row-b", kind="a")

    document = _render(StubDetailTablePanel)

    ids = [row.get("id") for row in document.cssselect("tr[data-row-detail]")]
    assert len(ids) == 2
    assert len(set(ids)) == 2


def test_a_detail_row_leaves_the_toggle_cell_empty_and_spans_the_rest(
    mock_site_context: Site,
) -> None:
    make_stub(name="row-a", kind="a")

    document = _render(StubDetailTablePanel)

    columns = len(document.cssselect("thead th"))
    toggle_cell, content_cell = document.cssselect("tr[data-row-detail] td")
    assert toggle_cell.text_content().strip() == ""
    assert content_cell.get("colspan") == str(columns - 1)
    assert content_cell.cssselect("[data-test-detail]")


def test_a_detail_row_spans_the_selection_column_too(
    mock_site_context: Site,
) -> None:
    make_stub(name="row-a", kind="a")

    document = _render(_BulkDetailTablePanel)

    columns = len(document.cssselect("thead th"))
    select_cell, toggle_cell, content_cell = document.cssselect(
        "tr[data-row-detail] td"
    )
    assert select_cell.text_content().strip() == ""
    assert toggle_cell.text_content().strip() == ""
    assert content_cell.get("colspan") == str(columns - 2)
    assert columns == 3


def test_the_empty_state_spans_the_columns_plus_the_toggle(
    mock_site_context: Site,
) -> None:
    document = _render(StubDetailTablePanel)

    columns = len(document.cssselect("thead th"))
    (cell,) = document.cssselect("tbody td[colspan]")
    assert cell.get("colspan") == str(columns)


def test_the_empty_state_spans_the_selection_column_too(
    mock_site_context: Site,
) -> None:
    document = _render(_BulkDetailTablePanel)

    columns = len(document.cssselect("thead th"))
    (cell,) = document.cssselect("tbody td[colspan]")
    assert cell.get("colspan") == str(columns)


def test_a_row_the_predicate_rejects_has_an_empty_toggle_cell_and_no_detail_row(
    mock_site_context: Site,
) -> None:
    make_stub(name="row-b", kind="b")

    document = _render(StubDetailTablePanel)

    (data_row,) = document.cssselect("tbody tr")
    assert data_row.cssselect("td:first-child")[0].text_content().strip() == ""
    assert data_row.cssselect("button") == []
    assert document.cssselect("tr[data-row-detail]") == []


def _card_toggles(document: lxml.html.HtmlElement) -> list[lxml.html.HtmlElement]:
    return list(document.cssselect("ul[x-data='rowDetail'] li button[aria-controls]"))


def test_a_card_with_a_detail_has_a_toggle_naming_its_hidden_detail(
    mock_site_context: Site,
) -> None:
    make_stub(name="row-a", kind="a")
    make_stub(name="row-b", kind="b")

    document = _render(StubDetailTablePanel)

    (button,) = _card_toggles(document)
    (detail,) = document.cssselect("ul li div[data-row-detail]")
    assert button.get("aria-expanded") == "false"
    assert button.get("aria-controls") == detail.get("id")
    assert detail.get("hidden") is not None
    assert detail.cssselect("[data-test-detail]")[0].text_content() == (
        "Detail for row-a"
    )
    assert document.cssselect("ul details") == []


def test_card_detail_ids_differ_from_the_table_detail_ids(
    mock_site_context: Site,
) -> None:
    make_stub(name="row-a", kind="a")

    document = _render(StubDetailTablePanel)

    ids = [element.get("id") for element in document.cssselect("[data-row-detail]")]
    assert len(ids) == 2
    assert len(set(ids)) == 2


def test_a_custom_card_template_still_gets_the_toggle(
    mock_site_context: Site,
) -> None:
    make_stub(name="row-a", kind="a")

    document = _render(_CardDetailTablePanel)

    assert document.cssselect("ul .stub-custom-card")
    assert len(_card_toggles(document)) == 1


def test_a_table_without_a_row_detail_renders_no_toggle_or_detail(
    mock_site_context: Site,
) -> None:
    make_stub(name="row-a", kind="a")

    document = _render(StubBTablePanel)

    assert "Details" not in [
        th.text_content().strip() for th in document.cssselect("th")
    ]
    assert document.cssselect("tbody button") == []
    assert document.cssselect("tr[data-row-detail]") == []
    assert document.cssselect("[data-row-detail]") == []
    assert document.cssselect("table[x-data]") == []
    assert document.cssselect("ul[x-data]") == []


class _PlainExportDataTable(StubPlainDataTable):
    """No filters and no sortable columns, with export columns."""

    @staticmethod
    def get_export_columns() -> list[ExportColumn]:
        return [ExportColumn("Name", "name")]


class _PlainExportTablePanel(DataTablePanel):
    title = "Plain export"
    data_table = _PlainExportDataTable
    table_key = "plainexport"


class _PlainNoExportTablePanel(DataTablePanel):
    title = "Plain"
    data_table = StubPlainDataTable
    table_key = "plain"


def test_a_table_with_only_an_export_has_an_export_link_in_the_phone_toolbar(
    mock_site_context: Site,
) -> None:
    make_stub(name="row-a")

    document = _render(_PlainExportTablePanel)

    (link,) = [
        a
        for a in document.cssselect(".md\\:hidden a")
        if a.text_content().strip() == "Export CSV"
    ]
    assert "plainexport-export=csv" in link.get("href")
    assert not document.cssselect("[x-data=sidePanel]")


def test_a_table_without_export_columns_renders_no_export_link(
    mock_site_context: Site,
) -> None:
    make_stub(name="row-a")

    document = _render(_PlainNoExportTablePanel)

    assert "Export CSV" not in document.text_content()


def test_the_bar_promotes_the_first_four_non_destructive_actions_as_buttons(
    mock_site_context: Site,
) -> None:
    document = _render(_bulk_panel(_SEVEN_ACTIONS))

    buttons = document.cssselect("fieldset > button[type='submit']")
    assert _bar_labels(buttons) == ["Mark processed", "Archive", "Export", "Deactivate"]


def test_the_more_menu_lists_the_remaining_then_the_destructive_actions(
    mock_site_context: Site,
) -> None:
    document = _render(_bulk_panel(_SEVEN_ACTIONS))

    (menu,) = document.cssselect("fieldset > span [role='menu']")
    items = menu.cssselect("[role='menuitem']")
    assert _bar_labels([i for i in items if "lg:hidden" not in i.get("class")]) == [
        "Mark processed (classified)",
        "Discard",
        "Purge",
    ]


def test_the_more_menu_holds_the_promoted_actions_first_for_tablet_widths(
    mock_site_context: Site,
) -> None:
    """Between md and lg the promoted buttons are hidden, so the menu repeats
    them first, hidden again from lg up."""
    document = _render(_bulk_panel(_SEVEN_ACTIONS))

    (menu,) = document.cssselect("fieldset > span [role='menu']")
    items = menu.cssselect("[role='menuitem']")
    assert _bar_labels(items[:4]) == [
        "Mark processed",
        "Archive",
        "Export",
        "Deactivate",
    ]
    assert all("lg:hidden" in item.get("class") for item in items[:4])
    for button in document.cssselect("fieldset > button[type='submit']"):
        assert "md:max-lg:hidden" in button.get("class")


def test_the_more_menu_rule_sits_between_the_two_groups(
    mock_site_context: Site,
) -> None:
    document = _render(_bulk_panel(_SEVEN_ACTIONS))

    (menu,) = document.cssselect("fieldset > span [role='menu']")
    roles = [child.get("role") for child in menu]
    assert roles == ["menuitem"] * 5 + ["separator", "menuitem", "menuitem"]


def test_only_destructive_menu_items_read_in_error_text(
    mock_site_context: Site,
) -> None:
    document = _render(_bulk_panel(_SEVEN_ACTIONS))

    items = document.cssselect("fieldset > span [role='menuitem']")
    red = [i.text_content().strip() for i in items if "text-error" in i.get("class")]
    assert red == ["Discard", "Purge"]


def _overflow_inline(document: lxml.html.HtmlElement) -> lxml.html.HtmlElement:
    (inline,) = document.cssselect("fieldset > [data-selection-overflow-inline]")
    return inline


def test_the_overflow_actions_are_also_buttons_shown_only_below_md(
    mock_site_context: Site,
) -> None:
    document = _render(_bulk_panel(_SEVEN_ACTIONS))

    inline = _overflow_inline(document)
    assert "md:hidden" in inline.get("class").split()
    buttons = inline.cssselect("button[type='submit']")
    assert _bar_labels(buttons) == ["Mark processed (classified)", "Discard", "Purge"]
    for button in buttons:
        assert button.get("role") is None
        assert {"panel-btn", "panel-btn-ghost", "panel-btn-sm"} <= set(
            button.get("class").split()
        )
        assert button.get("formaction")
        assert button.get("hx-post") == button.get("formaction")
        assert button.get("hx-target") == "#app-modal-body"


def test_only_destructive_inline_overflow_buttons_read_in_error_text(
    mock_site_context: Site,
) -> None:
    document = _render(_bulk_panel(_SEVEN_ACTIONS))

    buttons = _overflow_inline(document).cssselect("button")
    red = [b for b in buttons if "text-error" in b.get("class").split()]
    assert _bar_labels(red) == ["Discard", "Purge"]


def test_the_more_menu_shows_only_from_md(mock_site_context: Site) -> None:
    document = _render(_bulk_panel(_SEVEN_ACTIONS))

    (menu,) = document.cssselect("fieldset > span [role='menu']")
    (wrapper,) = [
        span for span in document.cssselect("fieldset > span") if menu in span.iter()
    ]
    assert wrapper.get("data-selection-overflow-inline") is None
    assert {"hidden", "md:contents"} <= set(wrapper.get("class").split())


def test_the_bars_actions_stack_one_per_line_below_md(
    mock_site_context: Site,
) -> None:
    document = _render(_bulk_panel(_SEVEN_ACTIONS))

    (actions,) = document.cssselect("fieldset[data-selection-actions]")
    classes = set(actions.get("class").split())
    assert {"max-md:flex-col", "max-md:items-start", "md:flex-wrap"} <= classes


def test_four_non_destructive_actions_render_no_inline_overflow(
    mock_site_context: Site,
) -> None:
    document = _render(_bulk_panel(_FOUR_ACTIONS))

    assert document.cssselect("[data-selection-overflow-inline]") == []
    assert len(document.cssselect("fieldset[data-selection-actions] > button")) == 4


def test_a_bulk_tables_card_list_opens_with_a_select_all_header_row(
    mock_site_context: Site,
) -> None:
    make_stub(name="row-a", kind="a")

    document = _render(_bulk_panel([StubBulkAction()]))

    (row,) = document.cssselect("[data-card-select-all]")
    classes = set(row.get("class").split())
    assert {"border-b", "border-border", "md:hidden"} <= classes
    # Hidden with the toolbar while the selection bar takes its place.
    assert row.get("x-bind:class") == "toolbarClass"
    (checkbox,) = row.cssselect("input[type='checkbox'][data-select-all]")
    assert checkbox.get("aria-label") == "Select all on this page"
    assert row.text_content().strip() == "Select all on this page"
    # It is the list's header: the cards follow it.
    (cards,) = document.cssselect("ul")
    order = list(document.iter())
    assert order.index(row) < order.index(cards)


def test_a_table_without_bulk_actions_has_no_select_all_row(
    mock_site_context: Site,
) -> None:
    make_stub(name="row-a", kind="a")

    document = _render(StubDetailTablePanel)

    assert document.cssselect("[data-card-select-all]") == []


def test_four_non_destructive_actions_get_a_menu_only_between_md_and_lg(
    mock_site_context: Site,
) -> None:
    document = _render(_bulk_panel(_FOUR_ACTIONS))

    (wrapper,) = document.cssselect("fieldset > span.md\\:contents")
    assert "lg:hidden" in wrapper.get("class").split()


def test_a_menu_of_destructive_actions_alone_has_no_rule(
    mock_site_context: Site,
) -> None:
    document = _render(_bulk_panel([*_FOUR_ACTIONS, StubDiscardBulkAction()]))

    items = document.cssselect("fieldset > span [role='menu'] [role='menuitem']")
    assert len([i for i in items if "lg:hidden" not in i.get("class")]) == 1
    assert document.cssselect("fieldset [role='separator']") == []


def test_an_action_the_user_may_not_run_is_in_neither_the_bar_nor_the_menu(
    mock_site_context: Site,
) -> None:
    document = _render(_bulk_panel([*_FOUR_ACTIONS, StubForbiddenBulkAction()]))

    assert (
        "Forbidden bulk action" not in document.cssselect("fieldset")[0].text_content()
    )


def test_no_bar_button_takes_a_filled_variant(mock_site_context: Site) -> None:
    document = _render(_bulk_panel(_SEVEN_ACTIONS))

    for button in document.cssselect("fieldset .panel-btn"):
        classes = button.get("class").split()
        assert not {
            "panel-btn-secondary",
            "panel-btn-error",
            "panel-btn-primary",
        } & set(classes)


def test_a_bulk_table_without_controls_keeps_the_toolbars_row_height(
    mock_site_context: Site,
) -> None:
    """The bar takes the toolbar's row from lg, so a toolbar with nothing in
    it still holds that row's height, or the table would move under it."""
    document = _render(_bulk_panel([StubBulkAction()]))

    (toolbar,) = document.xpath(
        '//*[@*[name()="x-bind:class"]="toolbarClass"][not(@data-card-select-all)]'
    )
    assert "lg:min-h-16.75" in toolbar.get("class").split()


def _positions(document: lxml.html.HtmlElement) -> dict[str, int]:
    order = list(document.iter())
    return {
        name: order.index(found[0])
        for name, selector in {
            "table": "table",
            "footer": "[data-entry-count]",
        }.items()
        if (found := document.cssselect(selector))
    }


def test_a_bulk_table_renders_its_entry_count_after_the_table(
    mock_site_context: Site,
) -> None:
    make_stub(name="row-a", kind="a")

    document = _render(_bulk_panel([StubBulkAction()]))

    (count,) = document.cssselect("[data-entry-count]")
    assert count.text_content().strip()
    assert _positions(document)["footer"] > _positions(document)["table"]


def test_a_table_without_bulk_actions_renders_its_entry_count(
    mock_site_context: Site,
) -> None:
    make_stub(name="row-a", kind="a")

    document = _render(StubBTablePanel)

    assert len(document.cssselect("[data-entry-count]")) == 1


def test_the_bar_sticks_above_the_table_at_every_width(
    mock_site_context: Site,
) -> None:
    """One position at every width: sticky in the toolbar's place, never
    fixed to the bottom of the viewport."""
    make_stub(name="row-a", kind="a")

    document = _render(_bulk_panel([StubBulkAction()]))

    (bar,) = document.cssselect("[data-total-count]")
    classes = bar.get("class").split()
    assert "sticky" in classes
    assert not {"fixed", "bottom-0", "lg:static"} & set(classes)
    assert document.cssselect("[data-selection-bar-space]") == []


def test_a_card_lists_its_secondary_values_in_an_inline_definition_list(
    mock_site_context: Site,
) -> None:
    make_stub(name="row-a", kind="a")

    document = _render(StubDataTablePanel)

    (card,) = document.cssselect("ul li.panel-data-table-card")
    assert [dt.text_content() for dt in card.cssselect("dl > div > dt")] == ["Kind"]
    assert [dd.text_content().strip() for dd in card.cssselect("dl > div > dd")] == [
        "Alpha"
    ]


def test_a_group_row_has_a_chevron_naming_its_child_rows(
    mock_site_context: Site,
) -> None:
    document = _render(StubChildRowsTablePanel)

    group = document.cssselect("tbody tr")[0]
    (button,) = group.cssselect("button")
    child_ids = [
        row.get("id")
        for row in document.cssselect("tbody tr")
        if row.get("data-parents") == group.get("id")
    ]
    assert button.get("aria-expanded") == "true"
    assert button.get("aria-controls") == " ".join(child_ids)
    assert button.get("aria-label") == "group"
    assert button.get("data-row") == group.get("id")


def test_a_leaf_row_has_no_chevron_button(mock_site_context: Site) -> None:
    document = _render(StubChildRowsTablePanel)

    leaf = document.cssselect("tbody tr")[-1]
    assert leaf.cssselect("button") == []


def test_a_child_rows_data_parents_lists_its_ancestors(
    mock_site_context: Site,
) -> None:
    document = _render(StubChildRowsTablePanel)

    rows = document.cssselect("tbody tr")
    group, inner, leaf_one = rows[0], rows[1], rows[2]
    assert group.get("data-parents") is None
    assert inner.get("data-parents") == group.get("id")
    assert leaf_one.get("data-parents") == f"{group.get('id')} {inner.get('id')}"
    assert leaf_one.get("x-show") == "shown"


def test_the_table_and_the_card_list_share_one_child_rows_state(
    mock_site_context: Site,
) -> None:
    document = _render(StubChildRowsTablePanel)

    (scope,) = document.cssselect('[x-data="childRows"]')
    assert scope.get("data-table-layout") is not None
    assert scope.cssselect("table")
    assert scope.cssselect("ul")


def test_a_collapsed_child_rows_table_flags_the_shared_scope(
    mock_site_context: Site,
) -> None:
    document = _render(StubCollapsedChildRowsTablePanel)

    (scope,) = document.cssselect("[data-child-rows-collapsed]")
    assert scope.get("x-data") == "childRows"
    # Without JavaScript every row shows, so the toggle still reads expanded.
    assert document.cssselect("tbody tr button")[0].get("aria-expanded") == "true"


def test_a_child_rows_table_starts_open_unless_it_opts_in(
    mock_site_context: Site,
) -> None:
    document = _render(StubChildRowsTablePanel)

    assert document.cssselect("[data-child-rows-collapsed]") == []
    assert document.cssselect("tbody tr button")[0].get("aria-expanded") == "true"


def test_every_id_in_a_child_rows_region_is_unique(mock_site_context: Site) -> None:
    document = _render(StubChildRowsTablePanel)

    ids = [element.get("id") for element in document.cssselect("[id]")]
    assert len(set(ids)) == len(ids)


def test_every_card_id_ends_in_the_card_suffix(mock_site_context: Site) -> None:
    document = _render(StubChildRowsTablePanel)

    cards = document.cssselect("ul > li")
    assert [card.get("id").endswith("-card") for card in cards] == [True] * 7


def test_a_deeper_child_row_is_indented_further(mock_site_context: Site) -> None:
    document = _render(StubChildRowsTablePanel)

    cells = [row.cssselect("td")[0] for row in document.cssselect("tbody tr")]
    classes = [cell.get("class") or "" for cell in cells]
    assert "ps-" not in classes[0]
    assert "ps-8" in classes[1]
    assert "ps-12" in classes[2]


def test_a_table_without_child_rows_has_no_row_ids_or_child_rows_state(
    mock_site_context: Site,
) -> None:
    make_stub(name="row-a", kind="a")

    document = _render(StubBTablePanel)

    assert document.cssselect("tr[id]") == []
    assert document.cssselect('[x-data="childRows"]') == []
    assert document.cssselect("tbody button") == []


def _note_row(document: lxml.html.HtmlElement) -> lxml.html.HtmlElement:
    (row,) = [
        row for row in document.cssselect("tbody tr") if row.cssselect("td[colspan]")
    ]
    return row


def test_a_row_with_a_row_template_renders_it_once_in_the_table(
    mock_site_context: Site,
) -> None:
    document = _render(StubChildRowsTablePanel)

    (template,) = document.cssselect("tbody [data-test-row-template]")
    assert template.get("data-object") == "note"


def test_the_row_template_receives_the_row_dict(mock_site_context: Site) -> None:
    document = _render(StubChildRowsTablePanel)

    note = _note_row(document)
    (template,) = note.cssselect("[data-test-row-template]")
    assert template.get("data-row-id") == note.get("id")


def test_a_row_template_keeps_the_rows_id_and_data_parents(
    mock_site_context: Site,
) -> None:
    document = _render(StubChildRowsTablePanel)

    note = _note_row(document)
    group = document.cssselect("tbody tr")[0]
    assert note.get("data-parents") == group.get("id")
    assert note.get("x-show") == "shown"


def test_a_row_template_spans_every_column_from_the_primary_one(
    mock_site_context: Site,
) -> None:
    document = _render(StubLeadingColumnChildRowsTablePanel)

    note = _note_row(document)
    cells = note.cssselect("td")
    assert [cell.text_content().strip() for cell in cells[:-1]] == [""]
    assert cells[-1].get("colspan") == "2"


def test_a_leading_cell_of_a_row_template_carries_the_columns_cell_class(
    mock_site_context: Site,
) -> None:
    document = _render(StubLeadingColumnChildRowsTablePanel)

    leading = _note_row(document).cssselect("td")[0]
    assert leading.get("class") == "w-12"


def test_a_row_template_is_indented_by_its_depth(mock_site_context: Site) -> None:
    document = _render(StubChildRowsTablePanel)

    assert "ps-8" in _note_row(document).cssselect("td")[0].get("class")


def test_a_row_template_lines_up_with_the_titles_of_its_sibling_rows(
    mock_site_context: Site,
) -> None:
    """The template sat at the cell's start edge, left of the sibling rows' titles.

    A primary cell puts a chevron-wide slot before its value, so the template
    needs the same slot or it is indented less than its siblings.
    """
    document = _render(StubChildRowsTablePanel)

    (template,) = _note_row(document).cssselect("[data-test-row-template]")
    assert "ps-10" in template.getparent().get("class", "")


def test_a_row_template_row_takes_no_hover_and_has_no_chevron(
    mock_site_context: Site,
) -> None:
    document = _render(StubChildRowsTablePanel)

    note = _note_row(document)
    assert note.get("class") == "hover:bg-transparent"
    assert note.cssselect("button") == []


class _NoteDetailDataTable(StubDetailDataTable):
    """The detail table with every kind "a" row drawn through a row template."""

    @staticmethod
    def get_row_template_name(row: object) -> str | None:
        if cast(str, cast(Model, row).kind) == "a":
            return "panel_framework/test_row_template.html"
        return None


class _BulkNoteDetailTablePanel(DataTablePanel):
    title = "Bulk note detail"
    data_table = _NoteDetailDataTable
    table_key = "bulknotedetail"

    def get_bulk_actions(self) -> list[BulkAction]:
        return [StubBulkAction()]


def _template_row(document: lxml.html.HtmlElement) -> lxml.html.HtmlElement:
    (template,) = document.cssselect("tbody [data-test-row-template]")
    return next(template.iterancestors("tr"))


def _cells_spanned(row: lxml.html.HtmlElement) -> int:
    return sum(int(cell.get("colspan", "1")) for cell in row.cssselect("td"))


def test_a_row_template_keeps_the_selection_and_detail_cells(
    mock_site_context: Site,
) -> None:
    make_stub(name="row-a", kind="a")
    make_stub(name="row-b", kind="b")

    document = _render(_BulkNoteDetailTablePanel)

    columns = len(document.cssselect("thead th"))
    rows = document.cssselect("tbody tr:not([data-row-detail])")
    assert [_cells_spanned(row) for row in rows] == [columns, columns]
    note = _template_row(document)
    select_cell, toggle_cell = note.cssselect("td")[:2]
    assert select_cell.text_content().strip() == ""
    assert toggle_cell.text_content().strip() == ""


def test_a_row_template_row_has_no_checkbox_and_no_detail_row(
    mock_site_context: Site,
) -> None:
    make_stub(name="row-a", kind="a")

    document = _render(_BulkNoteDetailTablePanel)

    assert _template_row(document).cssselect("input[name='keys']") == []
    assert document.cssselect("tr[data-row-detail]") == []
    (card,) = document.cssselect("li.panel-data-table-card")
    assert card.cssselect("input[name='keys']") == []
    assert card.cssselect("[data-row-detail]") == []


def test_a_table_without_row_templates_renders_every_cell(
    mock_site_context: Site,
) -> None:
    make_stub(name="row-a", kind="a")

    document = _render(StubBTablePanel)

    assert document.cssselect("tbody [data-test-row-template]") == []
    assert document.cssselect("tbody td[colspan]") == []


def test_a_compact_table_root_carries_the_compact_class(
    mock_site_context: Site,
) -> None:
    document = _render(StubCompactTablePanel)

    assert "panel-data-table-compact" in document.get("class").split()


def test_a_default_table_root_does_not_carry_the_compact_class(
    mock_site_context: Site,
) -> None:
    document = _render(StubSequenceTablePanel)

    assert "panel-data-table-compact" not in document.get("class").split()


def test_a_top_aligned_table_body_aligns_its_cells_to_the_top(
    mock_site_context: Site,
) -> None:
    document = _render(StubTopAlignedTablePanel)

    assert "align-top" in document.cssselect("tbody")[0].get("class").split()


def test_a_default_table_body_carries_no_alignment_class(
    mock_site_context: Site,
) -> None:
    document = _render(StubSequenceTablePanel)

    assert document.cssselect("tbody")[0].get("class") is None


def _sortable_region(panel_class: type[DataTablePanel]) -> lxml.html.HtmlElement:
    request = RequestFactory().get("/p")
    panel = panel_class(
        PanelContext(
            request=request,
            instance=None,
            base_url="/p",
            name="",
            config=RecordingCapabilityConfig,
            page_url="/p",
        )
    )
    return lxml.html.fromstring(
        render_to_string(
            panel.region_template_name, panel.get_context_data(), request=request
        )
    )


def test_a_reorderable_table_leads_each_row_with_a_handle_where_the_row_moves(
    mock_site_context: Site,
) -> None:
    free = make_stub_sortable("free", 1)
    pinned = make_stub_sortable("pinned", 2, is_pinned=True)

    region = _sortable_region(StubSortableTablePanel)

    rows = region.cssselect("tbody tr")
    assert [row.get("data-sortable-item") for row in rows] == [
        str(free.pk),
        str(pinned.pk),
    ]
    assert [row.get("data-sortable-label") for row in rows] == ["free", "pinned"]
    handles = [row.cssselect("td:first-child [data-sortable-handle]") for row in rows]
    assert [button.get("aria-label") for button in handles[0]] == ["Reorder free"]
    assert handles[1] == []
    assert [len(row.findall("td")) for row in rows] == [2, 2]
    header = region.cssselect("thead th")[0]
    assert header.text_content().strip() == "Reorder"


def test_a_reorderable_table_tells_its_components_where_to_post(
    mock_site_context: Site,
) -> None:
    make_stub_sortable("only", 1)

    region = _sortable_region(StubSortableTablePanel)

    layout = region.cssselect("[data-table-layout]")[0]
    assert layout.get("x-data") == "tableReorder"
    assert layout.get("data-reorder-url") == "/p/__actions/reorder_sortable"
    assert layout.get("data-reorder-row-param") == "sortable"
    assert layout.get("data-reorder-anchor-param") == "anchor"
    assert layout.get("data-reorder-refresh-url") == "/p"
    engine = region.cssselect('[x-data="panelSortable"]')[0]
    assert len(engine.cssselect("[data-sortable-marker]")) == 1


def test_a_reorderable_table_holds_a_hidden_message_for_a_move_not_saved(
    mock_site_context: Site,
) -> None:
    make_stub_sortable("only", 1)

    region = _sortable_region(StubSortableTablePanel)

    # A direct child of the region, so outside any form around the rows.
    [holder] = region.xpath("./*[@data-request-error]")
    assert holder.get("hidden") is not None
    assert holder.get("role") == "alert"
    assert (
        holder.get("data-request-error-message")
        == "The new order was not saved. Try again."
    )


def test_a_reorder_handle_is_described_by_how_to_use_the_keyboard(
    mock_site_context: Site,
) -> None:
    make_stub_sortable("only", 1)

    region = _sortable_region(StubSortableTablePanel)

    handle = region.cssselect("[data-sortable-handle]")[0]
    [help_text] = region.xpath("//*[@id=$id]", id=handle.get("aria-describedby"))
    assert help_text.text_content().startswith("Press Space to pick up")


def test_a_reorderable_table_holds_a_live_region_for_the_steps_of_a_move(
    mock_site_context: Site,
) -> None:
    make_stub_sortable("only", 1)

    region = _sortable_region(StubSortableTablePanel)

    engine = region.cssselect('[x-data="panelSortable"]')[0]
    [status] = engine.cssselect("[data-sortable-status]")
    assert status.get("role") == "status"


def test_the_empty_row_of_a_reorderable_table_spans_the_handle_column(
    mock_site_context: Site,
) -> None:
    region = _sortable_region(StubSortableTablePanel)

    assert region.cssselect("tbody td")[0].get("colspan") == "2"


def _cards(region: lxml.html.HtmlElement) -> list[lxml.html.HtmlElement]:
    return region.cssselect("[data-table-layout] ul > li")


def _arrow_names(card: lxml.html.HtmlElement) -> list[str]:
    return [arrow.get("aria-label") for arrow in card.cssselect("[data-direction]")]


def test_a_reorderable_card_holds_a_handle_only_where_the_row_moves(
    mock_site_context: Site,
) -> None:
    free = make_stub_sortable("free", 1)
    pinned = make_stub_sortable("pinned", 2, is_pinned=True)

    cards = _cards(_sortable_region(StubSortableTablePanel))

    assert [card.get("data-sortable-item") for card in cards] == [
        str(free.pk),
        str(pinned.pk),
    ]
    assert [card.get("data-sortable-label") for card in cards] == ["free", "pinned"]
    assert [len(card.cssselect("[data-sortable-handle]")) for card in cards] == [1, 0]


def test_a_reorderable_card_names_its_arrows_after_the_row(
    mock_site_context: Site,
) -> None:
    make_stub_sortable("free", 1)
    make_stub_sortable("pinned", 2, is_pinned=True)

    cards = _cards(_sortable_region(StubSortableTablePanel))

    assert [_arrow_names(card) for card in cards] == [
        ["Move free up", "Move free down"],
        [],
    ]


def test_the_arrows_that_lead_off_the_list_are_disabled(
    mock_site_context: Site,
) -> None:
    make_stub_sortable("first", 1)
    make_stub_sortable("last", 2)

    region = _sortable_region(StubSortableTablePanel)

    arrows = region.cssselect("[data-direction]")
    assert [arrow.get("disabled") is not None for arrow in arrows] == [
        True,
        False,
        False,
        True,
    ]
    # A move can switch a disabled arrow back on, so each one is wired.
    assert [arrow.get("x-on:click") for arrow in arrows] == ["step"] * 4


class _TemplatedSortableDataTable(StubSortableDataTable):
    card_template_name = "panel_framework/test_stub_card.html"


class _TemplatedSortableTablePanel(StubSortableTablePanel):
    data_table = _TemplatedSortableDataTable


def test_a_card_drawn_by_its_own_template_has_the_arrows(
    mock_site_context: Site,
) -> None:
    make_stub_sortable("only", 1)

    [card] = _cards(_sortable_region(_TemplatedSortableTablePanel))

    assert _arrow_names(card) == ["Move only up", "Move only down"]


def test_the_cards_of_a_reorderable_table_have_an_engine_of_their_own(
    mock_site_context: Site,
) -> None:
    make_stub_sortable("only", 1)

    region = _sortable_region(StubSortableTablePanel)

    [_, engine] = region.cssselect('[x-data="panelSortable"]')
    assert len(engine.cssselect("ul > li[data-sortable-item]")) == 1
    assert len(engine.cssselect("[data-sortable-marker]")) == 1
    assert len(engine.cssselect("[data-sortable-status]")) == 1


def test_a_table_the_request_may_not_reorder_renders_no_reorder_markup(
    mock_site_context: Site,
) -> None:
    make_stub_sortable("only", 1)
    RecordingCapabilityConfig.reset(answer=False)

    region = _sortable_region(StubSortableTablePanel)

    assert region.cssselect("[data-sortable-handle], [data-sortable-item]") == []
    assert region.cssselect("[data-direction]") == []
    assert region.cssselect("[data-reorder-url], [data-sortable-marker]") == []
    assert region.cssselect("[data-request-error]") == []
    assert len(region.cssselect("thead th")) == 1


class _PlainSortableDataTable(StubSortableDataTable):
    reorder_action = None


class _PlainSortableTablePanel(StubSortableTablePanel):
    data_table = _PlainSortableDataTable


def test_a_table_without_a_reorder_action_renders_no_reorder_markup(
    mock_site_context: Site,
) -> None:
    make_stub_sortable("only", 1)

    region = _sortable_region(_PlainSortableTablePanel)

    assert region.cssselect("[data-sortable-handle], [data-sortable-item]") == []
    assert region.cssselect("[data-direction]") == []
    assert region.cssselect("[data-reorder-url], [data-sortable-marker]") == []
    assert region.cssselect("[data-request-error]") == []


class _MisnamedDataTable(StubSortableDataTable):
    reorder_action = "no_such_action"


class _MisnamedTablePanel(StubSortableTablePanel):
    data_table = _MisnamedDataTable


class _DeafTablePanel(StubSortableTablePanel):
    refresh_events = ("somethingElse",)


class _OtherActionTablePanel(StubSortableTablePanel):
    def get_actions(self) -> list[PanelAction]:
        action = PanelAction()
        action.action_name = "reorder_sortable"
        action.renders_in_footer = False
        return [action]


@pytest.mark.parametrize(
    "panel_class", [_MisnamedTablePanel, _DeafTablePanel, _OtherActionTablePanel]
)
@pytest.mark.parametrize("answer", [True, False])
def test_a_misconfigured_reorderable_table_is_refused_for_every_user(
    mock_site_context: Site, panel_class: type[DataTablePanel], answer: bool
) -> None:
    RecordingCapabilityConfig.reset(answer=answer)

    with pytest.raises(ImproperlyConfigured, match="reorder_action"):
        _sortable_region(panel_class)


def test_the_section_list_of_a_reorderable_table_is_wired(
    mock_site_context: Site,
) -> None:
    """A section's list panel takes its refresh events from the section."""
    make_stub_sortable("only", 1)
    url = reverse("panel_framework_test:reorder", kwargs={"path_string": "sortables/"})

    response = Client().get(url, HTTP_HX_REQUEST="true", HTTP_HX_TARGET="x-table")

    region = lxml.html.fromstring(response.content.decode())
    assert region.cssselect("[data-reorder-url]")


class _RowModelReorderAction(StubReorderAction):
    row_model = StubSortable


class _RowModelSortableTablePanel(StubSortableTablePanel):
    def get_actions(self) -> list[PanelAction]:
        return [_RowModelReorderAction()]


def test_rows_of_a_move_over_several_models_are_named_by_their_row_keys(
    mock_site_context: Site,
) -> None:
    only = make_stub_sortable("only", 1)

    region = _sortable_region(_RowModelSortableTablePanel)

    items = region.cssselect("[data-sortable-item]")
    assert [item.get("data-sortable-item") for item in items] == [
        str(RowKey.of(only)),
        str(RowKey.of(only)),
    ]


class _DetailSortableTablePanel(StubSortableTablePanel):
    data_table = StubDetailSortableDataTable


class _BulkDetailSortableTablePanel(_DetailSortableTablePanel):
    def get_bulk_actions(self) -> list[BulkAction]:
        return [StubBulkAction()]


@pytest.mark.parametrize(
    ("panel_class", "row_cells", "detail_cells"),
    [
        (_DetailSortableTablePanel, 3, ["1", "1", "1"]),
        (_BulkDetailSortableTablePanel, 4, ["1", "1", "1", "1"]),
    ],
    ids=["row-detail", "row-detail-and-bulk-actions"],
)
def test_a_detail_row_of_a_reorderable_table_lines_up_under_its_row(
    mock_site_context: Site,
    panel_class: type[DataTablePanel],
    row_cells: int,
    detail_cells: list[str],
) -> None:
    make_stub_sortable("only", 1)

    region = _sortable_region(panel_class)

    [row] = region.cssselect("tbody tr[data-sortable-item]")
    [detail] = region.cssselect("tbody tr[data-row-detail]")
    assert len(row.findall("td")) == row_cells
    assert [cell.get("colspan", "1") for cell in detail.findall("td")] == detail_cells
    assert detail.get("data-sortable-item") is None
    assert detail.findall("td")[0].text_content().strip() == ""


class _NoteSortableDataTable(StubSortableDataTable):
    @staticmethod
    def get_row_template_name(row: object) -> str | None:
        return "panel_framework/test_row_template.html"


class _NoteSortableTablePanel(StubSortableTablePanel):
    data_table = _NoteSortableDataTable


def test_a_row_template_row_of_a_reorderable_table_leads_with_a_handle(
    mock_site_context: Site,
) -> None:
    make_stub_sortable("only", 1)

    region = _sortable_region(_NoteSortableTablePanel)

    [row] = region.cssselect("tbody tr[data-sortable-item]")
    assert len(row.cssselect("td:first-child [data-sortable-handle]")) == 1
    assert [cell.get("colspan", "1") for cell in row.findall("td")] == ["1", "1"]
