"""The component reference page: every panel_framework component, every state.

Static example data only, so the page carries no model access and no query
cost of its own. The table, entry stream, lazy-panel, reason-dialog, delete-dialog and
after-fields dialog examples are drawn by the framework's own classes and templates from that static
data. `component_reference` is the one view; `config/urls.py`
includes it only under `if settings.DEBUG:`, and the isolated test URLconf
(`tests/urls.py`) exposes the same view unconditionally so it can be tested
without a real dev server.
"""

from __future__ import annotations

import datetime
from collections.abc import Sequence
from dataclasses import dataclass
from operator import attrgetter
from typing import cast
from urllib.parse import quote

from django import forms
from django.contrib.admin.views.decorators import staff_member_required
from django.core.paginator import Page
from django.http import HttpRequest, HttpResponse, QueryDict
from django.middleware.csrf import get_token
from django.shortcuts import render
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.safestring import SafeString

from panel_framework.action_placement import render_row_actions
from panel_framework.actions import (
    CHOOSE_AGAIN_MESSAGE,
    EditableListAddAction,
    FormPanelAction,
    ModalPanelAction,
    PanelAction,
    PostOnClickAction,
    ReorderRowAction,
    count_phrase,
    field_error_count,
)
from panel_framework.bulk_action_base import BulkAction
from panel_framework.context import PanelContext
from panel_framework.filters import (
    DateRangeFilter,
    NumberRangeFilter,
    TableFilter,
    TextFilter,
)
from panel_framework.forms import ReasonForm, SwatchField
from panel_framework.panels import (
    BulkActionEntry,
    EditableListSummary,
    StreamEntry,
    TabCount,
    editable_list_cap_line,
    editable_list_entry,
    entry_count_text,
    neighbour_index,
    reorder_region_context,
    table_region_context,
)
from panel_framework.tables import Column, DataTable, TableQuery
from panel_framework.tiles import Tile
from panel_framework.views import SectionConfigBase
from panel_framework.widgets import (
    CountedTextarea,
    CountedTextInput,
    GridPosition,
    PanelClearableFileInput,
    PositionPicker,
    SearchChoiceInput,
    SegmentedControl,
    SliderInput,
    Swatch,
    TileMultiplePicker,
    TilePicker,
)

__all__ = [
    "component_reference",
]


class _ExampleFile:
    """Stands in for a stored file: a name and nothing else, so the page
    reads no storage."""

    name = "certificates/2026/first-aid-certificate.pdf"


class _OptionalFieldForm(forms.Form):
    name = forms.CharField(label="Name")
    nickname = forms.CharField(label="Nickname", required=False)


class _OptionalFileForm(forms.Form):
    title = forms.CharField()
    attachment = forms.FileField(required=False, widget=PanelClearableFileInput)


class _RequiredFileForm(forms.Form):
    attachment = forms.FileField(widget=PanelClearableFileInput)


def _file_field_initial() -> dict[str, object]:
    return {"title": "First aid", "attachment": _ExampleFile()}


class _SearchChoiceForm(forms.Form):
    # A plain field with the search widget: the page holds no queryset, so the
    # box has no search URL and shows the field at rest.
    person = forms.Field(widget=SearchChoiceInput, label="Person")


def search_choice_form() -> forms.Form:
    return _SearchChoiceForm(prefix="search-choice")


# The page shows the same form more than once, so each takes its own prefix
# to keep its field ids apart.
def file_field_dialog_form() -> forms.Form:
    return _OptionalFileForm(
        initial=_file_field_initial(),
        prefix="file-field-dialog",
    )


def file_field_error_form() -> forms.Form:
    form = _OptionalFileForm(
        data={},
        initial=_file_field_initial(),
        prefix="file-field-error",
    )
    form.is_valid()
    form.add_error("attachment", CHOOSE_AGAIN_MESSAGE)
    return form


_FILE_FIELD_ERROR_FORM = file_field_error_form()


def file_field_inline_form() -> forms.Form:
    return _RequiredFileForm(auto_id="file-field-inline-%s")


_SWATCHES = (
    Swatch("ink", "Ink", "#1f2937"),
    Swatch("plum", "Plum", "#7e3f8f"),
    Swatch("coral", "Coral", "#f26b5b"),
    Swatch("sand", "Sand", "#ead7b0"),
    Swatch("white", "White", "#ffffff"),
)


class _EditorWidgetsForm(forms.Form):
    """The live form of the editor field widgets, which has no record behind it."""

    title = forms.CharField(
        initial="Open day on Saturday: meet the team and look round with us",
        help_text="Shown in large type at the top.",
        widget=CountedTextInput(limit=60),
    )
    description = forms.CharField(
        initial="Doors open at 09:00.\nParking is free, and lunch is on us.",
        widget=CountedTextarea(limit=200, attrs={"rows": 3}),
    )
    text_size = forms.IntegerField(
        min_value=24,
        max_value=96,
        step_size=4,
        initial=56,
        widget=SliderInput(unit="px"),
    )
    background_colour = SwatchField(
        _SWATCHES, allow_custom=True, required=False, initial="plum"
    )
    text_position = forms.ChoiceField(
        choices=GridPosition.choices,
        initial=GridPosition.BOTTOM_LEFT,
        widget=PositionPicker,
    )
    alignment = forms.ChoiceField(
        choices=[("left", "Left"), ("centre", "Centre"), ("right", "Right")],
        initial="left",
        widget=SegmentedControl,
    )


