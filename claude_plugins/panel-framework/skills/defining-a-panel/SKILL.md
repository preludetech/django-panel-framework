---
name: defining-a-panel
description: "How to declare a django-panel-framework page: Panel, PanelStack, TabSet, EditorLayout, DataTablePanel, EntryStreamPanel, InstanceDetailsPanel, EditableListPanel and a live FormPanel with a preview beside it; ListViewConfig, ObjectViewConfig and InstanceView; PanelContext and ctx.once; LazyBodyPanel and PanelBodyTooLargeError; the page header; and the rules for what sits on the canvas and inside a panel. Use when adding or changing a panel, a section's list or record page, a page header, a lazy panel, an editor page that saves as the user types, or the layout of a card."
allowed-tools: Read, Grep, Glob, Skill
---

# Defining a panel

A page is declared, not templated: a `Panel` subclass says what the page holds, a view config says
where it is mounted. This skill covers both, then the layout rules every panel follows. What the
host must provide first is in `panel-framework:host-contract`.

## Panels

`panels.py` holds the shapes. A `Panel` subclass is a definition: `model`, `fields`, `children`,
`template_name`, `refresh_events`. An instance is bound fresh per request from a `PanelContext`,
and the instance is what renders, so a definition holds no request state.

- `PanelStack`: its children, one under another.
- `TabSet`: its children as tabs. A tab shows the numbers its panel returns from
  `get_tab_counts()`, a sequence of `TabCount(count, label="")`, as in `TabCount(2, "open")` and
  `TabCount(3, "closed")`. A panel that defines only `get_tab_count()` shows that one number
  with no label.
- `EditorLayout`: up to three children as a rail, a main area and a pane, named by the keys `rail`, `main` and `pane`. They sit side by side when the layout itself is wide enough (a container query: three areas from `@6xl`, two from `@4xl`) and stack in that order otherwise. Without a shown `main` the layout is hidden, and a rail or pane that is not shown leaves its area out. A key other than those three, or no `main`, fails `panel_framework.E011`. Each child is addressed under `__areas/<name>`. Put the layout in `<c-panel-page width="full">`: the default page width leaves too little room for three areas. See "Editor pages" below.
- `DataTablePanel`: a data table in a card. Its table, columns, filters and selection bar are in
  `panel-framework:tables-and-filters`. Filters that depend on the page's record come from the
  panel's `get_table_filters`, described there.
- `EntryStreamPanel`: computed rows as entries in time order, opened at the newest or at a target
  entry the address names, such as a conversation. A search box, and `get_row_position` for the
  target entry, are in "Entry streams" in `panel-framework:tables-and-filters`.
- `InstanceDetailsPanel`: the `fields` of the bound instance, read-only, or editable with
  `editable = True` and a `form_class`. `InstanceDetailsPanel.detail_row(label, value, kind)`
  builds one row. `kind` is `"text"` (default, an already formatted value), `"boolean"`,
  `"badge"` (a `StatusBadge`), `"date"` or `"datetime"`. Use `"datetime"` for a moment in time:
  it shows the time of day as well as the date, where `"date"` shows the date alone. It takes a
  datetime, never a string.
- `EditableListPanel`: a short list of the entries that belong to the page's instance, each with
  Edit and Remove, and one Add trigger. A subclass sets:
  - `form_class` (or overrides `get_form_class()`) and `parent_field`, the foreign key from the
    entry to the page's instance;
  - `empty_message`;
  - `refresh_events`. `panel_framework.E009` fails without it, since the list would never show a
    change;
  - `noun`, which names an entry in the dialogs;
  - `max_entries`, which caps the list. The cap line replaces the Add trigger;
  - `layout`, `"list"` (default) or `"table"`;
  - `reorder_action_class`, an `EditableListReorderAction` subclass that lets people put the
    entries in order (`panel-framework:actions-and-bulk-actions`, "Editable lists"). The `"list"`
    layout only: with `"table"` the panel raises `ImproperlyConfigured`. `get_entries()` returns
    the entries in the stored order.

  It implements `get_entries()` and `get_summary(entry)`, which returns an
  `EditableListSummary(title, detail, body, image_url)`.
  `detail` is a muted line under the title. `body` is plain text under it, with its line breaks
  kept. `image_url` is a small picture before the title; when any entry has one, the others draw
  a placeholder. All three are optional.

