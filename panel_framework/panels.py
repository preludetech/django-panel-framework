"""Panels: the units a panel-framework page is built from.

A `Panel` subclass is a definition: its class attributes say which model,
fields, children and template it has. An instance of it is a bound panel,
built fresh for one request from a `PanelContext`, and it is what renders.
"""

from __future__ import annotations

import datetime
import hashlib
import math
import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field, replace
from functools import cached_property
from typing import Literal, TypedDict, cast
from urllib.parse import quote, unquote

from django import forms
from django.core.exceptions import ImproperlyConfigured
from django.core.paginator import Page, Paginator
from django.db.models import Model, QuerySet
from django.http import Http404, HttpRequest
from django.utils.timezone import localtime

from panel_framework.action_placement import render_row_actions
from panel_framework.actions import (
    EditableListAddAction,
    EditableListEditAction,
    EditableListRemoveAction,
    EditableListReorderAction,
    EditAction,
    FormPanelAction,
    PanelAction,
    ReorderRowAction,
    count_noun,
    count_phrase,
)
from panel_framework.bulk_actions import BulkAction
from panel_framework.context import PanelContext
from panel_framework.editable_list import EditableListSummary
from panel_framework.field_display import (
    display_for_field,
    display_for_value,
    label_for_field,
    lookup_field,
)
from panel_framework.filters import TableFilter
from panel_framework.row_keys import row_key_of
from panel_framework.tables import DataTable, EntryStream, TableQuery, group_child_rows

__all__ = [
    "OLDEST_ENTRY_HEADER",
    "DataTablePanel",
    "EditableListPanel",
    "EditableListSummary",
    "EditorLayout",
    "EntryBackground",
    "EntryPlacement",
    "EntryStreamPanel",
    "FormPanel",
    "InstanceDetailsPanel",
    "Panel",
    "PanelStack",
    "StreamEntry",
    "TabCount",
    "TabSet",
    "entry_count_text",
    "poll_marker_digest",
    "region_id_for",
]

#: How many permitted, non-destructive bulk actions the selection bar shows
#: as buttons. Every other action goes under More.
PROMOTED_BULK_ACTION_COUNT = 4


@dataclass(frozen=True)
class TabCount:
    """One number shown after a tab label, with the word that says what it
    counts."""

    count: int
    label: str = ""


def poll_marker_digest(parts: Iterable[str]) -> str:
    """A short, stable digest of the strings a poll marker is built from."""
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()[:16]


def region_id_for(panel_url: str) -> str:
    """The DOM id of the region the panel at `panel_url` renders in.

    A link from outside the page can carry it as a fragment to land on that
    panel. A `DataTablePanel` is the exception: its region is named by its
    `table_key`.
    """
    return "panel-" + re.sub(r"[^\w-]+", "-", panel_url).strip("-")


def entry_count_text(page_obj: Page, singular: object, plural: object) -> str:
    """A table footer's count: which entries this page shows when there are
    several pages, else how many there are. Empty for an empty table."""
    count = page_obj.paginator.count
    if count == 0:
        return ""
    if page_obj.paginator.num_pages > 1:
        return (
            f"Showing {page_obj.start_index()}\u2013{page_obj.end_index()} "
            f"of {count} {plural}"
        )
    return count_phrase(count, singular, plural)


class BulkActionEntry(TypedDict):
    action: BulkAction
    url: str
    #: True on the first destructive entry under More when a
    #: non-destructive entry sits above it, so the menu draws its rule once.
    separator_before: bool


def promote_bulk_actions(
    entries: list[BulkActionEntry],
) -> tuple[list[BulkActionEntry], list[BulkActionEntry]]:
    """The bar's buttons and the entries under More, from the permitted
    actions in registration order. Non-destructive actions are promoted
    first; a destructive action never takes a button, so it is always a
    deliberate second step from the menu."""
    non_destructive = [e for e in entries if not e["action"].destructive]
    destructive = [e for e in entries if e["action"].destructive]
    promoted = non_destructive[:PROMOTED_BULK_ACTION_COUNT]
    rest = non_destructive[PROMOTED_BULK_ACTION_COUNT:]
    # A rule only separates two groups; a menu of destructive actions alone
    # starts with its first item, not a rule. The entry is copied so the
    # full list the caller still holds is left as it was.
    if rest and destructive:
        destructive[0] = {**destructive[0], "separator_before": True}
    return promoted, rest + destructive


def table_region_context(
    table: type[DataTable],
    *,
    request: HttpRequest,
    noun: str,
    entry_count: str,
    bulk_entries: list[BulkActionEntry],
    has_reorder_cell: bool = False,
) -> dict[str, object]:
    """What the table region reads beyond `DataTable.get_context`: the
    noun, the footer count, the bulk actions and the column span a
    full-width cell must cover. Shared by a table panel and by any page that
    renders a table region without a panel."""
    promoted, overflow = promote_bulk_actions(bulk_entries)
    columns = table.get_request_columns(request)
    return {
        "noun": noun,
        "entry_count": entry_count,
        "bulk_actions": bulk_entries,
        "promoted_bulk_actions": promoted,
        "overflow_bulk_actions": overflow,
        "reorder": {},
        # Every column a full-width cell must span: the data columns, the
        # toggle column when rows have a detail, the selection column when
        # bulk actions render, the column of drag handles and that of row actions.
        "table_colspan": len(columns)
        + (1 if table.row_detail_template_name else 0)
        + (1 if bulk_entries else 0)
        + (1 if has_reorder_cell else 0)
        + (1 if table.row_actions else 0),
    }


def reorder_region_context(
    table: type[DataTable],
    rows: list[dict[str, object]],
    action: ReorderRowAction,
    url: str,
) -> dict[str, str | None]:
    """What the templates read to make `rows` reorderable: sets `reorder_key`
    and `reorderable` on each row dict and returns the value of the region's
    `reorder`. An empty `url` leaves the moves unsaved."""
    for row in rows:
        record = row["object"]
        row["reorder_key"] = action.get_row_value(record)
        row["reorderable"] = table.is_row_reorderable(record)
    return {
        "url": url,
        "row_param": action.row_param,
        "anchor_param": action.anchor_param,
    }


