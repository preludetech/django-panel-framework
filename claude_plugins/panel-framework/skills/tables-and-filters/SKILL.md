---
name: tables-and-filters
description: "How a django-panel-framework data table is declared and how it looks: DataTable and TableQuery, Column, filters, search, sorting and paging, row actions, row detail and child rows, row reordering, a tiles (picture grid) layout, sequence-backed tables, entry streams, the selection bar, and the rowDetail, childRows, tableSelection and entryStream Alpine components. Use when adding or changing a table, a column, a filter, a sort, the buttons and menu on a row, drag-to-reorder rows, a picture grid or tiles/table switch, a conversation or activity history read from the newest entry, a table footer, an empty state or the selection bar."
allowed-tools: Read, Grep, Glob, Skill
---

# Tables and filters

A `DataTablePanel` shows a `DataTable` in a card. The panel is in `panel-framework:defining-a-panel`;
the actions a table's rows and selection run are in `panel-framework:actions-and-bulk-actions`;
the quick view a row opens is in `panel-framework:dialogs-and-quick-view`.

## The table

`tables.py` holds `DataTable`, `Column` and `TableQuery`. A `DataTable` subclass sets:

- `get_queryset(request)`: the rows. It scopes the rows to what the request may see and
  `select_related`s or `prefetch_related`s every relation a column or the export reads.
- `get_columns()`: the `Column`s, left to right. A column sorts only when `sortable = True`; its
  `sort_field` defaults to `text_attr` or `attr`. A sort naming a field no sortable column owns is
  dropped, not passed to `order_by`.
- A column of numbers sets `align="right"`, which right-aligns its header, sort link and cells and
  gives digits equal width. Cards keep their label and value layout. Never right-align through
  `header_class` or `cell_class`.
- `search_fields`: the fields the search box looks in.
- `noun` and `noun_singular`: the words the caption, footer, selection bar, bulk dialogs and
  default empty messages use. Empty means the model's verbose names, which is wrong when a table
  shows a model under another name.
- `default_sort`: the `sort_field` the queryset's own ordering already applies, so that column's
  header reads as sorted and its first click flips the direction.
- `get_request_columns(request)` and `get_request_filters(request)`: classmethods that return
  `get_columns()` / `get_filters()` by default. Override them when the columns or filters depend on
  who is asking. Every request-time read (sort, filter parsing, the toolbar, chips, the column
  span) uses them; the system checks keep reading the static `get_columns()` / `get_filters()`, so
  keep the static sets valid. A request filter key that breaks the filter-key rules raises
  `ImproperlyConfigured`. When filters depend on the panel's `instance`, which a classmethod
  cannot reach, override `get_table_filters()` on the panel instead. The same key rules apply,
  and the system checks never see that list.
- A link column whose `text_attr` is a date or date-time shows it through `<c-panel-date>` or
  `<c-panel-datetime>`; never rebuild the link cell to format one.
- A time-since column is `template_name="cotton/data-table-cells/time_since.html"` with `attr`
  naming a moment. It renders `<c-panel-time-since>`, which keeps counting in the browser, so a
  polled table's marker never needs the elapsed time. A row with no value shows `empty_text`.
- `get_filters()`, `get_export_columns()` and `get_row_label(row)`. An empty export list turns the
  export off. `get_row_label` is the accessible name of a row's selection checkbox.
- `prepare_export_rows(cls, request, rows: list[Model]) -> None`: a classmethod called once per export
  chunk, before that chunk's cells are read. Set per-row attributes there, batch-loading related data
  for the chunk instead of querying per row. It runs while the CSV streams, after middleware has
  finished, so a lookup that relies on request-scoped state must scope itself. Does nothing by default.
- `empty_message`, `empty_no_results` and `empty_state_template_name`.
- `get_end_note(request, query, page_obj)`: a classmethod returning a muted line that closes the table,
  shown below the footer on the last page and under the empty-state message. Empty by default.

