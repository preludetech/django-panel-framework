"""Render tests for the <c-data-table-card /> cotton component."""

from __future__ import annotations

from dataclasses import dataclass
from typing import cast

import lxml.html
import pytest

from django.utils.safestring import mark_safe

from panel_framework.status_badge import StatusBadge
from panel_framework.tables import BadgeColumn, Column
from tests.cotton_helpers import render_cotton

_TEXT_CELL = "cotton/data-table-cells/text.html"


@dataclass
class _Item:
    pk: int
    name: str
    kind: str


@dataclass
class _Row:
    object: _Item
    label: str
    has_row_detail: bool = False
    row_id: str = "region-row-1"
    depth: int = 0
    parent_ids: tuple[str, ...] = ()
    child_row_ids: tuple[str, ...] = ()
    row_template_name: str | None = None
    is_group: bool = False
    is_open: bool = True
    actions_html: str = ""
    reorderable: bool = False
    reorder_key: str = "7"


def _row(has_row_detail: bool = False) -> _Row:
    item = _Item(pk=7, name="Alpha", kind="Letter")
    return _Row(object=item, label="Alpha", has_row_detail=has_row_detail)


def _child_row(
    *,
    depth: int = 0,
    parent_ids: tuple[str, ...] = (),
    child_row_ids: tuple[str, ...] = (),
) -> _Row:
    return _Row(
        object=_Item(pk=7, name="Alpha", kind="Letter"),
        label="Alpha",
        row_id="region-row-3",
        depth=depth,
        parent_ids=parent_ids,
        child_row_ids=child_row_ids,
        is_group=bool(child_row_ids),
    )


def _child_rows_card(row: _Row) -> lxml.html.HtmlElement:
    return _card(
        "<c-data-table-card :row='row' :primary_column='primary' "
        ":has_child_rows='True' />",
        row=row,
        primary=_name_column(),
    )


def _name_column() -> Column:
    return Column(header="Name", template_name=_TEXT_CELL, attr="name")


def _kind_column() -> Column:
    return Column(header="Kind", template_name=_TEXT_CELL, attr="kind")


def _card(source: str, **context: object) -> lxml.html.HtmlElement:
    return lxml.html.fromstring(render_cotton(source, **context))


def test_the_primary_value_leads_and_secondary_values_are_labelled() -> None:
    card = _card(
        "<c-data-table-card :row='row' :primary_column='primary' "
        ":secondary_columns='secondary' />",
        row=_row(),
        primary=_name_column(),
        secondary=[_kind_column()],
    )

    assert card.tag == "li"
    assert card.cssselect("[data-card-primary-line]")[0].text_content().strip() == (
        "Alpha"
    )
    assert [dt.text_content() for dt in card.cssselect("dl dt")] == ["Kind"]
    assert [dd.text_content().strip() for dd in card.cssselect("dl dd")] == ["Letter"]


def test_a_card_leaves_out_the_columns_its_row_has_no_value_for() -> None:
    bare = _row()
    bare.object.kind = ""

    cards = _card(
        "<ul>"
        "<c-data-table-card :row='bare' :primary_column='primary' "
        ":secondary_columns='secondary' />"
        "<c-data-table-card :row='full' :primary_column='primary' "
        ":secondary_columns='secondary' />"
        "</ul>",
        bare=bare,
        full=_row(),
        primary=_name_column(),
        secondary=[
            Column(
                header="Kind",
                template_name=_TEXT_CELL,
                attr="kind",
                has_value=lambda item: bool(cast(_Item, item).kind),
            ),
            BadgeColumn(
                header="State",
                template_name="cotton/data-table-cells/badge.html",
                badge=lambda item: (
                    StatusBadge(tone="success", label="Sent")
                    if cast(_Item, item).kind
                    else None
                ),
            ),
        ],
    )

    bare_card, full_card = cards.cssselect("li")
    assert bare_card.cssselect("dl dt") == []
    assert [dt.text_content() for dt in full_card.cssselect("dl dt")] == [
        "Kind",
        "State",
    ]