class Panel:
    """One rectangle of an interface page, rendered through `template_name`.

    Containers (`PanelStack`, `TabSet`, `EditorLayout`) declare `children`; every other panel
    is a leaf. A panel that declares `model` needs an instance to bind to. One
    that leaves it `None` renders with or without an instance.
    """

    title: str = ""
    template_name: str = "panel_framework/panels/panel.html"
    #: The template a targeted htmx refresh of this panel renders, when that
    #: refresh should replace only part of the panel. `None` makes the whole
    #: panel its own region, so a refresh re-renders `template_name`.
    region_template_name: str | None = None
    model: type[Model] | None = None
    children: dict[str, type[Panel]] = {}
    #: The URL segment ("__panels", "__tabs" or "__areas") that addresses a
    #: child; empty for a leaf.
    child_segment: str = ""
    #: The capability this panel asks about, or None to show it whenever the
    #: page itself is reachable.
    capability: str | None = None
    #: Domain events that make this panel re-fetch itself. Empty means the
    #: panel never refreshes itself in place.
    refresh_events: tuple[str, ...] = ()
    #: The card drops its body padding because the body brings its own
    #: edge-to-edge content.
    card_flush: bool = False
    #: Seconds between polls of this panel's region while the tab is visible,
    #: or None to never poll. Independent of `refresh_events`.
    poll_seconds: int | None = None
    #: The label of the button a poll shows when the new items cannot be
    #: swapped in place, and of the announcement when they can.
    poll_prompt_label: str = "New items"

    def __init__(self, ctx: PanelContext) -> None:
        if self.model is not None and ctx.instance is None:
            raise ImproperlyConfigured(
                f"{type(self).__name__} declares a model and needs an instance."
            )
        self.ctx = ctx
        self.request = ctx.request
        self.instance = ctx.instance

    def has_permission(self, request: HttpRequest) -> bool:
        """Whether this request may see this panel at all.

        Evaluated per request, before the panel renders or its URL resolves.
        A panel that returns False is left out of its container, and its own
        URL is a 404. The default allows every request when `capability` is
        None, denies one with no scope object to check, and otherwise asks
        the section config. A consumer narrows a panel further by overriding
        this, keeping the signature so it can still call `super()`.
        """
        if self.capability is None:
            return True
        scope = self.ctx.scope_object()
        if scope is None:
            return False
        return self.ctx.config.has_capability(request, self.capability, scope)

    def is_shown(self) -> bool:
        """Whether this bound panel renders.

        A leaf is shown when `has_permission` allows it. A container also
        needs at least one shown child, so a container whose children are all
        hidden is hidden itself.
        """
        if not self.has_permission(self.request):
            return False
        return not self.children or bool(self.get_children())

    def get_actions(self) -> list[PanelAction]:
        return []

    def get_tab_count(self) -> int | None:
        """A number shown after this panel's tab label when it is a tab, or
        None to show none."""
        return None

    def get_tab_counts(self) -> Sequence[TabCount] | None:
        """The numbers shown after this panel's tab label when it is a tab,
        or None to show none. By default the single unlabelled number from
        `get_tab_count`; override this to show several labelled counts."""
        count = self.get_tab_count()
        return None if count is None else (TabCount(count),)

    @cached_property
    def _shown_children(self) -> list[Panel]:
        bound = []
        for name, child_class in self.children.items():
            base_url = f"{self.ctx.base_url}/{self.child_segment}/{name}"
            # A tab has its own page in the address bar; a panel inside a
            # stack shares the page its tab already named.
            page_url = (
                base_url
                if self.child_segment == TabSet.child_segment
                else self.ctx.page_url
            )
            bound.append(
                child_class(
                    replace(self.ctx, base_url=base_url, name=name, page_url=page_url)
                )
            )
        return [child for child in bound if child.is_shown()]

    def get_children(self) -> list[Panel]:
        """The shown children, bound once per request and in declared order."""
        return self._shown_children

    def child(self, name: str) -> Panel:
        """The shown child called `name`. A missing or hidden child is a 404."""
        for child in self.get_children():
            if child.ctx.name == name:
                return child
        raise Http404(f"Panel '{name}' not found")

    @property
    def poll_page_param(self) -> str:
        """The query parameter that holds the page number of this panel, or
        an empty string for a panel that does not page."""
        return ""

    def get_poll_marker(self) -> str:
        """A string that changes whenever this panel has something new to
        show. A poll sends the marker it last saw, and an unchanged marker
        gets a 204 so nothing on the page changes. The empty default never
        matches, so a panel that does not override it renders on every poll.
        """
        return ""

    def swaps_poll_in_place(self) -> bool:
        """Whether a poll that finds a new marker swaps the region in place
        (True) or shows a prompt for the user to click (False)."""
        return True

    @cached_property
    def poll_marker(self) -> str:
        """`get_poll_marker()`, computed once per request. Empty for a panel
        that does not poll, which then never pays for the marker's queries."""
        return self.get_poll_marker() if self.poll_seconds else ""

    @property
    def region_id(self) -> str:
        """The DOM id a targeted htmx refresh of this panel swaps.

        Derived from the panel's own URL, so it is unique on the page and no
        consumer ever writes one by hand.
        """
        return region_id_for(self.ctx.base_url)

    @cached_property
    def available_actions(self) -> list[PanelAction]:
        """`get_actions()` narrowed to what this request may use. Evaluated
        once per panel instance, since a page header and the panel's own
        context both read it and each check may cost a permission query."""
        return [
            action for action in self.get_actions() if action.is_available(self.ctx)
        ]

    def get_context_data(self) -> dict[str, object]:
        """The context `template_name` renders with.

        Subclasses call `super()` and add keys. Actions the request may not
        use are already filtered out. `panel_header_actions` holds the
        triggers beside the heading (add/create actions, `renders_in_header`);
        `actions` holds the footer's triggers; `row_action_urls` maps each row-scoped action's name to its URL, for
        the cell template that renders its trigger per row.
        """
        available = self.available_actions
        return {
            "panel": self,
            "request": self.request,
            "name": self.ctx.name,
            "base_url": self.ctx.base_url,
            "title": self.title,
            "panel_header_actions": [
                action
                for action in available
                if action.renders_in_footer and action.renders_in_header
            ],
            "actions": [
                action
                for action in available
                if action.renders_in_footer and not action.renders_in_header
            ],
            "row_action_urls": {
                action.action_name: action.get_action_url(self.ctx)
                for action in available
                if not action.renders_in_footer
            },
            "region_id": self.region_id,
            "region_template_name": self.region_template_name,
            "refresh_events": self.refresh_events,
        }