class _EditorWidgetsStatesForm(forms.Form):
    """States of the editor field widgets that the live form does not show."""

    text_weight = forms.ChoiceField(
        choices=[
            ("200", "Extra light"),
            ("300", "Light"),
            ("400", "Regular"),
            ("500", "Medium"),
            ("600", "Semibold"),
            ("700", "Bold"),
            ("900", "Black"),
        ],
        initial="400",
        widget=SegmentedControl,
    )
    text_shadow = forms.ChoiceField(
        choices=[("", "No shadow"), ("soft", "Soft"), ("strong", "Strong")],
        required=False,
        widget=SegmentedControl,
    )
    badge_position = forms.ChoiceField(
        choices=GridPosition.choices, required=False, widget=PositionPicker
    )
    columns = forms.IntegerField(
        min_value=1, max_value=6, initial=3, widget=SliderInput
    )
    long_title = forms.CharField(
        label="Title",
        initial="Open day on Saturday 14 March: meet the team, look around and stay on",
        widget=CountedTextInput(limit=60),
    )
    short_label = forms.CharField(
        label="Button text", initial="Book now!", widget=CountedTextInput(limit=8)
    )
    white_picked = SwatchField(
        _SWATCHES, label="Background colour", allow_custom=True, initial="white"
    )
    custom_picked = SwatchField(
        _SWATCHES, label="Background colour", allow_custom=True, initial="#2e7391"
    )
    no_custom = SwatchField(_SWATCHES, label="Background colour", initial="sand")
    unoffered = SwatchField(_SWATCHES, label="Background colour", initial="teal")


class _EditorWidgetsRefusedForm(forms.Form):
    """Editor field widgets as a save that refused them draws them."""

    text_position = forms.ChoiceField(
        choices=GridPosition.choices, widget=PositionPicker
    )
    title = forms.CharField(widget=CountedTextInput(limit=60))
    background_colour = SwatchField(_SWATCHES, allow_custom=True)

    def clean_title(self) -> str:
        raise forms.ValidationError("Another banner already uses this title.")


def _editor_widgets_refused_form() -> _EditorWidgetsRefusedForm:
    prefix = "editor-widgets-refused"
    title = "Open day on Saturday 14 March: meet the team, look around and stay on"
    data = {f"{prefix}-title": title, f"{prefix}-background_colour": "teal"}
    form = _EditorWidgetsRefusedForm(data=data, prefix=prefix)
    form.is_valid()
    return form


_EDITOR_WIDGETS_REFUSED_FORM = _editor_widgets_refused_form()


def _example_picture(sky: str, ground: str) -> str:
    """A picture as a data URI, so the page fetches no file."""
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 4 3">'
        f'<path fill="{sky}" d="M0 0h4v3H0z"/>'
        f'<path fill="{ground}" d="M0 3l1.5-2 1 1 .5-.5 1 1.5z"/></svg>'
    )
    return f"data:image/svg+xml,{quote(svg)}"


_TILES = {
    "harbour": (
        "Harbour at dawn",
        Tile(_example_picture("#f2b48c", "#3d5a80"), "1600 x 1200"),
    ),
    "ridge": (
        "Mountain ridge",
        Tile(_example_picture("#8ab6d6", "#334e3f"), "2400 x 1800"),
    ),
    "city": (
        "City at night",
        Tile(_example_picture("#1d2147", "#8a7f5c"), "1080 x 1350"),
    ),
    "pools": ("Tide pools", Tile("", "1600 x 1200")),
}
_TILE_CHOICES = [(key, name) for key, (name, _) in _TILES.items()]


def _example_tile(key: str) -> Tile:
    return _TILES[key][1]


class _TilePickerForm(forms.Form):
    """The tile picker's states, with fixed choices in place of rows."""

    background = forms.ChoiceField(
        label="Background image",
        choices=_TILE_CHOICES,
        initial="ridge",
        required=False,
        widget=TilePicker(get_tile=_example_tile),
    )
    gallery = forms.MultipleChoiceField(
        label="Gallery images",
        choices=_TILE_CHOICES,
        initial=["harbour", "city"],
        required=False,
        help_text="Pick as many as you like.",
        widget=TileMultiplePicker(get_tile=_example_tile),
    )
    cover = forms.ChoiceField(
        label="Cover image",
        choices=_TILE_CHOICES,
        widget=TilePicker(get_tile=_example_tile),
    )
    empty = forms.ChoiceField(label="Background image", choices=[], widget=TilePicker)
    narrow = forms.ChoiceField(
        label="Background image",
        choices=_TILE_CHOICES,
        initial="city",
        widget=TilePicker(get_tile=_example_tile),
    )


def _tile_picker_refused_form() -> _TilePickerForm:
    prefix = "tile-picker-refused"
    form = _TilePickerForm(data={}, prefix=prefix)
    form.is_valid()
    return form


_TILE_PICKER_REFUSED_FORM = _tile_picker_refused_form()


_EDITOR_WIDGETS_EXAMPLE = "editor-widgets"


def _editor_widgets_form(data: QueryDict | None = None) -> _EditorWidgetsForm:
    return _EditorWidgetsForm(data=data, prefix=_EDITOR_WIDGETS_EXAMPLE)


