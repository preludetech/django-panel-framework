---
name: testing-panels
description: "How to test django-panel-framework code with pytest and pytest-django: stub models and stub panels, the test URLconf, the session fixtures that register the stub models and create their tables, the double-import hazard, the panel_framework.testing rule functions (template_rules, action_rules) a host runs over its own templates and actions, the bulk-run scoping guard, Playwright flows against the reference page, holding a response with page.route to test a slow navigation, and the Playwright flow pattern for a live form. Use when writing or changing a test for a panel, action, table, filter or dialog, when adding a host invariant test, and when a stub model or stub panel misbehaves."
allowed-tools: Read, Grep, Glob, Skill
---

# Testing panels

The package's own tests prove the framework without any host app: stub models, stub panels and a
test URLconf stand in for a host. A host proves its own panels the same way and adds the framework's
rule functions over its own templates and actions. The general test standard (layout, markers,
fixtures) is the skill named by the `Testing skill` key in `.claude/panel-framework/config.md`.
When the key is blank, report it as missing and use plain pytest and pytest-django conventions.

## Stubs

- Stub models are in `tests/stub_models.py`, built by the `make_stub*` helpers in
  `tests/helpers.py`. They have no factories. They are test-only, with no migrations.
- Two session fixtures in `tests/conftest.py` serve the stub models. `_registered_stub_models` is
  autouse: it registers each one in the app registry under the `panel_framework` label and pops the
  entries at the end. `django_db_setup` overrides pytest-django's fixture of that name: it creates
  the tables the test database lacks and drops them at the end, only in a run where a test asks for
  the database. An autouse fixture must not need the database, or a file with no database test
  fails when run alone. Add a new stub model in three places: `stub_models.py`, the registration
  lines and the `stub_models` list.
  The unblock covers only the schema work on either side of the `yield`: holding it open across the
  `yield` would let an unmarked test write rows outside a transaction.
- Stub panels, tables, filters, actions and quick views are in `tests/stub_panels.py`, and
  the stub config is the `ListViewConfig` the test URLs serve. A new behaviour gets a stub there
  before it gets a test; `StubQuickView` is the worked example of a quick view.
- `tests/root_urls.py` is the test URLconf: `tests/urls.py` under `test-panel/`, plus the admin so
  the staff-only redirect resolves. An autouse fixture points the root URLconf setting at it, so a test reverses
  only names that URLconf holds (`panel_framework_test:framework` and the reference page).
- Other autouse fixtures keep tests isolated: the stub file storage is a per-test temporary
  directory, the recording capability stub is reset before and after each test, and the test
  template directory and the framework's own template directory come ahead of the project's, so a
  host's override of a framework component never changes what a framework test renders.
- `make_staff_user` builds the staff user a test acts as. `mock_site_context` and `site` fixtures
  (`tests/standalone_fixtures.py`) give the standalone site.

## The double-import hazard

`tests/stub_panels.py` is loaded twice under two module paths: by pytest as a test helper and by
Django's URL resolver through `tests/urls.py`. A module-level `import` of `stub_models` in it would
register the stub models at an unexpected moment, before `_registered_stub_models` has run, and could
define them twice. So `stub_panels.py` fetches each model through `apps.get_model` (or a small
function that imports on first use) at call time, never at import time. A class that needs a model
for its `Meta` is built inside a `functools.cache` function. Follow the same rule in any new stub
module that the URLconf imports.

## Rule functions a host runs

`panel_framework.testing` holds two modules a host calls from its own invariant tests. Each
function walks the files or classes it is given and returns the offending entries as strings, so a
test asserts the list is empty. None names a host path, tag or spelling: whatever differs between
the framework and a host (a button tag, a prose-exempt file, an allowed set) is an argument.

- `panel_framework.testing.template_rules` checks templates: hand-styled control links, anchors
  without classes, hand-written tables and touch heights, buttons setting their own size, expanding
  chevrons that do not turn, hand-drawn alerts, request-error holders, and the dialog rules (a
  header, body and footer, no footer inside the body, no padded body, no button group, loading
  text, disabled elements, the wide size). Their meaning is in
  `panel-framework:tables-and-filters`, `panel-framework:actions-and-bulk-actions` and
  `panel-framework:dialogs-and-quick-view`. Read the module's `__all__` for the full list.
  Three rules hold the callouts to their places
  (`panel-framework:components-and-templates`, "Callouts by place"):
  `block_callouts_in_rows_or_fields`, `stacked_callouts` and `callouts_styled_by_the_caller`. Each
  takes the callout tag names without `c-`, a host's own included: the first two the block
  callouts (every kind but `panel-callout-text`), the third every callout. Give the first a
  `row_or_field_templates` glob for the cell and field notice templates that Python names.
