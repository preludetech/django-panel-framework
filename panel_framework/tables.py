from __future__ import annotations

import hashlib
import itertools
import re
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from typing import Literal

from django.core.exceptions import ImproperlyConfigured
from django.core.paginator import Page, Paginator
from django.db.models import Model, Q, QuerySet
from django.http import HttpRequest
from django.utils.functional import SimpleLazyObject

from panel_framework.config import config
from panel_framework.csv_safety import escape_csv_formula
from panel_framework.filters import TableFilter
from panel_framework.row_keys import row_key_of
from panel_framework.status_badge import StatusBadge
from panel_framework.templatetags.data_table_tags import getattr_str
from panel_framework.tiles import Tile

__all__ = [
    "BadgeColumn",
    "Column",
    "DataTable",
    "EntryStream",
    "ExportColumn",
    "RelatedListColumn",
    "TableQuery",
    "list_page_links",
]

#: A filter with more options than this opens with a search field that narrows
#: them by label.
FILTER_SEARCH_THRESHOLD = 8

_TABLE_KEY_PATTERN = re.compile(r"^[a-z0-9_]+$")
_RESERVED_FILTER_KEYS = {
    "q",
    "sort",
    "page",
    "export",
    "children",
    "all",
    "entry",
    "layout",
}

#: The layouts a table may list, in the order the switch shows them.
TABLE_LAYOUTS = (("tiles", "Tiles"), ("table", "Table"))


def is_valid_filter_key(key: str) -> bool:
    """Whether `key` can name a filter's query parameter without clashing with
    the table's own parameters."""
    return bool(_TABLE_KEY_PATTERN.fullmatch(key)) and key not in _RESERVED_FILTER_KEYS


def filter_key_message(owner: str, key: str) -> str:
    """The error text for a filter key `is_valid_filter_key` rejects, naming
    `owner`, the table that declares it."""
    return (
        f"{owner} declares a filter key '{key}', which must match "
        f"'{_TABLE_KEY_PATTERN.pattern}' and must not be one of "
        f"{', '.join(sorted(_RESERVED_FILTER_KEYS))}."
    )


def filter_key_hint() -> str:
    """What a filter key may be, for the check that reports a bad one."""
    return (
        "Use a filter key of lowercase letters, digits and underscores, other "
        f"than {', '.join(sorted(_RESERVED_FILTER_KEYS))}."
    )


def group_digest(group_key: str) -> str:
    """The form a group key takes in a URL and in an HTML id: 16 hex
    characters, whatever the key holds."""
    return hashlib.blake2s(group_key.encode(), digest_size=8).hexdigest()


