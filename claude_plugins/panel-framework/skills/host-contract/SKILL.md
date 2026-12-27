---
name: host-contract
description: "What a Django project must provide for django-panel-framework to work: the icon component, the page shell and its scripts, the site resolver, a durable task backend, the housekeeping sweeps it schedules, the public API, and every system check the framework registers (E001 to E014, W001 to W005) with what fires it. Use when installing or upgrading the framework, wiring a project to it, when `manage.py check` reports a panel_framework error or warning, or when a bulk action does not run."
allowed-tools: Read, Grep, Glob, Skill
---

# What the host provides

The framework works as installed, but a few things belong to the project that mounts it. This
skill lists each one and the check that reports it missing.

A pointer below to `panel_framework/CUSTOMISING.md` is a path in the package repository. When the
file is not on disk, read
`https://raw.githubusercontent.com/preludetech/django-panel-framework/v<plugin version>/panel_framework/CUSTOMISING.md`,
with `<plugin version>` read from `${CLAUDE_PLUGIN_ROOT}/.claude-plugin/plugin.json`.

## Icons

Every icon is drawn through the `c-panel-icon` component, which takes `name`, `class` and
`aria_label`. `panel_framework.checks.REQUIRED_ICON_NAMES` is the set of names the framework's own
templates draw, and the package ships a body for each in `panel_framework/icons/`. A host that
overrides `c-panel-icon` (for example to forward to its own icon component) must draw every name in
that set, `unknown` included: the scope switcher draws it for a scope with no image and no initials.
Names that host data supplies, such as a sidebar item's `icon`, an empty state's `icon`
or a button's `icon_left`, need a body each: a name with no body raises `TemplateDoesNotExist`.

How the host serves icons, and which names its icon set calls them, is the host's own: read the
skill named by the `Icon skill` key in `.claude/panel-framework/config.md`. When the key is blank,
report it as missing and apply only the rule above. `panel_framework/CUSTOMISING.md` has the
icon section.

## The shell

`panel_framework_view` renders `panel_framework/shell/base.html` unless the view passes a
`template_name`. A host with its own base template passes it, and that template includes the
framework's pieces from `panel_framework/shell/`: `styles.html`, `scripts.html`, `alpine.html`,
`toasts.html`, `navigation.html` and `overlays.html`, in the order `panel_framework/CUSTOMISING.md`
gives. Three things in it are not optional:

- `hx-headers` on `<body>` carries the CSRF token, or every htmx POST answers 403.
- A `sidePanel` wrapper holds the navigation and the main region, because the menu toggle in each
  page header belongs to it.
- The page sits in `#interface-main` and the overlays sit outside it, so an open dialog survives an
  htmx swap of the page.

The framework's scripts find elements by id, so a host does not reuse `#interface-main`,
`#main-content`, `#instance-header`, `#sidebar-nav`, `#breadcrumbs`, `#page-title`, `#shell-notices`, `#app-modal`,
`#app-modal-body`, `#quick-view*`, `#scope-announcer`, `#scope-switcher`, `#toast-region-polite` or
`#toast-region-assertive`.

A host with its own base document sets `PANEL_FRAMEWORK_SHELL_PARENT` to that template (for example
`"myapp/base.html"`; the default is `panel_framework/shell/document.html`, the package's own
document) and defines a `document_body` block in it. `panel_framework/shell/base.html` extends the
parent the setting names and fills that block. The setting reaches the template through the
`panel_framework.context_processors.shell_parent` context processor, which the host lists in
`TEMPLATES[...]["OPTIONS"]["context_processors"]` whenever it sets the setting: without it the
shell ignores the setting and renders the default document (`panel_framework.W004`). The block
contract, `site_header` and `site_footer` are in `panel_framework/CUSTOMISING.md`, "Your own shell".

A host that builds its own Tailwind stylesheet runs `manage.py write_panel_framework_css` before
each build and imports the file it writes; that file also imports the shell's side-panel rules
(`panel-framework:components-and-templates`). Any change to the framework's own CSS sources or
template classes needs `npm run panel_framework_css` in the package, or its tests fail.

## Messages and toasts

