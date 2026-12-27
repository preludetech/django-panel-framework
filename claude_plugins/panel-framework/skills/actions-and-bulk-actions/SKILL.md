---
name: actions-and-bulk-actions
description: "How django-panel-framework actions work and look: PanelAction, FormPanelAction, ConfirmAction, ReasonMixin, DeleteAction, CreateInstanceAction, EditAction, ReorderRowAction and EditableListReorderAction; success messages, and undo versus confirm; the permission seam (permission_object, has_permission); bulk actions, BULK_BACKGROUND_THRESHOLD and the BulkActionRun scoping rule; trigger and button size, variant and placement; add and edit forms; file fields. Use when adding or changing an action, a bulk action, a button, a trigger, the action that saves a reordered row or editable-list entry, an add or edit form, a file upload, or when deciding which panel holds an action."
allowed-tools: Read, Grep, Glob, Skill
---

# Actions and bulk actions

An action is the operation; a trigger is the button or link that starts it. A panel lists its
actions in `get_actions()`, and a table lists the actions over its selected rows in
`get_bulk_actions()`. The table and its selection bar are in `panel-framework:tables-and-filters`;
the dialog an action opens and the quick view are in `panel-framework:dialogs-and-quick-view`.

## Actions

`actions.py` holds the shapes. `PanelAction` is a button and what submitting it does.
`FormPanelAction`, `CreateInstanceAction`, `EditAction` and `DeleteAction` build on it.