`fields` names must be a field, property or method on `model` (`panel_framework.E001`), and a panel
that sets `fields` sets `model` (`panel_framework.E002`). Every value in `children` is a `Panel`
subclass (`panel_framework.E003`). The full list of checks is in `panel-framework:host-contract`.

The package's own examples are in `tests/stub_panels.py` (`StubPairStack`, `StubDetailsPanel`,
`StubEditableListPanel`, `StubCappedEditableListPanel`) over the models in `tests/stub_models.py`.
The reference page shows each component rendered.

### Editor pages

An editor page is an `EditorLayout` whose `main` is a `FormPanel` with `live = True` and whose `pane`
is a preview of what the form edits.

- A live `FormPanel` saves as the user edits, with no Save click. It still takes its inline action,
  `inline_form_id` and the `panel_form_before` and `panel_form_after` blocks as a plain `FormPanel`
  does. What its action may do is in `panel-framework:actions-and-bulk-actions`.
- The preview is an ordinary `Panel` with `refresh_events` naming the event the form's action
  fires on success (`success_events` on an `EditAction`, `build_hx_trigger` on a custom action). The
  save fires it and the preview fetches itself again. A live panel never lists an event its own
  action fires, since it would replace itself mid-typing: that raises `ImproperlyConfigured`.
- A panel with `refresh_events` keeps its current render until the new one swaps in, and a burst of
  saves never lets an older render land after a newer one. A request inside the panel (a form POST,
  a dialog GET) is not aborted by its refresh.
- A live panel raises `ImproperlyConfigured` when its form has a `FileField` and when its inline
  action is an `EditAction` that sets `success_message`.

## Polling a panel

Set `poll_seconds` (`None` or a positive integer, `panel_framework.E012`) on a panel or a `ListViewConfig` to poll its region
while the tab is visible, and `poll_prompt_label` (default "New items") for its button and
announcement. It is independent of `refresh_events`.

- `get_poll_marker()` returns a string that changes when there is something new. A `DataTablePanel`
  hashes the first page's row keys under the current filters, plus the count. A poll sends the
  marker it last saw, and an unchanged one gets a 204.
- `get_poll_row_marker(row)` on a `DataTablePanel` returns a value that changes when a row on the first
  page changes in place, for example a status. It is empty by default, so the marker follows the row
  keys and the count alone.
- A list section sets `poll_seconds` and `poll_prompt_label` on its `ListViewConfig`. Its
  `get_poll_marker(rows, count)` defaults to the first page's row keys and the count; override it
  when a row shows something its key does not, and build the string with `poll_marker_digest(parts)`.
- On the first page with no search and no filter (`swaps_poll_in_place()`) the region swaps in place,
  as for a `refresh_events` refresh, out-of-band parts included, and open row details stay open.
  Anywhere else the panel shows a `poll_prompt_label` button above the card, and clicking it loads
  the first page with the filters kept. An `EntryStreamPanel` swaps every poll in place.