class FormPanel(Panel):
    """A panel that holds one form, laid out the one standard way: the fields
    stacked in a narrow column in the body, the submit in the card footer.

    The form belongs to the panel's inline form action: the first available
    `FormPanelAction` with `renders_in_footer = False`. That action sets
    `inline_form_id` and uses `INLINE_FORM_TEMPLATE`, so the fragment it
    answers a save or a 422 with is the form the panel rendered. A subclass
    template extends `form_panel.html` and fills `panel_form_before` or
    `panel_form_after` to put content around the fields.
    """

    template_name = "panel_framework/panels/form_panel.html"
    #: The footer submit's label and its label while the request runs.
    submit_label: str = "Save"
    submit_loading_text: str = "Saving…"
    #: Save the form as the user edits it, with no Save click. The `liveForm`
    #: component posts the inline action 500 ms after the last keystroke, at
    #: once on a change or Enter, and never during an IME composition. A save
    #: does not swap the form, so focus, caret and text typed after the
    #: request left stay put. The footer shows the save status, and the Save
    #: button renders only inside `<noscript>`.
    live: bool = False

    def get_form_action(self) -> FormPanelAction:
        for action in self.available_actions:
            if isinstance(action, FormPanelAction) and not action.renders_in_footer:
                if not action.inline_form_id:
                    raise ImproperlyConfigured(
                        f"{type(action).__name__} renders inline in "
                        f"{type(self).__name__}, so it must set inline_form_id."
                    )
                return action
        raise ImproperlyConfigured(
            f"{type(self).__name__} has no available inline form action. Hide "
            "the panel from a request that may not use its form."
        )

    def get_submit_label(self) -> str:
        return self.submit_label

    def get_context_data(self) -> dict[str, object]:
        context = super().get_context_data()
        action = self.get_form_action()
        context["inline_form"] = action.get_context_data(self.ctx)
        context["form_id"] = action.inline_form_id
        context["submit_label"] = self.get_submit_label()
        context["submit_loading_text"] = self.submit_loading_text
        context["live"] = self.live
        if self.live:
            self._check_live_form(
                action, cast(forms.BaseForm, context["inline_form"]["form"])
            )
        return context

    def _check_live_form(self, action: FormPanelAction, form: forms.BaseForm) -> None:
        name = type(self).__name__
        if any(isinstance(field.field, forms.FileField) for field in form):
            raise ImproperlyConfigured(
                f"{name} is live, so its form cannot hold a file field: a file "
                "cannot be re-sent on every edit."
            )
        if isinstance(action, EditAction) and action.success_message:
            raise ImproperlyConfigured(
                f"{name} is live, so {type(action).__name__} must not set "
                "success_message: it would toast on every pause in typing."
            )
        clash = set(self.refresh_events) & set(action.success_events)
        if clash:
            raise ImproperlyConfigured(
                f"{name} is live and refreshes on {sorted(clash)}, which its own "
                "action fires: it would replace itself while the user types."
            )


class PanelStack(Panel):
    """Renders its shown children one after another."""

    template_name = "panel_framework/panels/panel_stack.html"
    child_segment = "__panels"

    def get_context_data(self) -> dict[str, object]:
        context = super().get_context_data()
        context["children"] = self.get_children()
        return context


class EditorLayout(Panel):
    """Places up to three children side by side: a rail, the main area and a
    properties pane. Keys of `children` name the area each child fills.

    The areas sit side by side only when the layout itself is wide enough,
    measured with a container query rather than the viewport, because the
    shell's sidebar or an instance view's tabs can leave the layout far
    narrower than the window. Narrower, the areas stack in DOM order (rail,
    main, pane), which is also the tab order.
    """

    template_name = "panel_framework/panels/editor_layout.html"
    child_segment = "__areas"
    AREAS = ("rail", "main", "pane")

    def is_shown(self) -> bool:
        # With no main area there is nothing to edit, so the layout hides
        # rather than showing a rail and a pane around a gap.
        return super().is_shown() and any(
            child.ctx.name == "main" for child in self.get_children()
        )

    def get_context_data(self) -> dict[str, object]:
        context = super().get_context_data()
        shown = {child.ctx.name: child for child in self.get_children()}
        # Areas in DOM order whatever order the dict declared them in.
        areas = [(name, shown[name]) for name in self.AREAS if name in shown]
        context["areas"] = areas
        context["layout_key"] = "-".join(name for name, _ in areas)
        return context


class TabSet(Panel):
    """Renders its shown children as tabs, one visible at a time.

    Each child's `title` is its tab label. The active tab comes from the
    request path, so a tab's own URL renders with that tab showing.
    """

    template_name = "panel_framework/panels/tab_set.html"
    child_segment = "__tabs"

    def get_active_child(self) -> Panel:
        path = self.request.path
        children = self.get_children()
        for child in children:
            base = child.ctx.base_url
            # The trailing slash keeps a tab named "details" from claiming
            # "details2".
            if path == base or path.startswith(base + "/"):
                return child
        return children[0]

    @cached_property
    def tabs(self) -> list[dict[str, object]]:
        """One entry per shown child, in declared order: its name, label,
        URL, whether it is the active tab, and its counts. Cached, since the
        instance page reads it for the header band and the template reads
        it again."""
        active = self.get_active_child()
        return [
            {
                "name": child.ctx.name,
                "title": child.title,
                "url": child.ctx.base_url,
                "active": child is active,
                "counts": child.get_tab_counts(),
            }
            for child in self.get_children()
        ]

    def get_context_data(self) -> dict[str, object]:
        context = super().get_context_data()
        context["tabs"] = self.tabs
        context["active_child"] = self.get_active_child()
        return context


def _check_sequence_table(table: type[DataTable]) -> None:
    """Raise unless `table` is one a sequence of rows can serve: a sequence
    cannot be searched, sorted or exported, and has no model to take its
    noun from. It may declare filters, which its panel applies itself."""
    name = table.__name__
    if table.search_fields:
        raise ImproperlyConfigured(
            f"{name} returns a sequence of rows, so it cannot set `search_fields`."
        )
    if any(column.sortable for column in table.get_columns()):
        raise ImproperlyConfigured(
            f"{name} returns a sequence of rows, so it cannot have a sortable column."
        )
    if table.get_export_columns():
        raise ImproperlyConfigured(
            f"{name} returns a sequence of rows, so it cannot declare export columns."
        )
    if not table.noun or not table.noun_singular:
        raise ImproperlyConfigured(
            f"{name} returns a sequence of rows, so it must set `noun` and `noun_singular`."
        )