- `renders_in_header` places the action in the panel header, beside the heading
  (`panel_header_actions` in the panel's context). `renders_in_footer` places it in the panel footer, or
  inline (per row) when `False`.
- Set `creates_record = True` on each action that adds a record to the table it sits with;
  `CreateInstanceAction` has it. An empty table offers its create button from this
  (`panel-framework:tables-and-filters`, "Layout rules").
- `submit_buttons` names a form's buttons.
- `row_param` names the parameter a row-scoped action reads. `get_row(ctx)` calls
  `find_row(ctx, key)` with its value, once per request. By default `find_row` looks the row up in
  `get_row_queryset(ctx)` (404 when absent). `get_row_object(ctx)` is `get_row` typed as a model.
- An action over computed rows (a sequence table) overrides `find_row(ctx, key)`: return any object
  with a `pk`, raise `Http404` for a key naming no row, and narrow to what the request may reach.
  `key` is request input. Read the row with `get_row`.
- `row_model` limits a row action to one model of a list over several models. `row_param` then
  carries a `RowKey` (`app_label.model:pk`) rather than a pk, and a key for any other model, or a
  bare pk, is a 404. `get_hidden_fields` posts the key, and `get_row_queryset` returns that model's
  rows.
- `get_hidden_fields(ctx)` returns the name-to-value pairs the submit posts back as hidden inputs:
  the `pk` of the row `row_param` names, by default. `ConfirmAction` and `FormPanelAction` pass it to their
  template as `hidden_fields`, and `modal/confirm.html` and `modal/form.html` render it.
- The form hooks take `ctx`. The action's URL is `action_url` in every fragment. A GET to an
  action with no `template_name` answers 405. `CreateInstanceAction`'s form never takes the page's
  instance.
- `FormPanelAction.get_notice(ctx, form)` returns a sentence the user should know before submitting,
  drawn above a dialog's fields; `""`, the default, draws none. Errors and a status message take its
  place (`panel-framework:dialogs-and-quick-view`, "Notices"). A form in a panel draws none.
- `trigger_id` is the `id` of the action's button, for code that names it, such as a
  `data-refocus-id`. Set it only on an action whose button renders once on a page. Row buttons, menu
  items, title actions (their id is `title-action-<action_name>`) and an editable list's Add trigger
  do not take it. `{% render_action %}` and a header put it in the trigger's context, which a
  `trigger_template_name` of your own draws as its button's `id`.

`PostOnClickAction` is a row action with no dialog: `renders_in_footer = False`, no `template_name`
(a GET answers 405). Override `perform(ctx) -> Model | None`; `handle_submit` runs it in a
transaction and answers with `success_events` for the row it returns. Refuse by raising
`ValidationError` there: nothing it wrote or queued is kept, and the app modal says why. The
permission seam applies as for any action, so a denied POST answers 403 and `perform` never runs.
Its trigger is `<c-panel-button-table-cell url="{{ action_url }}" post="true" label="..." />`:
small, `secondary`, `hx-post` to `url`, and no modal trigger. It targets the app modal's body, so a
403, 404 or 422 answer opens there, and a success swaps nothing into the page. Pass the row's action
URL: its query string carries the row parameter, which `get_row_object` reads on a POST when the
body has none.

A panel-level `PostOnClickAction` (`renders_in_footer = True`, `renders_in_header = True` for the
page header) has no row: its trigger is `partials/post_trigger.html`, a small button that posts to
`action_url`. It overrides `perform` too, since a `handle_submit` of its own loses the success
message and Undo. A `PanelAction` that posts without a form names the same partial as its
`trigger_template_name`.

`ReorderRowAction` saves one row move of a reorderable table
(`panel-framework:tables-and-filters`). Override `perform(ctx, row, anchor, position)`.

- A move names the row it was dropped beside (`anchor`), so `get_row_queryset` returns every row
  the table shows, the ones that cannot move included.
- Place `row` directly before or after `anchor` in the whole stored order: a search or filter hides
  rows and leaves them in that order.
- Refuse a move by raising `ValidationError`. The answer is a bare 422, with no dialog and none of
  the error's text; the table puts the saved order back and says it was not saved.
- `is_row_reorderable` is not checked on submit, so `perform` refuses a row that may not move.

### Success messages and Undo

An action queues a Django message and never builds a toast: the view shows it as a toast over htmx,
and with JavaScript off it shows on the next page. `PostOnClickAction`, `ConfirmAction`, `EditAction`
and any action listing `SuccessMessageMixin` take `success_message`, or override
`get_success_message` to name the record (`DeleteAction` and `EditableListRemoveAction` name it by
default). Word it in the past tense, naming the record, as one sentence: "Archived Ada Lovelace." A
`ConfirmAction` subclass ends `handle_submit` with `return self.success_response(ctx, changed)`. An
override of `success_response` that navigates instead calls `super()` first, to queue the message.

A reversible change happens on click and offers Undo; a hard delete or a costly action confirms.
Removing from a list offers Undo only where the host has a service that puts the thing back, so
`EditableListRemoveAction`, which deletes the row, confirms. A change with Undo can also be reversed
from the page (Restore, add it again), because the toast goes away (WCAG 2.2.1).

Only a `PostOnClickAction` offers Undo:

- Set `undo_action` to the `action_name` of an action listed beside it, and give the first action a
  success message: Undo is a button on its toast, so a response that navigates has none.
- The undo action is an ordinary action with its own permission, service call and history. Its
  `get_row_queryset` includes the row in its changed state (the archived rows, for a restore): a
  queryset of only the visible rows answers 404.
- Any change to a watched record since the action, by anyone, refuses the undo.
- A `perform` that found nothing to change returns `None`, and its message has no Undo.
- Override `get_undo` to return a `panel_framework.undo.Undo` when the undo acts on another row or
  none. `perform` reads what it is about to overwrite through `ctx.once`, and locks
  (`select_for_update`) a watched record it does not write.
- `Undo.data` is untrusted request input, since a POST can be made by hand: the undo action
  validates it and narrows it to what the request may reach.

`StubArchiveAction`, `StubMakePrimaryAction` and `StubRemoveEntryAction` in `tests/stub_panels.py`
are the worked examples.

### The confirm dialog

`ConfirmAction` is the confirm dialog: `confirm_label`, `confirm_variant`, `loading_text`, and the
hooks `get_title` and `get_confirm_context`. `refusal_response(ctx, *, title, message, status=422)`
renders a refusal in `modal/message.html`, and `ConfirmAction.refuse` calls it.

`DeleteAction` extends it. When a protected or restricted relation blocks the delete, the dialog
draws `get_blocked_reason(instance, error)` as a lead line over its own list of counts, one per
type, so an override words the lead line alone. `get_known_blocked_reason(ctx, instance)` returns a
refusal known without collecting the cascade. `get_known_blockers(ctx, instance)` gives that
refusal a list, one string per line, and `_blocked_response` takes the same list as `blockers`. A
blocked delete's one footer button reads "Close".

`ReasonMixin` adds a reason to the dialog: a `ReasonForm` (`forms.py`, `reason_form_class`) whose
field `modal/confirm.html` renders in the body, validated in `handle_submit`.

- List it first in the bases, so the reason is validated before any other submit handling. An
  action with its own submit overrides `handle_confirmed_submit`, never `handle_submit`.
- `reason_max_length` on the `ReasonForm` subclass is the length the host's own store takes.
- `reason_required = True` refuses an empty reason. Use it when the record needs a why.
- A `reason_choices` list of `(value, label)` pairs adds a choice ahead of the text, which becomes
  its "Details". A choice is then always required, whatever `reason_required` says. Override
  `get_reason_choices(ctx)` when the list is per request: the same list renders and validates.
- The submit reads the text from `ctx.reason` and the choice's value from `ctx.reason_choice`.
  With neither option set the dialog is the plain optional reason.

`StubConfirmReasonAction` and `StubRequiredReasonAction` in `tests/stub_panels.py` are the worked
examples.

### The permission seam

The framework asks one question of the host, through the panel's config: may this request hold this
capability on this object. An action answers it in two hooks.

- `permission_object(ctx)` is the object the capability is asked about. By default it is the
  instance the page shows, or on a list-level action the list's own scope (`ctx.scope_object()`).
  `DeleteAction` narrows it to the instance alone, since there is nothing to delete without one.
- `has_permission(ctx)` is `True` for an action with no capability, `False` when
  `permission_object` returns `None`, and otherwise the config's answer.
- The capability is the action's `capability`, or what `get_capability(ctx)` returns. Edit, create
  and delete derive it from the model (`change_`, `add_`, `delete_<model>`).

A page whose instance the host's rules have nothing to say about overrides `permission_object` to
return the object they do cover, and `has_permission` when the answer is not a capability at all.
`is_offered(ctx)` decides whether a permitted action's trigger renders; an action that is permitted
but not offered still resolves, so a stale submit is refused with a reason, not a 404.
`is_available(ctx)` is both. A trigger that is not available does not render, and the server
refuses a hand-built request for it all the same.

Hide with `is_offered` an action that does not apply. Use `get_disabled_reason(ctx)` when it
applies but cannot be used until something the person can change does, and the reason says what.
It changes only the trigger, so the submit makes the same check and refuses. Rows, menus and a
`trigger_template_name` of your own do not get the reason from the framework. An empty table does
not offer an action while it has a reason, whatever its `creates_record`.

A record that changed under the person, so the action no longer applies (someone else already made
the change), is refused in the dialog: the row lookup still finds the record, and `handle_submit`
calls `refuse` with a title naming what already happened and a message saying nothing was changed.
A 404 is for a record that does not exist or lies outside the person's scope.

How the host words capabilities and which models they cover is the host's: read the skill named by
the `Host panel skill` key in `.claude/panel-framework/config.md`. When the key is blank, report it
as missing and apply only the rules above.

### Editable lists

`EditableListPanel.get_actions()` returns `EditableListAddAction`, `EditableListEditAction` and
`EditableListRemoveAction`. Each derives its capability from the entry model and asks it of the
parent instance. A subclass sets `derive_capability = False` to state its own `capability` (or
`None`). The panel itself is in `panel-framework:defining-a-panel`.

After an add, edit or remove, focus lands on a named element (`pendingEntryAction` in
`alpine-components.js`). An add or an edit is announced politely in `#scope-announcer`; a removal is
announced by its toast.
Add focuses the cap line when the add filled the list, else the new entry's Edit trigger ("Added
<title>."). Edit focuses that entry's Edit trigger ("Saved <title>."). Remove focuses the next
entry's Edit trigger, else the previous one's, else the Add trigger. A dialog
closed without a change returns focus to its trigger.

To let people order the entries, the panel's `reorder_action_class` names a subclass of
`EditableListReorderAction`, which implements `perform(ctx, row, anchor, position)` as a
`ReorderRowAction` does. It finds both entries in `get_entries()`, narrowed to the parent, and asks
the entry model's `change` capability of the parent instance. Each entry then starts with a drag
handle and up and down buttons; whoever may not run it sees a plain list. After a saved move, focus
is on the moved entry's handle.

## Bulk actions

`bulk_actions.py` holds the action that runs once over the selected rows.

- `PermittedBulkAction[ActorT]` is the base a host subclasses. It changes only the rows its user
  may change: `permitted` decides which, read once per preview and once per run so the two agree.
  `scope_for_request` supplies the scope `permitted` narrows by and has no default: an action that
  is unscoped on purpose returns `None` itself.
- Each skip reason is worded in both tenses: `confirmation_skip_line` for the preview and
  `result_line` for the result. A result states counts and names only the rows that failed; the
  wording is in `panel-framework:tables-and-filters`.
- `failure_exceptions` names the exception types `apply` turns into a failed row; any other
  exception propagates. The row's reason is "could not be changed" unless the
  action overrides `failure_reason(exc, cleaned_data)`. The reason is a phrase that follows a count
  ("{count} {reason}.") and is shown to the person, so it must not echo raw exception text.
- An action that words no title of its own asks "{label} {count} {noun}?" ("Tag 12 people?"),
  counting the rows that will change, and "{label}?" with nothing to change or on an error. Give it
  a label that reads as a verb before a count, or override `confirmation_title`.
- `register_bulk_action` files an action class under its table and name, and `bulk_actions_for_table`
  returns them. Registration order is the selection bar's order.
- Unlike a `PanelAction`, a bulk action derives `destructive` from its `variant`: it is true for
  `"error"`. The selection bar puts a destructive action last.
- A table with child rows, or backed by a sequence, has no bulk actions; the framework raises on
  render.

A bulk action over more than `BULK_BACKGROUND_THRESHOLD` rows (default 250) runs as a background
task; fewer run inline. A durable task backend and its warning are in
`panel-framework:host-contract`. A background run started from a table keeps its progress in the
`bulkRuns` store, described in `panel-framework:tables-and-filters`.

### Bulk runs and their site

`BulkActionRun` is a plain `models.Model` with an explicit `site` foreign key, and
`BulkActionRun.objects` filters by no site. It exposes three things, and a host uses nothing else:

- `BulkActionRun.objects.for_request(request)` for a read in a view. A request that resolves to no
  site sees no runs, never every site's.
- `BulkActionRun.objects.for_site(site_id)` for a worker or a sweep, which has no request and reads
  by the site id it was given.
- `BulkActionRun.objects.create(site=site, ...)` to start a run. Name the site. `PermittedBulkAction`
  does this itself, from `panel_framework.sites.resolve_site(ctx.request)`.

Never read through `.objects.all()`, `.filter()`, `.get()` or a related manager: each sees every
site's runs. The model has no reverse accessor from `Site` for this reason.

When no site resolves, the bulk-action view answers 422 ("This request belongs to no site.") before
the preview, and `execute` raises `PermissionDenied` as a backstop. How the host's resolver is set
is in `panel-framework:host-contract`.

## Triggers and buttons

On a table row and in a page or panel header, an action says where it shows:

- A row shows at most two buttons. `show = "menu"` puts an action in the row menu or the header's
  More menu instead, and a row's third `show = "always"` action goes there too. A hand-written
  actions cell keeps to two as well. `DataTable.row_actions` is in
  `panel-framework:tables-and-filters`, and the More menu in `panel-framework:defining-a-panel`.
- A header holds at most one `primary` action, and a panel at most one `primary` button outside a
  dialog. The framework draws what is declared and does not enforce this. `variant` defaults to
  `secondary`; `CreateInstanceAction` and `EditableListAddAction` default to `primary`, so a second
  create action in one header sets `variant = "secondary"`.
- `destructive = True` marks an action that removes, disconnects or revokes something. On a row or
  in a header it is in the menu, even alone and whatever `show` says: last, in error text. In a
  panel footer it stays a button. It is declared, never read from `variant` or `confirm_variant`.
  `DeleteAction` and `EditableListRemoveAction` set it; an action of your own declares it.
- An action with its own `trigger_template_name` that can reach a menu sets
  `menu_item_template_name` too.

A button's size and variant follow from where it sits:

| Place | Size | Variant |
| --- | --- | --- |
| Dialog footer (`<c-modal-footer>`) | default from `md` up, small below | Cancel `secondary`; the one confirm `primary`, or `error` when it deletes |
| Panel header, panel footer, page header | small | `primary` for the panel's one main create action; `secondary` for the rest; `error` for a `DeleteAction` in a panel footer |
| Beside a page title | small | `link`, whatever the action's `variant` |
| Table row, card | small | `secondary`, whatever the action's `variant`. A destructive action has no button on a table row: it is a menu item. An editable list entry's Remove is a `secondary` button |
| Toolbar (Filter, Sort, Export), pager | small | `secondary` |
| Selection bar | small | `ghost`, text only |
| Top right of a stream entry: an on/off toggle, the entry's menu | small | `ghost`, icon only |
| Text action in content ("Edit", "Change", "Clear all") | small | `link` |

A hand-written button takes the wrapper for its place, which sets the size and the default variant,
and never a `size` of its own: `<c-panel-button-table-cell>` in a table row or card,
`<c-panel-button-footer>` in a panel footer, `<c-panel-button-header>` in a panel or page header,
`<c-panel-button-dialog>` in a dialog footer. Each renders a `<c-modal-trigger>` when it is given
`url`, else a `<c-panel-button>`. Every trigger the framework renders is `size="small"`
(`{% render_action %}`, `<c-modal-trigger>`). The dialog footer's pair is full size from `md` up and
small below it.

- A button looks the same at every width. Below `md` the shared stylesheet gives every panel button
  an invisible 44px-tall hit area and leaves its look alone, so a small button stays about 32px
  tall on a phone, a dialog footer's included (the footer's 16px padding holds the 6px the hit area
  reaches past the button). A text field is 44px tall on a phone. No template or button rule adds a
  height to a button. A `link` button also keeps a 2.75rem minimum width below `md`, so a
  one-word label such as "Edit" is still an easy touch target.