- New items are announced once through a polite `role="status"` element rendered with the panel.
- Audio or video playing in the region (a row detail's voice recording, say) is not cut off: no
  poll is sent and no poll's answer is swapped in until playback pauses or ends. A `refresh_events`
  refresh and the prompt's click still replace the region.
- Polling stops when the session ends (401, `HX-Redirect`, or a redirect to another path), and
  pauses while the tab is hidden or a modal dialog is open. Write no polling code in a project.

How the live form saves, its status line and its navigation guards are in `docs/reference.md`
under "Live mode"; read it rather than copying it here.

### Context

`PanelContext` (`context.py`) carries the request, the bound instance and the list-level scope.
`ctx.once(key, load)` reads a value once per request: a dialog's hooks each ask for the same row,
and only the first ask reaches the database. The key names everything the value depends on,
because every context of the request shares the store. A `load` that raises stores nothing.

New fields on `PanelContext` have a default, so an existing subclass keeps working.

### Lazy panels

`LazyBodyPanel` (`lazy_panels.py`) is for a body that costs a gather. The first render is a
skeleton that fetches the body; `get_loaded_context()` runs only on that fetch.

- `load_label` is the link text a browser without JavaScript follows.
- `skeleton_shape` and `skeleton_lines` shape the skeleton.
- A body that is too large raises `PanelBodyTooLargeError` (`errors.py`) from
  `get_loaded_context()`; the region shows the error's message in place of the body.
- `show_as_of = True` draws "As of <time>" above the loaded body (`partials/as_of.html`, the
  `as_of` block of `panels/_lazy_region.html`). Use it when the data is gathered or cached: return
  the time it was computed, as an aware datetime, under `"as_of"` from `get_loaded_context()`.
  Without one the stamp is the render time, which is wrong for older data. `None` (nothing
  computed yet) shows the body with no stamp. A naive or non-datetime value raises.

## Views

`views.py` holds the page configs. Each section is a class that subclasses one of them and is
mounted through `panel_framework_view`.

- `ListViewConfig`: a section's table page, with its quick view. It declares `list_view` (the
  table panel) and a `table_key`. Without a `table_key` it fails `panel_framework.E004`.
  A list section with several tables overrides `get_tabs(request)` to return `ListTab`s, in
  order, and leaves `list_view` unset. A `ListTab` holds `name` (the URL segment, unique in the
  section), `label`, `list_view`, `table_key`, `actions` (a callable from the request to that
  tab's action instances), `refresh_events`, `model` (on a section whose `models` lists several, the
  one model the tab's table covers: its rows come from the tab's own `list_view` queryset, not
  the section's mixed rows) and `subtitle` (replaces the section's on that tab;
  `None` keeps the section's, `""` shows none). The first tab is served at the section's own URL,
  the others at `<section>/__tab/<name>`; an unknown name is a 404. Give each tab its own
  `table_key`, so search, filter, sort and page state are never shared. A header action shows
  only on the tab whose `actions` returns it. The tab row sits at the foot of the page header
  band, and a click swaps the whole `#main-content`, since the header's actions change with the
  tab. With no tabs, or one, the section is the single table from `list_view`, `table_key`,
  `get_actions` and `refresh_events`. `get_cell_context` is shared by every tab. A tab's
  `bulk_actions` (a callable from the request) replaces the section's `get_bulk_actions` on that
  tab, and `row_sequence` gives the tab computed rows (see `panel-framework:tables-and-filters`). A section's own `get_action` does not resolve on a tab: a tab's actions come from
  its `actions` callable.
- `ObjectViewConfig`: one record's page. Its `InstanceView` subclass names the root `panel`,
  usually a `PanelStack` or `TabSet`, bound to the instance on every request.
- `InstanceView`: `get_actions()` holds the actions that belong to the instance as a whole and
  owns their URLs. `get_header_actions()` picks which of them the page header draws at the right
  (all, by default), and `get_title_actions()` which it draws directly after the title (none, by
  default; see "Page header"). An action in neither stays reachable, so a Settings panel can offer
  it instead.
  `header_refresh_events` names the domain events that make the header (stats and tab counts)
  fetch itself again.
- `ListViewConfig.get_instance_redirect(request, pk)` returns the pk of the row that replaced a
  missing one, or `None` for a 404. A GET or HEAD of any path under the old instance then lands on
  the replacement. Scope the lookup to what the request may reach: `pk` is the raw URL segment.
  Don't override `get_instance` to serve another row under the old URL. `docs/reference.md`,
  "Redirecting a replaced instance", has the responses.
- Back or Forward to a path that raises `Http404`, such as a deleted record's page, shows
  `views/not_found_view.html` inside the shell with a 200. A host adds nothing for it.
- `StatusBadge` and `HeaderStat`, from `get_status_badge()` and `get_stats()`, feed the header;
  `get_subtitle()` returns one muted line under the heading. `get_document_heading()` returns the
  first segment of the browser tab title: the instance label by default. When it differs from the
  label, `#instance-header` carries `data-keeps-document-title` and a rename leaves the tab title
  alone.

### Scoped interfaces

An interface that works inside one scope at a time (a tenant, team or project) passes a
`ScopeConfig` (`panel_framework.scoping`) to `panel_framework_view(..., scope_config=...)`. The URL
carries the scope's slug under `ScopeConfig.url_kwarg`, and `url_name` is the route that carries it.

- The slug is matched inside `accessible_to(user)`, so an unknown slug and one the user cannot
  reach give the same 404. The scope is set on `request.<request_attr>`; a view or panel reads it
  from there.
- A section's `get_queryset` filters by that scope. A panel raises `ScopeDenied` (an `Http404`)
  for an object that exists but belongs to another scope; a scope switch then lands on the
  section's list instead of a 404.
- A scoped interface mounts two URLs: the `panel_framework_view` route with the slug, and a bare
  root served by `scope_root_view(request, config=..., scope_config=..., url_name=...)`, which
  redirects to the remembered scope or the first accessible one.
- An old unscoped path is redirected by `scope_redirect_view`, mounted on a route that captures
  `path_string`, ahead of the scoped route. It shares the root's scope choice.
- An empty path redirects to the first section `first_visible_section` finds, so a scope whose
  sections are all hidden from the user is a 404.

`ScopeConfig`'s fields, the create settings and the switcher are in `docs/reference.md` under
"Scoped interfaces"; read it rather than copying it here.

### Menu and paths

`in_menu = False` on a section keeps it out of the menu while its paths still resolve. Use it for
a record reached from another section's page rather than from a list. Ask
`section.is_in_menu(request)`, which also applies `is_visible` and `is_available`; the menu and
`first_visible_section` both use it. The default is `True`.

Name a `menu_parent` on such a section when a menu item should stay marked on its pages, usually
that of the section its records are reached from (`SectionConfigBase` in
`panel_framework/sections.py`). A name no section has raises `ImproperlyConfigured`. A scope switch
never stays on a section outside the menu: it lands on the parent's list when the menu shows the
parent in the new scope, and otherwise on the first section the menu shows.

A section can show a count beside its menu label. `get_menu_count(request)` renders it with the
page. `get_menu_count_url(request)` names a view that returns the count as a fragment, polled every
`get_menu_count_poll_seconds()` and reloaded on each event `get_menu_count_events()` names; that
view returns `menu_count_fragment(request, section, count)`. `get_menu_count_tone(request)`
returns a `panel-status-badge` tone (`success`, `warning`, `error`, `info` or `muted`) and shows the
count as a badge of that tone, with nothing shown for zero. The default `None` shows the count as
muted text. Any other value raises `ImproperlyConfigured`.

A section with `list_view = None` has no list page. Its bare list path is a 404 when
`in_menu = False`, and raises `ImproperlyConfigured` when the section is still in the menu.

`ListViewConfig.get_back_link(request, instance)` returns the `(label, url)` an instance page's
back link goes to, or `None` for the section's own list (the default). Override it when the
record is reached from another page's row, so going back returns the reader to that page.

## Page header

`<c-panel-page-header>` states each fact once.

- Its `badge` slot carries a state only when it differs from the default (Inactive, Pending).
- Stats stay out when the tabs already count them.
- Each action lives with the thing it changes. The header holds only instance-wide actions, in
  two places:
  - An action that changes what the title says, such as editing the record's name, comes from
    `get_title_actions()`. It draws as a text button directly after the title, before the badge,
    opens a dialog, and sets `accessible_name` to say what it edits ("Edit course name"), starting
    with its visible label. Leave it out of `get_header_actions()`, whose default returns every
    action, or it draws twice. The record then has no Settings panel for its name.
  - Every other one comes from `get_header_actions()` and sits at the right of the band.
- A list page's header, a record page's header and a panel header draw their buttons and then a
  "More" menu for the rest. Which action goes where is in
  `panel-framework:actions-and-bulk-actions`, "Triggers and buttons". Title actions are never in the
  menu. A template that writes its own header gets the same split from
  `{% render_header_actions actions ctx menu_key %}` (`panel_tags`) in the header's actions slot,
  with a `menu_key` unique on the page.
- History is a tab, never a header action or a More menu item. A record's history is a tab of its
  `TabSet`. A list's history is a `ListTab` beside the list's own, with `row_sequence` when its rows
  are computed.
- A page template that writes its own `<c-panel-page-header>` passes title actions in the
  `title_actions` slot, never inside `title`: the heading holds the title text alone, which a
  rename replaces.
- A list page opens with its heading and its toolbar, so the list starts at the top.
  `ListViewConfig.get_subtitle(request)` puts one or two short sentences of plain text under the
  heading. Longer help is a `HelpAction(title, body_template_name)` (`panel_framework.actions`)
  among the list page's or tab's actions: a "?" beside the heading opens your body template in a
  dialog.
- The browser tab title reads "<heading> — <scope> — <site>" and names each thing once. A record
  page whose record is the current scope names the page in its first segment, through
  `get_document_heading()`, instead of repeating the scope's name.

The mobile navigation toggle (`partials/panel_toggle.html`) is the first item in the heading's
row, at the left of the `<h1>` and centred on it. It comes from
`<c-panel-page-header panel_toggle="true">` or from the `_main_base.html` header band, never from
a row or wrapper of its own above the heading.

Every page in an area built on panels has the same three layers: the header band
(`.panel-surface`, the heading and its toggle), the canvas (`.panel-canvas`) and the cards on it.
A page whose body another app renders is wrapped in that structure, its content inside a
`<c-panel-card>`; it never fills the content column bare. Better still, its job becomes a panel
with framework actions that call the other app's forms and flows. The exception is a step on the
way in, such as set-password or reauthenticate: it keeps an entrance layout, a centred heading
and a full-width button with no shell, so the person finishes the step before anything else is
offered.

## Layout inside a panel

- Everything on the canvas sits inside a box: a `<c-panel-card>`, a boxed `<c-panel-stat-tile>` or
  a table panel. The canvas holds boxes and nothing else. `<c-panel-callout-page>` is a box of its
  own, for a notice about the whole page or account
  (`panel-framework:components-and-templates`, "Callouts by place"). A `<c-panel-callout>`, a date
  line ("Figures as of..."), a paragraph, a button, an empty state or a stepper is never a sibling
  of the cards. It goes inside the card it is about:
  - a notice at the top of that card's body, as a `<c-panel-callout>`;
  - the date its data is from, as the card's `description`;
  - an add or create button in the card's header beside the title;
  - a submit in the card's `actions` slot.

  Page navigation (a stepper, tabs) goes in the header band. A box carries `data-panel-box`,
  which the component sets.
- A panel's add and create actions (Add, Create, Register, Import, New) sit in the panel header,
  right of the heading, wrapping under it on a narrow card. The action sets
  `renders_in_header = True` and `_panel_base.html` renders it there; no template overrides
  `panel_header_action` to place one by hand. The footer holds a form's submit and status lines
  such as an editable list's cap line, never an add button. A table or entry stream with
  nothing yet also offers its one create action under the empty message
  (`panel-framework:tables-and-filters`, "Layout rules"). An `EditableListPanel`'s empty state
  says the list is empty, and its Add trigger is the only one.
- Each panel does one job. A tab that does several jobs is a `PanelStack` of panels, one per job
  (a project's Settings tab: Name, Members, Status), never one card with sub-headings.
- A panel's title is the only heading for its job. Nothing inside the panel repeats or nests a
  heading for a different job.
- `<c-panel-card>` looks the same flush or not: the header draws no rule, and `card_flush` only
  drops the body padding. A panel never adds its own rule, border or uppercase sub-heading inside
  the card.
- A part built for its own page and embedded in a panel (a conversation thread) drops its own
  header, sits on the panel's padding, and a bar along the card's bottom edge follows the card's
  rounded corners.
- Inside a panel, space separates items. A list of people or records is rows in a grid with a
  gap, one column per kind of content (person, role, buttons), so the columns line up.
- A list of records the person acts on gives each row its own actions, on the row's line, so
  picking a record and acting on it is one click. A radio plus a shared button below the list is
  the form this replaces.
- `<c-panel-list>` is the one list that draws a rule between its rows. Nothing else inside a
  panel does, and nothing inside a panel is boxed: a group within a panel is a section with its
  own heading, separated from the next by space, never a card inside the card. The entries of an
  `EntryStreamPanel` are the exception: the framework boxes each one.

An action's own rules (triggers, buttons, permissions, placement beyond the header) are in
`panel-framework:actions-and-bulk-actions`.
