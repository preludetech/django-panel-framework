---
name: panel-framework
description: "How a django-panel-framework page looks and behaves: list and instance views, data tables, actions and triggers, filters, the quick view, dialogs and sheets, the selection bar, and the invariant tests that enforce each rule. Use when building or changing a panel, table, action, filter, quick view or dialog, when writing a test for one, and when capturing feedback on how one looks."
allowed-tools: Read, Grep, Glob, Skill
---

# Panel framework

`panel_framework` is a Django toolkit for building management pages from panels: tables, record
pages, actions, filters, dialogs. A rule about how a panel-framework page looks or behaves lives
in the panel-framework skills, not in a host's brand guidelines: a trigger size, a table footer, a
sheet's chrome. A host that keeps its own page-by-page rules (which page holds which action) keeps
them in its own skill.

## Vocabulary

- `Panel`: a subclass is a definition (model, fields, children, template). An instance is bound
  fresh per request from a `PanelContext`, and the instance is what renders.
- `PanelStack`, `TabSet`, `DataTablePanel`, `InstanceDetailsPanel` and `EditableListPanel`: the
  shapes a panel takes.
- `ListViewConfig`: a section's table page, with its quick view.
- Actions and triggers: an action is the operation; a trigger is the button or link that starts it.
- Quick view: the sheet that previews a table row without leaving the table.
- Public names: a framework module lists what a host may import in `__all__`. `tasks`, `checks`,
  `field_display` and `templatetags` are private, except `return_url_tags`, which a hand-written
  dialog template loads.

Components live in `panel_framework/templates/cotton/` inside the installed package.

## The reference page

`panel_framework.urls` serves a page that shows every component. Mount it under `DEBUG`, behind
staff-only access:

```python
if settings.DEBUG:
    urlpatterns += [path("panel-framework/", include("panel_framework.urls"))]
```

Open it to see a component rendered before deciding how to use it.

## The API reference

`docs/reference.md` documents the settings, form panels, where an action renders, buttons, list
rows and filter search. It is a path in the package repository. When the file is not on disk, read
`https://raw.githubusercontent.com/preludetech/django-panel-framework/v<plugin version>/docs/reference.md`,
with `<plugin version>` read from `${CLAUDE_PLUGIN_ROOT}/.claude-plugin/plugin.json`.

## The other skills

Read the skill that matches the work. Each is `panel-framework:<name>`.

- `panel-framework:host-contract`: what a project must provide, and every system check. Read it
  when installing the framework or when a `panel_framework.` check fires.
- `panel-framework:defining-a-panel`: panels, views, `PanelContext`, lazy bodies. Read it when
  declaring a page.
- `panel-framework:tables-and-filters`: tables, columns, filters, search, sorting, paging, row
  detail and the selection bar. Read it when building or changing a data table.
- `panel-framework:actions-and-bulk-actions`: actions, triggers, permissions, bulk actions. Read it
  when adding an operation a user starts.
- `panel-framework:dialogs-and-quick-view`: dialogs, sheets, the quick view, the modal host. Read
  it when an action or a row opens an overlay.
- `panel-framework:testing-panels`: stub models and panels, fixtures, the rule functions. Read it
  when writing or running a test for a panel.
- `panel-framework:components-and-templates`: cotton components, template tags, overriding
  templates, padding and phone rules. Read it when editing a template or a component.

## The visual checklist

`resources/visual_checklist.md` lists what to check in a screenshot of a panel-framework page at
every viewport that the framework's components do not already guarantee: the host's own templates,
content and configuration. Read it when reviewing a page's layout, or after changing a template or a component.

## Config keys

`.claude/panel-framework/config.md` holds one bullet per key, all set by the host:

- `Manage command`: runs the host's `manage.py`. `/panel-framework:init` (through
  `resources/init_steps.md`) and `/panel-framework:update` use it.
- `Test command`: runs the host's tests. `/panel-framework:update` uses it.
- `Tailwind build command`: rebuilds the host's stylesheet. `panel-framework:components-and-templates`
  and `/panel-framework:update` use it.
- `Testing skill`: the host's own test fixtures. `panel-framework:testing-panels` defines it.
- `Icon skill`: the host's icon set. `panel-framework:host-contract` defines it.
- `File storage skill`: the host's storage aliases. `panel-framework:actions-and-bulk-actions`
  defines it.
- `Vocabulary skill`: the verbs on the host's buttons. `panel-framework:actions-and-bulk-actions`
  and `panel-framework:dialogs-and-quick-view` define it.
- `Host panel skill`: the host's own panel rules, defined below.

A blank key is a missing key. Report it as missing, apply only the generic rules and carry on.

### Host panel skill

When `Host panel skill` is set, invoke that skill with the `Skill` tool for the host's own panel
rules: which page holds which action, and the host's layout. When it is blank, say so, and carry
on with the generic rules in these skills.