Actions report through Django's `messages`, so the host installs that framework with its middleware,
and lists its context processor for the messages a full page draws. The framework attaches queued
messages to htmx responses itself, so the host writes no middleware for that. For one it already
has, see "Success messages and Undo" in `docs/reference.md` (`panel-framework:panel-framework` says
where to read it).

A host's own shell includes `shell/toasts.html`. One that writes its own instead needs its
`<template data-post-failed>`, without which a post that fails to save shows nothing, and the other
hooks in `panel_framework/CUSTOMISING.md`, "Overriding toasts".

## Scripts

The host's base template loads, in this order:

1. htmx 2.x. `panel_framework/shell/scripts.html` loads the bundled copy and sets the history
   cache off, because a restored page must come from the server with the rows and permissions of
   now.
2. `panel_framework/js/shell-components.js` (`sidePanel`, `refreshTimer`, `visibilityPoller`).
3. `panel_framework/js/alpine-components.js`.
4. The host's own Alpine component scripts.
5. Alpine's CSP build, last: it starts as soon as it loads, and an `x-data` name it meets before
   registration stays inert.

A host that already loads htmx and Alpine leaves out `scripts.html` and `alpine.html` and loads the
two framework scripts itself.

## Shell notices

`PANEL_FRAMEWORK_SHELL_NOTICES` is the dotted path of a callable that takes the request and returns
a sequence of `panel_framework.shell_notices.ShellNotice(tone, text, link_label=None,
link_url=None, problem="", item="", several="")`. The default is `None`: nothing renders. Each
notice is a `<c-panel-callout-page>` (announced as `role="status"`, even an error one) in
`#shell-notices`, under the header band at the top of the canvas. It is part of `#main-content`, so
it appears or goes away with the page content.

Give notices about the same thing one `problem`, so that they show as one:

- `item` names what each notice is about, and `several` is the heading over the items, with
  `{count}` for their number ("{count} mailboxes have stopped syncing"). A notice alone in its
  `problem` shows its own `text`.
- A merged notice has one button, so its notices share `link_label` and `link_url`. Different ones
  raise `ImproperlyConfigured`.
- `problem` without both `item` and `several`, or a `several` without `{count}`, raises
  `ValueError` when the notice is built.

The most severe notices come first: error, warning, info, success. A merged notice takes the tone
and `several` of the most severe in its group
(`panel_framework/shell_notices.py`, `resolve_shell_notices`).

Keep each `text` short (`panel-framework:components-and-templates`, "Callouts by place"), and
return nothing for a page that already shows the same fact beside the thing it is about. The
callable runs on every shell page and navigation, so it keeps to one cheap query. A path that
cannot be imported or is not callable raises `ImproperlyConfigured` when resolved; no system check
covers it.

## Sites

`PANEL_FRAMEWORK_SITE_RESOLVER` is the dotted path of a callable that takes the request and
returns its `Site`, or `None` or a `RequestSite` when the request belongs to no site. Whatever it
raises propagates. The default is `panel_framework.sites.current_site_or_none`, which wraps
`django.contrib.sites.shortcuts.get_current_site` and answers an unknown host with `None`. There
`settings.SITE_ID` wins over the host name: a project that serves several sites from one process
sets its own resolver, or every request shares one site's runs.

`panel_framework.sites.resolve_site` returns the `Site`, or `None` when the resolver returns `None`
or a `RequestSite`. It resolves once per request. A path that cannot be imported or is not
callable, or a resolver that returns anything else, raises `ImproperlyConfigured`.

`BulkActionRun` is a plain model with an explicit `site` foreign key, and its manager filters by no
site. How a run is scoped, and what a view does when no site resolves, is in
`panel-framework:actions-and-bulk-actions`.

## The task backend

A bulk action over `BULK_BACKGROUND_THRESHOLD` rows runs as a background task. The host sets
`settings.TASKS["default"]["BACKEND"]` to a durable backend and runs a worker for it. The immediate
and dummy backends run the task inline or never, so with `DEBUG` off the framework warns
(`panel_framework.W001`). Silence it with `settings.SILENCED_SYSTEM_CHECKS` only when that is
intended.

## Housekeeping