@dataclass(frozen=True)
class TableQuery:
    """One table's own slice of the request's query string, keyed so two
    tables on the same page never read each other's parameters."""

    key: str
    search: str = ""
    sort: str = ""  # a sort_field, "-" prefix for descending
    page: str = "1"  # raw; Paginator.get_page clamps it
    filters: dict[str, list[str]] = field(default_factory=dict)
    default_sort: str = ""  # the table's declared default, same shape as sort
    #: Each filter's choices for this request, keyed by filter key, so the
    #: toolbar does not ask a filter whose choices come from a query again.
    choices: dict[str, list[tuple[str, str]]] = field(default_factory=dict)
    #: A listed layout other than the table's first; empty for the first.
    layout: str = ""

    def param(self, name: str) -> str:
        """This table's own name for a bare parameter name, e.g. "page"."""
        return f"{self.key}-{name}"

    @property
    def effective_sort(self) -> str:
        """The sort the rows are in: the request's, or the table's default.
        Only `sort` travels in URLs; the default is already the queryset's
        own order."""
        return self.sort or self.default_sort

    def to_params(self) -> dict[str, list[str]]:
        """This query's current state as prefixed GET parameters.

        Only non-empty values are included, so a table with nothing set
        contributes nothing to a query string built from it.
        """
        params: dict[str, list[str]] = {}
        if self.search:
            params[self.param("q")] = [self.search]
        if self.sort:
            params[self.param("sort")] = [self.sort]
        if self.page:
            params[self.param("page")] = [self.page]
        if self.layout:
            params[self.param("layout")] = [self.layout]
        for filter_key, values in self.filters.items():
            if values:
                params[self.param(filter_key)] = values
        return params

    def page_changes(self, number: int) -> dict[str, object]:
        """The `{% querystring %}` changes that link to page `number`."""
        return self._without_target({self.param("page"): number})

    def sort_changes(self, column: Column) -> dict[str, object]:
        """The `{% querystring %}` changes that sort by `column`, flipping
        its direction when it is already the sorted column, the table's
        default sort included. Sorting always returns to page 1, since the
        current page may not exist in the new order."""
        currently_ascending = self.effective_sort == column.sort_field
        next_sort = (
            f"-{column.sort_field}" if currently_ascending else column.sort_field
        )
        return self._without_target(
            {self.param("sort"): next_sort, self.param("page"): None}
        )

    def layout_changes(self, name: str, first: str) -> dict[str, object]:
        """The `{% querystring %}` changes that draw the table in layout
        `name`. The `first` layout is what no parameter shows, so linking to it
        removes the parameter. The page stays: both layouts page alike."""
        return {self.param("layout"): None if name == first else name}

    def filter_changes(self, filter_key: str, values: list[str]) -> dict[str, object]:
        """The `{% querystring %}` changes that set `filter_key` to `values`,
        clearing it when `values` is empty. Filtering always returns to page
        1, since the current page may not exist once the rows are narrowed."""
        return self._without_target(
            {self.param(filter_key): values or None, self.param("page"): None}
        )

    def all_rows_changes(self) -> dict[str, object]:
        """The `{% querystring %}` changes that render every row of a table
        that otherwise fetches a group's rows when it is opened."""
        return self._without_target({self.param("all"): "1"})

    def clear_filters_changes(self, filter_keys: list[str]) -> dict[str, object]:
        """The `{% querystring %}` changes "Clear all" applies: every filter
        removed and the page reset. Search and sort are left alone."""
        changes: dict[str, object] = {self.param(key): None for key in filter_keys}
        changes[self.param("page")] = None
        return self._without_target(changes)

    def clear_search_changes(self) -> dict[str, object]:
        """The `{% querystring %}` changes that drop the search and reset the
        page."""
        return self._without_target({self.param("q"): None, self.param("page"): None})

    def show_all_changes(self, filters: list[TableFilter]) -> dict[str, object]:
        """The `{% querystring %}` changes that widen every defaulted filter
        to all of its choices, for when the defaults alone hide every row.
        Clearing would only return to the defaults. Filters without a
        default, the search and the sort are left alone."""
        changes: dict[str, object] = {
            self.param(table_filter.key): [
                value for value, _label in self.choices.get(table_filter.key, [])
            ]
            for table_filter in filters
            if table_filter.default
        }
        changes[self.param("page")] = None
        return self._without_target(changes)

    def target_changes(
        self, row_key: str, filters: list[TableFilter]
    ) -> dict[str, object]:
        """The `{% querystring %}` changes that open the whole list at the row
        `row_key` names: no search, sort or page, and no filter but a defaulted
        one, which is set to all of its choices because dropping it would bring
        its default back. A defaulted filter that takes one value, or has no
        choices, cannot be widened and keeps narrowing the list."""
        names = ["q", "sort", *(table_filter.key for table_filter in filters)]
        return {
            **{self.param(name): None for name in names},
            **self.show_all_changes(filters),
            self.param("entry"): row_key,
        }

    def _without_target(self, changes: dict[str, object]) -> dict[str, object]:
        """`changes` and the dropping of the target entry, which only the link
        to it names."""
        return {**changes, self.param("entry"): None}


def page_links(page_obj: Page, query: TableQuery) -> dict[str, object]:
    """The previous/next/numbered links a table's pagination control renders.

    Each link carries only the `{% querystring %}` changes needed to reach
    it, so applying it on top of the current query string leaves every other
    table's state, and every other parameter on the page, untouched.
    """

    return _page_links(page_obj, query.page_changes)


def list_page_links(page_obj: Page, param: str = "page") -> dict[str, object]:
    """The pagination links of a paged list that is not a `DataTable` (a list
    of rows in a panel), whose page number travels in `param`. Pass the result
    to `partials/table_footer.html` as `pagination`."""
    return _page_links(page_obj, lambda number: {param: number})


def _page_links(
    page_obj: Page, changes: Callable[[int], dict[str, object]]
) -> dict[str, object]:
    def _link(number: int) -> dict[str, object]:
        return {"number": number, "changes": changes(number)}

    pages: list[dict[str, object]] = [
        {**_link(number), "current": number == page_obj.number}
        if isinstance(number, int)
        else {"number": None, "changes": {}, "current": False}
        for number in page_obj.paginator.get_elided_page_range(
            page_obj.number, on_each_side=2, on_ends=2
        )
    ]
    return {
        "previous": (
            _link(page_obj.previous_page_number()) if page_obj.has_previous() else None
        ),
        "next": _link(page_obj.next_page_number()) if page_obj.has_next() else None,
        "pages": pages,
    }


def hidden_inputs(
    request: HttpRequest, query: TableQuery, exclude: tuple[str, ...]
) -> list[tuple[str, str]]:
    """Every current query parameter a table's search or sheet form must
    carry as a hidden input, so submitting it doesn't drop another table's
    state, an unrelated parameter, or this table's own state the form itself
    doesn't already supply.

    Every parameter outside this table's own namespace is carried as-is from
    the request. This table's own state comes from `query.to_params()`
    instead of the raw request, so a value that failed validation (an
    unknown sort, a dropped filter) is never re-submitted, and `exclude`
    leaves out the names the form's own fields already supply.
    """
    prefix = f"{query.key}-"
    excluded_params = {query.param(name) for name in exclude}
    pairs: list[tuple[str, str]] = [
        (name, value)
        for name, values in request.GET.lists()
        if not name.startswith(prefix)
        for value in values
    ]
    for name, values in query.to_params().items():
        if name in excluded_params:
            continue
        pairs.extend((name, value) for value in values)
    return pairs