def _editor_widgets_url(request: HttpRequest) -> str:
    return f"{request.path}?example={_EDITOR_WIDGETS_EXAMPLE}"


def _save_editor_widgets(request: HttpRequest) -> HttpResponse:
    """Answer the live form as a save would, storing nothing: 204, or 422 with
    the form and its errors."""
    form = _editor_widgets_form(request.POST)
    if form.is_valid():
        return HttpResponse(status=204)
    return render(
        request,
        "panel_framework/partials/inline_record_form.html",
        {
            "form": form,
            "form_id": f"{_EDITOR_WIDGETS_EXAMPLE}-form",
            "action_url": _editor_widgets_url(request),
            "live": True,
        },
        status=422,
    )


# Two rows for `#attention-list-default`, so the divider between rows is
# visible. Their `href`/`action_href` are fragments on the page itself
# (`#attention-row-target` / `#attention-row-action`), which lets the
# Playwright test assert on the URL after a tap without leaving the page.
EXAMPLE_CONTEXT: dict[str, object] = {
    "attention_rows": [
        {
            "subject": "Thandi Mokoena",
            "user_id": 42,
            "reason": "4 days idle",
            "badge_label": "Stalled",
            "badge_tone": "warning",
            "href": "#attention-row-target",
            "action_label": "Message",
            "action_href": "#attention-row-action",
        },
        {
            "subject": "Sipho Nkosi",
            "user_id": 7,
            "reason": "Last active 6 days ago",
            "badge_label": "",
            "badge_tone": "muted",
            "href": "#attention-row-target",
            "action_label": "Message",
            "action_href": "#attention-row-action",
        },
    ],
    "file_field_dialog_form": file_field_dialog_form(),
    "file_field_error_form": _FILE_FIELD_ERROR_FORM,
    "file_field_error_count": field_error_count(_FILE_FIELD_ERROR_FORM),
    "file_field_inline_form": file_field_inline_form(),
    "search_choice_form": search_choice_form(),
    "optional_field_form": _OptionalFieldForm(prefix="form-field-optional"),
    "polling_options": [
        (
            "poll_seconds",
            "Seconds between polls while the tab is visible. None, the default, "
            "never polls. Set on any Panel, and independent of refresh_events.",
        ),
        (
            "poll_prompt_label",
            "The label of the button a poll shows when the new items cannot be "
            "swapped in place, and of the announcement when they can. "
            'Defaults to "New items".',
        ),
    ],
}


@dataclass(frozen=True)
class ExampleItem:
    """One row of an example table: a name, a status, a longer description
    for the row detail, the rows nested under it, the key that names it in a
    reorderable table and a view count for a column of numbers."""

    name: str
    status: str
    description: str = ""
    kind: str = "item"
    children: tuple[ExampleItem, ...] = ()
    pk: str = ""
    views: int = 0


EXAMPLE_ITEMS: list[ExampleItem] = [
    ExampleItem(
        pk="1",
        views=1204,
        name="Quarterly report",
        status="Published",
        description="Totals for the quarter, with a breakdown by team.",
    ),
    ExampleItem(
        pk="2",
        views=87,
        name="Onboarding checklist",
        status="Draft",
        description="Steps a new member completes in their first week.",
    ),
    ExampleItem(
        pk="3",
        views=9,
        name="Annual review",
        status="Archived",
        description="The year in figures, kept for reference.",
    ),
]

EXAMPLE_NESTED_ITEMS: list[ExampleItem] = [
    ExampleItem(
        name="Handbook",
        status="Published",
        children=(
            ExampleItem(
                name="Getting started",
                status="Published",
                children=(
                    ExampleItem(name="Welcome", status="Published"),
                    ExampleItem(name="First steps", status="Draft"),
                ),
            ),
            ExampleItem(name="Glossary", status="Published"),
            ExampleItem(name="Updated each quarter", status="", kind="note"),
        ),
    ),
    ExampleItem(name="Appendix", status="Draft"),
]


@dataclass(frozen=True)
class ExampleMessage:
    """One row of the example entry stream. `more` is the rest of a text too
    long to show whole."""

    author: str
    time: str
    text: str
    more: str = ""


_STREAM_REGION_ID = "entry-stream-default-region"

#: Oldest first, as a stream shows them.
EXAMPLE_STREAM_ENTRIES: list[StreamEntry] = [
    StreamEntry(
        object=ExampleMessage(
            author="Thandi Mokoena",
            time="09:12",
            text="Has the quarterly report gone out yet?",
        ),
        id=f"{_STREAM_REGION_ID}-entry-1",
        label="Thandi Mokoena at 09:12",
        placement="start",
        background="neutral",
        new_day=datetime.date(2026, 3, 2),
    ),
    StreamEntry(
        object=ExampleMessage(
            author="You",
            time="09:40",
            text="Not yet. It goes out tomorrow, with the totals for each team.",
            more=(
                "The breakdown is still being checked. I will send you the link "
                "as soon as it is published."
            ),
        ),
        id=f"{_STREAM_REGION_ID}-entry-2",
        label="You at 09:40",
        placement="end",
        background="own",
        new_day=None,
        target_changes={"example-entry": "2"},
    ),
    StreamEntry(
        object=ExampleMessage(
            author="Private note",
            time="08:05",
            text="Thandi presents these figures on Friday.",
        ),
        id=f"{_STREAM_REGION_ID}-entry-3",
        label="Private note at 08:05",
        placement="centre",
        background="private",
        new_day=datetime.date(2026, 3, 3),
    ),
    StreamEntry(
        object=ExampleMessage(
            author="Thandi Mokoena",
            time="10:30",
            text="Got it, thank you.",
        ),
        id=f"{_STREAM_REGION_ID}-entry-4",
        label="Thandi Mokoena at 10:30",
        placement="start",
        background="neutral",
        new_day=None,
    ),
]