def test_a_card_without_secondary_columns_has_no_definition_list() -> None:
    card = _card(
        "<c-data-table-card :row='row' :primary_column='primary' />",
        row=_row(),
        primary=_name_column(),
    )

    assert card.cssselect("dl") == []


def test_a_selectable_card_has_a_labelled_checkbox_for_its_row() -> None:
    card = _card(
        "<c-data-table-card :row='row' :primary_column='primary' :selectable='True' />",
        row=_row(),
        primary=_name_column(),
    )

    (box,) = card.cssselect("input[type=checkbox]")
    assert box.get("name") is None
    assert box.get("data-key") == "7"
    assert box.get("value") == "7"
    assert box.get("aria-label") == "Select Alpha"


def test_an_unselectable_card_has_no_checkbox() -> None:
    card = _card(
        "<c-data-table-card :row='row' :primary_column='primary' />",
        row=_row(),
        primary=_name_column(),
    )

    assert card.cssselect("input[type=checkbox]") == []


def test_a_detail_toggle_names_the_hidden_detail_it_controls() -> None:
    card = _card(
        "<c-data-table-card :row='row' :primary_column='primary' "
        "row_detail_template_name='panel_framework/test_row_detail.html' "
        "detail_id='card-detail-1' />",
        row=_row(has_row_detail=True),
        primary=_name_column(),
    )

    (toggle,) = card.cssselect("button[aria-controls]")
    assert toggle.get("aria-controls") == "card-detail-1"
    assert toggle.get("aria-expanded") == "false"
    assert toggle.get("aria-label") == "More about Alpha"
    (detail,) = card.cssselect("[data-row-detail]")
    assert detail.get("id") == "card-detail-1"
    assert detail.get("hidden") is not None


def test_a_row_without_a_detail_has_an_empty_toggle_slot_and_no_detail() -> None:
    card = _card(
        "<c-data-table-card :row='row' :primary_column='primary' "
        "row_detail_template_name='panel_framework/test_row_detail.html' "
        "detail_id='card-detail-1' />",
        row=_row(has_row_detail=False),
        primary=_name_column(),
    )

    assert card.cssselect("button") == []
    assert card.cssselect("[data-row-detail]") == []


def test_a_table_without_a_row_detail_renders_no_toggle() -> None:
    card = _card(
        "<c-data-table-card :row='row' :primary_column='primary' />",
        row=_row(has_row_detail=True),
        primary=_name_column(),
    )

    assert card.cssselect("button") == []
    assert card.cssselect("[data-row-detail]") == []


def test_a_card_template_replaces_the_primary_and_secondary_rendering() -> None:
    card = _card(
        "<c-data-table-card :row='row' :primary_column='primary' "
        ":secondary_columns='secondary' card_template_name='panel_framework/test_stub_card.html' />",
        row=_row(),
        primary=_name_column(),
        secondary=[_kind_column()],
    )

    assert card.cssselect("[data-card-primary-line]") == []
    assert card.cssselect("dl") == []
    assert card.cssselect(".stub-custom-card")[0].text_content() == (
        "Custom card for Alpha"
    )


def test_a_linked_primary_column_ends_its_line_with_a_decorative_open_icon() -> None:
    column = Column(
        header="Name",
        template_name=_TEXT_CELL,
        attr="name",
        url_name="panel_framework_test:framework",
        url_path_template="stubs/{pk}",
    )
    assert column.is_link

    card = _card(
        "<c-data-table-card :row='row' :primary_column='primary' />",
        row=_row(),
        primary=column,
    )

    (icon,) = card.cssselect("[data-card-primary-line] > span[aria-hidden=true]")
    assert icon.cssselect("svg[data-icon=open_page]")


def test_an_unlinked_primary_column_has_no_open_icon() -> None:
    card = _card(
        "<c-data-table-card :row='row' :primary_column='primary' />",
        row=_row(),
        primary=_name_column(),
    )

    assert card.cssselect("svg[data-icon=open_page]") == []