class DataTablePanel(Panel):
    """A panel holding one `DataTable`, scoped through `get_queryset`."""

    template_name = "panel_framework/panels/data_table.html"
    region_template_name = "panel_framework/panels/data_table_region.html"
    data_table: type[DataTable]
    #: This table's namespace for its own query parameters (`<table_key>-page`,
    #: and so on), and the source of its region id. Every concrete subclass
    #: must set one; two DataTablePanels sharing a container must set
    #: different ones.
    table_key: str
    #: Content above the toolbar that belongs to the rows, such as their
    #: totals. It renders with the panel's context, and every response that
    #: replaces the table replaces it too. The card is flush, so the template
    #: pads itself.
    header_template_name: str | None = None
    card_flush = True

    @property
    def region_id(self) -> str:
        return f"{self.table_key}-table"

    def __init_subclass__(cls, **kwargs: object) -> None:
        super().__init_subclass__(**kwargs)
        overrides_sequence = cls.get_row_sequence is not DataTablePanel.get_row_sequence
        if overrides_sequence and hasattr(cls, "data_table"):
            _check_sequence_table(cls.data_table)

    @cached_property
    def create_action(self) -> PanelAction | None:
        """The one action that adds a row to this table, for the empty state to
        offer. None when there are several, since the table cannot tell which
        one the reader wants. One with a disabled reason does not count: its own
        trigger already shows the reason."""
        creating = [
            action
            for action in self.available_actions
            if action.creates_record
            and action.renders_in_footer
            and not action.get_disabled_reason(self.ctx)
        ]
        return creating[0] if len(creating) == 1 else None

    def get_queryset(self, request: HttpRequest) -> QuerySet:
        """The rows this panel may show.

        This is the one place a table panel is scoped. Narrow it in a
        subclass with `super().get_queryset(request).filter(...)`, so the
        table's own scoping always applies underneath.
        """
        return self.data_table.get_queryset(request)

    def get_row_sequence(self, request: HttpRequest) -> Sequence[object] | None:
        """Rows that are computed rather than stored, or None for a table
        over `get_queryset`. A sequence pages, has an empty state and may
        declare filters, and nothing else: no search, sorting, export or
        bulk actions, and the table must set `noun` and `noun_singular`. The
        table is checked when a panel overriding this is defined.

        A filter's `apply` is never called for a sequence, which has no
        queryset to narrow: the override reads the validated selection from
        `self.table_query.filters` and returns only the rows it keeps."""
        return None

    def get_table_filters(self) -> list[TableFilter]:
        """This panel's filters, in toolbar order. A panel whose filters depend
        on its `instance` overrides this. It is called once in a request."""
        return self.data_table.get_request_filters(self.request)

    @cached_property
    def _table_filters(self) -> list[TableFilter]:
        return self.get_table_filters()

    @cached_property
    def _filters_argument(self) -> dict[str, list[TableFilter]]:
        """The `filters` keyword for the table's methods, given only by a panel
        with filters of its own. For any other panel the table asks itself, so
        a table that overrides those methods without the keyword still works."""
        if type(self).get_table_filters is DataTablePanel.get_table_filters:
            return {}
        return {"filters": self._table_filters}

    @cached_property
    def table_query(self) -> TableQuery:
        """This table's own state from the request: page, search, sort and
        each filter's validated values."""
        return self.data_table.parse_query(
            self.request, self.table_key, **self._filters_argument
        )

    @cached_property
    def open_groups(self) -> frozenset[str] | None:
        """The digests of the groups a `child_rows_on_open` table renders the
        rows of, or None for every group."""
        header = self.request.headers.get("X-Panel-Open-Groups")
        # Sent, even empty, it is what the reader has open now, so a group
        # they closed on a page showing every row stays closed.
        if header is not None:
            return frozenset(filter(None, header.split(",")))
        if self.request.GET.get(f"{self.table_key}-all") == "1":
            return None
        return frozenset()

    @property
    def poll_page_param(self) -> str:
        return f"{self.table_key}-page"

    @cached_property
    def _narrowed(self) -> tuple[TableQuery, QuerySet | Sequence[object], bool]:
        """This request's query and the rows it shows, computed once: the
        render and the poll marker both read it. The flag is True for a
        sequence-backed table."""
        sequence = self.get_row_sequence(self.request)
        if sequence is None:
            query, rows = self.narrow(self.request)
            return query, rows, False
        return self.table_query, sequence, True

    @cached_property
    def _page_obj(self) -> Page:
        """The page this request renders, fetched once."""
        query, rows, _ = self._narrowed
        return self.data_table.get_rows(self.request, rows, query)

    @cached_property
    def _first_page(self) -> Page:
        """The first page under the current search, sort and filters. It is
        `_page_obj` when the request asks for the first page, so a polling
        render fetches its rows once."""
        query, rows, _ = self._narrowed
        if self._page_obj.number == 1:
            return self._page_obj
        return self.data_table.get_rows(self.request, rows, replace(query, page="1"))

    def get_poll_row_marker(self, row: object) -> str:
        """A value that changes when a row on the first page changes in
        place, for example a status. A row's key says only that the row is
        there, so a change to one of its fields moves the poll marker only
        through this value. Empty by default: the marker then follows the
        row keys and the count alone."""
        return ""

    def get_poll_marker(self) -> str:
        """A hash of the first page's row keys under the current search,
        sort and filters, each followed by its `get_poll_row_marker()` when
        that is not empty, plus the number of rows."""
        page = self._first_page
        parts = []
        for row in page.object_list:
            key = row_key_of(row)
            marker = self.get_poll_row_marker(row)
            parts.append(f"{key}:{marker}" if marker else key)
        return poll_marker_digest([*parts, str(page.paginator.count)])

    def swaps_poll_in_place(self) -> bool:
        """True on the first page with no search and no filter set."""
        query = self.table_query
        return (
            query.page in ("", "1")
            and not query.search
            and not any(query.filters.values())
        )

    def get_export_scope_slug(self, request: HttpRequest) -> str:
        """A URL-safe fragment naming this panel's scope in its export
        filename, e.g. an organisation or cohort slug. Empty by default; a
        panel scoped to one instance overrides it."""
        return ""

    def get_bulk_actions(self) -> list[BulkAction]:
        """Bulk actions this table offers, in button order. Empty by
        default; ListViewPanel overrides this to return its ListViewConfig's
        own bulk actions instead."""
        return []

    def noun(self, request: HttpRequest) -> str:
        """What this table calls its rows, plural and lower case."""
        return self.data_table.noun or str(
            self.get_queryset(request).model._meta.verbose_name_plural
        )

    def noun_singular(self, request: HttpRequest) -> str:
        return self.data_table.noun_singular or str(
            self.get_queryset(request).model._meta.verbose_name
        )

    def entry_count(self, request: HttpRequest, page_obj: Page) -> str:
        """The footer's count: which rows this page shows when there are
        several pages, else how many there are. Empty for an empty table."""
        return entry_count_text(
            page_obj, self.noun_singular(request), self.noun(request)
        )

    def get_export_queryset(self, request: HttpRequest) -> QuerySet:
        """The rows the CSV export narrows with the same search, filters
        and sort as the screen. Defaults to the screen's own rows; a panel
        overrides it to add a `select_related` the screen does not need."""
        return self.get_queryset(request)

    def before_export(self, request: HttpRequest, rows: QuerySet) -> QuerySet:
        """Runs once after narrowing and before the streaming response is
        built, while the request's site is still the ambient scope, so a
        panel can record the export. Returns the rows to stream."""
        return rows

    def narrow(
        self, request: HttpRequest, queryset: QuerySet | None = None
    ) -> tuple[TableQuery, QuerySet]:
        """This table's own query, and its scoped rows searched and sorted
        from it. The one place a table's request parameters are parsed and
        applied, so a render and an export narrow identically. `queryset`
        replaces the panel's own rows as the starting point (the export
        passes `get_export_queryset`)."""
        rows = self.get_queryset(request) if queryset is None else queryset
        query = (
            self.table_query
            if request is self.request
            else self.data_table.parse_query(
                request, self.table_key, **self._filters_argument
            )
        )
        return query, self.data_table.filter_queryset(
            request, rows, query, **self._filters_argument
        )

    def table_refresh_events(self) -> tuple[str, ...]:
        """The domain events that refresh this panel's table."""
        return self.refresh_events

    def _reorder_action(self) -> ReorderRowAction | None:
        """The action `reorder_action` names, checked against the table and the
        panel, or None on a table that is not reorderable."""
        name = self.data_table.reorder_action
        if not name:
            return None
        action = next(
            (action for action in self.get_actions() if action.action_name == name),
            None,
        )
        if not isinstance(action, ReorderRowAction):
            raise ImproperlyConfigured(
                f"{self.data_table.__name__} sets `reorder_action` to {name!r}, "
                f"which names no ReorderRowAction of {type(self).__name__}."
            )
        if not set(action.success_events) & set(self.table_refresh_events()):
            raise ImproperlyConfigured(
                f"{self.data_table.__name__} sets `reorder_action` to {name!r}, "
                "whose success_events include none of the events that refresh "
                "the table, so it would never show the saved order."
            )
        return action

    def _row_actions(self) -> list[PanelAction]:
        """The actions `row_actions` names, in the table's order, each checked
        as one a row can draw."""
        names = self.data_table.row_actions
        if not names:
            return []
        by_name = {action.action_name: action for action in self.get_actions()}
        actions: list[PanelAction] = []
        for name in names:
            action = by_name.get(name)
            problem = ""
            if action is None:
                problem = "which names no action"
            elif isinstance(action, ReorderRowAction):
                problem = "which is a ReorderRowAction, named by `reorder_action`"
            elif action.row_param is None:
                problem = "which sets no row_param"
            if action is None or problem:
                raise ImproperlyConfigured(
                    f"{self.data_table.__name__} lists {name!r} in `row_actions`, "
                    f"{problem} of {type(self).__name__}."
                )
            actions.append(action)
        return actions

    def _set_row_actions_html(self, rows: list[dict[str, object]]) -> None:
        """Sets `actions_html` on each record's row dict to the buttons and menu
        the row draws."""
        configured = self._row_actions()
        if not configured:
            return
        # Matched by name: `get_actions()` may build new objects on each call.
        available = {action.action_name: action for action in self.available_actions}
        actions = [
            available[action.action_name]
            for action in configured
            if action.action_name in available
        ]
        for row in rows:
            if row["row_template_name"]:
                continue
            row["actions_html"] = render_row_actions(
                self.ctx,
                actions,
                row["object"],
                str(row["label"]),
                f"{self.region_id}:{row['row_key']}",
                f"{self.region_id}-post-form",
            )

    def get_group_context(self, digest: str) -> dict[str, object] | None:
        """The context for the rows under one group on this request's page,
        or None when the page has no group with that key digest."""
        rows = group_child_rows(
            self.data_table,
            self._page_obj,
            digest,
            self.region_id,
            open_groups=self.open_groups,
        )
        if rows is None:
            return None
        context = self.get_context_data()
        self._set_row_actions_html(rows)
        return {**context, "rows": rows}

    def get_context_data(self) -> dict[str, object]:
        context = super().get_context_data()
        query, rows, is_sequence = self._narrowed
        context.update(
            self.data_table.get_context(
                self.request,
                query,
                rows,
                base_url=self.ctx.base_url,
                page_url=self.ctx.page_url,
                region_id=self.region_id,
                page_obj=self._page_obj,
                open_groups=self.open_groups,
                **self._filters_argument,
            )
        )
        # Checked before the permission filter, so a misconfigured table
        # fails for every user rather than only for those allowed an action.
        bulk_actions = self.get_bulk_actions()
        if bulk_actions and self.data_table.has_child_rows:
            raise ImproperlyConfigured(
                f"{self.data_table.__name__} sets `has_child_rows`, so it cannot "
                "have bulk actions: a selection would not cover a group's rows."
            )
        if bulk_actions and is_sequence:
            raise ImproperlyConfigured(
                f"{type(self).__name__} returns a sequence of rows, so it cannot "
                "have bulk actions: its rows have no keys to select."
            )
        entries: list[BulkActionEntry] = [
            {
                "action": action,
                "url": action.get_action_url(self.ctx),
                "separator_before": False,
            }
            for action in bulk_actions
            if action.has_permission(self.request)
        ]
        reorder_action = self._reorder_action()
        reorder_url = ""
        if reorder_action:
            urls = cast(dict[str, str], context["row_action_urls"])
            reorder_url = urls.get(reorder_action.action_name, "")
        context.update(
            table_region_context(
                self.data_table,
                request=self.request,
                noun=self.noun(self.request),
                entry_count=self.entry_count(
                    self.request, cast(Page, context["page_obj"])
                ),
                bulk_entries=entries,
                has_reorder_cell=bool(reorder_url),
            )
        )
        if reorder_action and reorder_url:
            context["reorder"] = reorder_region_context(
                self.data_table,
                cast(list[dict[str, object]], context["rows"]),
                reorder_action,
                reorder_url,
            )
        self._set_row_actions_html(cast(list[dict[str, object]], context["rows"]))
        context["header_template_name"] = self.header_template_name
        # An empty page with every filter at its default is "nothing yet"
        # only when the scope itself is empty; otherwise the defaults are
        # hiding rows, and the empty state must say so and offer them.
        # A sequence has no unfiltered rows to ask, so it never claims this.
        context["hidden_by_defaults"] = (
            not is_sequence
            and cast(Page, context["page_obj"]).paginator.count == 0
            and bool(context["has_defaulted_filters"])
            and not context["any_filter_set"]
            and not query.search
            and self.get_queryset(self.request).exists()
        )
        return context