`TableQuery` is one table's own slice of the query string: search, sort, page and filters, all
prefixed with the table's `table_key` (`<key>-q`, `<key>-sort`, `<key>-page`). Two tables on one
page never read each other's parameters. The search term arrives without surrounding spaces or NUL
characters, so a table never cleans it. Build a link to another state of a table from the query's
`*_changes` methods, never from a hand-written query string.

A table keeps its own state through an event refresh (`refresh_events`): the same search, sort,
page and filters. A refresh or a poll never changes the address, even when the user has already gone
Back. Only the table's own links change its state; its reset link ("Clear filters", or "Clear all"
on an entry stream) still returns it to the default.

Content above the table that describes its rows (totals, a warning) goes in the panel's
`header_template_name`. It renders inside the card, above the toolbar, with the panel's
`get_context_data()`, and every response that replaces the table replaces it too. The card is
flush, so the template pads itself, around a warning's `<c-panel-callout>` too. Never override `region_template_name` to add an out-of-band
element for this.

A table's rows per page are its `page_size`, else the project setting `PANEL_TABLE_PAGE_SIZE`
(default 10). Set `page_size` only for a table that needs another count. Settings are declared in
`panel-framework:host-contract`.

`compact = True` shortens rows from `md` up, for a dense table. Cards keep their padding.
`align_top = True` sets every cell of a row at its top, the row-detail toggle's cell included, for
rows whose cells wrap to different heights. Never set `align-top` on each column's `cell_class`
instead: the framework's own cells would not follow.

`Column.has_value` drops a row's empty value from its card, never its cell from the table. A table's
own `card_template_name` ignores it.

`card_template_name` replaces the default card body below `md`, and `cards_when_narrow` shows the
cards wherever the table's own container is too narrow for its columns, including beside an open
quick view.

`field_display` resolves a field's label and value for the table and the details panel. It is
vendored from Django's admin utilities and is private: a host never imports it.

## Rows

### Row actions

`row_actions` names actions of the table's panel, in display order, and each row draws them in a
last column. Which show as buttons and which go in the row menu is in
`panel-framework:actions-and-bulk-actions`, "Triggers and buttons".

- Use it for every panel action a row offers, never a hand-written cell: it places them, names each
  after its row (`get_row_label`), draws them on cards and keeps them working without JavaScript. A
  hand-written cell is for what is not a panel action, such as a link to another page. A table that
  names no `row_actions` gains no column, and a cell of its own can read an action's URL from
  `row_action_urls`.
- Each name is an action with a `row_param`. A name that matches no action, an action without one
  and a `ReorderRowAction` raise `ImproperlyConfigured`.
- To leave an action off some rows, override its `is_offered_for_row(ctx, row)`. It runs for every
  row, so it reads the loaded row and runs no query. It only hides the control, so `handle_submit`
  still refuses a stale submit with a reason.
- An action with its own `trigger_template_name` draws that template on the row, with the row's URL
  as `action_url` and its accessible name as `aria_label`.
- Cards show the same buttons and menu, so a `card_template_name` template draws none of them. A
  row drawn from a row template has no actions.

### Row detail

`row_detail_template_name` renders a template under each row, behind a toggle (a disclosure below
`md`). `has_row_detail(row)` hides the toggle for a row with nothing to show. The `rowDetail`
Alpine component runs the toggle: it finds the detail element named by the button's
`aria-controls`, flips its `hidden` and sets the button's `aria-expanded`. Without JavaScript the
detail shows.
A swap of the region closes every row. A poll and a list's `refresh_events` refresh open again
the rows that were open.

### Child rows

Child rows are for a hierarchy shown in one table, a course outline or a folder tree.
`has_child_rows = True` with `get_child_rows(row)` nests full rows under a group row.