def test_a_group_card_has_a_chevron_naming_its_children_with_the_card_suffix() -> None:
    card = _child_rows_card(_child_row(child_row_ids=("region-row-4", "region-row-5")))

    (button,) = card.cssselect("button")
    assert button.get("aria-expanded") == "true"
    assert button.get("aria-controls") == "region-row-4-card region-row-5-card"
    assert button.get("aria-label") == "Alpha"
    assert button.get("data-row") == "region-row-3"


def test_a_leaf_card_has_no_chevron() -> None:
    card = _child_rows_card(_child_row())

    assert card.cssselect("button") == []


def test_a_card_id_ends_in_the_card_suffix() -> None:
    card = _child_rows_card(_child_row())

    assert card.get("id") == "region-row-3-card"


def test_a_child_card_lists_its_ancestors_by_row_id() -> None:
    card = _child_rows_card(
        _child_row(depth=2, parent_ids=("region-row-1", "region-row-2"))
    )

    assert card.get("data-parents") == "region-row-1 region-row-2"
    assert card.get("x-show") == "shown"


def test_a_top_level_card_has_no_parents_or_visibility_binding() -> None:
    card = _child_rows_card(_child_row())

    assert card.get("data-parents") is None
    assert card.get("x-show") is None


def test_a_card_without_child_rows_has_no_id() -> None:
    card = _card(
        "<c-data-table-card :row='row' :primary_column='primary' />",
        row=_row(),
        primary=_name_column(),
    )

    assert card.get("id") is None


def test_a_row_template_replaces_the_card_body() -> None:
    row = _child_row()
    row.row_template_name = "panel_framework/test_row_template.html"

    card = _card(
        "<c-data-table-card :row='row' :primary_column='primary' "
        ":card_template_name='card_template' :has_child_rows='True' />",
        row=row,
        primary=_name_column(),
        card_template="panel_framework/test_stub_card.html",
    )

    (template,) = card.cssselect("[data-test-row-template]")
    assert template.get("data-row-id") == "region-row-3"
    assert card.cssselect("[data-card-primary-line]") == []
    assert card.get("id") == "region-row-3-card"


def _footer_controls(row: _Row, **context: object) -> list[list[str]]:
    """The names of the buttons in each footer of `row`'s card."""
    card = _card(
        "<c-data-table-card :row='row' :primary_column='primary' "
        ":action_columns='action_columns' :card_template_name='card_template' "
        ":reorder='reorder' />",
        row=row,
        primary=_name_column(),
        action_columns=[
            Column(header="", template_name="panel_framework/test_sortable_button.html")
        ],
        **context,
    )
    return [
        [
            button.get("aria-label") or button.text_content().strip()
            for button in footer.cssselect("button")
        ]
        for footer in card.cssselect("[data-item-footer]")
    ]


def _row_with_actions(*, reorderable: bool = False) -> _Row:
    row = _row()
    row.actions_html = mark_safe('<button type="button">Act</button>')
    row.reorderable = reorderable
    return row


@pytest.mark.parametrize(
    ("card_template", "controls"),
    [
        ("", ["Edit Alpha", "Act"]),
        ("panel_framework/test_stub_card.html", ["Act"]),
    ],
)
def test_the_footer_holds_the_action_columns_then_the_row_actions(
    card_template: str, controls: list[str]
) -> None:
    footers = _footer_controls(_row_with_actions(), card_template=card_template)

    assert footers == [controls]


def test_a_reorderable_cards_move_controls_follow_its_actions() -> None:
    footers = _footer_controls(
        _row_with_actions(reorderable=True), reorder={"url": "/reorder"}
    )

    assert footers == [["Edit Alpha", "Act", "Move Alpha up", "Move Alpha down"]]


def test_a_card_with_nothing_for_its_footer_has_none() -> None:
    footers = _footer_controls(
        _row(), card_template="panel_framework/test_stub_card.html"
    )

    assert footers == []