- Buttons in a table cell or a card sit inside `<c-data-table-actions>`, which owns the gap. The
  buttons carry no margins.
- A table row's buttons sit in columns by what they act on. A button for one item in a cell sits in
  its own column, on the same line as its item; the buttons that act on the whole row take the last
  column. One cell never stacks both kinds. A desktop table row keeps its buttons in its actions
  cell.
- A list row's or card's buttons for its own entry sit in the entry's item footer: the `footer`
  slot of `<c-panel-list-row>` or `<c-panel-table-card>`, under the title and detail, left edge on
  the title's left edge, inside `<c-data-table-actions>`. Each button is as wide as its label; none
  stretches to fill the line or shares a line with the detail. The row's trailing slot holds a
  badge, figure, progress bar or on/off toggle, never the entry's other buttons.
- A 3-dot or "More" menu holds two actions or more. When one action is left for it, draw that
  action as a plain button in the menu's place, a destructive one included.
- A template that draws its own menu of actions, such as a stream entry's, uses
  `<c-panel-action-menu menu_key="…" aria_label="…">` with the items in its slot, so the menu also
  opens without JavaScript. The slot is drawn twice: its items carry no `id`.
- An on/off state of an entry, such as pinned, is one icon-only toggle at the entry's top right,
  ahead of the entry's menu: the outline icon when off, the filled icon when on, with no badge
  repeating it. Its `aria_label` and `title` say what pressing it does ("Pin", "Unpin").