#: Where an entry of a stream sits across its box.
EntryPlacement = Literal["start", "end", "centre"]

#: The surface an entry of a stream is drawn on: anyone's, the reader's own
#: side's, or one that only the reader's side can see.
EntryBackground = Literal["neutral", "own", "private"]


@dataclass(frozen=True)
class StreamEntry:
    """One entry as the stream's template reads it."""

    object: object
    #: The element id, built from the row key, so it survives a swap however
    #: many entries join the stream around it.
    id: str
    #: The entry's accessible name.
    label: str
    placement: EntryPlacement
    background: EntryBackground
    #: The entry's date when it is the first one shown from that day, else None.
    new_day: datetime.date | None
    #: Whether the address names this entry as the one to open at.
    is_target: bool = False
    #: The `{% querystring %}` changes of a link that opens the stream at it.
    target_changes: dict[str, object] = field(default_factory=dict)


#: The request header naming the oldest entry an entry stream shows. A poll,
#: an event refresh and "Load older" send it, so its presence says the request
#: continues the view on screen and its value says how far back that reaches.
OLDEST_ENTRY_HEADER = "X-Panel-Oldest-Entry"


@dataclass(frozen=True)
class _OldestEntry:
    """The oldest entry a stream is showing, as the page sends it back."""

    time: datetime.datetime
    key: str
    #: How many entries show.
    shown: int

    def token(self) -> str:
        return f"{self.time.isoformat()} {quote(self.key)} {self.shown}"

    @classmethod
    def parse(cls, token: str) -> _OldestEntry | None:
        """None for an empty token and for one that is not a stream's own."""
        try:
            moment, key, count = token.split(" ")
            time = datetime.datetime.fromisoformat(moment)
            shown = int(count)
        except ValueError:
            return None
        if time.tzinfo is None or shown < 0:
            return None
        return cls(time, unquote(key), shown)