The framework schedules nothing. The host schedules the sweeps in `panel_framework.housekeeping`
over the models that hold run records:

- `mark_unpicked_runs_failed(model, max_age_seconds)`: closes as failed a queued record older than
  that, because no worker took its task. The task is not requeued.
- `mark_orphaned_runs_failed(model, max_age_seconds)`: closes as failed a running record started
  longer ago than that. The work is not run again, since part of it may have been applied.
- `delete_finished_records`: deletes records that finished more than `retention_days` days ago,
  including the ones the two sweeps closed.
- `sweep_run_records`: all three for one model, returning `(unpicked, orphaned, deleted)`.

Each closing sweep takes an optional `report_closed` callback, called once per closed record with
its model, primary key and site id, so the host can tell the requester.

## Public API

A framework module lists what a host may import in `__all__`. `tasks`, `checks`, `field_display`
and `templatetags` are private, except the `return_url_tags` library a hand-written dialog
template loads. Import from a module that has an `__all__`, and treat a name
outside it as internal.

## System checks

`manage.py check` runs these. An id in `settings.SILENCED_SYSTEM_CHECKS` silences a warning.

| Id | Level | Fires when |
| --- | --- | --- |
| `panel_framework.E001` | error | a name in a panel's `fields` is not a field, property or method on its model |
| `panel_framework.E002` | error | a panel declares `fields` but no `model` |
| `panel_framework.E003` | error | a value in a panel's `children` is not a `Panel` subclass |
| `panel_framework.E004` | error | a `DataTablePanel`, or a `ListViewConfig` that declares `list_view`, has no `table_key` |
| `panel_framework.E005` | error | a `table_key` is not lowercase letters, digits and underscores |
| `panel_framework.E006` | error | two descendant tables of one container share a `table_key` |
| `panel_framework.E007` | error | a filter key is not lowercase letters, digits and underscores, or is one of `q`, `sort`, `page`, `export`, `children`, `all`, `layout` |
| `panel_framework.E008` | error | a table's `default_sort` names a field no sortable column sorts by |
| `panel_framework.E009` | error | an `EditableListPanel` has no `ModelForm` as its `form_class`, a `parent_field` that is not a foreign key on that form's model or that the form lists, a `max_entries` that is not `None` or a positive integer, no `refresh_events`, or a `layout` other than `list` or `table` |
| `panel_framework.E010` | error | `c-panel-icon` raises when it draws a name in `REQUIRED_ICON_NAMES` |
| `panel_framework.E011` | error | an `EditorLayout` has a `children` key other than `rail`, `main` or `pane`, or has no `main` child |
| `panel_framework.E012` | error | a panel's `poll_seconds` is not `None` or a positive integer |
| `panel_framework.E013` | error | a table with `reorder_action` has a sortable column, a `default_sort` or `has_child_rows` |
| `panel_framework.E014` | error | a table's `layouts` is empty or names a layout other than `table` and `tiles`; or it lists `tiles` and does not override `get_tile`, has a primary column that is not a link, sets `reorder_action` or `has_child_rows`, or overrides `get_row_template_name` |
| `panel_framework.W001` | warning | the task backend is an immediate or dummy backend and `DEBUG` is off |
| `panel_framework.W002` | warning | `settings.SITE_ID` is set, the resolver is still the default, and the database holds more than one `Site` |
| `panel_framework.W003` | warning | `c-panel-icon` draws nothing for a name in `REQUIRED_ICON_NAMES` |
| `panel_framework.W004` | warning | `PANEL_FRAMEWORK_SHELL_PARENT` is not the default and no template backend lists `panel_framework.context_processors.shell_parent` |
| `panel_framework.W005` | warning | a table's `empty_message` is blank, unless the table is `EntryStream` itself or `empty_state_template_name` names a template of the table's own |

The panel checks (E001 to E009, E011 and E012) walk every `Panel` and `ListViewConfig` subclass reachable from the
root URLconf, which they import first, since the framework keeps no registry. E013 checks each table those name, and every `DataTable`
subclass that has no subclass of its own. E014 and `panel_framework.W005` cover the tables E013 does.
`panel_framework.W002`
counts sites, so it runs only under `migrate` or `manage.py check --database default`.
