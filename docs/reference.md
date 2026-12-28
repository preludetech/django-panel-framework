# Reference

## Settings

All optional.

| Setting | Default | Meaning |
| --- | --- | --- |
| `BULK_BACKGROUND_THRESHOLD` | `250` | A bulk action over more objects than this runs in a background task. |
| `PANEL_TABLE_PAGE_SIZE` | `10` | Rows per page for a table with no `page_size` of its own. |
| `PANEL_FRAMEWORK_SITE_RESOLVER` | `panel_framework.sites.current_site_or_none` | Dotted path of a callable that takes the request and returns its `Site`, or `None`. A project serving several sites from one process must set its own. |
| `PANEL_FRAMEWORK_SHELL_NOTICES` | `None` | Dotted path of a callable that takes the request and returns a sequence of [`ShellNotice`](../panel_framework/shell_notices.py)s. They show as page callouts under the page title on every shell page (see "Shell notices" under "Host requirements"). Unset draws nothing. |

## Host requirements

The framework works as installed. A project that mounts it provides these, and a system check
reports each one that is missing. `manage.py check` runs them. An id in
`SILENCED_SYSTEM_CHECKS` silences a warning.

- **Icons.** Every icon is drawn through `c-panel-icon`, which takes `name`, `class` and
  `aria_label`. `panel_framework.checks.REQUIRED_ICON_NAMES` is the set of names the framework's
  templates draw, and the package ships a body for each. A project that overrides `c-panel-icon`
  must draw every name in that set. A name the project's own data supplies (a sidebar item's
  `icon`, an empty state's `icon`) needs a body too, or rendering raises `TemplateDoesNotExist`.
- **The page shell.** `panel_framework_view` renders `panel_framework/shell/base.html` unless the
  view passes `template_name`. A project's own base template includes the pieces in
  `panel_framework/shell/`: `styles.html`, `scripts.html`, `alpine.html`, `toasts.html`,
  `navigation.html` and `overlays.html`. It must carry the CSRF token in `hx-headers` on `<body>`,
  wrap the navigation and main region in a `sidePanel` element, and put the page in
  `#interface-main` with the overlays outside it.
- **Scripts.** Load htmx 2.x, then `panel_framework/js/shell-components.js`, then
  `panel_framework/js/alpine-components.js`, then the project's own Alpine components, and
  Alpine's CSP build last.
- **Element ids.** The framework's scripts find elements by id. A project does not reuse
  `#interface-main`, `#main-content`, `#instance-header`, `#sidebar-nav`, `#breadcrumbs`,
  `#page-title`, `#shell-notices`, `#app-modal`, `#app-modal-body`, `#scope-announcer`, `#toast-region-polite`,
  `#toast-region-assertive` or any id starting `quick-view`.
- **Stylesheet.** A project that builds its own Tailwind stylesheet runs
  `manage.py write_panel_framework_css` before each build and imports the file it writes.
- **Site resolution.** `PANEL_FRAMEWORK_SITE_RESOLVER` names a callable that takes the request and
  returns its `Site`, or `None` or a `RequestSite` for a request that belongs to no site.
  `panel_framework.sites.resolve_site(request)` calls it once per request and returns the `Site` or
  `None`. An unimportable or non-callable path, or a return value of any other type, raises
  `ImproperlyConfigured`. The default honours `settings.SITE_ID` over the host name, so a project
  serving several sites from one process sets its own resolver.
- **Shell notices.** `PANEL_FRAMEWORK_SHELL_NOTICES` names a callable that takes the request and
  returns the [`ShellNotice`](../panel_framework/shell_notices.py)s to show under the page title
  and tabs. Each draws as a page callout, announced as a status, in `#shell-notices`, inside
  `#main-content`, and swaps with it.
  - Notices with the same `problem` are about the same thing. Two or more of them become one
    callout, headed by `several` with `{count}` filled in, over a list of their `item`s. The most
    severe of them gives the tone and `several`, the first one on a tie. A notice that is alone in
    its `problem`, or has none, shows its own `text`.
  - Callouts are ordered `error`, `warning`, `info`, `success`, and an unknown tone counts as
    `info`. Equal tones keep your callable's order, with a merged callout where its first notice
    stood.
  - Building a notice raises `ValueError` if it sets `problem` without both `item` and `several`,
    or a `several` without `{count}`.
  - Resolving the notices raises `ImproperlyConfigured` if the path is not a string, cannot be
    imported or is not callable, or if notices with one `problem` differ in `link_label` or
    `link_url`. A merged callout has only one button.
- **A durable task backend.** A bulk action over `BULK_BACKGROUND_THRESHOLD` rows runs as a
  background task. Set `TASKS["default"]["BACKEND"]` to a durable backend and run a worker.
- **Housekeeping.** The framework schedules nothing. `panel_framework.housekeeping` holds the
  sweeps a project schedules over the models that hold run records:
  `mark_unpicked_runs_failed(model, max_age_seconds)` closes a queued record no worker took;
  `mark_orphaned_runs_failed(model, max_age_seconds)` closes a running record started longer ago
  than that; `delete_finished_records` deletes records finished more than `retention_days` ago;
  `sweep_run_records` does all three for one model and returns `(unpicked, orphaned, deleted)`.
  Neither closing sweep requeues or reruns the work. Each takes an optional `report_closed`
  callback, called once per closed record with its model, primary key and site id.
- **Public names.** A module lists what a project may import in `__all__`. `tasks`, `checks`,
  `field_display` and `templatetags` are private, except the `return_url_tags` library a
  hand-written dialog template loads.

### System checks

| Id | Level | Fires when |
| --- | --- | --- |
| `panel_framework.E001` | error | a name in a panel's `fields` is not a field, property or method on its model |
| `panel_framework.E002` | error | a panel declares `fields` but no `model` |
| `panel_framework.E003` | error | a value in a panel's `children` is not a `Panel` subclass |
| `panel_framework.E004` | error | a `DataTablePanel`, or a `ListViewConfig` that declares `list_view`, has no `table_key` |
| `panel_framework.E005` | error | a `table_key` is not lowercase letters, digits and underscores |
| `panel_framework.E006` | error | two descendant tables of one container share a `table_key` |
| `panel_framework.E007` | error | a filter key is not lowercase letters, digits and underscores, or is one of `q`, `sort`, `page`, `export`, `children`, `all`, `entry`, `layout` |
| `panel_framework.E008` | error | a table's `default_sort` names a field no sortable column sorts by |
| `panel_framework.E009` | error | an `EditableListPanel` has no `ModelForm` as its `form_class`, a `parent_field` that is not a foreign key on that form's model or that the form lists, a `max_entries` that is not `None` or a positive integer, no `refresh_events`, or a `layout` other than `list` or `table` |
| `panel_framework.E010` | error | `c-panel-icon` raises when it draws a name in `REQUIRED_ICON_NAMES` |
| `panel_framework.E012` | error | a panel's or a list section's `poll_seconds` is not `None` or a positive integer |
| `panel_framework.E013` | error | a table with `reorder_action` has a sortable column, a `default_sort` or `has_child_rows` |
| `panel_framework.E014` | error | a table's `layouts` is empty or names a layout other than `table` and `tiles`; or it lists `tiles` and does not override `get_tile`, has a primary column that is not a link, sets `reorder_action` or `has_child_rows`, or overrides `get_row_template_name` |
| `panel_framework.W001` | warning | the task backend is an immediate or dummy backend and `DEBUG` is off |
| `panel_framework.W002` | warning | `settings.SITE_ID` is set, the resolver is still the default, and the database holds more than one `Site` |
| `panel_framework.W003` | warning | `c-panel-icon` draws nothing for a name in `REQUIRED_ICON_NAMES` |
| `panel_framework.W005` | warning | a table's `empty_message` is blank. A table with its own `empty_state_template_name`, and `EntryStream` itself, are exempt |

The panel checks (E001 to E009 and E012) walk every `Panel` and `ListViewConfig` subclass reachable from the
root URLconf, which they import first. `panel_framework.W002` counts sites, so it runs only under
`migrate` or `manage.py check --database default`.

## Panels and views

### Panels

A `Panel` subclass is a definition: `model`, `fields`, `children`, `template_name`,
`refresh_events`. An instance is bound fresh per request from a `PanelContext` and is what
renders, so a definition holds no request state. The shapes are in `panel_framework.panels`:

| Class | What it shows |
| --- | --- |
| `PanelStack` | its children, one under another |
| `TabSet` | its children as tabs; each tab shows the numbers its panel returns from `get_tab_counts()` |
| `EditorLayout` | up to three children as a rail, a main area and a pane (keys `rail`, `main`, `pane`), side by side when the layout is wide enough and stacked otherwise; hidden without a shown `main` |
| `DataTablePanel` | a data table in a card |
| `InstanceDetailsPanel` | the `fields` of the bound instance, read-only, or editable with `editable = True` and a `form_class` |
| `EditableListPanel` | the entries that belong to the page's instance, each with Edit and Remove, and one Add trigger |

An `EditorLayout` sets no fields of its own. Its `children` is a dict whose keys name the area each
child fills: `rail`, `main` and `pane`. The layout hides itself unless a shown `main` child exists,
so a rail or pane never sits around a gap. The areas always come out in `rail`, `main`, `pane`
order, which is also the tab order, whatever order the dict declares. The grid has one column per
shown area. The areas sit side by side only when the layout is wide enough, measured on the layout's
own width and not the window's, because the shell sidebar or an instance view's tabs can leave it
far narrower than the window: two areas from `@4xl`, three from `@6xl`. Narrower, they stack. Past
that width the rail and the pane stay in view while the page scrolls, and scroll on their own when
taller than the screen. Their wrappers add no padding or border, so each child's card is the only
box. Put the layout in `<c-panel-page width="full">`, because the default page width leaves too
little room for three areas. `panel_framework.E011` reports a `children` key other than those three, and a layout with no `main`.

An `EditableListPanel` sets `form_class` (or overrides `get_form_class()`) and `parent_field`, the
foreign key from an entry to the page's instance. It also sets `refresh_events`, and may set
`empty_message`, `noun`, `max_entries` (the cap line replaces the Add trigger) and `layout`
(`"list"`, the default, or `"table"`). It implements `get_entries()` and `get_summary(entry)`,
which returns an `EditableListSummary(title, detail, body, image_url)`.
`detail` is a muted line under the title. `body` is plain text under it, with its line breaks
kept. `image_url` is a small picture before the title; when any entry has one, the others draw a
placeholder. All three are optional.

`reorder_action_class` lets people put the entries in order. It names a subclass of
`panel_framework.actions.EditableListReorderAction` that implements
`perform(ctx, row, anchor, position)`, and `get_entries()` returns the entries in the stored order.
The action finds both entries in `get_entries()`, narrowed to the parent, and asks the entry
model's `change` capability of the parent instance. Whoever may run it moves entries by a drag
handle or by up and down buttons. The "list" layout only: with `layout = "table"` the panel raises
`ImproperlyConfigured`.

### Polling a panel