class EntryStreamPanel(DataTablePanel):
    """A sequence of rows shown as entries in time order, the oldest at the
    top, in a scrolling box that opens at its end.

    `get_row_sequence()` returns the rows newest first, and each needs a row
    key (`row_key_of`). The page number in the address says how many pages of
    the newest entries show together, so "Load older" widens what is on screen
    and every later request of the same address renders all of it. A request
    that continues the view on screen (`continues_view`) also reaches back to
    the oldest entry showing, so entries that arrive never push one out.

    The address can name a target entry by its row key. The stream then shows
    every entry down to it and a page of older ones, as `get_row_position()`
    says how far down it is.

    A divider starts each day of the current time zone, read from
    `get_entry_time()`, the moment a row is sorted on.
    """

    template_name = "panel_framework/panels/entry_stream.html"
    region_template_name = "panel_framework/panels/entry_stream_region.html"
    data_table: type[EntryStream]
    #: One entry's content, rendered with the row as `object`.
    entry_template_name: str

    def get_row_sequence(self, request: HttpRequest) -> Sequence[object]:
        raise NotImplementedError

    def get_entry_time(self, row: object) -> datetime.datetime:
        raise NotImplementedError

    def get_entry_placement(self, row: object) -> EntryPlacement:
        return "start"

    def get_entry_background(self, row: object) -> EntryBackground:
        return "neutral"

    def get_row_position(self, row_key: str) -> int | None:
        """How many rows of the sequence are newer than the one `row_key`
        names, or None when it holds no such row. The key is the address's
        word, so it may be anything."""
        return None

    @property
    def _target_key(self) -> str:
        return self.request.GET.get(self.table_query.param("entry"), "")

    @cached_property
    def _target_position(self) -> int | None:
        """Asked only for a new view: one that continues is already bounded by
        the oldest entry showing."""
        if self.continues_view or not self._target_key:
            return None
        return self.get_row_position(self._target_key)

    def swaps_poll_in_place(self) -> bool:
        """Always: every entry on screen is covered by the marker and survives
        the swap, so a filtered or widened view updates as the first page does."""
        return True

    @property
    def _pages_asked(self) -> int:
        try:
            return max(int(self.table_query.page), 1)
        except ValueError:
            return 1

    @property
    def continues_view(self) -> bool:
        """True for a poll, an event refresh and "Load older", and false for a
        page load or a filter change, which start a view of their own."""
        return OLDEST_ENTRY_HEADER in self.request.headers

    @cached_property
    def _oldest_showing(self) -> _OldestEntry | None:
        return _OldestEntry.parse(self.request.headers.get(OLDEST_ENTRY_HEADER, ""))

    def _reach(self, rows: list[object], oldest: _OldestEntry) -> tuple[int, bool]:
        """How many of `rows`, newest first, keep the oldest entry showing, and
        whether `rows` goes back far enough to know.

        Reading the time as well as the key bounds the search when the entry
        was deleted, no longer matches or moved. Stopping at the key, not at
        its time, keeps entries that share the instant from joining the stream
        on the next poll, which would turn an unchanged poll into a swap.
        """
        reach = 0
        for number, row in enumerate(rows, start=1):
            time = self.get_entry_time(row)
            if time < oldest.time:
                return reach, True
            reach = number
            if time == oldest.time and row_key_of(row) == oldest.key:
                return reach, True
        return reach, False

    def _shown_rows(self, sequence: Sequence[object]) -> list[object]:
        """The rows on screen, newest first: the pages the address asks for,
        as far back as a page past the target entry, and as far back as the
        oldest entry already showing."""
        size, total = self.data_table.get_page_size(), len(sequence)
        asked = self._pages_asked * size
        if self._target_position is not None:
            asked = max(asked, self._target_position + 1 + size)
        asked = min(asked, total)
        oldest = self._oldest_showing
        if oldest is None:
            return list(sequence[:asked])
        # A page of slack covers the usual few new entries in one read. The
        # number showing counts too: arrivals can take it well past what the
        # address asks for. It is the page's word, so the total bounds it.
        stop = min(max(asked, oldest.shown) + size, total)
        while True:
            rows = list(sequence[:stop])
            reach, passed = self._reach(rows, oldest)
            if passed or stop >= total:
                return rows[: max(asked, reach)]
            stop = min(stop * 2, total)

    @cached_property
    def _page_obj(self) -> Page:
        """Every row on screen, as page 1 of a paginator whose page size is the
        number shown. The inherited poll marker then covers each of them, the
        paginator's count is the total and `has_next()` means older rows exist."""
        sequence = cast(Sequence[object], self._narrowed[1])
        rows = self._shown_rows(sequence)
        return Page(rows, 1, Paginator(sequence, max(len(rows), 1)))

    def entry_count(self, request: HttpRequest, page_obj: Page) -> str:
        """How many of the newest entries show while older ones exist, else how
        many there are. Empty for an empty stream."""
        total = page_obj.paginator.count
        if total == 0:
            return ""
        if page_obj.has_next():
            return (
                f"Showing the newest {len(page_obj.object_list)} of {total} "
                f"{self.noun(request)}"
            )
        return count_phrase(total, self.noun_singular(request), self.noun(request))

    def _entry(self, row: object, new_day: datetime.date | None) -> StreamEntry:
        key = row_key_of(row)
        if not key:
            raise ImproperlyConfigured(
                f"{type(self).__name__} returns a row with no row key, so its "
                "entry would have no id. Give the row a `pk`."
            )
        return StreamEntry(
            object=row,
            id=f"{self.region_id}-entry-{quote(key, safe=':.')}",
            label=self.data_table.get_row_label(row),
            placement=self.get_entry_placement(row),
            background=self.get_entry_background(row),
            new_day=new_day,
            is_target=key == self._target_key
            and (self.continues_view or self._target_position is not None),
            target_changes=self.table_query.target_changes(key, self._table_filters),
        )

    def _entries(self) -> list[StreamEntry]:
        """The entries on screen, oldest first."""
        entries: list[StreamEntry] = []
        day: datetime.date | None = None
        for row in reversed(self._page_obj.object_list):
            date = localtime(self.get_entry_time(row)).date()
            entries.append(self._entry(row, date if date != day else None))
            day = date
        return entries

    def _older_changes(self) -> dict[str, object] | None:
        """The query changes "Load older" links to: at least one page more than
        is showing, or all that is left. None when everything shows."""
        shown, total = len(self._page_obj.object_list), self._page_obj.paginator.count
        if shown >= total:
            return None
        size = self.data_table.get_page_size()
        older_page = min(math.ceil((shown + size) / size), math.ceil(total / size))
        return self.table_query.page_changes(older_page)

    def _oldest_token(self) -> str:
        """What the page sends back to keep its entries. Empty when none show."""
        rows = self._page_obj.object_list
        if not rows:
            return ""
        oldest = rows[-1]
        return _OldestEntry(
            self.get_entry_time(oldest), row_key_of(oldest), len(rows)
        ).token()

    def get_context_data(self) -> dict[str, object]:
        context = super().get_context_data()
        context["entries"] = self._entries()
        context["entry_template_name"] = self.entry_template_name
        context["older_changes"] = self._older_changes()
        context["oldest_entry"] = self._oldest_token()
        context["noun_singular"] = self.noun_singular(self.request)
        # Only a filter change announces: the page says what a continuing
        # request brought.
        context["announcement"] = (
            "" if self.continues_view else context["entry_count"] or "No results"
        )
        return context