- `panel_framework.testing.action_rules` checks actions: `subclasses_of(PanelAction)` gathers every
  subclass at any depth, and `add_actions_not_in_header` fails an action whose label starts with
  an add verb (the module's list of add verbs) and that renders in the footer. A class a host exempts is named by its
  dotted path.

A host test calls a function with its template root and its own arguments, then asserts the result
is `[]`. The package's `tests/invariants/test_templates.py` calls the same functions on the
framework's templates and is the pattern to copy. Pass a host template directory only after the
host's components are named the way the rule expects, or pass the host's names as the arguments.

Three package invariants also guard what a host builds on: `test_reason_mixin.py` (every
`ReasonMixin` subclass submits through the mixin's `handle_submit`), `test_alpine_registration.py`
(every `x-data` name a framework template uses is registered by `Alpine.data`) and
`test_public_names.py` (every name a public module lists in `__all__` exists).
`tests/test_import_guard.py` fails on a framework import of any host module: reach host behaviour
through a setting.

## The bulk-run scoping guard

`tests/invariants/test_bulk_run_scoping.py` enforces the rule in
`panel-framework:actions-and-bulk-actions`. It parses each production `.py` file with `ast`
(directories named `tests` and `migrations` excluded) and reports every use of `BulkActionRun`
whose manager call does not name a site.

- `unscoped_run_reads(path)` returns `"<path>:<line>: <what>"` for each offending read. The test
  over the real tree asserts the list is empty once the allowed pairs are removed. The allowance is
  a set of `(file, manager)` pairs, and the package's only entry is the worker's `_base_manager`
  read in `bulk_runs.py`.
- A host copies the file and points the file's root path constant at its own code. Do not widen the allowance to
  fix a failure: scope the read.
- The guard is tested with generated source: `tmp_path` modules holding one unscoped read per
  parametrised case (`filter`, `get`, `all`, `objects` kept in a variable, both private managers)
  must each be reported, and one scoped read per case must not. Add a case for any new unscoped
  shape before widening the matcher.
- A last test asserts a `Site` has no `bulkactionrun_set` reverse accessor, so a read through the
  site cannot skip the scoping.

## Testing a toast

- A POST that queues a message needs a session and message storage, and answers 200 with
  `HX-Reswap: none` where it would answer 204. `post_with_messages` and `toasts` in
  `tests/view_helpers.py` build the one and read the other (`tests/test_toasts.py`).
- A card's text includes its buttons' "F8" key and, with Undo, "Press F8 to undo.", so read the
  message from the card's `<p>`.
- The reference page's cards are still examples that no button or timer drives. A flow that needs a
  live toast uses a stub panel (`tests/playwright/test_toast_flow.py`, `test_undo_flow.py`).
- Test a card's timer on Playwright's clock: `page.clock.install()`, then stop it. htmx finishes
  starting on a timer, so after a reload under the stopped clock run it on briefly before a click.

## Testing a live form

`tests/playwright/test_live_form_flow.py` is the pattern for a live `FormPanel`. The stub editor tab
in `tests/stub_panels.py` (`StubEditorLayout`: a live form in `main`, a preview that refreshes on the
form's event in `pane`) stands in for a host's page, because the reference page renders static data
and has no record a save can reach. Copy its shape.

- One test per journey, each case a helper that leaves the form ready for the next. The first case
  is the no-lost-keystrokes flow: type a sentence at speed with the save route held, then assert
  every character is in the field, focus is still on it, the caret is at the end, and the status
  line reads "Saving..." while held. Release the save, then assert "Saved", the preview shows the
  sentence and the stored value equals it.
- Hold requests with `page.route` and answer them on demand ("Testing a slow navigation"), so a test
  controls the order answers arrive in. A burst of edits released newest first must still end on the
  last edit in the store and the preview.
- Cover each rule the form has: a `change` and Enter save at once; no save during an IME
  composition and one 500 ms after it ends; "Saved" never shows while an edit is pending; an
  invalid value shows its field error, keeps focus and reads "Not saved. Fix the highlighted
  field."; a 422 for an older save leaves newer typing alone; a blocked request reads "Not saved.
  Check your connection." and Retry recovers; a request that never answers fails after 10 s.
- Read the status line from `[data-live-status]`, and record what the `role="status"` region
  announces to assert it speaks on the first save and on a failure and stays quiet on routine saves.
- `test_live_form_navigation_flow.py` covers the guards: `beforeunload` while a debounce is pending
  or after a failed save and not after "Saved", and a tab click after typing or after a failed save.
- A live panel's markup is also tested without a browser, in `tests/test_form_panel.py`: the
  section's `x-data`, the form's hidden `live` field, `hx-trigger`, `hx-sync` and timeout, no
  `hx-disabled-elt` or `hx-indicator`, the `<noscript>` Save button, each `ImproperlyConfigured`
  case, a valid POST's `HX-Trigger`, an invalid POST's 422.
- `test_editor_layout_flow.py` shows the layout checks: side by side or stacked by container width
  at each layout viewport (listed in the playwright helpers), and no horizontal scroll.

## Playwright against the reference page

Browser flows live in `tests/playwright/`, each marked `playwright` and
`django_db(transaction=True)`: the live server runs in another thread, so the test's rows must be
committed.

- The `live_server_site` fixture sets the test `Site`'s domain to the live server's host, because
  the site is resolved from the request host.
- The test URLconf has no login page, so a flow signs in with a Django `Client` and adds its
  session cookie to the browser context of that test only.
- Run each flow at the three QA viewports (listed in the playwright helpers) and call
  `assert_no_horizontal_overflow`. A journey that changes no data loops over the viewports inside
  one test. A journey that writes data is not looped: give it a case per viewport
  (`test_scope_switcher_flow.py`), so each width starts from fresh rows, or run it once and loop
  only the layout checks.
- `assert_canvas_holds_only_boxes` fails on visible text or a control on the canvas outside a panel
  box; call it from the browser test of any new page.
- An autouse fixture removes htmx's settle delay: a click that lands inside it is dropped, which
  makes flows flaky and cannot happen to a person.
- `test_component_reference_flow.py` drives the reference page: `panel_framework.urls` mounts it
  under `DEBUG` behind staff-only access, and it shows every component in every state. A new
  component gets an example there, and a flow that needs a component in a state opens it from that
  page instead of building a stub panel.
- A reference page example that loads something gets it from the reference view
  (`_example_response` in `panel_framework/reference.py`), because the test URLconf's catch-all
  hides an address no host serves.

## Testing a slow navigation

A link or button that navigates shows a pending state while its response is out, and the area it
replaces shows a loading state once the response is slow. A test makes the response slow by holding
it with Playwright's `page.route`. The package's `HeldRoutes` (`tests/playwright/helpers.py`) is a
test helper that the installed package does not ship, so a host writes these lines itself:

```python
page.goto(record_url)
held: list[Route] = []
page.route(f"**{tab_path}", lambda route: held.append(route))
tab = page.get_by_role("link", name="Details")
area = page.locator("[data-tab-set]")

tab.click()
expect(tab).to_have_attribute(
    "data-navigation-pending", re.compile("inside|outside|icon")
)
expect(area).to_have_attribute("aria-busy", "true")
assert len(held) == 1

held[0].continue_()
page.unroute(f"**{tab_path}")
expect(area).not_to_have_attribute("aria-busy", "true")
expect(page.locator("[data-navigation-pending]")).to_have_count(0)
expect(tab).to_have_attribute("aria-current", "page")
```

- `area` is the element the link's `hx-target` names. The loading areas are listed near
  the top of the navigation code in `panel_framework/static/panel_framework/js/shell-components.js`.
- Pass `page.route` a lambda or a function. `held.append` itself raises `AttributeError`.
- The pattern matches the request's URL, which for a tab is the tab's own path, not the page's.
  A table page, sort or filter link adds a query string, which `**{path}` does not match: use
  `**{path}*page=2*`.
- Register the route after `page.goto`. A pattern that also matches the page holds the page load,
  and `goto` times out.
- Click with `click()`. `dispatch_event("click")` sends the request but shows neither state,
  because the browser does not mark the event as the user's.
- The loading state starts 300 ms after the request is sent. `expect` waits for it, but a check
  that the area is not busy, made right after the click, passes however slow the response is. To
  prove a fast response never dims, call `page.clock.install()` and stop the clock before the click,
  as `test_slow_navigation_flow` in `tests/playwright/test_navigation_feedback_flow.py` does.
- A click on dimmed content times out while the response is held. Tabs, the back link and a list's
  toolbar stay clickable.
- A test that ends with the request still held passes, and the server never gets the request.
  Release it and assert what lands.