- A quick view trigger (`partials/quick_view_button.html`) sits directly after the name of the
  record it opens, at the left: the `trigger` slot of `<c-panel-list-row>` and
  `<c-panel-attention-row>`. It never sits at the row's far end. Its icon is centred on the name's
  first line at every width; on a phone the 44px hit area is centred on that line too, not hung
  below it.
- On a card, a button for one item sits under that item, inside the item's block. The card never
  gathers every item's buttons under one shared label. Where the same label repeats for several
  items, each button's accessible name names its item ("Deactivate Staff member").
- A row the viewer cannot act on states its fields and leaves its buttons column empty: no note
  saying why, no link to the page where it can be changed. Where a withheld action stays on
  the row or its card, it is a disabled button whose own short label says why ("Needs
  permission"); no text sits beside it.
- A table cell, or the footer of a row's card, that holds buttons holds buttons only. A sentence
  beside a button wraps in the narrow cell and makes the row tall; the reason goes in the button's
  label or nowhere. A panel card's footer (the `actions` slot) may hold a
  `<c-panel-callout-text>`, which takes its own line above the button when the two do not fit
  (`panel-framework:components-and-templates`, "Callouts by place").
- A disabled button does nothing: it renders `disabled` with no `hx-*` or `x-on` attributes, so a
  click opens no dialog and sends no request. The server still refuses a hand-built request for a
  withheld action with the denied dialog.
- A row's own record is opened in the quick view. Detail a row does not need to be scanned (who
  made an entry, and when) lives there, not in the row.