@dataclass
class Column:
    """One column of a table: what it shows and, if sortable, how it sorts.

    A dataclass, so a typo in a declaration fails loudly instead of quietly
    reading `None` from a dict. A cell template that needs more fields than
    these gets a subclass, declared beside the table that uses it.
    """

    header: str
    template_name: str
    attr: str = ""
    text_attr: str = ""
    #: The link cell's text when `text_attr` is blank, so the row stays linked.
    fallback_text_attr: str = ""
    sortable: bool = False
    sort_field: str = ""
    url_name: str = ""
    url_path_template: str = ""
    htmx_nav: bool = False
    #: Open the row in the quick-view drawer instead of navigating to it.
    quick_view: bool = False
    header_class: str = ""
    #: Hide the header label visually but keep it for screen readers. The header
    #: cell itself stays in the table layout, so the column keeps its width.
    header_hidden: bool = False
    cell_class: str = ""
    #: "right" sets the header and cells against the right edge, with digits of
    #: equal width so numbers line up. A card keeps its label and value layout.
    align: Literal["left", "right"] = "left"
    card: Literal["primary", "secondary", "md_only"] = "secondary"
    #: What the date and related-list cells show when the row has no value
    #: (the cell's own default when blank).
    empty_text: str = ""
    #: Whether a row has a value for this column. When it answers False, the
    #: row's card leaves the column out; the table keeps the cell. A card always
    #: leaves out a badge column that has no badge, whatever this answers.
    has_value: Callable[[object], bool] | None = None

    def __post_init__(self) -> None:
        if self.sortable and not self.sort_field:
            self.sort_field = (self.text_attr or self.attr).replace(".", "__")

    @property
    def is_link(self) -> bool:
        """Whether the cell opens the row's page: only the link cell reads a URL."""
        return bool(self.url_name or self.url_path_template)


@dataclass
class BadgeColumn(Column):
    """A column of status badges: `badge` reads a row's badge, or `None` for a
    row that shows nothing."""

    badge: Callable[[Model], StatusBadge | None] = lambda row: None


@dataclass
class RelatedListColumn(Column):
    """A column listing every related object in `relation_set`.

    Each item shows `item_text_attr` (read off the item). With
    `url_name`/`url_path_template` set, each item links to the object
    `link_object_attr` names on the item (the item itself when blank).
    `layout` is "list" (one item per line) or "inline" (comma-separated).
    """

    relation_set: str = ""
    item_text_attr: str = ""
    link_object_attr: str = ""
    layout: Literal["list", "inline"] = "list"


@dataclass(frozen=True)
class ExportColumn:
    """One column of a table's CSV export: a header and how to read its
    value from a row. Independent of `Column` — a column may appear on
    screen, in the export, both or neither — so an export can carry a field
    hidden on screen (an email address) and leave out a screen-only one (a
    row-selection checkbox, an action button)."""

    header: str
    value: str | Callable[[Model], object]

    def cell(self, row: Model) -> str:
        if isinstance(self.value, str):
            raw = getattr_str(row, self.value)
        else:
            raw = self.value(row)
        return "" if raw is None else escape_csv_formula(str(raw))


def primary_column_of(columns: Sequence[Column]) -> Column | None:
    """The column that names a row: the one marked `card="primary"`, else the
    first."""
    return next(
        (column for column in columns if column.card == "primary"),
        columns[0] if columns else None,
    )