class _ExampleTable(DataTable):
    """The shared shape of the example tables, over a sequence of
    `ExampleItem` rows, so there is no model behind them."""

    noun = "items"
    noun_singular = "item"
    empty_message = "No items yet."

    @staticmethod
    def get_columns() -> list[Column]:
        return [
            Column(
                header="Name",
                template_name="cotton/data-table-cells/text.html",
                attr="name",
                card="primary",
            ),
            Column(
                header="Status",
                template_name="cotton/data-table-cells/text.html",
                attr="status",
            ),
        ]

    @staticmethod
    def get_row_label(row: object) -> str:
        return cast(ExampleItem, row).name


class RowDetailExampleTable(_ExampleTable):
    row_detail_template_name = "panel_framework/reference/_row_detail.html"


class ChildRowsExampleTable(_ExampleTable):
    has_child_rows = True

    @staticmethod
    def get_child_rows(row: object) -> Sequence[object]:
        return cast(ExampleItem, row).children

    @staticmethod
    def get_row_template_name(row: object) -> str | None:
        if cast(ExampleItem, row).kind == "note":
            return "panel_framework/reference/_note_row.html"
        return None


class _ExampleReorderAction(ReorderRowAction):
    action_name = "reorder_example"
    row_param = "item"


class ReorderExampleTable(_ExampleTable):
    reorder_action = "reorder_example"


class _ExampleRowAction(PanelAction):
    """A row action of the example table, with nowhere to open or post."""

    row_param = "item"

    def get_row_action_url(self, ctx: PanelContext, row: object) -> str:
        return "#"


class _ExampleEditAction(_ExampleRowAction, ModalPanelAction):
    label = "Edit"
    action_name = "edit_example"


class _ExampleDuplicateAction(_ExampleRowAction, PostOnClickAction):
    label = "Duplicate"
    action_name = "duplicate_example"


class _ExampleArchiveAction(_ExampleRowAction, PostOnClickAction):
    label = "Archive"
    action_name = "archive_example"
    show = "menu"

    def is_offered_for_row(self, ctx: PanelContext, row: object) -> bool:
        return cast(ExampleItem, row).status != "Archived"


class _ExampleDeleteAction(_ExampleRowAction, ModalPanelAction):
    label = "Delete"
    action_name = "delete_example"
    destructive = True


class RowActionsExampleTable(_ExampleTable):
    row_actions = (
        "edit_example",
        "duplicate_example",
        "archive_example",
        "delete_example",
    )

    @staticmethod
    def get_columns() -> list[Column]:
        return [
            *_ExampleTable.get_columns(),
            Column(
                header="Views",
                template_name="cotton/data-table-cells/text.html",
                attr="views",
                align="right",
            ),
        ]


class _ExampleHeaderAction(PanelAction):
    """A header action of the example page header, with nowhere to open or post."""

    def get_action_url(self, ctx: PanelContext) -> str:
        return "#"


class _ExampleAddAction(_ExampleHeaderAction, ModalPanelAction):
    label = "Add learner"
    action_name = "add_example"
    variant = "primary"
    renders_in_header = True


class _ExampleExportAction(_ExampleHeaderAction, PostOnClickAction):
    label = "Export"
    action_name = "export_example"
    variant = "secondary"


class _ExampleRefreshAction(_ExampleHeaderAction, PostOnClickAction):
    label = "Refresh figures"
    action_name = "refresh_example"
    show = "menu"


class _ExampleRemoveAction(_ExampleHeaderAction, ModalPanelAction):
    label = "Delete cohort"
    action_name = "remove_example"
    destructive = True


class CompactExampleTable(_ExampleTable):
    compact = True


class EndNoteExampleTable(_ExampleTable):
    @classmethod
    def get_end_note(
        cls, request: HttpRequest, query: TableQuery, page_obj: Page
    ) -> str:
        return "History starts on 1 March 2026."


class FreeInputFiltersExampleTable(_ExampleTable):
    """A table offering the three free-input filters. The rows are static, so
    the search and filters change the toolbar and the URL but not the rows."""

    search_fields = ["name"]
    search_placeholder = "Search by item name"

    @staticmethod
    def get_filters() -> list[TableFilter]:
        return [
            TextFilter("name", "Name", lookup="name"),
            NumberRangeFilter("pages", "Pages", lookup="pages"),
            DateRangeFilter("published", "Published", lookup="published"),
        ]