- Two buttons in one row each name their object, so no two share a bare verb.

The verbs a host uses on its buttons come from the skill named by the `Vocabulary skill` key in
`.claude/panel-framework/config.md`. When the key is blank, report it as missing and apply only the
rule that no two buttons in a row share a bare verb.

## Adding and editing records

- Adding a record by hand is a form for one record with "Add". Where a person adds several in a
  row, opt in to "Add and add another", so they add one, read the outcome and add the next:
  `add_another = True` on a `CreateInstanceAction` or an `EditableListPanel`.
- Another form action offers it by listing `panel_framework.actions.ADD_ANOTHER_BUTTON` ahead of
  "Add" in `submit_buttons`. In `form_valid`, `wants_add_another(ctx)` detects the press and
  `add_another_response(ctx, events, "Added <name>.")` returns the dialog again with an empty form
  and that status message, keeping it open while the panels behind it refresh. A
  `CreateInstanceAction` that overrides `form_valid` does the same.
- A textarea that asks for one record per line is an import wearing a form's clothes. A list goes
  to an import page with a preview.
- A record's own name is edited in a dialog (an `EditAction`) opened from beside the page title:
  `panel-framework:defining-a-panel`, "Page header".
- A form in a panel is a `FormPanel`, which lays every form out the same way: the fields stacked one
  under another in a column capped at `max-w-md`, each with its label above, its help text and its
  error under it. Two fields never share a row and no field stretches to the panel's width. A panel
  adds content around the fields through the `panel_form_before` and `panel_form_after` blocks; no
  panel template includes `partials/inline_record_form.html` itself.