`Panel.poll_seconds` (default `None`) polls the panel's region every that many seconds while the
tab is visible. `Panel.poll_prompt_label` (default `"New items"`) labels the button a poll can
show, and the announcement a poll makes. Both are independent of `refresh_events`. `poll_seconds`
must be `None` or a positive integer (`panel_framework.E012`).

A list section polls through the same mechanism: `ListViewConfig.poll_seconds` and
`ListViewConfig.poll_prompt_label` are set on the section's table, tabbed or not, and
`ListViewConfig.get_poll_marker(rows, count)` builds its marker. The default hashes the first
page's row keys and the row count. A section whose rows show more than their key (a count, a
badge) overrides it and builds the string with `poll_marker_digest(parts)`, which hashes the
strings joined by newlines and returns 16 hex characters.

- `Panel.get_poll_marker()` returns a string that changes whenever there is something new. A
  `DataTablePanel` hashes the first page's row keys under the current search, sort and filters,
  plus the row count. The default on `Panel` is `""`, which never matches, so such a panel renders
  on every poll.
- `DataTablePanel.get_poll_row_marker(row)` returns a value that changes when a row on the first
  page changes in place, for example a status. It is empty by default. When it is not empty, the
  row's contribution to the marker is its key followed by `:` and the value, so a panel that does
  not override it keeps the same markers.
- A poll sends the marker it last saw in `X-Panel-Poll-Marker`, the page's query string and
  `HX-Target`. An unchanged marker gets a 204 and nothing on the page changes.