def _render_table(
    request: HttpRequest,
    table: type[DataTable],
    rows: Sequence[object],
    key: str,
    region_id: str,
    reorder_action: ReorderRowAction | None = None,
    row_actions: Sequence[PanelAction] = (),
    bulk_entries: list[BulkActionEntry] | None = None,
) -> SafeString:
    """The table's region as a host gets it: the framework's own context and
    template, over `rows`. A `reorder_action` draws the handles and arrows of
    a reorderable table with nowhere to post, so no move is saved. `row_actions`
    are the actions the table's `row_actions` names, in that order."""
    query = table.parse_query(request, key)
    context = table.get_context(
        request,
        query,
        rows,
        base_url=request.path,
        page_url=request.path,
        region_id=region_id,
    )
    context.update(
        table_region_context(
            table,
            request=request,
            noun=table.noun,
            entry_count=entry_count_text(
                cast(Page, context["page_obj"]), table.noun_singular, table.noun
            ),
            bulk_entries=bulk_entries or [],
            has_reorder_cell=reorder_action is not None,
        )
    )
    if reorder_action:
        context["reorder"] = reorder_region_context(
            table,
            cast(list[dict[str, object]], context["rows"]),
            reorder_action,
            "",
        )
    if row_actions:
        ctx = _reference_context(request)
        for row in cast(list[dict[str, object]], context["rows"]):
            row["actions_html"] = render_row_actions(
                ctx,
                row_actions,
                row["object"],
                str(row["label"]),
                f"{region_id}:{row['row_key']}",
                f"{region_id}-post-form",
            )
    return render_to_string(
        "panel_framework/panels/data_table_region.html",
        {**context, "request": request},
        request=request,
    )


def _render_free_input_filters_table(request: HttpRequest) -> SafeString:
    return _render_table(
        request,
        FreeInputFiltersExampleTable,
        EXAMPLE_ITEMS,
        "freeinput",
        "data-table-free-input-filters-region",
    )


_TILE_LAYOUT_REGION_ID = "data-table-tile-layout-region"


class TileLayoutExampleTable(_ExampleTable):
    """A table drawn as tiles or rows, over the example pictures. An item's
    `status` holds its picture's size."""

    layouts = ("tiles", "table")
    page_size = 3
    default_sort = "name"
    noun = "images"
    noun_singular = "image"
    empty_message = "No images yet."

    @staticmethod
    def get_columns() -> list[Column]:
        return [
            Column(
                header="Name",
                # The examples have no pages of their own, so the link goes
                # back to this example.
                template_name="panel_framework/reference/_tile_name_link.html",
                url_path_template="#data-table-tile-layout",
                sortable=True,
                sort_field="name",
                card="primary",
            ),
            Column(
                header="Size",
                template_name="cotton/data-table-cells/text.html",
                attr="status",
                sortable=True,
            ),
        ]

    @staticmethod
    def get_tile(row: object) -> Tile:
        return _example_tile(cast(ExampleItem, row).pk)


class _ExampleBulkAction(BulkAction):
    """A button for the selection bar. The page answers its POST with 204, so
    it opens no dialog and changes nothing."""

    label = "Archive"
    action_name = "archive_example"


def _render_tile_layout_table(request: HttpRequest) -> SafeString:
    """The tile layout example, sorted here: its rows are a list, so no
    queryset sorts them."""
    query = TileLayoutExampleTable.parse_query(request, "images")
    rows = [
        ExampleItem(pk=key, name=name, status=tile.meta)
        for key, (name, tile) in _TILES.items()
    ]
    rows.sort(
        key=attrgetter(query.effective_sort.removeprefix("-")),
        reverse=query.effective_sort.startswith("-"),
    )
    entry: BulkActionEntry = {
        "action": _ExampleBulkAction(),
        "url": request.path,
        "separator_before": False,
    }
    return _render_table(
        request,
        TileLayoutExampleTable,
        rows,
        "images",
        _TILE_LAYOUT_REGION_ID,
        bulk_entries=[entry],
    )


def _render_reason_dialog(
    request: HttpRequest, form: ReasonForm, prefix: str
) -> SafeString:
    """The confirm dialog a `ReasonMixin` action shows, around `form`. Its
    own `auto_id` keeps its element ids apart from the other dialogs' on the
    page."""
    form.auto_id = f"{prefix}_%s"
    context: dict[str, object] = {
        "title": "Archive this report",
        "title_id": f"{prefix}_title",
        "action_url": request.path,
        "page_url": request.path,
        "hidden_fields": {},
        "confirm_label": "Archive",
        "confirm_variant": "primary",
        "loading_text": "Archiving",
        "reason_form": form,
        "csrf_token": get_token(request),
    }
    return render_to_string("panel_framework/reference/_reason_dialog.html", context)


def _render_delete_dialog(
    request: HttpRequest, title_id: str, state: dict[str, object]
) -> SafeString:
    """The dialog a `DeleteAction` shows, in the `state` given."""
    context: dict[str, object] = {
        "title": "Delete this report",
        "title_id": title_id,
        "action_url": request.path,
        "hidden_fields": {},
        "confirm_label": "Delete report",
        "confirm_variant": "error",
        "loading_text": "Deleting…",
        "noun": "report",
        "csrf_token": get_token(request),
        **state,
    }
    return render_to_string("panel_framework/modal/delete_confirmation.html", context)


class _AfterFieldsForm(forms.Form):
    topic = forms.CharField(label="Topic")
    note = forms.CharField(label="Note", required=False)