- Every framework form, in a panel or a dialog, draws each field with `<c-panel-form-field
  :field="field">`. A checkbox sits on one row before its label (`[ ] Verified`), with no colon;
  every other control has its label above. A template that lays out its own form fields uses the
  component too, and puts anything that belongs to one field (a notice under it, as a
  `<c-panel-callout-text icon="false">`) in its slot.
- A long form groups its fields under headings. The default form template
  (`partials/form.html`) reads a `field_headings` dict on the form class, mapping a field name to
  the heading drawn above that field: `field_headings = {"nickname": "Extras"}` puts an `<h3>`
  panel heading before `nickname`. A field the dict does not name has none, and a form with no
  `field_headings` draws none. A heading opens a group, so name the first field of each group.
- A form in a panel puts its submit button(s) in the card footer (the `actions` slot, right-aligned
  above the rule, where Deactivate sits), never beside or under the fields. The fields and their
  error lines stay in the body. `FormPanel`'s template renders `partials/inline_record_form.html` in
  `panel_body` and fills `panel_actions` with `{{ block.super }}` then
  `partials/inline_record_form_submit.html` (`form_id`, optional `label`). The submit names its form
  with `form=`, so the form posts with JavaScript off and the button survives a 422 swapping the
  form. The form points `hx-indicator` and `hx-disabled-elt` at the button's id
  (`<form_id>-submit`). A form the framework does not render follows the same shape.
- A live `FormPanel` (`live = True`) saves its inline action as the user edits. The action is posted
  many times, so it must be safe to repeat: an `EditAction` or a `FormPanelAction` that answers
  2xx with an `HX-Trigger` built by `build_hx_trigger`. A live form leaves in place whatever a 2xx
  answers, so a redirect or swap in the response never shows. These raise
  `ImproperlyConfigured`: a form with a `FileField`, an `EditAction` that sets `success_message`
  (a toast at every pause in typing), and a panel whose `refresh_events` include an event its
  action fires. A 422 swaps in the re-rendered live form, so editing carries on after a field error. A live form drops `hx-indicator`, `hx-disabled-elt` and
  `refocusAfterRequest`: no control is disabled while a save runs, since that would drop focus and
  caret, and the card footer's status line says "Saving..." instead. A live form has no submit
  button for JavaScript users; with JavaScript off it renders one inside `<noscript>`.
- An inline form works with JavaScript off: `partials/inline_record_form.html` carries a method, an
  action and a CSRF token, and a `FormPanelAction` with `renders_in_footer = False` answers a POST
  that has no `HX-Request` header with a 303 to the page, the save or the field errors as a flash.
  A template that renders its own inline form carries the same three, and a test that reads such an
  action's fragment sends `HX-Request: true`.
