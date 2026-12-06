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
  `field_display` and `templatetags` are private.

Components live in `panel_framework/templates/cotton/` inside the installed package.

## The reference page

`panel_framework.urls` serves a page that shows every component. Mount it under `DEBUG`, behind
staff-only access:

```python
if settings.DEBUG:
    urlpatterns += [path("panel-framework/", include("panel_framework.urls"))]
```

Open it to see a component rendered before deciding how to use it.