class _AfterFieldsExampleAction(FormPanelAction):
    """A dialog whose Topic field refreshes only the region after the fields,
    which counts the example items whose name contains what was typed."""

    label = "Count"
    action_name = "after-fields"
    form_class = _AfterFieldsForm
    form_title = "Count matching items"
    submit_buttons = [{"label": "Count", "variant": "primary"}]
    refresh_on_change = ("topic",)
    refresh_scope = "after_fields"
    after_fields_template = "panel_framework/reference/_after_fields.html"
    # The dialog sits in the page, which must not move focus as it loads.
    autofocus_first_field = False

    def get_action_url(self, ctx: PanelContext) -> str:
        return ctx.base_url

    def get_after_fields_context(
        self, ctx: PanelContext, form: forms.BaseForm
    ) -> dict[str, object]:
        typed = str(form["topic"].value() or "")
        matches = [item for item in EXAMPLE_ITEMS if typed.lower() in item.name.lower()]
        return {
            "typed": typed,
            "match_count": len(matches),
            "matches": [item.name for item in matches] if typed else [],
            "total": len(EXAMPLE_ITEMS),
        }

    def get_fragment_context(
        self, ctx: PanelContext, form: forms.BaseForm
    ) -> dict[str, object]:
        # The dialog sits in the page, whose shell may hold no #app-modal.
        return {
            **super().get_fragment_context(ctx, form),
            "dialog_body_id": "after-fields-dialog-body",
        }

    def form_valid(self, ctx: PanelContext, form: forms.BaseForm) -> HttpResponse:
        return HttpResponse(status=204)


class _ReferenceConfig(SectionConfigBase):
    """The section the example action's context names; the page is no section."""


def _reference_context(request: HttpRequest) -> PanelContext:
    return PanelContext(
        request=request,
        instance=None,
        base_url=request.path,
        name="",
        config=_ReferenceConfig,
    )


class _ExampleCreateAction(PanelAction):
    """The empty table example's create button. It leads back to the page,
    so pressing it reaches no unknown URL."""

    label = "Add item"
    action_name = "add_item"
    renders_in_header = True
    creates_record = True

    def get_action_url(self, ctx: PanelContext) -> str:
        return ctx.base_url


def _render_empty_table(request: HttpRequest) -> SafeString:
    """A table's "nothing yet" state with its create button. The example
    tables have no panel, so a stand-in holds what the template reads from
    one."""
    panel = {
        "create_action": _ExampleCreateAction(),
        "ctx": _reference_context(request),
    }
    return render_to_string(
        "panel_framework/partials/table_empty.html",
        {
            "panel": panel,
            "noun": _ExampleTable.noun,
            "empty_message": _ExampleTable.empty_message,
        },
    )


def _render_after_fields_dialog(request: HttpRequest) -> SafeString:
    """The dialog a `FormPanelAction` with an after-fields region opens,
    drawn by the action itself and live: changing Topic asks this page for the
    region again."""
    action = _AfterFieldsExampleAction()
    ctx = _reference_context(request)
    return render_to_string(
        action.get_fragment_template_name(),
        {**action.get_context_data(ctx), "csrf_token": get_token(request)},
    )


def _is_after_fields_request(request: HttpRequest) -> bool:
    return request.headers.get("HX-Request") == "true" and (
        request.method == "POST" or "topic" in request.GET
    )


def _editable_list_entries(
    people: Sequence[tuple[str, str]],
    *,
    editable: bool = True,
    image_urls: Sequence[str] = (),
) -> list[dict[str, object]]:
    """Entries built by the panel's own helper, from `(title, detail)` pairs
    numbered from 1. `image_urls`, when given, holds one per pair."""
    entries: list[dict[str, object]] = []
    for index, (title, detail) in enumerate(people):
        neighbour = neighbour_index(index, len(people))
        entries.append(
            editable_list_entry(
                pk=index + 1,
                summary=EditableListSummary(
                    title=title,
                    detail=detail,
                    image_url=image_urls[index] if image_urls else "",
                ),
                edit_url="#" if editable else "",
                remove_url="#" if editable else "",
                focus_after_remove="" if neighbour is None else neighbour + 1,
            )
        )
    return entries


def _render_editable_list(
    *,
    region_id: str,
    layout: str,
    entries: list[dict[str, object]],
    cap_line: str = "",
    reorderable: bool = False,
) -> SafeString:
    """The editable list's panel template over static data, the way the panel
    draws it: no model and no query behind it."""
    context: dict[str, object] = {
        "panel": {"card_flush": layout == "table"},
        "name": region_id,
        "base_url": "#",
        "title": "Emergency contacts",
        "actions": [],
        "region_id": region_id,
        "region_template_name": "",
        "refresh_events": [],
        "layout": layout,
        "noun": "contact",
        "empty_message": "No emergency contacts yet.",
        "entries": entries,
        "show_pictures": any(entry["image_url"] for entry in entries),
        # No URL: the moves are made on the page and saved nowhere.
        "reorder": (
            {"url": "", "row_param": "entry", "anchor_param": "anchor"}
            if reorderable
            else None
        ),
        "add_trigger": (
            None
            if cap_line
            else {
                "label": "Add contact",
                "variant": EditableListAddAction.variant,
                "action_url": "#",
            }
        ),
        "cap_line": cap_line,
        "entry_count": count_phrase(len(entries), "contact", "contacts"),
    }
    return render_to_string("panel_framework/panels/editable_list.html", context)