- A group row carries the row-detail chevron (`size-8`, `aria-expanded`, `aria-controls` naming
  its child rows once the page holds them) beside its title. Its children are the indented rows
  under it, open by default. `child_rows_collapsed = True` starts every group closed, nested groups
  included.
- A table keeps every row in the page, so every row shows without JavaScript, unless it opts in with
  `child_rows_on_open = True`. An opted-in table leaves a closed group's rows out and fetches them
  when the group is opened; opt in when the hidden rows make the page slow. It needs
  `has_child_rows` and `child_rows_collapsed`, or rendering raises `ImproperlyConfigured`.
- `get_group_key(row)`, required by `child_rows_on_open`, must be unique among the table's groups,
  so a record placed twice has two keys, and stable: the same on every request while the rows that
  put the group there exist.
- A test or script that reads child rows from an opted-in table's page requests
  `?<table_key>-all=1`.
- A cell, card or note-row template in an opted-in table follows its group's state: an element with
  `data-group-row="{{ group_id }}"` binds `x-show` to `whileClosed` or `whileOpen`, with `x-cloak`
  on the one that does not match `group_open`, and a button with the same attribute opens the group
  with `x-on:click="openGroup"`. Use them on group rows only. The worked example is
  `tests/templates/panel_framework/test_on_open_cell.html`.
- An empty group shows its note as a child row. A note row is `get_row_template_name(row)`, not a
  column: the template replaces the row's cells from the primary column to the last, and renders
  with `object` and `row`. A note has no checkbox and no row detail.
- Child rows cannot be combined with `row_detail_template_name`, and a table with child rows
  cannot have bulk actions. The framework raises `ImproperlyConfigured` for both, on render.
- The `childRows` Alpine component runs the chevrons. Its state is a map of closed rows. A
  group's chevron names its own row in `data-row`, and a child row names every group above it in
  `data-parents`, so closing a group hides all its descendants and reopening it restores each one
  as its own group left it. The ids travel in data attributes because the CSP build of Alpine
  passes no arguments. There is no transition: a table row's display cannot animate. One instance wraps
  the table and the card list, so both read the same map. A swap of the region starts a fresh
  instance. In a table that has not opted in, it puts back the groups the reader toggled, remembered
  per region id until the page is left; a row id the new region lacks is dropped, and an untoggled
  group takes the table's starting state. In an opted-in table the server renders each group's state,
  from the open groups the swap's request names.
- The worked examples are `StubChildRowsDataTable`, `StubCollapsedChildRowsDataTable` and
  `StubOnOpenDataTable` in `tests/stub_panels.py`, with `compact = True` in `StubCompactDataTable`.

### Row reordering

`reorder_action` names a `ReorderRowAction` of the table's panel, and whoever may run it moves rows
by a handle. The action is in `panel-framework:actions-and-bulk-actions`.

- Use it for a short, ordered list: the table does not page, so every row loads on one page.
- Order `get_queryset` by the stored position. That is the only order the table shows, so
  `panel_framework.E013` refuses a sortable column or a `default_sort`. It refuses
  `has_child_rows` too.
- At least one of the action's `success_events` must be an event that refreshes the table (the
  panel's `refresh_events`, or the list section's or its tab's), so the saved order shows. Without
  one, rendering raises `ImproperlyConfigured`.
- `is_row_reorderable(row)` withholds a row's handle. Other rows can still be dropped beside it.

### Sequence-backed tables

A table whose rows are computed, not stored, has its panel override `get_row_sequence(request)` to
return a list of row objects. A list section's tab sets `ListTab.row_sequence` instead, and returns
`[]` from `ListTab.bulk_actions` when the section has bulk actions. `get_queryset` stays a `QuerySet` for every other table. Such a
table pages, shows its empty state and may declare filters, nothing more: no `search_fields`, no
sortable column and no export columns, and `noun` and `noun_singular` must be set because there is
no model to name them. An entry stream may also have a search box ("Entry streams"). The panel
class checks this when it is defined. A sequence table has no bulk actions either; that, like child
rows with bulk actions, raises on render whether or not the user may run them.