class DataTable:
    """Abstract class used for rendering data tables"""

    #: Rows per page. None means the project's PANEL_TABLE_PAGE_SIZE.
    page_size: int | None = None
    search_fields: list[str] = []
    #: What the empty search field says it searches. Only shown with
    #: `search_fields`.
    search_placeholder: str = "Search..."
    #: The action name of a `ReorderRowAction` on the table's panel. Set, staff
    #: who may run it drag rows into a new order and the table holds every row
    #: on one page. The order shown is `get_queryset`'s, so order it by the
    #: stored position.
    reorder_action: str | None = None
    #: The action names of the table's panel that each row draws, in display
    #: order: up to two buttons and a menu with the rest, in a last column. Each
    #: action needs a `row_param`.
    row_actions: tuple[str, ...] = ()
    #: A template that replaces the default card body (the primary/secondary
    #: cell rendering) below md, for a denser layout than the generic card
    #: gives. `None` keeps the default.
    card_template_name: str | None = None
    #: Show the cards wherever the table's own container is too narrow for
    #: its columns, rather than only below md: at 768, and beside an open
    #: quick view. For a table whose row of columns and buttons would
    #: otherwise sit behind a sideways scroll.
    cards_when_narrow: bool = False
    #: A template rendered under a row, hidden until the row's toggle opens
    #: it (a <details> disclosure below md). None means rows have no detail
    #: and the table renders no toggle column.
    row_detail_template_name: str | None = None

    #: "Clear all", the sheet's "Reset" and the empty state's button clear the
    #: search along with the filters, and "Clear all" shows with only a search.
    clears_search: bool = False

    @classmethod
    def is_searchable(cls) -> bool:
        """Whether the toolbar shows the search box."""
        return bool(cls.search_fields)

    @staticmethod
    def has_row_detail(row: object) -> bool:
        """Whether this row has anything to show under it. Only consulted
        when `row_detail_template_name` is set; every row has one by default."""
        return True

    #: Shorter rows from `md` up. Below `md` the rows are cards, which keep
    #: their own padding.
    compact: bool = False

    #: Every cell, the row-detail toggle's included, sits at the top of its
    #: row, for rows whose cells wrap to different heights. Off, cells sit
    #: in the middle.
    align_top: bool = False

    #: How the table can be drawn: "table" (rows, or cards on a narrow screen)
    #: and "tiles" (a grid of pictures). A fresh visit shows the first one
    #: listed, and listing both adds a switch.
    layouts: tuple[Literal["table", "tiles"], ...] = ("table",)

    @staticmethod
    def get_tile(row: object) -> Tile:
        """The picture and meta line of one row's tile. Required when
        `layouts` lists "tiles"; the tile's name is the primary column."""
        raise NotImplementedError

    #: Rows may have child rows: full table rows nested under a group row,
    #: which carries a chevron that hides and shows them. Not for a table
    #: with a row detail or bulk actions.
    has_child_rows: bool = False

    #: Groups start collapsed once Alpine starts; without JavaScript every
    #: row shows. Only meaningful with `has_child_rows`.
    child_rows_collapsed: bool = False

    #: A group's rows are left out of the page and fetched when the group is
    #: opened. It needs `has_child_rows`, `child_rows_collapsed` and
    #: `get_group_key`.
    child_rows_on_open: bool = False

    @staticmethod
    def get_group_key(row: object) -> str:
        """A string naming one group row of this table, the same on every
        request while the rows that put it there exist. Only consulted when
        `child_rows_on_open` is set."""
        raise NotImplementedError

    @staticmethod
    def get_child_rows(row: object) -> Sequence[object]:
        """This row's child rows, in display order. Only consulted when
        `has_child_rows` is set; no row has any by default."""
        return ()

    @staticmethod
    def get_row_template_name(row: object) -> str | None:
        """A template that replaces this row's cells from the primary column
        to the last one, for a row that is a note rather than a record: it has
        no selection checkbox and no row detail. None keeps the columns."""
        return None

    #: The template drawn when the page has no rows. It renders with the
    #: table's own context (query, any_filter_set, has_filters, clear_changes,
    #: clear_search_changes, page_url, base_url, region_id, empty_message,
    #: empty_no_results), so it can tell "nothing yet" from
    #: "nothing matches" and offer the way back.
    empty_state_template_name: str | None = "panel_framework/partials/table_empty.html"
    #: What the empty state says when the table has no rows and no search or
    #: filter is in play.
    empty_message: str = ""
    #: What the empty state says when a search or filter leaves no rows.
    empty_no_results: str = ""
    #: The plural noun the caption, the scroll region's name, the selection
    #: bar and the bulk dialogs use for this table's rows, lower case. Empty
    #: means the model's `verbose_name_plural`, which is wrong when a table
    #: shows a model under another name (a User as a member).
    noun: str = ""
    #: The singular of `noun`, for the footer's "1 staff member". Empty means
    #: the model's `verbose_name`.
    noun_singular: str = ""
    #: The `sort_field` (with a leading "-" for descending) that the queryset's
    #: own ordering already applies. With no sort in the URL that column's
    #: header reads as sorted this way and its first click flips the direction,
    #: instead of repeating the order already on screen. Empty means no column
    #: reads as sorted until one is clicked.
    default_sort: str = ""

    @staticmethod
    def get_queryset(request: HttpRequest) -> QuerySet:
        """The table's rows. A table whose rows are computed rather than
        stored has its panel override `DataTablePanel.get_row_sequence`
        instead."""
        raise NotImplementedError

    @staticmethod
    def get_columns() -> list[Column]:
        raise NotImplementedError

    @classmethod
    def get_filters(cls) -> list[TableFilter]:
        """Filters this table's rows may be narrowed by, in toolbar order."""
        return []

    @classmethod
    def get_request_columns(cls, request: HttpRequest) -> list[Column]:
        """The columns for this request. A table whose columns depend on who is
        asking overrides this; the request-free set stays what the checks read."""
        return cls.get_columns()

    @classmethod
    def get_request_filters(cls, request: HttpRequest) -> list[TableFilter]:
        """The filters for this request. A table whose filters depend on who is
        asking overrides this; the request-free set stays what the checks read."""
        return cls.get_filters()

    @classmethod
    def _request_filters(
        cls, request: HttpRequest, filters: list[TableFilter] | None = None
    ) -> list[TableFilter]:
        """`filters`, or `get_request_filters` when None, with each filter held
        to the rules the startup check holds the static filters to: a filter
        chosen per request is never seen by that check."""
        if filters is None:
            filters = cls.get_request_filters(request)
        for table_filter in filters:
            if not is_valid_filter_key(table_filter.key):
                raise ImproperlyConfigured(
                    filter_key_message(cls.__name__, table_filter.key)
                )
        return filters

    @staticmethod
    def get_row_label(row: object) -> str:
        """One row's accessible name, for its selection checkbox's aria-label."""
        return str(row)

    @classmethod
    def get_export_columns(cls) -> list[ExportColumn]:
        """Columns this table serves through its CSV export, in export
        order. Empty by default, which disables the export for this table.

        Independent of `get_columns()`: a column may read a relation only if
        `get_queryset` already `select_related`s or `prefetch_related`s it,
        so the export's row iterator stays free of per-row queries.
        """
        return []

    @classmethod
    def prepare_export_rows(cls, request: HttpRequest, rows: list[Model]) -> None:
        """Prepare one chunk of export rows before their cells are read.

        Lets a table load what its export columns need for a whole chunk
        at once, instead of a query per row. Runs while the CSV streams,
        after the request's middleware has finished, so a lookup that
        relies on request-scoped state must scope itself. Does nothing by
        default.
        """

    @classmethod
    def applied_filter_text(
        cls,
        request: HttpRequest,
        query: TableQuery,
        filters: list[TableFilter] | None = None,
    ) -> list[str]:
        """The chip text of every filter the query applies, in toolbar order:
        what a person sees narrowing the table, in the words the toolbar uses.
        `filters` is the list `query` was parsed with, None meaning the table's
        own."""
        entries = (
            _toolbar_entry(request, query, table_filter)
            for table_filter in cls._request_filters(request, filters)
        )
        return [str(entry["chip_text"]) for entry in entries if entry["values"]]

    @classmethod
    def parse_query(
        cls,
        request: HttpRequest,
        key: str,
        filters: list[TableFilter] | None = None,
    ) -> TableQuery:
        """This table's own state from the request, keyed by `key`.

        A sort naming a field none of this table's columns sort by is
        dropped rather than passed through to `order_by`, which would raise
        `FieldError` on a guessed or stale query parameter. A filter value
        that fails its own `validate` is dropped the same way. The search
        term loses its surrounding spaces and any NUL character. `filters`
        replaces the table's own filters for this request.
        """
        page = request.GET.get(f"{key}-page", "1")
        # PostgreSQL rejects a NUL in a string, so one sent by hand would turn
        # the search into a server error.
        search = request.GET.get(f"{key}-q", "").replace("\x00", "").strip()
        sort = request.GET.get(f"{key}-sort", "")
        layout = request.GET.get(f"{key}-layout", "")
        sortable_fields = {
            column.sort_field
            for column in cls.get_request_columns(request)
            if column.sortable
        }
        sort_field = sort[1:] if sort.startswith("-") else sort
        if sort_field not in sortable_fields:
            sort = ""
        selected: dict[str, list[str]] = {}
        choices: dict[str, list[tuple[str, str]]] = {}
        for table_filter in cls._request_filters(request, filters):
            values = [
                value
                for value in request.GET.getlist(f"{key}-{table_filter.key}")
                if value
            ]
            choices[table_filter.key] = table_filter.get_choices(request)
            validated = table_filter.validate(
                values, request, choices[table_filter.key]
            ) or table_filter.validate(
                list(table_filter.default), request, choices[table_filter.key]
            )
            if validated:
                selected[table_filter.key] = validated
        return TableQuery(
            key=key,
            search=search,
            sort=sort,
            page=page,
            filters=selected,
            default_sort=cls.default_sort,
            choices=choices,
            layout=layout if layout in cls.layouts[1:] else "",
        )

    @classmethod
    def filter_queryset(
        cls,
        request: HttpRequest,
        queryset: QuerySet,
        query: TableQuery,
        filters: list[TableFilter] | None = None,
    ) -> QuerySet:
        """Search, then apply each declared filter, then sort `queryset` from
        `query`. Narrowing only — pagination is `get_rows`'s job, so this
        stays reusable wherever a table's full, unpaginated result set is
        needed (an export, a bulk action). `filters` is the list `query` was
        parsed with, None meaning the table's own.
        """
        if query.search and cls.search_fields:
            search_filter = Q()
            for search_field in cls.search_fields:
                search_filter |= Q(**{f"{search_field}__icontains": query.search})
            queryset = queryset.filter(search_filter)

        for table_filter in cls._request_filters(request, filters):
            values = query.filters.get(table_filter.key)
            if values:
                queryset = table_filter.apply(request, queryset, values)

        if query.sort:
            # The queryset's own ordering stays behind the sort, and pk ends
            # it, or pages repeat and skip rows when several share a value.
            sort_field = query.sort.lstrip("-")
            tail = [
                ordering
                for ordering in queryset.query.order_by
                if not isinstance(ordering, str)
                or ordering.lstrip("-") not in (sort_field, "pk")
            ]
            queryset = queryset.order_by(query.sort, *tail, "pk")
        return queryset

    @staticmethod
    def is_row_reorderable(row: object) -> bool:
        """Whether this row can be moved, on a table with `reorder_action`. A
        row that cannot has no handle, though others can be dropped beside it."""
        return True

    @classmethod
    def get_page_size(cls) -> int:
        """Rows per page: the table's own `page_size`, else the project default."""
        return (
            cls.page_size if cls.page_size is not None else config.PANEL_TABLE_PAGE_SIZE
        )

    @classmethod
    def get_rows(
        cls,
        request: HttpRequest,
        queryset: QuerySet | Sequence[object],
        query: TableQuery,
    ) -> Page:
        """Paginate `queryset`, already searched and sorted, to `query.page`.
        A table with `reorder_action` puts every row on one page, since a row
        cannot be dragged to a page that is not shown."""
        if cls.reorder_action:
            rows = list(queryset)
            return Paginator(rows, max(len(rows), 1)).get_page(1)
        return Paginator(queryset, cls.get_page_size()).get_page(query.page)

    @classmethod
    def get_end_note(
        cls, request: HttpRequest, query: TableQuery, page_obj: Page
    ) -> str:
        """A line shown after the last row, and under the empty-state message
        when the table has no rows. The footer shows it on the last page only,
        so a table returns it for every page and may read `page_obj` to decide
        anyway. An empty string shows nothing."""
        return ""

    @classmethod
    def get_context(
        cls,
        request: HttpRequest,
        query: TableQuery,
        queryset: QuerySet | Sequence[object],
        *,
        base_url: str,
        page_url: str,
        region_id: str,
        page_obj: Page | None = None,
        open_groups: frozenset[str] | None = frozenset(),
        filters: list[TableFilter] | None = None,
    ) -> dict[str, object]:
        """Everything the table's region template needs to render one page.

        `page_obj` is the page already fetched from `queryset` for `query`,
        for a caller that needs the same page elsewhere; it is fetched when
        not given. `open_groups` holds the digests of the groups a
        `child_rows_on_open` table renders the rows of; None opens them all.
        `filters` is the list `query` was parsed with, None meaning the table's
        own."""
        columns = cls.get_request_columns(request)
        if page_obj is None:
            page_obj = cls.get_rows(request, queryset, query)

        def _sort_state(column: Column) -> Literal["asc", "desc", ""]:
            if query.effective_sort == column.sort_field:
                return "asc"
            if query.effective_sort == f"-{column.sort_field}":
                return "desc"
            return ""

        header_columns = [
            {
                "column": column,
                "changes": query.sort_changes(column) if column.sortable else {},
                "state": _sort_state(column) if column.sortable else "",
            }
            for column in columns
        ]
        sorted_by = next(
            (
                column.header
                for column in columns
                if column.sortable and _sort_state(column)
            ),
            "",
        )
        if page_obj.paginator.count == 0:
            announcement = "No results"
        else:
            announcement = (
                f"Showing {page_obj.start_index()}\u2013{page_obj.end_index()} "
                f"of {page_obj.paginator.count}"
            )
            if sorted_by:
                announcement += f", sorted by {sorted_by}"

        filters = cls._request_filters(request, filters)
        # A choice filter with no choices for this request has nothing to
        # offer, so it is left off the toolbar, "Add filter" and the phone
        # sheet alike. A free-input filter offers a field, not choices.
        toolbar = [
            entry
            for table_filter in filters
            if (entry := _toolbar_entry(request, query, table_filter))["choices"]
            or table_filter.widget in ("text", "range")
        ]
        filter_keys = [table_filter.key for table_filter in filters]

        primary_column = primary_column_of(columns)
        card_columns = [
            column
            for column in columns
            if column is not primary_column and column.card != "md_only"
        ]
        # A column with no header holds the row's buttons: a card draws it as a
        # footer under the values, not as a labelled value.
        action_columns = [column for column in card_columns if not column.header]
        secondary_columns = [column for column in card_columns if column.header]
        sortable_columns = [column for column in columns if column.sortable]
        # A row template starts at the primary column, so the columns before
        # it keep an empty cell each.
        leading_columns = (
            columns[: columns.index(primary_column)] if primary_column else []
        )

        # "Reset" and "Clear all" clear every filter and leave the sort. They
        # leave the search text too, unless the table says it clears it.
        reset_changes = query.clear_filters_changes(filter_keys)
        clear_changes = query.clear_filters_changes(filter_keys)
        if cls.clears_search:
            reset_changes.update(query.clear_search_changes())
            clear_changes.update(query.clear_search_changes())
        any_filter_set = any(entry["changed"] for entry in toolbar)

        if cls.child_rows_on_open and not (
            cls.has_child_rows and cls.child_rows_collapsed
        ):
            raise ImproperlyConfigured(
                f"{cls.__name__} sets `child_rows_on_open`, which needs "
                "`has_child_rows` and `child_rows_collapsed`."
            )
        if cls.has_child_rows and cls.row_detail_template_name:
            raise ImproperlyConfigured(
                f"{cls.__name__} sets `has_child_rows` and a row detail, which "
                "both claim the first cell of a row."
            )
        if cls.child_rows_on_open:
            rows = list(
                _open_child_rows(
                    cls,
                    page_obj,
                    region_id,
                    open_groups,
                    id_prefix=f"{region_id}-row",
                )
            )
        elif cls.has_child_rows:
            rows = list(
                _flatten_child_rows(cls, page_obj, region_id, itertools.count(1))
            )
        else:
            rows = [_row_dict(cls, row) for row in page_obj]
        table_layout = query.layout or cls.layouts[0]
        if table_layout == "tiles":
            for row in rows:
                row["tile"] = cls.get_tile(row["object"])
        layout_links = [
            {
                "label": label,
                "changes": query.layout_changes(name, cls.layouts[0]),
                "current": name == table_layout,
            }
            for name, label in TABLE_LAYOUTS
            if name in cls.layouts
        ]
        return {
            "columns": columns,
            # Not `layout`, which `c-panel-toolbar` has of its own.
            "table_layout": table_layout,
            "layout_links": layout_links if len(layout_links) > 1 else [],
            "header_columns": header_columns,
            "sorted_by": sorted_by,
            "announcement": announcement,
            "searchable": cls.is_searchable(),
            "search_placeholder": cls.search_placeholder,
            "rows": rows,
            "page_obj": page_obj,
            "query": query,
            "base_url": base_url,
            "page_url": page_url,
            "region_id": region_id,
            "pagination": page_links(page_obj, query),
            "hidden_inputs": hidden_inputs(request, query, exclude=("q", "page")),
            "toolbar": toolbar,
            "add_filter": [entry for entry in toolbar if not entry["shown"]],
            "clear_changes": clear_changes,
            "show_all_changes": query.show_all_changes(filters),
            "has_defaulted_filters": any(f.default for f in filters),
            "has_filters": bool(filters),
            "any_filter_set": any_filter_set,
            "clears_search": cls.clears_search,
            "can_clear": any_filter_set or (cls.clears_search and bool(query.search)),
            "exports": bool(cls.get_export_columns()),
            "export_changes": {query.param("export"): "csv"},
            "clear_search_changes": query.clear_search_changes(),
            "primary_column": primary_column,
            "secondary_columns": secondary_columns,
            "action_columns": action_columns,
            "sortable_columns": sortable_columns,
            "card_template_name": cls.card_template_name,
            "cards_when_narrow": cls.cards_when_narrow,
            "row_detail_template_name": cls.row_detail_template_name,
            "has_child_rows": cls.has_child_rows,
            "child_rows_collapsed": cls.child_rows_collapsed,
            "child_rows_on_open": cls.child_rows_on_open,
            # Empty unless a group's rows are left out, which only scripting
            # can then fetch.
            "all_rows_changes": query.all_rows_changes()
            if any(row["is_group"] and not row["is_open"] for row in rows)
            else {},
            "compact": cls.compact,
            "align_top": cls.align_top,
            "leading_columns": leading_columns,
            "has_row_actions": bool(cls.row_actions),
            "row_template_colspan": len(columns)
            - len(leading_columns)
            + (1 if cls.row_actions else 0),
            "empty_state_template_name": cls.empty_state_template_name,
            "empty_message": cls.empty_message,
            "empty_no_results": cls.empty_no_results,
            "end_note": cls.get_end_note(request, query, page_obj),
            "sheet_hidden_inputs": hidden_inputs(
                request, query, exclude=("page", "sort", *filter_keys)
            ),
            "reset_changes": reset_changes,
        }