class InstanceDetailsPanel(Panel):
    """Shows `fields` of the bound instance as label and value rows.

    Each entry in `fields` is a field name, a `__` path through relations, a
    property or a method on `model`.
    """

    title = "Details"
    template_name = "panel_framework/panels/instance_details.html"
    fields: list[str] = []
    empty_value_display: str = "-"
    editable: bool = False
    form_class: Callable[..., forms.ModelForm] | None = None

    def __init__(self, ctx: PanelContext) -> None:
        if ctx.instance is None:
            raise ImproperlyConfigured(
                f"{type(self).__name__} shows an instance and needs one."
            )
        super().__init__(ctx)

    def _bound_instance(self) -> Model:
        return cast(Model, self.instance)

    def get_actions(self) -> list[PanelAction]:
        if not (self.editable and self.form_class):
            return []
        instance = self._bound_instance()
        return [
            EditAction(
                form_class=self.form_class,
                form_title=f"Edit {instance}",
                instance=instance,
                success_events=self.refresh_events,
            )
        ]

    @staticmethod
    def detail_row(
        label: str,
        value: object,
        kind: Literal["text", "boolean", "date", "datetime", "badge"] = "text",
    ) -> dict[str, object]:
        """One label/value row. `kind` picks how the template draws `value`:
        "badge" takes a `StatusBadge`, "date" a date or datetime, "datetime" a
        datetime and shows the time of day as well as the date, "boolean" a
        bool, and "text" anything already formatted for display."""
        return {"label": label, "value": value, "kind": kind}

    def get_rows(self) -> list[dict[str, object]]:
        instance = self._bound_instance()
        model = self.model or type(instance)
        rows: list[dict[str, object]] = []
        for name in self.fields:
            field, value = lookup_field(name, instance)
            label = label_for_field(name, model)
            if isinstance(value, datetime.date):
                rows.append(self.detail_row(label, value, "date"))
                continue
            display = (
                display_for_value(value, self.empty_value_display)
                if field is None
                else display_for_field(value, field, self.empty_value_display)
            )
            rows.append(
                self.detail_row(
                    label, display, "boolean" if isinstance(display, bool) else "text"
                )
            )
        return rows

    def get_context_data(self) -> dict[str, object]:
        context = super().get_context_data()
        context["rows"] = self.get_rows()
        return context