Filters on a sequence table show in the toolbar like any other, but the framework has no queryset
to narrow, so a filter's `apply` is never called. `get_row_sequence` reads the validated selection
from `self.table_query.filters` (a filter's key to its values, absent when nothing is selected)
and returns only the rows it keeps. Use `ChoiceFilter` with no `lookup`, and `ToggleFilter` for an
on/off switch. Set `empty_no_results` for the message shown when the filters leave no rows. The
worked example is `StubFilteredSequenceTablePanel` in `tests/stub_panels.py`.

### One list over several models

A `ListViewConfig` lists rows from more than one model by setting `models` to the model classes and
overriding the config's `get_row_sequence(request)` to return the merged, ordered rows. It is a
sequence table: the table sets `noun` and `noun_singular`, and has no search, sorting, export or
bulk actions. The section has no `model`.

- A row is named by `RowKey(model_label, pk)` (`panel_framework.row_keys`), written
  `app_label.model:pk`. `RowKey.of(instance)` builds one and `RowKey.parse(text)` reads one. A row's
  link uses `{row_key}` in `Column.url_path_template`; a cell template uses `{{ row.object|row_key }}`.
- `get_instance` finds a key's row through `get_model_queryset(request, model)`, then `check_access`.
  Override `get_model_queryset` to scope each model; the default is all of its rows. A malformed key,
  a model outside `models` and a row outside the scope are a 404.
- `has_row_detail(row)` decides the detail per row, so it tells the models apart by `isinstance`.
- A row action limited to one model sets `row_model`; see `actions-and-bulk-actions`.

## Tile layout

`layouts` on a `DataTable` lists how it can be drawn, `"tiles"` (a grid of pictures) and `"table"`,
and a fresh visit shows the first one listed. Listing both gives the table its switch, so never
build one.

A tile is the picture and meta line that `get_tile(row)`, a static method, returns as a `Tile`,
under the primary column, which must be a link. `get_queryset` preloads whatever `get_tile` reads.

A tile draws no other column, no row buttons and no row detail, and no system check reports the
loss. List `"table"` too when people need any of them. A table with `reorder_action`, child rows or
note rows cannot list `"tiles"`.

The full rules are under "Tile layout" in the package's `docs/reference.md`. The worked example is
`TileLayoutExampleTable` in `panel_framework/reference.py`.

## Entry streams

`EntryStreamPanel` shows computed rows as entries in time order, the oldest at the top, in a box that
opens at its end, or at a target entry. Its `data_table` is an `EntryStream`, which has no
columns, and `entry_template_name` draws each row (`object`, with `entry.label`).

- It is a sequence table (above): `get_row_sequence` returns the rows newest first and applies the
  filters. The panel takes its `len()` and front slices, so make `len()` a count; a queryset's
  loads every row.
- Give a history people look things up in a search box with `searchable = True` on the
  `EntryStream`, never `search_fields`. `get_row_sequence` must then narrow its rows by
  `self.table_query.search`, or the box does nothing.
- `get_entry_time(row)` returns the aware datetime the rows are sorted on. Each row needs a `pk` or
  is a model instance, since the row key names its element.
- Set `get_row_label`, the entry's accessible name, and `get_poll_row_marker` for anything that
  changes in place.
- Choose an entry's side and surface with `get_entry_placement` and `get_entry_background`, never
  with classes of your own.
- Long content is a `data-entry-short` part and a `data-entry-full hidden` part plus
  `panel_framework/partials/entry_toggle.html` with `label=entry.label`. Extra content is one
  `<c-panel-entry-disclosure>` per entry. Write no script for either.

It departs from the table rules on purpose: entries are boxed, "Load older" replaces the numbered
pager (the count reads "Showing the newest N of M"), and every poll swaps in place, so there is no
prompt above the card. A project adds none of these back.

Use a target entry to let a reader go from a narrowed stream, or from a link, to one entry with
its neighbours around it. The address names it by row key as `<table_key>-entry`.

- Override `get_row_position(row_key)` on the panel, or the stream opens at its end as if no
  target were named. It returns how many rows of `get_row_sequence`, under the same search and
  filters, are newer than that one. It counts them without loading them.
- The key comes from the address. Return `None`, never raise, for one that is malformed, gone or
  outside what the request may see.
- Offer the link by including `panel_framework/partials/entry_target_link.html` in the entry
  template, with `text` and `label=entry.label`. It clears the search and filters. A hand-written
  link would lose its progress state, its failure toast and the return by Back.

A poll, a refresh and "Load older" send `X-Panel-Oldest-Entry`, naming the oldest entry showing, so
the server keeps it on screen as new ones arrive. A request without it (a page load, a search or
filter change, a target link) starts a new view; `continues_view` tells them apart.

The `entryStream` component keeps the reader's place and what they opened through swaps and offers
new entries with a button. An override keeps the hooks in `panel_framework/CUSTOMISING.md`,
"Overriding an entry stream". The worked example is `StubStreamPanel` in `tests/stub_panels.py`.

## Layout rules

An entry stream has its own paging and boxes (see "Entry streams").

- The footer states the entry count at the left, in line with the pager, on a single-page table
  too ("12 records", "Showing 1–10 of 80 records"). It renders from `entry_count`, so a table
  never writes its own. A paged `<c-panel-table>` uses the same footer, never a bare pager. A list
  that holds more records than it shows is paged with it, never stopped at "Showing N of M".
- An empty table shows `<c-panel-empty-state>` inside the data table's empty row, which carries
  `hover:bg-transparent` so the empty state takes no row hover.
  The "nothing yet" state shows `empty_message`, and under it the table's create action when
  exactly one action has `creates_record`, counting those of the list page, tab or panel that the
  viewer may use, row actions and those with a `get_disabled_reason` text aside. The framework draws
  that button, so a table gets it by setting `creates_record` on the action. "No results" states
  draw no create button, and an `empty_state_template_name` replaces the whole state, button
  included.
  When a search or filter leaves no rows, the reset link reads "Clear filters" on a data table
  that declares filters and "Clear search" on one that has only `search_fields`. On an entry
  stream it reads "Clear all" and clears the search and the filters together, as the stream's
  toolbar "Clear all" does. The table's context carries `clears_search` and `has_filters` for
  this, so a custom empty-state template reads them, never the request.
- Every empty message is `<c-panel-empty-state>`: full size where it stands in for a whole panel
  body or table, `size="compact"` for a line inside a panel that holds other content. No template
  writes its own muted "No … yet" paragraph. The component owns its padding, and the row or card
  that holds it adds none.
- A table with no rows draws no "Select all on this page", on cards or in its header row.
- On cards, "Select all on this page" is the header of the card list. It sits above a full-width
  rule that separates it from the first card, as column headers sit above a table's rows.
- A table that scrolls sideways in its own region pins its row-header column (`sticky left-0`)
  from `sm` up only. Below `sm` the whole table scrolls, the row header with it. Every table in
  that region scrolls or wraps; none clips its last column.
- A person column renders `<c-panel-person-link>`. In a table cell a link with an email line keeps a 21rem floor
  (`[td_&]:min-w-84`), so an ordinary two-word name and a 30-character email stay whole beside
  wide sibling columns; a longer one still truncates. A name alone keeps a smaller 14rem floor
  (`[td_&]:min-w-56`), enough for an ordinary two-word name beside the avatar chip. A host adds no
  width classes to its person cell; to opt one cell out, it passes `[td_&]:min-w-0!` in the
  component's `class`. A card is not a cell, so the floor does not reach it.
- A record a list cannot show a figure for is a row like the rest, in its place in the list's
  order. A short warning takes the place of the figure or bar, as a `<c-panel-callout-text>`
  (`panel-framework:components-and-templates`, "Callouts by place"). It is never a callout above
  the list.
- A list of records in a panel is rows that share one shape: the name in `font-medium`, the detail
  under it in `text-sm text-muted`, the figure at the end in `tabular-nums`. A progress bar in a
  row is `<c-panel-progress-bar size="small">`, with the percentage in a fixed-width,
  right-aligned span so the figures of stacked rows line up. Values are never joined into a
  sentence with dashes, and one word names a relation everywhere.
- A numbered list with an action on each entry is a data table inside `.panel-data-table`: one
  `<tr>` per entry with its number, title and type in cells and its action in a
  `<c-data-table-actions>` cell, spaced by the table's own row padding. It is never a flex list
  with a button at the far end. A short list of records the user adds to, edits and removes is an
  `EditableListPanel`, not a hand-built table.
- A row of figures is `<c-panel-stat-row>`, a grid at every width, so the labels line up.

## Filters

`filters.py` holds the declared filters. Each is a `TableFilter` with a `key`, a `label` and a
`lookup`. `children`, `all`, `entry` and `layout` are reserved keys, as `q`, `sort`, `page` and
`export` are: each names one of the table's own query parameters.

- `ChoiceFilter`: a fixed, or per-request, set of choices. Each value is read as the lookup field's own
  type, so a boolean field takes `"true"` and `"false"`; never subclass it to convert values.
- `RelatedChoiceFilter`: choices from another model's rows. Its `get_queryset` is scoped the same
  way the table's is, so a value outside the scope is invisible and dropped.
- `BooleanFilter`: an on/off toggle that narrows by a field when its value is `"1"`.
- `ToggleFilter`: an on/off switch that narrows nothing itself; the table reads it from its query.
- `PeriodFilter`: rows whose date field falls in the last N calendar days, today included, counted
  from midnight in the project's time zone.
- `TextFilter`: rows whose field contains the typed text, case ignored; one value, blank or NUL
  dropped.
- `NumberRangeFilter` and `DateRangeFilter`: rows whose field lies between a typed From and To,
  either end optional. The ends travel as `from:<v>` and `to:<v>` values of one parameter, because
  blank values are dropped before `validate` and a lone To would otherwise read as a From. A From
  later or larger than the To is refused in the browser before it is sent, with a message under
  To. One written into the address drops the filter, and a number end too large for a float is
  dropped. The ORM gets an `int` or `float` (never a `Decimal`) or a `YYYY-MM-DD` string.

`widget` picks the control: `"chips"`, `"select"` or `"grouped_checklist"` (checkboxes under the
headings `get_groups` returns, for a filter with many values), or `"text"` and `"range"` for free
input. A free-input filter has no choices and always renders in the toolbar, "Add filter" and the
phone sheet; the `rangeFilter` Alpine component copies each visible From/To input into its named
hidden input. `chip_text(values, labels)` words an applied chip: override it for a filter whose
chip is not `Label: value`. `multiple = False` makes a filter
single-select. `always_shown` draws the filter with no value set; otherwise it appears once
applied or opened from "Add filter". A filter with a `default` always has a selection, so its chip
has no remove control and "Clear all" returns it to the default. A value that fails `validate`
(guessed, stale, out of scope) is dropped, never an error.

Filtering and sorting both return to page 1.

### Filter and sort rules

- A filter dropdown is a `<details>` whose `<summary>` carries `list-none marker:hidden
  [&::-webkit-details-marker]:hidden` and ends in `<c-icon name="dropdown">`, never the browser's
  triangle. A group nested inside a popover carries no `surface`: the popover is the one box.
- On a phone, Filter and Sort are two controls in the toolbar. Filter opens the filter sheet
  (selects and grouped checklists, one group per facet, never a chip cloud; chips show the values
  already applied). Sort opens a menu of columns; choosing the active column again flips its
  direction.
- Without JavaScript the phone filter sheet stays closed on load behind the Filter control, a
  disclosure that works without script; opened, the filter form shows in flow under the toolbar.
  The table comes straight after the toolbar until then.
- A filter with more than `panel_framework.tables.FILTER_SEARCH_THRESHOLD` (8) options opens with
  a search field above its options, in the popover and in the filter sheet. Typing narrows the
  options by label, case ignored, and hides a group with no option left. The `filterSearch` Alpine
  component runs it. A popover's option list scrolls inside the popover.
- A filter popover stays inside the window: the `filterPopover` Alpine component on
  `<c-panel-filter-toggle>` shifts it left when it would cross the right edge.
- Controls that belong together sit together: Filter next to Sort, the search field next to its
  filters, each sized to its content.
- From `md` up the toolbar is one row: search, filters, "Add filter", "Clear all" and Export.
  Below `xl` the search field shrinks, from 22rem down to 10rem, before anything wraps. From `xl`
  it keeps its 22rem, so its placeholder reads in full, and the filters wrap to a second row when
  they do not fit.

## Selection bar

The selection bar shows only while rows are selected or a bulk run is going. It has one position
at every width: it replaces the whole toolbar above the table and sticks under the site header
while the page scrolls. From `md` up it is one row at the toolbar's height. On a phone it may be
taller than the toolbar. Search, filters and export are out of reach until the selection clears.
Every control stays inside the bar at 375px.

- Actions are ghost, text-only, `size="small"` buttons.
  The first `panel_framework.panels.PROMOTED_BULK_ACTION_COUNT` (4) permitted non-destructive
  actions, in registration order, get a button each from `lg` up.
- On a phone the bar lists every action, one per line, each starting at the same left edge under
  the count, destructive ones last in error text. There is no "More" menu on a phone; the bar
  scrolls when the actions run past its height.
- From `md` to `lg` every action, promoted ones included, sits under "More", so the bar holds the
  count, "Select all N", More and Clear on one row.
- From `lg` up, every action without a button sits under "More". A destructive action
  (`BulkAction.destructive`, a `variant` of `"error"`) never takes a button: it is last in the
  menu, in error text, under a rule when a non-destructive entry sits above it.
- More is a `<c-dropdown-menu>`. Without JavaScript it is a `<details>` with the same panel, rule
  and error tone, never a row of loose buttons.
- The count reads "N selected". "Select all N" (a `variant="link"` button) selects every row the
  filters match, and reads "Deselect all" once it has. "Deselect all" empties the whole selection,
  as Clear does; it does not go back to the rows ticked before. "Clear" empties the selection and
  sits alone at the right edge.
- Changing page, sort or filters clears the selection.
- A bulk result states counts: the headline "N records changed", then one line per skip reason
  ("N records already up to date"). It names only the rows that failed, never the skipped ones.

### The `tableSelection` component

`tableSelection` is the Alpine component on the table's region. It reads the total and page row
counts from the selection bar's `data-total-count` and `data-page-count`, and removes the
`data-selection-bar-pending` attribute that keeps the stylesheet hiding the bar until Alpine has
started; from then on `x-show` decides.

- `count` is the number of selected rows. `mode` is `"keys"` (submit the ticked rows) or
  `"all_matching"` (submit every row the filters match, minus the keys in `excluded`). The mode
  travels in a hidden input that belongs to the bulk form alone, never the search form in the
  toolbar.
- The bar is visible while there is a selection or a background run. The toolbar and the bar swap
  through one bound class and style so they change in the same frame.
- A background run started from the table lives in the `bulkRuns` Alpine store, keyed by the
  region's id, because every region swap rebuilds this component. While one runs, the count line
  reads "<label> is running…".