class EntryStream(DataTable):
    """The rows of an entry stream (`EntryStreamPanel`). A stream draws each
    row through one template, so it has no columns. It takes its filters,
    noun, page size, empty messages and each entry's accessible name
    (`get_row_label`) from here."""

    #: The toolbar shows the search box. A stream's rows are computed, so it
    #: has no `search_fields`: the panel narrows its row sequence by
    #: `table_query.search` itself.
    searchable: bool = False
    clears_search: bool = True

    @classmethod
    def is_searchable(cls) -> bool:
        return cls.searchable

    @staticmethod
    def get_columns() -> list[Column]:
        return []


def _lazy_label(table: type[DataTable], row: object) -> SimpleLazyObject:
    """The row's label, computed on first use. A table with no bulk action
    never renders it (the checkbox is the only place it's read), and
    get_row_label defaults to str(row), which would otherwise cost a query per
    row on a model whose __str__ reads an un-prefetched relation."""
    return SimpleLazyObject(lambda: table.get_row_label(row))


def _row_dict(table: type[DataTable], row: object) -> dict[str, object]:
    """One row's dict, as a table without child rows renders it."""
    row_template_name = table.get_row_template_name(row)
    return {
        "object": row,
        "label": _lazy_label(table, row),
        "has_row_detail": table.row_detail_template_name is not None
        and row_template_name is None
        and table.has_row_detail(row),
        "row_template_name": row_template_name,
        "row_key": row_key_of(row),
        "row_id": "",
        "depth": 0,
        "parent_ids": (),
        "child_row_ids": [],
        "group_key": "",
        "is_group": False,
        "is_open": True,
    }