def editable_list_cap_line(max_entries: int | None) -> str:
    """The sentence an editable list shows in place of its Add trigger at the cap."""
    return f"You can have up to {max_entries}. Remove one to add another."


def neighbour_index(index: int, length: int) -> int | None:
    """The index of the entry that takes focus once the entry at `index` of
    `length` is gone: the next one, else the previous one, else None."""
    if index + 1 < length:
        return index + 1
    return index - 1 if index > 0 else None


def editable_list_entry(
    *,
    pk: object,
    summary: EditableListSummary,
    edit_url: str,
    remove_url: str,
    focus_after_remove: object,
) -> dict[str, object]:
    """One entry as the editable list's template draws it. Each trigger is
    named by the title and detail together, so two entries with one title
    still differ."""
    return {
        "pk": pk,
        "title": summary.title,
        "detail": summary.detail,
        "body": summary.body,
        "image_url": summary.image_url,
        "accessible_name": (
            f"{summary.title}, {summary.detail}" if summary.detail else summary.title
        ),
        "edit_url": edit_url,
        "remove_url": remove_url,
        "focus_after_remove": focus_after_remove,
    }


class EditableListPanel(Panel):
    """Lists the entries that belong to the bound parent and adds one through
    a dialog.

    A subclass names the form, the field that points an entry at its parent,
    and how to find and summarise its entries.
    """

    template_name = "panel_framework/panels/editable_list.html"
    form_class: type[forms.ModelForm]
    parent_field: str
    #: What one entry is called in the Add dialog; the entry model's verbose
    #: name when empty.
    noun: str = ""
    empty_message: str
    #: The most entries a parent may have; None for no limit.
    max_entries: int | None = None
    add_another: bool = False
    layout: Literal["list", "table"] = "list"
    #: Set to let people put the entries in order; `get_entries()` returns
    #: them in the order it stores. The "list" layout only.
    reorder_action_class: type[EditableListReorderAction] | None = None

    def __init__(self, ctx: PanelContext) -> None:
        if ctx.instance is None:
            raise ImproperlyConfigured(
                f"{type(self).__name__} lists a parent's entries and needs one."
            )
        if self.reorder_action_class and self.layout == "table":
            raise ImproperlyConfigured(
                f"{type(self).__name__} sets reorder_action_class, which the table "
                'layout cannot draw. Use layout = "list".'
            )
        super().__init__(ctx)
        # The table runs to the card's edges, as a data table does; the list keeps the card's padding.
        self.card_flush = self.layout == "table"

    def get_form_class(self) -> type[forms.ModelForm]:
        return self.form_class

    def get_entries(self) -> QuerySet[Model]:
        raise NotImplementedError

    def get_summary(self, entry: Model) -> EditableListSummary:
        raise NotImplementedError

    @property
    def entry_model(self) -> type[Model]:
        return self.get_form_class()._meta.model

    def get_noun(self) -> str:
        return self.noun or str(self.entry_model._meta.verbose_name)

    @cached_property
    def loaded_entries(self) -> list[Model]:
        # Evaluated once: the render, the cap and the Add trigger all read this list.
        return list(self.get_entries())

    def at_cap(self, count: int | None = None) -> bool:
        """Whether `count` entries fill the list; the loaded entries when not given."""
        if self.max_entries is None:
            return False
        return (
            len(self.loaded_entries) if count is None else count
        ) >= self.max_entries

    def get_cap_line(self) -> str:
        return editable_list_cap_line(self.max_entries)

    def get_actions(self) -> list[PanelAction]:
        actions: list[PanelAction] = [
            EditableListAddAction(self),
            EditableListEditAction(self),
            EditableListRemoveAction(self),
        ]
        if self.reorder_action_class:
            actions.append(self.reorder_action_class(self))
        return actions

    def get_context_data(self) -> dict[str, object]:
        """`loaded_entries` holds the model instances; the `entries` key holds
        plain dicts, so the template draws from static data alone."""
        context = super().get_context_data()
        add_trigger: dict[str, object] | None = None
        cap_line = ""
        edit_action: PanelAction | None = None
        remove_action: PanelAction | None = None
        reorder: dict[str, str | None] | None = None
        for action in self.available_actions:
            if isinstance(action, EditableListAddAction):
                add_trigger = action.get_trigger_context(self.ctx)
            elif isinstance(action, EditableListEditAction):
                edit_action = action
            elif isinstance(action, EditableListRemoveAction):
                remove_action = action
            elif isinstance(action, EditableListReorderAction):
                reorder = {
                    "url": action.get_action_url(self.ctx),
                    "row_param": action.row_param,
                    "anchor_param": action.anchor_param,
                }
        if self.at_cap() and any(
            isinstance(action, EditableListAddAction)
            and action.has_permission(self.ctx)
            for action in self.get_actions()
        ):
            cap_line = self.get_cap_line()
        entries = []
        for index, entry in enumerate(self.loaded_entries):
            entries.append(
                editable_list_entry(
                    pk=entry.pk,
                    summary=self.get_summary(entry),
                    edit_url=(
                        edit_action.get_row_action_url(self.ctx, entry)
                        if edit_action
                        else ""
                    ),
                    remove_url=(
                        remove_action.get_row_action_url(self.ctx, entry)
                        if remove_action
                        else ""
                    ),
                    focus_after_remove=self._focus_after_remove(index),
                )
            )
        context.update(
            {
                "layout": self.layout,
                "noun": self.get_noun(),
                "empty_message": self.empty_message,
                "entries": entries,
                "show_pictures": any(entry["image_url"] for entry in entries),
                "reorder": reorder,
                "add_trigger": add_trigger,
                "cap_line": cap_line,
                "entry_count": count_noun(self.entry_model, len(self.loaded_entries)),
            }
        )
        return context

    def _focus_after_remove(self, index: int) -> str:
        """The pk of the entry that takes focus once the entry at `index` is
        gone: the next one, else the previous one, else nothing."""
        neighbour = neighbour_index(index, len(self.loaded_entries))
        return "" if neighbour is None else str(self.loaded_entries[neighbour].pk)