- Otherwise `Panel.swaps_poll_in_place()` decides. A `DataTablePanel` answers true on the first
  page with no search and no filter. Then the region renders as it does for a `refresh_events`
  refresh, out-of-band parts included, and the rows that were open in a row detail are open again,
  matched by `data-row-key`. On any other page the response is only a button labelled
  `poll_prompt_label`, swapped into the panel's prompt slot, and clicking it loads the first page
  with the current filters. An `EntryStreamPanel` always swaps in place ([Entry streams](#entry-streams)).
- New items are announced once, through a polite `role="status"` element that the panel renders
  from load.
- The `panelPoller` Alpine component sits on the panel's `<section>`. `visibilityPoller` drives it,
  so it pauses while the tab is hidden and polls once on return. It skips a tick while a modal
  dialog is open or a request from the panel is running. It stops for good on a 401, an
  `HX-Redirect` or a redirect to another path. The poller cancels `htmx:beforeOnLoad` for its own
  request, through the `stopPollOnSessionEnd` helper that `refreshTimer` uses too, so htmx never acts on the `HX-Redirect`: the tab stays on its page, an open dialog keeps
  its input, and a login page is never swapped into the panel. Other requests keep htmx's normal
  `HX-Redirect` handling.
- While audio or video plays in the region, no poll is sent, and the answer to a poll sent before
  playback started is not swapped in, so the player is not replaced. The change shows on the first
  poll after playback pauses or ends. Media that loops therefore holds off polling for as long as
  it plays. The prompt's click and a `refresh_events` refresh replace the region as usual.
- The region carries the marker as `data-poll-marker`. A panel with its own region template that
  does not render the `c-data-table` must set it on the region's root element, from
  `{{ panel.poll_marker }}`. The templates read every polling attribute from `panel`, so a context
  key of the panel's own named `poll_seconds` does not start the poller.
- A panel that keeps `panel_attrs` for its own `x-data` cannot also poll: both would need the
  `<section>`'s `x-data`.

### Context

`PanelContext` carries the request, the bound instance and the list-level scope.
`ctx.once(key, load)` runs `load` the first time the request asks for `key` and returns the stored
value afterwards, so a dialog's hooks that each need the same row reach the database once. The
key must name everything the value depends on, since every context of one request shares the
store. A `load` that raises stores nothing.

### Lazy panels

`panel_framework.lazy_panels.LazyBodyPanel` is for a body that costs a gather. The first render is
a skeleton that fetches the body, and `get_loaded_context()` runs only on that fetch.

- `load_label`: the link text a browser without JavaScript follows.
- `skeleton_shape` and `skeleton_lines`: the skeleton's shape.
- `show_as_of = True`: draws "As of <time>" above the body. `get_loaded_context()` returns the
  aware datetime the data was computed under `"as_of"`. Without one the stamp is the render time.
  `None` shows no stamp, and a naive or non-datetime value raises.
- `get_loaded_context()` raises `panel_framework.errors.PanelBodyTooLargeError` for a body that is
  too large, and the region shows the error's message in place of the body.

### Views

Each section is a class that subclasses a config in `panel_framework.views` and is mounted
through `panel_framework_view(sections, request, path_string, url_name=...)`.

- `ListViewConfig`: a section's table page. It declares `list_view` (the table panel), a
  `table_key`, and optionally `quick_view` and `models` (a list over several models; see
  "Row detail, child rows and computed rows"). A section with several tables overrides
  `get_tabs(request)` to return `ListTab`s and leaves `list_view` unset; see "List section tabs"
  below. `get_back_link(request, instance)` returns the
  `(label, url)` an instance page's back link goes to, or `None` for the section's own list.
  `get_instance_redirect(request, pk)` handles a row that another one replaced; see "Redirecting
  a replaced instance" below.
- `ObjectViewConfig`: one record's page. Its `InstanceView` subclass names the root `panel`.
- `InstanceView`: `get_actions()` returns the actions that belong to the instance as a whole.
  `get_header_actions()` picks which of them the page header draws at the right, all by default,
  as buttons and a "More" menu (see "Where an action renders").
  `get_title_actions()` picks those drawn directly after the title as text (`link`) buttons,
  whatever their `variant`, for an action that changes what the title says; none by default. An
  action it returns stays in `get_actions()`, which owns its URL, and `get_header_actions()` leaves
  it out, or the header draws it twice.
  `header_refresh_events` names the events that make the header fetch itself again.
  `get_status_badge()` returns a `StatusBadge`, `get_stats()` returns `HeaderStat`s and
  `get_subtitle()` returns one line under the heading. `get_document_heading()` returns the first
  segment of the browser tab title: the section's instance label by default. A page whose
  instance is also the current scope overrides it to name the page, so the tab does not repeat the
  scope's name. When it differs from the instance label, a saved rename changes the heading and
  leaves the tab title alone.
- `Panel.get_tab_count()` returns one number shown after the panel's tab label, or `None`.
  `Panel.get_tab_counts()` returns a sequence of `TabCount(count, label="")` for a tab that shows
  several, for example `TabCount(2, "open")` and `TabCount(3, "closed")`. A `·` that screen
  readers skip sits between them, so the tab reads "Items 2 open 3 closed". The default
  `get_tab_counts()` wraps `get_tab_count()`, so a panel that defines only that renders as before.
- `in_menu = False` keeps a section out of the menu while its paths still resolve.
  `section.is_in_menu(request)` also applies `is_visible` and `is_available`.
- Name a `menu_parent` on such a section when a menu item should stay marked on its pages, usually
  that of the section its records are reached from (`SectionConfigBase` in
  `panel_framework/sections.py`). A name no section has raises `ImproperlyConfigured`. A scope
  switch never stays on a section outside the menu: it lands on the parent's list when the menu
  shows the parent in the new scope, with the `ScopeDenied` toast ("The switcher") if the page was a
  record's, and otherwise on the first section the menu shows.
- A section can show a count beside its menu label. `get_menu_count(request)` renders it with the
  page. `get_menu_count_url(request)` names a view that returns the count as a fragment, polled every
  `get_menu_count_poll_seconds()` and reloaded on each event `get_menu_count_events()` names; that
  view returns `menu_count_fragment(request, section, count)`. `get_menu_count_tone(request)`
  returns a `panel-status-badge` tone (`success`, `warning`, `error`, `info` or `muted`) and shows the
  count as a badge of that tone, with nothing shown for zero. The default `None` shows the count as
  muted text. Any other value raises `ImproperlyConfigured`.
- A section with `list_view = None` has no list page: its bare list path is a 404 when
  `in_menu = False`, and raises `ImproperlyConfigured` when the section is still in the menu.

### List page subtitle and help

A list page explains itself in its page header, so nothing sits between the header and the table.

- `ListViewConfig.get_subtitle(request)` returns one or two short sentences of plain text for under
  the heading, or `""` (the default) for none. On a tab, `ListTab.subtitle` replaces it: `None`
  keeps the section's and `""` shows none.
- Anything longer goes in a `panel_framework.actions.HelpAction(title, body_template_name)`,
  returned among the list page's or tab's actions. It draws a "?" beside the heading, named
  "Help: <title>", which opens a dialog holding the title, your body template and Close.
- `intro_template_name`, on a `ListViewConfig` or a `ListTab`, and `get_intro_context` are
  deprecated. The intro still renders inside the list's card, above the toolbar (the card is flush,
  so the template pads itself), and using either option or overriding the method emits
  `panel_framework.deprecation.PanelFrameworkDeprecationWarning`.

### Redirecting a replaced instance

When `get_instance_view` raises `Http404` on a GET or HEAD, the framework calls
`ListViewConfig.get_instance_redirect(request, pk)`, which returns the pk to send the request to,
or `None` (the default) for the 404. It runs after `check_request`. `pk` is the raw URL segment,
and the host scopes its lookup to what the request may reach.

- The answer is a 302 to the same path with the pk segment replaced, so a tab stays a tab, and the
  query string is kept. A history restore gets the same 302.
- Any other htmx request gets a 204 with `HX-Redirect` to the replacement's instance page.
- Any other method is a 404, as is an unknown tab or action on an instance that exists.

### Back or Forward to a missing page

htmx swaps nothing on Back and Forward when the server answers with an error. A history restore of a
path that raises `Http404` therefore gets the shell with `panel_framework/views/not_found_view.html`
in it and a 200, so the navigation and the rest of the history keep working. Every other request for
that path is still a 404.

### Layout inside a panel

A page has three layers: the header band (`.panel-surface`), the canvas (`.panel-canvas`) and the
cards on it. The canvas holds boxes only (a `c-panel-card`, a boxed `c-panel-stat-tile`, a table
panel or a `c-panel-callout-page`), so a date line or a button goes inside the card it is about. A
notice about one card goes inside it too, and a notice about the whole page is a
`c-panel-callout-page`. Each panel does one job: a tab with several jobs is a `PanelStack` with one
panel per job. A panel's title is the only heading for its job, and nothing inside a card is boxed
again.

## Scoped interfaces

`panel_framework.scoping` holds what a host needs to make an interface work inside one scope. It
imports nothing from `panel_framework.views`.

### ScopeConfig

A frozen dataclass handed to `panel_framework_view(..., scope_config=...)`, `scope_root_view` and
`scope_create_view`.

| Field | Meaning |
|---|---|
| `model` | the scope's model |
| `accessible_to(user)` | the queryset of scopes the user may reach, in the order the switcher lists them |
| `request_attr` | the request attribute the resolved scope is set on |
| `url_kwarg` | the URL keyword that carries the scope's slug |
| `session_key` | where the last scope visited is remembered |
| `slug_field` | the model field holding the slug (`"slug"`) |
| `label_field` | the model field holding the display name (`"name"`) |
| `noun` | what the interface calls a scope; the model's verbose name when `None` |
| `may_create(user)` | whether the user may create a scope |
| `create_form_class` | the `ModelForm` of `model` that makes one |
| `create_url_name` | the URL name the host mounted `scope_create_view` under |
| `create_form_kwargs(request)` | extra keyword arguments for `create_form_class`, built from the request, for a form whose save must grant its creator access; needs `create_form_class`; `None` (the default) passes none |
| `no_scope_url_name` | the URL name a user who reaches no scope and may not create one is sent to, in place of a 404; `None` (the default) keeps the 404 |
| `activate(scope)` | returns a context manager that `panel_framework_view` holds open around everything it does once the scope is resolved, for example to activate the scope's timezone; `None` (the default) activates nothing |
| `image_url_of(scope)` | the URL of an image the switcher draws for the scope in place of its initials tile, or `None` for the tile; `None` (the default) gives every scope the tile |
| `initials_of(scope)` | the letters the tile draws when the scope has no image, or `None` or an empty string for none; `None` (the default) uses the first letters of the label's first and last words |

`may_create`, `create_form_class` and `create_url_name` are set together or not at all. A field name
the model lacks, a partial set of the three, or a `create_form_class` that is not a `ModelForm` of
`model` raises `ImproperlyConfigured` when the config is built.

### Views

- `panel_framework_view(..., scope_config=...)` resolves the slug in the URL before anything else.
  A slug that matches no scope the user may reach is a 404, the same as an unknown one. It sets the
  scope on `request.<request_attr>`, the scope's name on `request.panel_scope_name`, the slug on
  `request.panel_url_kwargs`, and remembers the slug in the session. An empty path redirects to the
  first section the scope shows the visitor. When `activate` is set, everything after the slug is
  resolved runs inside the context manager it returns. The root, create and redirect views do not
  call it.
- `scope_root_view(request, *, config, scope_config, url_name, template_name=...)` redirects the
  interface's bare root to the remembered scope when the user can still reach it, otherwise to the
  first accessible one. A user who reaches no scope but may create one gets a landing that offers to
  create it. A user who reaches no scope and may not create one is redirected to
  `no_scope_url_name` (`HX-Redirect` for an htmx request, since that page sits outside the shell), or
  gets `Http404` when it is unset.
- `scope_redirect_view(request, *, config, scope_config, url_name, template_name=...)` serves a route
  that captures `path_string` and redirects it, query string kept, to the same path under the scope
  the root would choose. The redirect is a 302 because the target depends on the session. It answers
  GET and HEAD, and raises `Http404` for any other method. It does not check that the path exists:
  the scoped view answers 404 for one that does not. A user who reaches no scope is answered as
  `scope_root_view` answers them.
- `scope_create_view(request, *, config, scope_config, url_name)` serves the create dialog on GET and
  saves on POST, and answers 422 for an invalid form. Both methods check `may_create` and raise
  `PermissionDenied` when it fails. A valid save remembers the new scope and navigates into its first
  visible section. The framework never grants access to the scope it creates: when the form's `save`
  leaves a scope that `accessible_to` does not return for the creator, the view rolls back and raises
  `ImproperlyConfigured`.

### The switcher

The sidebar draws `panel_framework/partials/scope_switcher.html` above the menu when
`request.panel_scope_config` is set. It is a dropdown of radio options when the user reaches two or
more scopes or may create one, and static text otherwise. The last item opens the create dialog.
Each scope shows beside its name the image `image_url_of` gives, else its initials (`initials_of`, else the first letters of its
label), else the `unknown` icon.

Choosing an option requests the same path under the new scope with the `X-Scope-Switch: true`
header. On a switch:

- the page announces `Now viewing <scope>` to screen readers;
- a section the menu does not show in the new scope is replaced by one it does, and the response
  sets `HX-Push-Url` to match;
- a `ScopeDenied` from path resolution, meaning the object belongs to another scope, lands on the
  section's list, and the response appends an out-of-band toast to `#toast-region-polite` through
  `panel_framework/partials/toast.html`. No Django message is queued. Without the header the same
  error is a 404.

`panel_framework.scoping.scope_switcher(request)` returns the `ScopeSwitcher` the template draws,
and is available in templates as `{% scope_switcher request as switcher %}`. Each option's URL is
built from `request.path_string`, not `request.path`.

### ScopeDenied

`ScopeDenied` subclasses `Http404`. A panel raises it for an object that exists but belongs to
another scope.

## Form panels, buttons and rows

### Form panels

A panel that holds one form is a `FormPanel`. The fields stack in one column in the body and the
submit button sits in the card footer. The form belongs to the panel's first available
`FormPanelAction` with `renders_in_footer = False`:

```python
from panel_framework.actions import INLINE_FORM_TEMPLATE, FormPanelAction, PanelAction
from panel_framework.panels import FormPanel


class RenameAction(FormPanelAction):
    label = "Rename"
    action_name = "rename"
    form_class = RenameForm
    template_name = INLINE_FORM_TEMPLATE
    renders_in_footer = False
    autofocus_first_field = False
    inline_form_id = "rename-form"

    # has_permission and form_valid as for any FormPanelAction


class RenamePanel(FormPanel):
    title = "Name"
    submit_label = "Save name"

    def get_actions(self) -> list[PanelAction]:
        return [RenameAction()]
```

`inline_form_id` is the `<form>` element's id, and the footer button names the form by it.
`submit_label` defaults to "Save". A `FormPanel` whose request has no such action raises
`ImproperlyConfigured`, so hide the panel from a request that may not use its form.

An `EditAction` saves a model form this way too. Set `success_message` to have a save say what it
did ([Success messages and Undo](#success-messages-and-undo)). A form in a panel stays where it is,
and a dialog closes.

#### Live mode

A `FormPanel` with `live = True` saves as the user edits, with no Save click. The `liveForm` Alpine
component, on the panel's `<section>`, posts the inline action 500 ms after the last keystroke in a
text-like control (never during an IME composition), and at once on a `change` or Enter. The form's
`hx-trigger` is `liveSave`, which only that component fires, so a template of your own writes no
`hx-post`, `hx-trigger` or debounce.

- Saves queue (`hx-sync="this:queue last"`), every save sends the whole form, and no control is
  disabled during one.
- A 2xx never swaps the form, so focus, caret and text typed after the request left stay put.
- A 422 swaps in the re-rendered form, unless a newer save is queued or pending or the form's values
  have changed since. That newer save then answers instead.
- The card footer shows the save state: "Saving...", "Saved", "Not saved. Fix the highlighted
  field." or "Not saved. Check your connection." with a Retry button. It sits in a `role="status"`
  element that announces the first save and any change to invalid or failed.
- The browser asks before leaving the page while an edit is pending, in flight or failed, and an
  htmx navigation that would remove the form asks after a failed save.
- With JavaScript off, the Save button renders inside `<noscript>` and the form posts plainly.
- A live panel raises `ImproperlyConfigured` when its form has a `FileField`, when its inline action
  is an `EditAction` that sets `success_message`, or when its `refresh_events` include an event its
  action fires.
- A preview beside the form refreshes through its own `refresh_events`.

To put content around the fields, extend `panel_framework/panels/form_panel.html` and fill
`panel_form_before` or `panel_form_after`. A panel template never includes
`partials/inline_record_form.html` itself.

### Where an action renders

A panel-level action renders in the card footer by default. A panel's add/create action (its label
starts with Add, Create, Register, Import or New) sets `renders_in_header = True` and renders in the
panel header, right of the heading. The footer is for a form's submit and for status lines. An
action with `renders_in_footer = False` renders per row instead. Footer buttons that do not fit one
row wrap onto a second. The page header's two places are chosen by the `InstanceView` (see
"Views").

A table draws the actions its `row_actions` names on each row. A row, a page header and a panel
header each show some actions as buttons and the rest in a menu, set by an action's `show` and
`destructive`. A footer shows every action as a button. The rules are in the
`actions-and-bulk-actions` skill, "Triggers and buttons".

```python
class RegisterForCourseAction(FormPanelAction):
    label = "Register for a course"
    action_name = "register_for_course"
    renders_in_header = True
```

`panel_framework.testing.action_rules.add_actions_not_in_header` checks this rule in a host's
invariant tests.

### Buttons

A button's size follows from where it sits. A template never passes `size`. It takes the wrapper
for the place:

| Component | Place | Default |
| --- | --- | --- |
| `c-panel-button-table-cell` | a table row or a card | small, `secondary` |
| `c-panel-button-footer` | a panel's footer | small, `secondary` |
| `c-panel-button-header` | a panel header or the page header | small, `secondary` |
| `c-panel-button-dialog` | a dialog footer | full size, `primary` |

Each takes `variant` and forwards every other attribute (`type`, `href`, `hx-*`, `data-*`) to the
button. With `url` and `label` it opens the dialog that URL returns:

```django
<c-panel-button-table-cell url="{{ edit_url }}" label="Edit" />
<c-panel-button-header variant="primary" href="{{ new_url }}">Add course</c-panel-button-header>
```

`tone="error"` on `c-panel-button` colours the label of a destructive action and leaves the
variant alone.

### List rows

`c-panel-list-row` takes a `trigger` slot for the record's quick view trigger. The row renders it
directly after the title:

```django
<c-panel-list-row title="{{ course.title }}" href="{{ course_url }}">
    <c-slot name="trigger">
        {% include "panel_framework/partials/quick_view_button.html" with href=course_url url=quick_view_url label=course.title only %}
    </c-slot>
</c-panel-list-row>
```

For a paged list that is not a `DataTable`, `list_page_links(page_obj, param="page")` from
`panel_framework.tables` builds the pagination links. Pass them to
`panel_framework/partials/table_footer.html` as `pagination`, with `entry_count`, `page_obj`,
`base_url`, `region_id` and, inside a padded card body, `flush="true"`.

### Filter search

A filter with more than 8 choices opens with a search box that narrows its options by label. The
number is the constant `panel_framework.tables.FILTER_SEARCH_THRESHOLD`, not a setting.

## Tables and filters

### The table

`panel_framework.tables` holds `DataTable`, `Column` and `TableQuery`. A `DataTable` subclass sets:

| Member | Meaning |
| --- | --- |
| `get_queryset(request)` | the rows, scoped to what the request may see, with every relation a column reads already selected or prefetched |
| `get_columns()` | the `Column`s, left to right |
| `search_fields` | the fields the search box looks in |
| `search_placeholder` | what the empty search box says it searches, `"Search..."` by default. An entry stream has a search box only when it is [searchable](#entry-streams) |
| `default_sort` | the `sort_field` the queryset's own ordering already applies |
| `noun`, `noun_singular` | the words the caption, footer, selection bar and bulk dialogs use; empty means the model's verbose names |
| `get_filters()` | the table's filters |
| `get_request_columns(request)` | classmethod: the columns for this request. Override it when the columns depend on who is asking; it returns `get_columns()` by default. Sorting, the header, the card layout and the column span read it, while the startup checks read `get_columns()` |
| `get_request_filters(request)` | classmethod: the filters for this request, `get_filters()` by default. Parsing, filtering, the chips and the toolbar read it, the startup checks read `get_filters()`. A key that is not lowercase letters, digits and underscores, or is one `panel_framework.E007` reserves, raises `ImproperlyConfigured` when the request reads it |
| `get_export_columns()` | the export's columns; an empty list turns the export off |
| `prepare_export_rows(request, rows)` | classmethod called once per export chunk, before that chunk's cells are read; set per-row attributes your export columns read, loading related data for the whole chunk instead of one query per row. Does nothing by default |
| `get_row_label(row)` | the accessible name of the row's selection checkbox |
| `empty_message`, `empty_no_results`, `empty_state_template_name` | the [empty states](#empty-states) |
| `get_end_note(request, query, page_obj)` | classmethod: a line shown below the footer on the last page, and under the empty-state message when there are no rows. Empty by default, which shows nothing |
| `page_size` | rows per page, else `PANEL_TABLE_PAGE_SIZE` |
| `row_actions` | the action names of the table's panel that each row draws, in display order; see the `tables-and-filters` skill, "Row actions" |
| `compact` | shorter rows from `md` up |
| `align_top` | every cell, the row-detail toggle's included, sits at the top of its row, for rows whose cells wrap to different heights |
| `card_template_name`, `cards_when_narrow` | the card body used below `md`, and whether the cards show whenever the table's own container is too narrow |

A column of numbers sets `align = "right"`. A card keeps its label and value layout.

A link column whose `text_attr` is a date or date-time shows it through `<c-panel-date>` or
`<c-panel-datetime>`.

A column with `template_name="cotton/data-table-cells/time_since.html"` shows the time since its
`attr`, a moment, through `<c-panel-time-since>`, such as "3 hours, 5 minutes". The words keep
counting in the browser while the page stays open, so a table that is not re-rendered, such as a
polled one whose marker has not changed, still reads true. A row with no value shows `empty_text`.

When `Column.has_value` answers `False` for a row, the row's card leaves out that labelled value
and the table keeps the cell. A table's own `card_template_name` ignores `has_value`.

A column sorts only when `sortable = True`. Its `sort_field` defaults to `text_attr` or `attr`,
and a sort naming a field no sortable column owns is dropped.

`TableQuery` is one table's slice of the query string: search, sort, page and filters, each
prefixed with the `table_key` (`<key>-q`, `<key>-sort`, `<key>-page`), so two tables on one page
never read each other's parameters. The search term arrives without surrounding spaces or NUL
characters. Build a link to another state of a table from the query's `*_changes` methods.

### Empty states

A table or entry stream with no rows says one of two things:

- With nothing hiding rows, `empty_message`. Blank, it reads "No {noun} yet", and
  `panel_framework.W005` asks for a message ([System checks](#system-checks)). `c-data-table` used
  without a panel or a noun reads "Nothing here yet".
- With a search, a filter or a filter's default hiding every row, `empty_no_results`. Blank, it
  reads "No {noun} match your search or filters."

The first also offers the table's create action in a small secondary button under the message,
whatever the action's `variant`. It does so only when exactly one action that the request may use
has `creates_record`, among the panel's own, or the list page's or tab's. Row actions do not count,
and neither do the actions in an instance page's header or an action with a
[disabled reason](#actions). A table with its own
`empty_state_template_name` draws no button.

### Content above the table

`DataTablePanel.header_template_name` names a template for content that describes the rows, such as
their totals or a warning. It renders inside the card, above the toolbar, with everything
`get_context_data()` returns. An event refresh, search, sort, filter or page change replaces it
along with the table. The card is flush, so the template sets its own padding. With no
`header_template_name` (the default) nothing renders there.

### Row detail, child rows and computed rows

- `row_detail_template_name` renders a template under each row behind a toggle.
  `has_row_detail(row)` hides the toggle for a row with nothing to show.
- `has_child_rows = True` with `get_child_rows(row)` nests full rows under a group row, for a
  hierarchy such as a course outline. `child_rows_collapsed = True` starts every group closed.
  `get_row_template_name(row)` replaces a row's cells, for a note row. Child rows cannot combine
  with `row_detail_template_name`, and a table with child rows cannot have bulk actions. Both raise
  `ImproperlyConfigured` on render.
- A table keeps every row in the page unless it opts in with `child_rows_on_open = True`, which
  leaves a closed group's rows out and fetches them when the group is opened. It needs
  `has_child_rows` and `child_rows_collapsed`, or rendering raises `ImproperlyConfigured`.
  `get_group_key(row)` must then be unique among the table's groups and the same on every request
  while the rows that put the group there exist. `?<table_key>-all=1` renders every row.
- In an opted-in table, a cell, card or note-row template shows content by its group's state with
  the `childRows` component's `whileClosed` and `whileOpen`, and opens the group with `openGroup`.
  `tests/templates/panel_framework/test_on_open_cell.html` shows the attributes each needs.
- `children`, `all` and `entry` are reserved filter keys, as `q`, `sort`, `page` and `export` are.
- A table whose rows are computed overrides `get_row_sequence(request)` to return a list of row
  objects. It pages, shows its empty state and may declare filters, and nothing more: no
  `search_fields`, sortable columns, export columns or bulk actions, and `noun` and
  `noun_singular` must be set. The panel class checks this when it is defined. A filter's `apply`
  is never called for it: `get_row_sequence` reads `self.table_query.filters` and returns only
  the rows the selection keeps. An entry stream may also have a search box
  ([Entry streams](#entry-streams)).
- A `ListViewConfig` lists rows from several models by setting `models` (a tuple of model
  classes) and overriding `get_row_sequence(request)` to return the merged rows. The table is a
  sequence table, so it has no search, sorting, export or bulk actions, and a `ListViewConfig`
  with `models` and no `get_row_sequence` raises `ImproperlyConfigured` on render. A row is named
  by `RowKey(model_label, pk)` from `panel_framework.row_keys`, written `app_label.model:pk`:
  `RowKey.of(instance)` builds it and `RowKey.parse(text)` reads it, raising `ValueError` for text
  that is not a key. The key is the row's instance URL segment, and `{{ row.object|row_key }}`
  and the `{row_key}` placeholder in `Column.url_path_template` write it. `get_instance` resolves
  the key through `get_model_queryset(request, model)`, which is where each model is scoped, then
  runs `check_access`. A malformed key, a model outside `models` and a row outside the scope are
  a 404. `has_row_detail(row)` decides the detail per row, so it can tell the models apart.

### Row reordering

`DataTable.reorder_action`, in `panel_framework.tables`, names a
`panel_framework.actions.ReorderRowAction` of the table's panel, and staff who may run it then move
rows by a handle. Use it for a short, ordered list: a reorderable table does not page, so every row
is loaded and drawn at once.

- Order `get_queryset` by the stored position. The table shows that order and takes no other, so
  `panel_framework.E013` ([System checks](#system-checks)) refuses a second one.
- Put at least one of the action's `success_events` in the events that refresh the table: the
  `refresh_events` of the panel, or of the list section or its tab. Otherwise the table would never
  show the saved order, and rendering it raises `ImproperlyConfigured`.
- Keep every row the table shows in the action's `get_row_queryset`, the rows that cannot move
  included. A moved row can be dropped beside any of them, and the move names that row as its
  anchor.
- In `perform`, place the row directly before or after the anchor in the whole stored order. A
  search or filter hides rows while leaving them in that order.
- Where `is_row_reorderable` is false for some rows, refuse their moves in `perform` too. It only
  withholds the handle, not a hand-built POST.

`panel_framework/CUSTOMISING.md` ("Overriding a reorderable table or list") lists the hooks a template
override keeps.

### Tile layout

`DataTable.layouts` and `DataTable.get_tile`, in `panel_framework.tables`, draw a table's rows as a
grid of pictures, each a [`Tile`](../panel_framework/tiles.py) named by the primary column, whose
link opens the record. A fresh visit shows the first layout listed. Listing both adds a switch, whose choice
travels in the query string as `<key>-layout`.

A tile draws no other column, no row buttons and no row detail, so list `"table"` too when people
need any of those. Every column still supplies sorting. `panel_framework.E014`
([System checks](#system-checks)) reports a table that tiles cannot draw.

### Entry streams

`panel_framework.panels.EntryStreamPanel` shows computed rows as entries in time order, the oldest at
the top, in a box that scrolls and opens at its end, or at a target entry. Use it for a history read
from the latest backwards, such as a conversation. Its `data_table` is a `panel_framework.tables.EntryStream`, which
has no columns: one template draws each entry.

```python
class MessageStream(EntryStream):
    noun = "messages"
    noun_singular = "message"


class MessagesPanel(EntryStreamPanel):
    title = "Messages"
    data_table = MessageStream
    table_key = "messages"
    entry_template_name = "app/message_entry.html"

    def get_row_sequence(self, request):
        return MessageHistory(self.instance)

    def get_entry_time(self, row):
        return row.sent_at
```

- `get_row_sequence` returns the rows newest first, sorted on what `get_entry_time` returns. The
  panel takes its `len()` and slices off the front, so give it an object (`MessageHistory` above)
  whose length is a count and whose slice reads only those rows. `len()` of a queryset loads every
  row. The sequence-table rules of
  [Row detail, child rows and computed rows](#row-detail-child-rows-and-computed-rows) apply, so
  filters are applied there.
- For a search box, set `searchable = True` on the `EntryStream`, not `search_fields`.
  `get_row_sequence` then narrows its rows by `self.table_query.search`, as it does by the filters.
  A stream's "Clear all" clears the search and the filters.
- When the filters depend on the panel's `instance`, override `get_table_filters()` on the panel.
  `get_request_filters` only gets the request. The panel calls it once in a request, and
  passes the list to the table's methods as `filters`, so an override of `parse_query`,
  `filter_queryset` or `get_context` takes that argument. The startup checks do not see these filters.
- `get_entry_time` returns an aware datetime. A divider starts each day of the current time zone.
- Each row needs a row key (`panel_framework.row_keys.row_key_of`): a model instance, or an object
  with a `pk`. The table's `get_row_label` names the entry for screen readers.
- The entry template gets the row as `object` and the entry as `entry`.
- An entry that changes in place reaches a polling page only through `get_poll_row_marker(row)`
  ([Polling a panel](#polling-a-panel)).
- `get_entry_placement(row)` returns `"start"` (default), `"end"` or `"centre"`, and
  `get_entry_background(row)` returns `"neutral"` (default), `"own"` (the reader's side) or
  `"private"` (only the reader's side can see it).
- For an entry too long to show whole, mark the short version `data-entry-short` and the full one
  `data-entry-full hidden`, and include `panel_framework/partials/entry_toggle.html` with
  `label=entry.label`. Without JavaScript the full version shows. `c-panel-entry-disclosure`
  ([Controls](#controls)) holds extra content that opens apart from that.

A stream departs from the table rules in three ways:

- Each entry is boxed on its own background.
- There is no numbered pager. "Load older", above the oldest entry, widens the view, the page
  parameter of the address says how many pages of the newest entries show, and the count reads
  "Showing the newest 20 of 80 messages" while older ones exist.
- Every poll swaps in place, filtered or widened views included.

The address can name a target entry by its row key, as `<table_key>-entry`, so `entry` is a
reserved filter key. A new view then shows every entry down to the target and one page of older
ones, and opens at it. To support this, override `get_row_position(row_key)` on the panel:

- Return how many rows are newer than that one, counted in the order and under the search and
  filters of `get_row_sequence`. The first row is 0.
- Return `None` for a key the sequence does not hold, and the stream opens as it would with no
  target. The key comes from the address, so it may be any text, or name a row the request may not
  see.
- Count without loading the rows.

To link an entry to the whole stream opened at it, include the target link in the entry template.
`text` is what the link reads. The link drops the search and every filter, and sets a
multiple-choice filter with a `default` to all of its choices. Any other filter with a `default` goes
back to it, and the stream opens at its end when that hides the entry.

```django
{% include "panel_framework/partials/entry_target_link.html" with text="Show in stream" label=entry.label %}
```

A poll, a `refresh_events` refresh and "Load older" continue the view on screen. Each sends
`X-Panel-Oldest-Entry`, which names the oldest entry showing and how many show. The server reads it
to reach back that far, so entries that arrive never push one off the top; to add no history step;
and to announce no result count. A page load, a search or filter change and a target link send none
and start a new view, opened at its end or at the target entry. `EntryStreamPanel.continues_view`
tells the two apart.

A reader at the end of the box stays there as entries arrive. One who has scrolled up keeps their
place and gets a button labelled `poll_prompt_label`, except that a `refresh_events` refresh that
brings a new entry goes to the end. A "Load older" that fails shows an error toast.

### Filters

`panel_framework.filters` holds the filter classes. Each is a `TableFilter` with a `key`, a
`label` and a `lookup`.

| Filter | Narrows by |
| --- | --- |
| `ChoiceFilter` | a fixed, or per-request, set of choices, each read as the field's own type (`"true"` and `"false"` on a boolean field) |
| `RelatedChoiceFilter` | choices from another model's rows, through a `get_queryset` scoped like the table's |
| `BooleanFilter` | a field, when its value is `"1"` |
| `ToggleFilter` | nothing itself: the table reads the switch from its query |
| `PeriodFilter` | a date field within the last N calendar days, today included, from midnight in the project's time zone |
| `TextFilter` | a field containing the typed text, case ignored |
| `NumberRangeFilter` | a numeric field between two typed numbers, either end optional; the ORM gets an `int` or `float`, never a `Decimal`, and an end too large for a float is dropped |
| `DateRangeFilter` | a date field between two typed dates, either end optional; the ORM gets a `YYYY-MM-DD` string |

`widget` is `"chips"`, `"select"`, `"grouped_checklist"` (with `get_groups` returning the
headings), `"text"` or `"range"`. The last two are free input: the filter has no choices and
always renders. A range filter's ends travel as `from:<value>` and `to:<value>` values of one
parameter. `TableFilter.chip_text(values, labels)` words the applied chip. `multiple = False` makes a filter single-select. `always_shown` draws a filter with no
value set. A filter with a `default` always has a selection, so its chip has no remove control. A
value that fails `validate` is dropped, never an error. Filtering and sorting both return to page
1. A filter with more than `panel_framework.tables.FILTER_SEARCH_THRESHOLD` options opens with a
search field.

### Selection bar

The bar shows while rows are selected or a bulk run is going. The first
`panel_framework.panels.PROMOTED_BULK_ACTION_COUNT` permitted non-destructive bulk actions, in
registration order, get a button from `lg` up. Every other action sits under a "More" menu, and a
destructive action (`BulkAction.destructive`) is always there, last. "Select all N" selects every
row the filters match, and changing the page, sort or filters clears the selection. A bulk result
states counts: a headline ("N records changed") and one line per skip reason.

The Alpine components behind a table are `rowDetail` (the row-detail toggle), `childRows` (the
chevrons), `tableSelection` (the selection state and the bar) and `filterSearch`. The `bulkRuns`
store keeps a background run's progress across region swaps.

## Actions and bulk actions

### Actions

An action is the operation and a trigger is the button that starts it. A panel lists its actions in
`get_actions()` and a table lists the actions over selected rows in `get_bulk_actions()`. The
classes are in `panel_framework.actions`: `PanelAction`, `FormPanelAction`, `ConfirmAction`,
`DeleteAction`, `CreateInstanceAction`, `EditAction`, `PostOnClickAction` and `ReasonMixin`.

| Member | Meaning |
| --- | --- |
| `renders_in_header` | draw the trigger in the panel header |
| `renders_in_footer` | draw it in the panel footer, or per row when `False` |
| `creates_record` | the action adds a record to the table it sits with, so that table's [empty state](#empty-states) may offer it. `False` by default, `True` on `CreateInstanceAction` |
| `variant` | the button's style, `secondary` by default; `CreateInstanceAction` and `EditableListAddAction` set `primary`, and `DeleteAction` sets `error` |
| `show` | `"always"` (default) for a button on a row or in a header, `"menu"` for the menu |
| `destructive` | it removes, disconnects or revokes something, so on a row or in a header it is in the menu; never read from `variant` |
| `menu_item_template_name` | the template that draws it in a menu, when the framework's does not fit |
| `is_offered_for_row(ctx, row)` | whether a row in `row_actions` draws it, `True` by default; it only hides the control |
| `submit_buttons` | a form's buttons |
| `trigger_id` | the button's `id`, for an action whose button renders once on a page; row buttons, menu items, title actions and an editable list's Add trigger do not take it |
| `get_notice(ctx, form)` | on a `FormPanelAction`, an informing sentence above a dialog's fields; errors and a status message take its place, and `""` (default) draws none |
| `row_param` | the parameter a row-scoped action reads |
| `get_row(ctx)` | the row `row_param` names, from `find_row`, once per request |
| `find_row(ctx, key)` | the row `key` names: by default looked up in `get_row_queryset(ctx)` (404 when absent) |
| `get_row_object(ctx)` | `get_row`, typed as a model instance |
| `row_model` | the one model a row action acts on in a list over several models: `row_param` then carries a `RowKey`, and a key for another model, or a bare pk, is a 404 |
| `get_hidden_fields(ctx)` | the name-to-value pairs the submit posts back as hidden inputs |

An action whose label does not say what it acts on, such as "Edit" beside a title, sets
`accessible_name`, which becomes the trigger's `aria-label`. Start it with the visible label
("Edit course name" for "Edit"), so the name still matches what is on screen. It applies to the
triggers the framework draws, and a row's trigger adds the row's label to it; a button a template
writes passes its own `aria_label`.

A `trigger_template_name` of your own draws its button with the `variant`, `aria_label` and
`trigger_id` of its context: `{% render_action %}` sets the last two and replaces `variant` for a
title action. `trigger_id`, the `id` htmx returns focus to after a swap, is the tag's argument, or
the action's `trigger_id` when the argument is left out; a header's buttons get the action's too. A `get_trigger_context` override builds on
`super()`'s. On a row, `get_row_trigger_context` adds the row's `action_url` and `aria_label`.

An action with its own `trigger_template_name` that can reach a menu sets
`menu_item_template_name` too, or drawing the menu raises `ImproperlyConfigured`. A menu item
template gets the trigger's context plus `tone` (`"error"` for a destructive action) and
`form_id`, the hidden form that a posting item submits. Start from
`panel_framework/partials/modal_menu_item.html` or `post_menu_item.html`.

`is_offered` hides an action that does not apply. `get_disabled_reason(ctx)` is for one that
applies but cannot be used until something the person can change does, and the reason says what. It
changes only the trigger, so the submit makes the same check and refuses. The framework's own
triggers in page headers, panel headers and panel footers draw the reason. Rows, menus and a
`trigger_template_name` of your own do not.

A GET to an action with no `template_name` answers 405. The action's URL is `action_url` in every
fragment.

A row action over computed rows, the rows of a sequence table, overrides `find_row`. It returns any
object with a `pk`, which the dialog posts back as `row_param`, and raises `Http404` for a key that
names no row. `key` is request input: parse it, and look up only what the request may reach.

```python
class SwapAction(FormPanelAction):
    row_param = "pair"
    renders_in_footer = False

    def find_row(self, ctx: PanelContext, key: str) -> Pair:
        pair = find_pair(ctx.request, key)
        if pair is None:
            raise Http404
        return pair
```

Read such a row with `get_row`, not `get_row_object`.

`PostOnClickAction` is a row action with no dialog. Set `row_param`, `get_row_queryset` and
`success_events`, and override `perform(ctx)`, which runs in a transaction and returns the changed
row; the action answers with `success_events` and has no template, so a GET is 405. Its trigger is
`<c-panel-button-table-cell url="..." post="true" label="..." />`, with the row's `row_action_url`:
it posts on click, and the row parameter travels in the URL's query string, which `get_row_object`
reads on a POST. A success swaps nothing. To refuse, raise `ValidationError` in `perform`: nothing
it wrote or queued is kept, and the app modal says why. A 403 or 404 opens there too. A server
error, a timeout or no connection shows an error toast, which the next successful post removes; a
shell without the `<template>` in `panel_framework/shell/toasts.html` shows none.

A panel-level `PostOnClickAction` (`renders_in_footer = True`, plus `renders_in_header = True` for
the page header) renders `panel_framework/partials/post_trigger.html`: a small button that posts
to the action's URL and shows a refusal dialog in the app modal. It overrides `perform` too,
because a `handle_submit` of its own loses the success message and Undo. A `PanelAction` that posts
without a form can name the same partial as its `trigger_template_name`.

`ConfirmAction` is the confirm dialog: `confirm_label`, `confirm_variant`, `loading_text`, and the
hooks `get_title` and `get_confirm_context`. `refusal_response(ctx, *, title, message,
status=422)` renders a refusal and `ConfirmAction.refuse` calls it. `DeleteAction` extends it, and
its `get_known_blocked_reason(ctx, instance)` returns a refusal known without collecting the
cascade.

A blocked delete shows a lead line, a list under it, and Close in place of Cancel.
`get_blocked_reason(instance, error)` words only the lead line when a protected or restricted
relation blocks the delete: the framework lists a count of each blocking type under it.
`get_known_blockers(ctx, instance)` lists what stands behind a known reason, one line each, and
`_blocked_response` takes the same list as `blockers`. With no list the reason shows alone.

`ReasonMixin` adds a reason to the dialog, validated by a `ReasonForm` (`reason_form_class`).
List it first in the bases. An action with its own submit overrides `handle_confirmed_submit`, not
`handle_submit`. `reason_max_length` is set on the `ReasonForm` subclass and `reason_required`
refuses an empty reason. A `reason_choices` list of `(value, label)` pairs adds a required choice
ahead of the text, and `get_reason_choices(ctx)` supplies it per request. The submit reads
`ctx.reason` and `ctx.reason_choice`.

### Success messages and Undo

An action says what it did by queueing a Django message, never by building a toast.
`panel_framework_view` shows the messages an htmx request queues as toasts, with no host middleware,
and with JavaScript off they show on the next page. `attach_queued_toasts` in
[`panel_framework/toasts.py`](../panel_framework/toasts.py) holds which responses keep them queued
instead. A host middleware that attaches queued messages of its own leaves alone a storage already
marked `used`, and a response with `HX-Location`, whose messages wait for the navigation.

`PostOnClickAction`, `ConfirmAction` and `EditAction` take `success_message`, or override
`get_success_message(ctx, changed)` to name the record. `DeleteAction` and
`EditableListRemoveAction` name it by default. A `ConfirmAction` subclass ends `handle_submit` with
`return self.success_response(ctx, changed)`, and another action gets the same by listing
`SuccessMessageMixin`. An override of `success_response` that navigates calls `super()` first, to
queue the message.

A reversible change happens on click and offers Undo; a hard delete or a costly action confirms.
Removing from a list offers Undo only where the host has a service that puts the thing back. A
change with Undo can also be reversed from the page (Restore, add it again), because the toast goes
away (WCAG 2.2.1).

Only a `PostOnClickAction` offers Undo:

- Set `undo_action` to the `action_name` of an action listed beside it, and give the first action a
  success message: Undo is a button on its toast, so a response that navigates has none.
- The undo action is an ordinary action with its own permission, service call and history. Its
  `get_row_queryset` includes the row in its changed state (the archived rows, for a restore): a
  queryset of only the visible rows answers 404.
- Any change to a watched record since the action, by anyone, refuses the undo.
- A `perform` that found nothing to change returns `None`, and its message has no Undo.
- Override `get_undo` to return a [`panel_framework.undo.Undo`](../panel_framework/undo.py) when the
  undo acts on another row or none. `perform` reads what it is about to overwrite through
  `ctx.once`, and locks (`select_for_update`) a watched record it does not write.
- `Undo.data` is untrusted request input, since a POST can be made by hand: the undo action
  validates it and narrows it to what the request may reach.

`StubArchiveAction`, `StubMakePrimaryAction` and `StubRemoveEntryAction` in
[`tests/stub_panels.py`](../tests/stub_panels.py) are the worked examples.

### Permissions

The framework asks the host one question: may this request hold this capability on this object. An
action answers it in two hooks.

- `permission_object(ctx)` is the object asked about: the page's instance, or on a list-level
  action the list's scope (`ctx.scope_object()`). `DeleteAction` narrows it to the instance alone.
- `has_permission(ctx)` is `True` for an action with no capability, `False` when
  `permission_object` returns `None`, and otherwise the config's answer.

The capability is the action's `capability`, or what `get_capability(ctx)` returns. Edit, create
and delete derive it from the model (`change_`, `add_`, `delete_<model>`). `is_offered(ctx)`
decides whether a permitted action's trigger renders, and `is_available(ctx)` is permission and
offer together. A trigger that is not available does not render, and the server refuses a
hand-built request for it all the same.

`EditableListPanel.get_actions()` returns `EditableListAddAction`, `EditableListEditAction` and
`EditableListRemoveAction`, each asking its capability of the parent instance. A subclass sets
`derive_capability = False` to state its own `capability`.

### Adding records

A dialog offers "Add and add another" only when asked to. `CreateInstanceAction` and
`EditableListPanel` take `add_another = True`. Another `FormPanelAction` puts
`panel_framework.actions.ADD_ANOTHER_BUTTON` ahead of "Add" in `submit_buttons`. In `form_valid`,
`wants_add_another(ctx)` is true when the dialog has the button and it was pressed, and
`add_another_response(ctx, events, "Added <name>.")` returns the dialog again with an empty form
and that status message.

### Optional fields

A dialog or panel form, and the bulk picker, add "(optional)" to the label of each field with
`required=False`, so a label never says it itself. Single checkboxes, disabled fields and hidden
fields are not marked. A form names in `no_optional_marker`, a tuple of field names on the class or
the instance, the fields that are not `required` yet are refused blank in some cases.
`field.label` stays bare, for error lines. A template of your own gets the marked label from
`panel_framework.forms.marked_label(field)`.

A field whose widget sets `use_fieldset`, such as radios or a checkbox group, is drawn as a
`<fieldset>` whose `<legend>` is that marked label and whose `aria-describedby` names its help text
and error. Focus sent to such a field goes to its picked control, else its first one.

### Errors that go as a field changes

`FormPanelAction.clear_errors_on_change: Mapping[str, tuple[str, ...]]` maps a field to the fields
whose change removes its error at once, without a request. Name the field itself, and any other its
check reads:

```python
class AddNumberAction(FormPanelAction):
    clear_errors_on_change = {"number": ("number", "country")}
```

The input loses `aria-invalid` and the error's id from `aria-describedby`. The error summary counts
the errors still shown and goes with the last one, unless it also holds an error of the whole form.
The server checks the value again only when the form is submitted. A field not named keeps its error
until then, which is the default.

### Forms that refresh as a field changes

A `FormPanelAction` lists the fields whose change refreshes the dialog in `refresh_on_change`, and
what that change re-renders in `refresh_scope`. `panel_framework.actions.RefreshScope` is the type
of the scope: `"dialog"` replaces the whole dialog body, `"after_fields"` replaces only the region
drawn from `after_fields_template`, so the fields keep their values and the focus.

Override `get_refresh_fields(ctx, form) -> Mapping[str, RefreshScope]` to choose them per request,
from the form that request builds. It returns each refresh field with its own scope, so one
dialog can have a select that re-renders everything and a text box that re-renders only the region
after the fields. A field that exists on only some forms is named only when the form has it. The
default returns each `refresh_on_change` name with `refresh_scope`, so an action that sets only the
class attributes behaves as before.

A refresh GET is bound to the query when it names one of those fields. The scope that applies is
that of the field htmx names in `HX-Trigger-Name`, and `refresh_scope` when the header is absent.
The `<noscript>` refresh submits follow the same names.

`refresh_labels: Mapping[str, str]` says what each field's `<noscript>` submit reads. A field not
named gets "Update the fields below", and an empty string leaves its submit out, for a field that is
no use without JavaScript.

```python
class SendAction(FormPanelAction):
    after_fields_template = "app/preview.html"

    def get_refresh_fields(self, ctx, form):
        fields: dict[str, RefreshScope] = {"channel": "dialog"}
        if "note" in form.fields:
            fields["note"] = "after_fields"
        return fields
```

### Forms with a file field

A `ModelForm` with a `FileField` or `ImageField` on a `FormPanelAction` uploads with no further
host code. A form with a file field posts as `multipart/form-data`. A field whose widget is
exactly Django's `ClearableFileInput` gets `panel_framework.widgets.PanelClearableFileInput`, which
shows the current file's basename and a Remove checkbox when the field is not required. A form
that declares its own widget keeps it. After a 422 the file input is empty, and each file field
the person had filled in gets `panel_framework.actions.CHOOSE_AGAIN_MESSAGE`.

The host owns the storage alias on the model field, size and type validators (the framework limits
neither), and a reverse-proxy body limit at or above the largest accepted file. The form must
accept Django's `(data, files)` arguments, because `FormPanelAction.get_form_kwargs` passes
`files`.

A request that fails with nothing to swap in (a 413, a 5xx, a network error) shows an error form
callout and Save works again. The callout is at the top of the dialog body, or above the fields of
an inline form, and it takes the place of the other form callouts there until the next request. A
live form shows the failure only in the save status in its card footer. A response that carries a
toast of its own gets no framework message. A host that shows a failed response some other way sets
`event.detail.requestConfig.panelErrorShown = true` in its `htmx:beforeSwap` handler.

### Picking a row by searching

`panel_framework.forms.SearchChoiceField(queryset, search=...)` is a `ModelChoiceField` that picks one
row by typing. `search(queryset, term)` narrows the field's own queryset, so an option is always a
row the field accepts on submit, which stays `ModelChoiceField`'s own "Select a valid choice" check.
`max_results` (20) caps the options and a "More matches, keep typing" line follows when more
matched; the term is stripped of spaces at both ends, and a term shorter than `min_term_length` (2)
after that answers no options; `no_results_message` words the empty answer.

On a `FormPanelAction` the text box asks the action's own URL for options with `<field>__search=<term>`.
A GET without that parameter, or naming a field that is not a `SearchChoiceField`, renders the dialog.
A row-scoped action resolves its row first, so a search for a missing or out-of-scope row is a 404.

To narrow a search by other fields of the form, name them in `search_with=("<field>", ...)`: their
current values travel with each search. The form that answers is then bound to the query and never
validated, so its `__init__` reads `self["<field>"].value()` and narrows `field.search` with it. The
query carries none of the other fields, so name every field that `__init__` reads for the search.
Narrowing `search` does not narrow what a submit accepts: a rule the submitted pick must obey is also
checked in validation.

A `SearchChoiceField` can be named in `refresh_on_change`: picking an option fires `change` on the
hidden input, which carries the refresh, and the text box keeps searching. The refresh leaves the
typed term off its query. Typing clears the pick at once, and `change` fires when the user leaves the
text box without picking again, so a refresh never lands on a search being typed.
The widget is `panel_framework.widgets.SearchChoiceInput`: a hidden input with the pk and a text box
showing the chosen label. The label is read from the form's own copy of the field, so a queryset the
form scopes in `__init__` labels the value.

The text box follows the WAI-ARIA combobox pattern with list autocomplete (`role="combobox"`,
`aria-autocomplete="list"`, `aria-expanded`, `aria-controls`, `aria-activedescendant`). The options
fill a `role="listbox"` and each is a `role="option"`; a visually hidden `role="status"` line
announces the count or the empty message. `Alpine.data("searchChoice")` drives it: Up and Down move
the highlight, Enter picks it (with none highlighted, Enter submits the form), Esc closes the list,
a click picks and a click outside closes. Typing clears the hidden pk, so a half-edited label never
submits the old row. A term shorter than `min_term_length` sends no request.

The list overlays the page. Inside a `<dialog>`, whose scrolling body would clip it, it takes space
in the flow instead: the dialog grows while the list is open, and the body scrolls to show it.

### Sliders, swatches, grid positions, segments and counted text

These are for editor forms. Each submits through native inputs, so a dialog, a `FormPanel` and a
live one read it alike. The widgets are in [`panel_framework.widgets`](../panel_framework/widgets.py).

- `SliderInput` picks a number within a range. Give the field an initial value within that range:
  a slider cannot be empty, so the browser picks a position for a missing value.
- `panel_framework.forms.SwatchField` picks one of a set of named colours (`Swatch`), drawn by
  `SwatchPicker`, and with `allow_custom` any colour. When the form's initial value is no longer
  offered, the picker shows it as an extra choice marked "No longer offered", and a save keeps it.
- `PositionPicker` picks one of the nine places of `GridPosition`.
- `SegmentedControl` picks one of a few choices shown side by side. It has no way to clear a pick
  unless the form adds a choice for that, worded other than Django's "---------", which is not
  drawn.
- `CountedTextInput` and `CountedTextarea` warn past a soft `limit` that does not stop a save. The
  column must hold longer text, such as a `TextField`, and a form field that sets `max_length`
  keeps Django's hard stop.

On an optional field, pressing the picked choice of a position picker or swatch picker again clears
it, which needs JavaScript. `PositionPicker` takes `required` from the field as the field was
built, so a form that changes a field's `required` in `__init__` sets `widget.is_required` to match.
`SwatchField` and the tile fields carry the change over themselves.

### Picking by picture (tile picker)

`panel_framework.forms.TileChoiceField` and `TileMultipleChoiceField` pick rows of a queryset from a
grid of pictures, such as images. A subclass implements `get_tile(obj)`, which returns a
[`Tile`](../panel_framework/tiles.py), and `label_from_instance` names it. The grid shows every row
of the queryset, with no search or paging, so keep it for a short set and use
[`SearchChoiceField`](#picking-a-row-by-searching) for a long one. For fixed choices that are not
rows, the widgets `TilePicker` and `TileMultiplePicker` in `panel_framework.widgets` take
`get_tile`.

The picker does not add images, so a form whose picker can be empty says in `empty_message` where
to add them. Unpicking the tile is the only way to empty an optional `TileChoiceField`, and it needs
JavaScript. Picking does not: with scripting off the native inputs show.

### Bulk actions

`panel_framework.bulk_actions` holds the action that runs once over the selected rows.

- `PermittedBulkAction[ActorT]` is the base a project subclasses. It changes only the rows its
  user may change: `permitted` decides which, read once for the preview and once for the run so
  the two agree. `scope_for_request` supplies the scope `permitted` narrows by and has no
  default, so an unscoped action returns `None` itself.
- Each skip reason is worded twice: `confirmation_skip_line` for the preview and `result_line`
  for the result.
- The dialog's title is "{label} {count} {noun}?", counting the rows that will change, with the
  table's noun. With nothing to change, or on an error, it is "{label}?". Override
  `confirmation_title` where the label does not read as a verb before a count. Its default returns
  `""`, as `ConfirmationWording.sentence` defaults to `""`, which draws no line.
- `failure_exceptions` names the exception types `apply` turns into a failed row; any other
  exception propagates. The row's reason is "could not be changed" unless the
  action overrides `failure_reason(exc, cleaned_data)`, which returns a phrase that follows a
  count ("{count} {reason}.") and is shown to the person, so it must not echo raw exception text.
- `register_bulk_action` files an action class under its table and name, and
  `bulk_actions_for_table` returns them in registration order.
- `destructive` is true when `variant` is `"error"`.

Over `BULK_BACKGROUND_THRESHOLD` rows the run is a background task, and fewer run inline.

### Bulk runs and their site

`BulkActionRun` is a plain model with an explicit `site` foreign key, and `BulkActionRun.objects`
filters by no site. Use only these:

- `BulkActionRun.objects.for_request(request)` reads in a view. A request that resolves to no site
  sees no runs.
- `BulkActionRun.objects.for_site(site_id)` reads in a worker or a sweep, which has no request.
- `BulkActionRun.objects.create(site=site, ...)` starts a run. `PermittedBulkAction` does this
  itself.

`.all()`, `.filter()`, `.get()` and a related manager each see every site's runs, and `Site` has no
reverse accessor for this reason. When no site resolves, the bulk-action view answers 422 before
the preview, and `execute` raises `PermissionDenied`.

## Dialogs and the quick view

Two shared elements hold every fragment the framework loads. `#app-modal` is the modal, driven by
the `appModal` Alpine component. `#quick-view` is the drawer a table row opens, driven by
`quickView`. A project's shell includes both.

### Dialogs

A dialog is three sibling components and nothing else at the top level: `c-modal-header`,
`c-modal-body` and `c-modal-footer`. It takes one of three shapes:

| Template | Use |
| --- | --- |
| `panel_framework/modal/confirm.html` | one form: the body, the reason field when `reason_form` is set, one confirm button |
| `panel_framework/modal/message.html` | states something and ends in a Close; used for refusals and empty messages |
| `panel_framework/modal/form.html` | a multi-field form that renders `hidden_fields` |

`c-modal-footer` draws its own Cancel at the left (`cancel`, `cancel_href`, `cancel_click`,
`focus_cancel`) and the slot's actions at the right. With `stepping="true"` it draws Previous and
Next slots instead and no Cancel. A footer's Cancel or Close calls `cancel()` and drops the input.
The header close control and Esc call `requestClose()`, which goes through the discard prompt for
a dirty form. A dialog's loading text ends in the ellipsis character, and its `hx-disabled-elt` is
`find button[type='submit']`.

A reversible change to one record gets no confirm
([Success messages and Undo](#success-messages-and-undo)). A confirm that deletes, or makes a change
that cannot be undone, is `error`; one for a reversible change that still confirms (a costly one, or
a bulk one, which has no Undo) is `primary`. The action's `confirm_variant` sets it.

The callout component depends on where the message sits: see
[Callouts by place](../panel_framework/CUSTOMISING.md#callouts-by-place). A message a script fills
in goes in `partials/request_error.html`. The confirm, delete, form and bulk dialogs show at most
one of their own messages at the top of the body, the most severe one. A message under a field is
not counted, and neither is a callout your template adds. A confirm that would change nothing is
disabled, and its button names the message that says why with `aria-describedby`: the disabled
reason, or the refusal or reason error that replaces it.

Only a dialog's body scrolls. A fragment opts in to the wide size with `data-modal-size="wide"` on
its root, or to `"full"`, which fills the screen, for a document with a second column beside it.

A dialog that shows a file holds `c-panel-file-preview` in a wide body, directly or inside a
`c-panel-lazy-region`. A PDF frame shrinks to keep what follows it in view, down to a minimum
height, after which the body scrolls. To do that, the dialog makes the preview and every wrapper
between it and the body `display: contents`, so padding, borders and layout classes on those
wrappers have no effect.

### The modal host

`partials/modal_host.html` holds the one `<dialog id="app-modal">`.

- A request whose target is `#app-modal-body` clears the previous fragment and records its
  trigger. When the fragment lands, `appModal` calls `showModal()`. A `closeModal` event on
  `<body>` closes it, which is how a success is seen: it swaps nothing, whether it answers 204 or,
  to carry a toast, 200 with `HX-Reswap: none`.
- A response with `HX-Reswap: none` never opens the dialog, so a save that sends `closeModal` and a
  toast out of band leaves it closed.
- Closing returns focus to the trigger, or to `#main-content` when a swap removed it. When a refresh
  replaced the region that held the trigger, focus goes to the same row's new trigger, matched by its
  `href`. When the refresh removes a dialog's trigger for good, as the first row does to the button
  under an empty message, focus goes to the same action's trigger elsewhere on the page, whatever
  `next` either link carries. The dialog closes before htmx saves history.
- After each fragment lands, the values of its forms are the baseline for the dirty-form guard. A dirty
  form held by Esc or `requestClose()` shows the discard prompt.
- `running` is true while a confirm that runs in the request is under way. The footer Cancel and
  the header close control are disabled and Esc does nothing. Every host of those components
  declares `running`, because the CSP build of Alpine throws on an undeclared name.
- `#app-modal-status` is a polite live region where a result that replaces the body is announced.

A validation error returns HTTP 422 with the form re-rendered, and the dialog never closes on it.
`appModal` then focuses the fragment's `[data-error-summary]`, else its first
`[aria-invalid="true"]` field. A refresh, by a bulk picker or a `refresh_on_change` field, keeps focus on the control the user is
on, a button included, or moves it to the nearest control the new body still has. A field rendered
as a hidden input counts as gone. Every other re-render focuses the fragment's `[autofocus]`
element.

### The quick view

`panel_framework.quick_view.QuickView` feeds the drawer a row opens. A `ListViewConfig` names it in
`quick_view`, and `None` means rows have none and the route answers 404. It is bound fresh per
request with `request` and `instance`, which the framework has already authorised.

| Member | Meaning |
| --- | --- |
| `template_name` | the template the drawer renders: the body only |
| `get_title()` | the heading, `str(instance)` by default |
| `get_subtitle()` | one muted line under it; empty means none |
| `get_context_data()` | the template's context |
| `refresh_events` | events that make an open drawer refetch when one names the shown instance in `event.detail.ids`; a closed or dirty drawer is marked stale |

A non-htmx request to the quick view URL redirects to the instance's full page. A row opens it
through `partials/quick_view_button.html` (`href`, `url`, `label`), which wraps
`c-quick-view-trigger`. A plain click opens the drawer. A click with a modifier key, a middle click
and "open in new tab" reach the full page.

`#quick-view` opens with `show()` at every width, never `showModal()`, so the list behind it stays
usable. It is a bottom sheet below 768px, a side drawer from 768px and a docked drawer from
1280px. The header's "Open full page" link (`#quick-view-open`) is its one link to the record. A
failed load shows an error callout with a Retry button. Dismissing a drawer whose body holds an
edited field goes through the discard prompt.

## Testing

### Stubs

The package's own tests use stub models (`tests/stub_models.py`, built by the `make_stub*` helpers
in `tests/helpers.py`), stub panels, tables, filters, actions and quick views
(`tests/stub_panels.py`), and a test URLconf (`tests/root_urls.py`). Two session
fixtures in `tests/conftest.py` serve the stub models: `_registered_stub_models` registers each one
under the `panel_framework` label, and `django_db_setup` creates and drops its table in a run where
a test asks for the database. A new stub model is added in `stub_models.py`, in the registration
lines of the first fixture and in the `stub_models` list of the second.

`tests/stub_panels.py` is imported under two module paths, by pytest and by the URL resolver, so it
fetches each model through `apps.get_model` at call time and builds a class that needs a model for
its `Meta` inside a `functools.cache` function.

### Rule functions

`panel_framework.testing` holds two modules a project calls from its own invariant tests. Each
function takes what to walk and returns the offending entries as strings, so a test asserts the
list is empty. Whatever differs between a project and the framework (a button tag, an exempt file,
an allowed set) is an argument.

- `panel_framework.testing.template_rules` checks templates: hand-styled control links, anchors
  without classes, hand-written tables, buttons setting their own size, hand-drawn alerts,
  request-error holders, callouts in the wrong place (`block_callouts_in_rows_or_fields`,
  `stacked_callouts`, `callouts_styled_by_the_caller`), and the dialog rules
  (`dialogs_missing_a_part`, `dialogs_with_a_footer_inside_the_body`,
  `dialogs_padding_their_own_body`, `dialogs_using_a_button_group`,
  `dialogs_declaring_the_wide_size`, `dialog_footer_problems`). Its `__all__` is the full list.
- `panel_framework.testing.action_rules` checks actions. `subclasses_of(PanelAction)` gathers every
  subclass, and `add_actions_not_in_header` fails an action whose label starts with an add verb and
  that renders in the footer. A class a project exempts is named by its dotted path.

`tests/invariants/test_templates.py` calls the same functions on the framework's templates and is
the pattern to copy.

### The conventions command

`manage.py check_panel_conventions` lists where a project's actions cells, headers and actions
break the rules in the `actions-and-bulk-actions` skill, "Triggers and buttons". It changes
nothing and exits 0 whatever it finds, so it cannot gate CI. It reads the project's own classes
that the URLconf's imports define, and its own templates, never a request. A finding about actions
that depend on a condition can therefore be wrong.

### The bulk-run scoping guard

`tests/invariants/test_bulk_run_scoping.py` parses each production `.py` file with `ast` and
reports every use of `BulkActionRun` whose manager call does not name a site. `unscoped_run_reads(path)`
returns `"<path>:<line>: <what>"` for each one. A project copies the file and points its root path
constant at its own code. Scope the read to fix a failure rather than widening the allowance.

### Browser tests

Browser flows live in `tests/playwright/`, each marked `playwright` and
`django_db(transaction=True)`, because the live server runs in another thread. The
`live_server_site` fixture sets the test `Site`'s domain to the live server's host. A flow signs in
with a Django `Client` and adds its session cookie to the browser context. Run each flow at the
three QA viewports and call `assert_no_horizontal_overflow`. `assert_canvas_holds_only_boxes`
fails on visible text or a control on the canvas outside a panel box.

`panel_framework.urls` mounts a reference page under `DEBUG`, behind staff-only access, showing
every component in every state. A new component gets an example there.

## Templates, components and scripts

### Where things live

The framework's templates are in `panel_framework/templates/`. `cotton/` holds the components:
`data-table`, `data-table-card`, `data-table-actions` and `data-table-cells/` draw tables;
`panel-action-menu`, with `partials/row_actions.html` and `partials/header_actions.html`, draws the
buttons and menu of a row or a header;
`modal-header`, `modal-body`, `modal-footer`, `modal-trigger` and `quick-view-trigger` draw dialogs;
the `panel-*` set draws everything else. `panel_framework/templates/panel_framework/` holds
`partials/`, `modal/`, `shell/`, `views/` and `panels/`. A component tag is a template file:
`<c-panel-callout>` is `cotton/panel-callout.html`. A tag with no file behind it renders nothing.
`panel_framework/reference.py` builds the reference page from
`panel_framework/templates/panel_framework/reference/_examples.html`.

### Overriding a template

Django uses the first template it finds for a path. To replace a framework template, add one at
the same path in a directory listed in the project's template `DIRS`, or in an app listed before
`panel_framework` in `INSTALLED_APPS`. Override the smallest piece. An override keeps the ids,
`data-*` attributes and Alpine names the original carries. It need not carry `data-testid`, which
only the framework's own tests read. `panel_framework/CUSTOMISING.md` lists every primitive, the
shell pieces and the hooks an override keeps.

### Controls

Framework templates draw controls with the package's primitives: `panel-button`,
`panel-button-group`, `panel-chip`, `panel-callout`, `panel-back-link`, `panel-date`,
`panel-datetime`, `panel-time-since`, `panel-pagination`, `panel-dropdown-menu`, `panel-icon` and `panel-page`.
Every anchor is a control: `c-panel-person-link` links a person, `c-panel-back-link` goes back, and
`c-panel-button` with `variant="link"` is a text action.

`c-panel-file-card` shows one file a record carries: `name`, `file_format` ("PDF"), `size` ("24 KB")
and `href`, which adds the Download button. Without `href`, `note` says why the file cannot be
downloaded.

- `download`, set to any value, puts the `download` attribute on the Download link, so the browser
  saves the file even when its view answers inline. Leave it unset for a view that may redirect:
  the browser would save the page the redirect leads to.
- `preview_url` turns the format, name and size into one link, named "Preview <name>", that opens
  the dialog fragment at that URL as a `c-modal-trigger` does. Download stays a separate button.

`c-panel-entry-disclosure` is a `<details>` inside an entry of an entry stream: `label` is the summary,
`entry_label` (the entry's `entry.label`) completes its accessible name, and the slot is what it holds.
It opens apart from "Show more", keeps the entry's top where it is, stays open through swaps and works
without JavaScript. Use at most one per entry: the stream remembers one.

`c-panel-file-preview` shows a file inside a dialog body or a page: `url`, `name` (the image's alt
text or the frame's title) and `kind`, `image` or `pdf`. An image fits the width and is never
enlarged. A PDF is framed in the browser's own viewer, and the frame gets its address only when
`navigator.pdfViewerEnabled` is true. The view at `url` answers `Content-Disposition: inline`, and
for a PDF also allows same-origin framing, which Django's default `X-Frame-Options: DENY` does not.
When the image fails to load or the browser has no PDF viewer, a callout says to download the file
and the "Open in new tab" link goes. The component draws no Download control, so put one beside it.
A PDF request that fails shows its response inside the frame, with no callout.

`c-panel-lazy-region` is a region of a dialog or page that fetches its content once it loads:
`url`, and `link_url` and `link_label` for the link a browser without JavaScript follows. It shows
a skeleton and is `aria-busy` until the fragment lands. The fragment view answers 200 with a
failure of its own written into it. An error status, a dropped connection or a timeout shows a
generic callout instead. A whole panel that is slow to build is a `LazyBodyPanel` (see "Lazy
panels").

`c-panel-page` takes `width`: `wide` (the default) is `max-w-7xl` and `narrow` is `max-w-4xl`. `full`
sets no maximum width, for a page whose content sets its own widths, such as one holding an
`EditorLayout`. It keeps `mx-auto w-full`, the vertical padding, and the horizontal padding unless
`flush="true"`. Any other value renders as `wide`.

`c-panel-form-field` draws one form field: its label, control, help text and error. A checkbox sits
on one row before its label; every other control has its label above. Both framework form
templates use it, and so does a host template that lays out its own fields. Its slot renders under
the field, for content that belongs to that field.

### The stylesheet

The compiled stylesheet is built from the package's CSS sources and the Tailwind classes its
templates use. After changing either, run `npm run panel_framework_css` in the package, or its
token and template tests fail.

### Alpine components

The framework registers its components in `panel_framework/js/alpine-components.js` and
`panel_framework/js/shell-components.js`. The CSP build of Alpine runs no inline expression, so a
handler is a method name and every name a template binds is declared by its component. A template
that names an unregistered `x-data` stays inert.

| Component | What it does | Mounted by |
| --- | --- | --- |
| `panelDropdownMenu` | opens, closes and positions a dropdown menu; closes on Esc, outside click and a scroll of the page or of a box around its button | `cotton/panel-dropdown-menu.html` |
| `sidePanel` | owns the navigation dialog, its toggle and the mobile sheet; declares `running` as false | `panel_framework/shell/base.html`, and `cotton/panel-toolbar.html` when `sheet_key` is set |
| `refreshTimer` | polls its own `hx-get` every `data-poll-seconds` while the tab is visible; stops, without navigating the tab, when the session has ended (a 401, an `HX-Redirect` or a redirect to another path) | the menu count in `panel_framework/partials/sidebar_nav.html` |
| `panelPoller` | polls a panel's region every `data-poll-seconds` while the tab is visible, with the marker it last saw; swaps the region in place, or fills the prompt slot, keeps open row details open, and waits while audio or video plays in the region | `panel_framework/panels/_panel_base.html`, when `poll_seconds` is set |
| `eventRefresh` | refetches its region when a domain event named in `data-refresh-events` fires on `<body>`, and keeps open row details open | `panel_framework/partials/list_refresh.html` and `panel_framework/views/_instance_header.html` |
| `panelTimeSince` | rewords the time since a moment every half minute while the page stays open, counting on from the seconds the server rendered in `data-seconds` | `cotton/panel-time-since.html` |
| `panelCopyValue` | copies the value of a read-only input with the clipboard API, selects the input when the clipboard is unavailable, and announces "Copied" in a polite live region | `cotton/panel-copy-value.html` |
| `refocusAfterRequest` | focuses the element `data-refocus-id` names after an htmx request | `panel_framework/partials/inline_record_form.html` |
| `tabStrip` | scrolls the tab strip so the active, clicked or keyboard-focused tab is in view, clear of the edge fades | `panel_framework/panels/_tab_nav.html` |
| `filePreview` | gives a PDF frame its address when the browser has a PDF viewer; shows the cannot-show callout for an image that fails to load or a browser without a viewer | `cotton/panel-file-preview.html` |
| `entryStream` | fits an entry stream's box to the window, keeps the reader's place and what they opened through swaps, offers and announces new entries, and shows the toast for a failed "Load older" | `panel_framework/panels/_entry_stream_base.html` |
| `panelToast` | closes a toast card: a success or info card on a timer or when a later one arrives, a warning or error only by hand; F8 reaches it | `panel_framework/partials/toast_card.html` |
| `lazyRegion` | tracks its region's `aria-busy` and shows the callout when the region's own request fails | `cotton/panel-lazy-region.html` |
| `liveForm` | drives a live `FormPanel`: debounces typing, fires `liveSave`, tracks the save state for the footer status, and guards navigation while a save is pending or failed | `panel_framework/panels/form_panel.html`, when `live` is true |

## List section tabs

A `ListViewConfig` whose `get_tabs(request)` returns `ListTab`s shows one table per tab. Each
`ListTab` holds:

| Attribute | Meaning |
| --- | --- |
| `name` | the URL segment, unique within the section |
| `label` | the tab's title |
| `list_view` | the tab's `DataTable` |
| `table_key` | namespaces the tab's query parameters, so tabs never share search, filter, sort or page state |
| `actions` | a callable from the request to that tab's action instances; a header action shows only on the tab that returns it |
| `refresh_events` | the events that make the tab's table fetch itself again |
| `row_sequence` | a callable from the request to the tab's rows, when they are computed rather than a queryset; the tab's table is then a sequence table (no search, sort, export or bulk actions; `noun` and `noun_singular` set) |
| `bulk_actions` | a callable from the request to the tab's bulk actions, used instead of the section's `get_bulk_actions`; `None` (the default) keeps the section's |
| `subtitle` | replaces the section's `get_subtitle` on this tab ([List page subtitle and help](#list-page-subtitle-and-help)) |
| `intro_template_name` | deprecated ([List page subtitle and help](#list-page-subtitle-and-help)); it replaces the section's intro on this tab, and `None` keeps it |
| `model` | on a section whose `models` lists several, the one model this tab's table covers: its rows come from the tab's own `list_view` queryset, with search, filters and paging, not from the section's mixed rows. Without it the tab keeps the mixed rows |

The first tab is served at the section's own URL and the others at `<section>/__tab/<name>`; an
unknown name is a 404, and so is `__tab` on a section without tabs. The tab row sits at the foot
of the page header band and a click swaps the whole `#main-content`. With no tabs, or one, the
section is the single table from `list_view`, `table_key`, `get_actions` and `refresh_events`.
`get_cell_context` applies to every tab, and `get_bulk_actions` to every tab without its own
`bulk_actions`. A sequence tab in a section with bulk actions therefore returns an empty list from
`bulk_actions`.

## Form field headings

A form class may set `field_headings`, a dict from a field name to a heading. The default form
template (`partials/form.html`) draws each heading as an `<h3>` panel heading before its field.
Fields the dict does not name get none.