def _flatten_child_rows(
    table: type[DataTable],
    rows: Iterable[object],
    region_id: str,
    numbers: Iterator[int],
    parent_ids: tuple[str, ...] = (),
) -> Iterator[dict[str, object]]:
    """Each row's dict, followed by its descendants' in display order.
    `numbers` is shared down the recursion so every row id is unique."""
    for row in rows:
        row_id = f"{region_id}-row-{next(numbers)}"
        children = list(
            _flatten_child_rows(
                table,
                table.get_child_rows(row),
                region_id,
                numbers,
                (*parent_ids, row_id),
            )
        )
        yield {
            **_row_dict(table, row),
            "row_id": row_id,
            "depth": len(parent_ids),
            "parent_ids": parent_ids,
            "is_group": bool(children),
            # Direct children only: a grandchild names this row among its parents.
            "child_row_ids": [
                child["row_id"]
                for child in children
                if child["depth"] == len(parent_ids) + 1
            ],
        }
        yield from children


def _group_row_id(region_id: str, digest: str) -> str:
    return f"{region_id}-group-{digest}"


def _open_child_rows(
    table: type[DataTable],
    rows: Iterable[object],
    region_id: str,
    open_groups: frozenset[str] | None,
    *,
    id_prefix: str,
    parent_ids: tuple[str, ...] = (),
) -> Iterator[dict[str, object]]:
    """Each row's dict, followed by those of its descendants that are on show.

    A row in a closed group gets no dict, so nothing of it is rendered. A
    group's id comes from its key, so it is the same in every response."""
    for position, row in enumerate(rows, start=1):
        children = table.get_child_rows(row)
        digest = group_digest(table.get_group_key(row)) if children else ""
        is_open = bool(children) and (open_groups is None or digest in open_groups)
        row_id = (
            _group_row_id(region_id, digest) if digest else f"{id_prefix}-{position}"
        )
        below = (
            list(
                _open_child_rows(
                    table,
                    children,
                    region_id,
                    open_groups,
                    id_prefix=row_id,
                    parent_ids=(*parent_ids, row_id),
                )
            )
            if is_open
            else []
        )
        yield {
            **_row_dict(table, row),
            "row_id": row_id,
            "group_key": digest,
            "is_group": bool(children),
            "is_open": is_open,
            "depth": len(parent_ids),
            "parent_ids": parent_ids,
            "child_row_ids": [
                child["row_id"]
                for child in below
                if child["depth"] == len(parent_ids) + 1
            ],
        }
        yield from below