- A plain POST of a dialog's form, with no `HX-Request` header, reads the headers htmx would have
  acted on: an `HX-Location` or `HX-Redirect` target answers a 303 to it; a response that only
  closes the dialog (a 204, or `closeModal` in `HX-Trigger`) answers a 303 to the `next` return
  URL; a response that shows a dialog again (a 422 re-render, a refusal, "add another") answers
  the page with the dialog open over it, at the response's status. A trigger's `next` is read
  through `validated_return_url`, never trusted.
- An action whose change shows outside its panel (a status in the page header) re-renders the page
  the person is on: `success_response` returns
  `navigation_response(current_page_within(ctx.request, <record URL>, keep_query=True))`.
  `keep_query=True` keeps each table's page, sort and filters. Without it only the path is kept,
  which suits an action that removes what the query names.
- A `refresh_on_change` field gets a `<noscript>` submit named `panel_framework.actions.REFRESH_SUBMIT_NAME`;
  `FormPanelAction.handle_submit` and `ReasonMixin.handle_submit`
  answer a POST carrying it with the dialog re-rendered, bound, no errors, status 200. A form that
  includes `partials/form.html` itself passes `refresh_fields` and `refresh_name`.
- The button reads "Update the fields below". Say what pressing it does with
  `FormPanelAction.refresh_labels`, a mapping of field name to text. An empty string leaves the
  field's button out, for a field that is no use without JavaScript.
- A form dialog shows a region after its fields with `after_fields_template`, rendered in
  `#app-modal-after-fields` (`panel_framework.actions.AFTER_FIELDS_ID`, `aria-live="polite"`) with the dialog's context plus
  `get_after_fields_context(ctx, form)`. With `refresh_scope = "after_fields"` a `refresh_on_change`
  field refreshes only that region (`hx-target` and `hx-select` the region, `hx-swap="outerHTML"`):
  the fields, their values and the focus stay. The refresh GET binds the form to the query valid or
  not and clears its errors, so the hook reads every typed value. The default `"dialog"` re-renders
  the whole dialog body. A field edited while that refresh was out keeps its new value when the
  answer lands, if the refreshed form still has it, and the focus and caret stay on the field the
  user was in (`keepRefreshInput` in `alpine-components.js`). Focus on a button stays on it, and goes
  to the nearest control when the refreshed form has lost the one it was on. A host needs no code for this.
- `get_refresh_fields(ctx, form) -> Mapping[str, RefreshScope]` (`RefreshScope` is in
  `panel_framework.actions`) chooses the refresh fields and each one's scope per request, from the
  form that request builds. Override it when a field exists on only some forms, or when one dialog
  needs a select that re-renders everything (`"dialog"`) and a text box that keeps the focus
  (`"after_fields"`). The default is each `refresh_on_change` name with `refresh_scope`. The scope
  that applies to a refresh GET is that of the field named in `HX-Trigger-Name`, and `refresh_scope`
  without the header.
- An inline form in a panel shows a field error as one line under its field: the message alone,
  never prefixed with the field's label, with `role="alert"`. The input names it with
  `aria-describedby` and carries `aria-invalid`. It gets no notice box and no error summary.
- An element that takes focus only by script, so a screen reader announces it (a result heading, a
  notice, an error summary: `tabindex="-1"`), shows no outline. One shared rule does this. Buttons,
  links and fields keep their focus rings.

## Picking a row by searching

A form field that picks one row from a large queryset is `panel_framework.forms.SearchChoiceField(queryset,
search=callable)`; `search(queryset, term)` narrows the field's own queryset. On a `FormPanelAction`
the text box asks the action's own URL with `<field>__search=<term>` and the action answers the
options (`partials/search_choice_options.html`); a row-scoped action resolves its row first.
`search_with=("<field>", ...)` sends those fields' current values with each search. The form that
answers is then bound to the query and never validated: `__init__` reads `self["<field>"].value()`
to narrow `field.search`, only for the fields named. A submit does not apply that narrowing, so
validation checks a rule the pick must obey.
Name the field in `refresh_on_change` to re-render the dialog when an option is picked. Typing clears
the pick at once; the dialog re-renders when the text box is left with nothing picked again.
`max_results` (20), `min_term_length` (2, counted after the term is stripped of surrounding spaces)
and `no_results_message` shape the answer, and a "More
matches, keep typing" line follows a capped list. The widget is a keyboard combobox (APG list
autocomplete): `searchChoice` in `alpine-components.js` moves `aria-activedescendant` with Up and
Down, Enter picks, Esc closes. Typing clears the hidden pk. The list overlays the page, and inside
a `<dialog>` takes space in the flow, so a short dialog grows instead of clipping it. `StubPickAction` in
`tests/stub_panels.py` is the worked example.