def _render_entry_stream() -> SafeString:
    """The entry stream panel's region template over static data: one page of
    entries, with no polling and no "Load older", since the page has no panel
    to answer a request."""
    entry_total = len(EXAMPLE_STREAM_ENTRIES)
    context: dict[str, object] = {
        "panel": {"poll_marker": "", "poll_prompt_label": "New items"},
        "region_id": _STREAM_REGION_ID,
        "title": "Example conversation",
        "oldest_entry": "",
        "toolbar": [],
        "entries": EXAMPLE_STREAM_ENTRIES,
        "entry_template_name": "panel_framework/reference/_stream_entry.html",
        "older_changes": None,
        "entry_count": count_phrase(entry_total, "entry", "entries"),
        # What the link to a target entry reads. It leads nowhere here.
        "request": HttpRequest(),
        "page_url": "#",
        "base_url": "#",
    }
    return render_to_string("panel_framework/panels/entry_stream_region.html", context)


class _EditorForm(forms.Form):
    title = forms.CharField(label="Title", initial="Welcome to the course")
    alignment = forms.ChoiceField(
        label="Alignment",
        choices=[("left", "Left"), ("centre", "Centre")],
        initial="left",
    )


def _render_editor_layout() -> SafeString:
    """The editor layout's template over static data, the way a page draws it:
    no panel, record or query behind it."""
    context: dict[str, object] = {
        "name": "editor-layout-example",
        "layout_key": "rail-main-pane",
        "form": _EditorForm(prefix="editor-layout"),
        "form_id": "editor-layout-form",
        "preview_title": "Welcome to the course",
    }
    return render_to_string("panel_framework/reference/_editor_layout.html", context)


def _render_tab_counts() -> SafeString:
    """The tab row over fixed tabs: one with two labelled counts and one with
    a single unlabelled count."""
    tabs = [
        {
            "title": "Items",
            "url": "#",
            "active": True,
            "counts": (TabCount(2, "open"), TabCount(3, "closed")),
        },
        {"title": "Notes", "url": "#", "active": False, "counts": (TabCount(4),)},
        {"title": "Settings", "url": "#", "active": False, "counts": None},
    ]
    return render_to_string(
        "panel_framework/panels/_tab_nav.html",
        {
            "tabs": tabs,
            "title": "Tab counts example",
            "region_id": "tab-counts-region",
            "in_band": False,
        },
    )


def example_context(request: HttpRequest) -> dict[str, object]:
    """Every example's context. The table, entry stream, lazy-panel and dialog
    examples are rendered by the framework's own classes and templates, so the
    page shows what a host gets rather than a copy that can drift."""
    choices = [("duplicate", "Duplicate"), ("out_of_date", "Out of date")]
    reason_dialogs = {
        "required": _render_reason_dialog(
            request, ReasonForm(required=True), "reason_required"
        ),
        "choices": _render_reason_dialog(
            request, ReasonForm(choices=choices), "reason_choices"
        ),
        "choices_required": _render_reason_dialog(
            request,
            ReasonForm(required=True, choices=choices),
            "reason_choices_required",
        ),
    }
    lazy_panel = render_to_string(
        "panel_framework/reference/_lazy_panel.html",
        {
            "region_id": "lazy-panel-as-of-region",
            "is_loaded": True,
            "show_as_of": True,
            "as_of": datetime.datetime(2026, 1, 15, 9, 30, tzinfo=datetime.UTC),
        },
    )
    data_tables = {
        "row_detail": _render_table(
            request,
            RowDetailExampleTable,
            EXAMPLE_ITEMS,
            "detail",
            "data-table-row-detail-region",
        ),
        "child_rows": _render_table(
            request,
            ChildRowsExampleTable,
            EXAMPLE_NESTED_ITEMS,
            "childrows",
            "data-table-child-rows-region",
        ),
        "reorder": _render_table(
            request,
            ReorderExampleTable,
            EXAMPLE_ITEMS,
            "reorder",
            "data-table-reorder-region",
            _ExampleReorderAction(),
        ),
        "row_actions": _render_table(
            request,
            RowActionsExampleTable,
            EXAMPLE_ITEMS,
            "rowactions",
            "data-table-row-actions-region",
            row_actions=(
                _ExampleEditAction(),
                _ExampleDuplicateAction(),
                _ExampleArchiveAction(),
                _ExampleDeleteAction(),
            ),
        ),
        "compact": _render_table(
            request,
            CompactExampleTable,
            EXAMPLE_ITEMS,
            "compact",
            "data-table-compact-region",
        ),
        "end_note": _render_table(
            request,
            EndNoteExampleTable,
            EXAMPLE_ITEMS,
            "endnote",
            "data-table-end-note-region",
        ),
        "free_input_filters": _render_free_input_filters_table(request),
        "tile_layout": _render_tile_layout_table(request),
    }
    contacts = [
        ("Nomsa Dlamini", "Mother, 082 555 0101"),
        ("Pieter van Wyk", "Neighbour, 083 555 0142"),
        ("Aisha Patel", ""),
    ]
    pictures = (
        _example_picture("#f2b48c", "#3d5a80"),
        _example_picture("#8ab6d6", "#334e3f"),
        "",
    )
    editable_lists = {
        "default": _render_editable_list(
            region_id="editable-list-default-region",
            layout="list",
            entries=_editable_list_entries(contacts),
        ),
        "empty": _render_editable_list(
            region_id="editable-list-empty-region", layout="list", entries=[]
        ),
        "cap": _render_editable_list(
            region_id="editable-list-cap-region",
            layout="list",
            entries=_editable_list_entries(contacts),
            cap_line=editable_list_cap_line(3),
        ),
        "table": _render_editable_list(
            region_id="editable-list-table-region",
            layout="table",
            entries=_editable_list_entries(contacts),
        ),
        "pictures": _render_editable_list(
            region_id="editable-list-pictures-region",
            layout="list",
            entries=_editable_list_entries(contacts, image_urls=pictures),
        ),
        "table_pictures": _render_editable_list(
            region_id="editable-list-table-pictures-region",
            layout="table",
            entries=_editable_list_entries(contacts, image_urls=pictures),
        ),
        "reorder": _render_editable_list(
            region_id="editable-list-reorder-region",
            layout="list",
            entries=_editable_list_entries(contacts, image_urls=pictures),
            reorderable=True,
        ),
    }
    return {
        **EXAMPLE_CONTEXT,
        "lazy_content_url": f"{request.path}?example=lazy-content",
        "sample_pdf_url": f"{request.path}?example=sample-pdf",
        "editable_lists": editable_lists,
        "header_actions": [
            _ExampleAddAction(),
            _ExampleExportAction(),
            _ExampleRefreshAction(),
            _ExampleRemoveAction(),
        ],
        "header_ctx": _reference_context(request),
        "editor_layout": _render_editor_layout(),
        "editor_widgets_form": _editor_widgets_form(),
        "editor_widgets_url": _editor_widgets_url(request),
        "editor_widgets_states": _EditorWidgetsStatesForm(
            prefix="editor-widgets-states"
        ),
        "editor_widgets_refused": _EDITOR_WIDGETS_REFUSED_FORM,
        "tile_picker": _TilePickerForm(prefix="tile-picker"),
        "tile_picker_refused": _TILE_PICKER_REFUSED_FORM,
        "entry_stream": _render_entry_stream(),
        "tab_counts": _render_tab_counts(),
        "reason_dialogs": reason_dialogs,
        "delete_dialog": _render_delete_dialog(
            request,
            "delete_refused_title",
            {
                "refusal": "This report was not deleted because it is being exported.",
                "cascade_summary": ["3 attachments", "2 comments"],
            },
        ),
        "blocked_delete_dialog": _render_delete_dialog(
            request,
            "delete_blocked_title",
            {
                "blocked_reason": (
                    "This report can't be deleted because it still has:"
                ),
                "blockers": ["3 schedules", "1 share link"],
            },
        ),
        "after_fields_dialog": _render_after_fields_dialog(request),
        "lazy_panel": lazy_panel,
        "data_tables": data_tables,
        "empty_table": _render_empty_table(request),
        "time_since_example": timezone.now() - datetime.timedelta(hours=3),
    }