def group_child_rows(
    table: type[DataTable],
    rows: Iterable[object],
    digest: str,
    region_id: str,
    open_groups: frozenset[str] | None,
    *,
    parent_ids: tuple[str, ...] = (),
) -> list[dict[str, object]] | None:
    """The row dicts under the group whose key has `digest`, at their real
    depth, or None when no group in `rows` or under them has it.

    The group is found among the rows given, never looked up by its key."""
    for row in rows:
        children = table.get_child_rows(row)
        if not children:
            continue
        row_digest = group_digest(table.get_group_key(row))
        row_id = _group_row_id(region_id, row_digest)
        below_ids = (*parent_ids, row_id)
        if row_digest == digest:
            return list(
                _open_child_rows(
                    table,
                    children,
                    region_id,
                    open_groups,
                    id_prefix=row_id,
                    parent_ids=below_ids,
                )
            )
        found = group_child_rows(
            table,
            children,
            digest,
            region_id,
            open_groups,
            parent_ids=below_ids,
        )
        if found is not None:
            return found
    return None


def _toolbar_entry(
    request: HttpRequest, query: TableQuery, table_filter: TableFilter
) -> dict[str, object]:
    """One filter's toolbar rendering: its current values, their labels, and
    the choices its disclosure lists, each carrying the changes selecting it
    would make."""
    values = query.filters.get(table_filter.key, [])
    # A query built by hand, as tests do, carries no choices.
    choices = query.choices.get(table_filter.key)
    if choices is None:
        choices = table_filter.get_choices(request)
    labels = [label for value, label in choices if value in values]
    chip_text = table_filter.chip_text(values, labels) if values else ""

    def _choice(value: str, label: str) -> dict[str, object]:
        return {
            "value": value,
            "label": label,
            "selected": value in values,
            "changes": query.filter_changes(
                table_filter.key, table_filter.toggled(values, value)
            ),
        }

    entry: dict[str, object] = {
        "filter": table_filter,
        "values": values,
        "labels": labels,
        "chip_text": chip_text,
        "shown": table_filter.always_shown or bool(values),
        # Whether "Clear all" would change this filter's selection.
        "changed": set(values) != set(table_filter.default),
        "choices": [_choice(value, label) for value, label in choices],
        "remove_changes": query.filter_changes(table_filter.key, []),
        # A long list of options opens with a search field above it.
        "searchable": len(choices) > FILTER_SEARCH_THRESHOLD,
    }
    if table_filter.widget == "text":
        entry["text_value"] = values[0] if values else ""
    elif table_filter.widget == "range":
        ends = dict(value.split(":", 1) for value in values)
        entry["from_value"] = ends.get("from", "")
        entry["to_value"] = ends.get("to", "")
    if table_filter.widget == "grouped_checklist":
        entry["groups"] = [
            {
                "label": group,
                "choices": [_choice(value, label) for value, label in members],
            }
            for group, members in table_filter.get_groups(request)
        ]
    if table_filter.widget in ("grouped_checklist", "text", "range"):
        # These controls are forms of their own, so each carries the rest of
        # the table's state and leaves out this filter's own values.
        entry["form_hidden_inputs"] = hidden_inputs(
            request, query, exclude=("page", table_filter.key)
        )
    return entry