## Forms with a file field

A `ModelForm` with a `FileField` or `ImageField` on a `FormPanelAction` (`EditAction`,
`CreateInstanceAction`), in a dialog or the inline record form, uploads with no host code beyond the
form. The framework does the rest:

- A form with a file field posts as `multipart/form-data` (`form.is_multipart`, in `modal/form.html`
  and `partials/inline_record_form.html`).
- A field whose widget is exactly Django's `ClearableFileInput` gets
  `panel_framework.widgets.PanelClearableFileInput` (`widgets.py`): "Current file:" and the
  basename, never a link or the storage key, and a "Remove" checkbox when the field is not required.
  A form that declares a widget of its own, a subclass included, keeps it. The checkbox's id is the
  file input's id plus `_clear`, so it follows the form's prefix and `auto_id`.
- A browser cannot be handed a file back, so after a 422 the file input is empty. Each file field the
  person had filled in and that has no error of its own gets
  `panel_framework.actions.CHOOSE_AGAIN_MESSAGE`.
- While a file is going up, the submit button's loading text reads "Uploading…".
- The discard prompt counts a chosen file as a change.
- A request that fails with nothing to swap in (a 413 or 5xx, a network error, a timeout) shows an
  error callout, the form's `partials/request_error.html`, and Save works again. It shows at the
  top of a dialog's body or above an inline form's fields, in place of the other form callouts
  there (`panel-framework:dialogs-and-quick-view`, "Notices"). A live form has none, because a
  message appearing above the fields would push them down mid-typing: its footer status says it was
  not saved and offers Retry. A 413 says the file may be too large; anything else says the changes could not be saved. A 403 or 404 from a user's
  own submit reloads the page instead, except inside `[data-htmx-owns-errors]` or
  `[data-htmx-no-reload]` (a page whose forms must keep what was typed); any other 403 or 404
  gets the message. Every form a dialog submits includes the partial, a template that renders its
  own form and the bulk confirm form included. A template of your own puts the include where the
  message shows, first in the body or above the fields.
- A form whose failure the generic message misdescribes passes its own to the partial as `message`.
  The bulk confirm form does: a failed run may have changed some records, so "could not be saved" is
  wrong there.
- A `refresh_on_change` request is a GET and carries no files, so a file field's errors do not stop
  the dialog re-rendering, and a file already chosen is dropped. Put file fields after the fields
  that refresh the dialog.

The host owns:

- The storage alias on the model field, from the skill named by the `File storage skill` key in
  `.claude/panel-framework/config.md`. When the key is blank, report it as missing and leave the
  alias to the project's default.
- Size and type validators on the form or the model field. The framework limits neither.
- A reverse-proxy body limit (nginx `client_max_body_size`) at or above the largest file the
  validators allow. Below it, the proxy answers 413 before Django runs and the person sees the "file
  may be too large" message, not a field error. A proxy that drops the connection mid-upload shows
  the generic request error instead.
- A form that accepts Django's `(data, files)` arguments. `FormPanelAction.get_form_kwargs` passes
  `files`, so a form whose `__init__` is `def __init__(self, data=None, *, ...)` raises `TypeError`.
  Take `files` after `data` and pass both to `super().__init__(data, files)`.

A response that carries a toast of its own gets no framework message: the toast is the message. A
host that shows a failed response some other way sets
`event.detail.requestConfig.panelErrorShown = true` in its `htmx:beforeSwap` handler. Without the
flag, the person sees both. `StubUploadAction` and `StubInlineUploadAction` in `tests/stub_panels.py`
are the worked examples.

## Placement

A control sits beside the thing it changes. A Settings panel holds only the actions with no home of
their own. A panel that lists a thing the person is meant to act on offers those actions on that
panel, and each row links to the thing's own page. Which page of a host holds which action is the
host's: read the skill named by the `Host panel skill` key in `.claude/panel-framework/config.md`.
When the key is blank, report it as missing and apply only the rule above.