# The numbers in the xref table are the byte offsets of the objects above it.
_SAMPLE_PDF = (
    b"%PDF-1.4\n"
    b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
    b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n"
    b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
    b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n"
    b"4 0 obj\n<< /Length 52 >>\nstream\n"
    b"BT /F1 24 Tf 72 740 Td (This is a sample PDF.) Tj ET\n"
    b"endstream\nendobj\n"
    b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n"
    b"xref\n0 6\n"
    b"0000000000 65535 f \n"
    b"0000000009 00000 n \n"
    b"0000000058 00000 n \n"
    b"0000000115 00000 n \n"
    b"0000000241 00000 n \n"
    b"0000000343 00000 n \n"
    b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n413\n%%EOF\n"
)


def _example_response(request: HttpRequest) -> HttpResponse | None:
    """What an example on the page loads, or None for any other request."""
    if request.method != "GET":
        return None
    if request.GET.get("example") == "lazy-content":
        return render(request, "panel_framework/reference/_lazy_region_content.html")
    if request.GET.get("example") == "sample-pdf":
        return HttpResponse(
            _SAMPLE_PDF,
            content_type="application/pdf",
            headers={
                "Content-Disposition": 'inline; filename="sample.pdf"',
                # Django's default, DENY, would stop the page from framing it.
                "X-Frame-Options": "SAMEORIGIN",
            },
        )
    return None


@staff_member_required
def component_reference(
    request: HttpRequest,
    template_name: str = "panel_framework/reference/component_reference.html",
) -> HttpResponse:
    # Ahead of the after-fields example, which claims every other htmx POST.
    if (
        request.method == "POST"
        and request.GET.get("example") == _EDITOR_WIDGETS_EXAMPLE
    ):
        return _save_editor_widgets(request)
    # A bulk form alone posts a selection mode: the tile layout example's.
    if request.method == "POST" and "mode" in request.POST:
        return HttpResponse(status=204)
    # Ahead of the HX-Request answer below, which takes any other htmx GET.
    example = _example_response(request)
    if example is not None:
        return example
    if _is_after_fields_request(request):
        action = _AfterFieldsExampleAction()
        ctx = _reference_context(request)
        if request.method == "POST":
            return action.handle_submit(ctx)
        return action.render_fragment(ctx)
    if request.headers.get("HX-Target") == _TILE_LAYOUT_REGION_ID:
        return HttpResponse(_render_tile_layout_table(request))
    if request.headers.get("HX-Request"):
        # A filter in the free-input example swaps its own region, so the
        # answer is that region and not the whole page.
        return HttpResponse(_render_free_input_filters_table(request))
    return render(request, template_name, example_context(request))
