# Changelog

## Deprecation rule

A breaking change keeps the old name, path or setting working for one tag. While it works, it
emits a `DeprecationWarning` subclass with `stacklevel=2`. The next tag removes it.

Each entry opens with a flag block that says what the upgrade asks of a host.

## [0.53.0] - 2026-12-28

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - panel_framework/partials/error_summary_body.html
requires_settings_change: false
requires_tailwind_rebuild: false
```

### Added

- `FormPanelAction.clear_errors_on_change` maps a field to the fields whose change removes its error at once, without a request. The error summary counts the errors still shown, and goes with the last one.

A host changes nothing. One that overrides `panel_framework/partials/error_summary_body.html` and sets the option puts `data-field-error-count="{{ field_error_count }}"` on the element that holds the count.

## [0.52.1] - 2026-12-28

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - panel_framework/panels/_panel_base.html
requires_settings_change: false
requires_tailwind_rebuild: false
```

### Fixed

- A refresh or poll no longer changes the address. Nor does a page load after a save the user has left.
- The phone navigation sheet stays open until the user taps, goes Back or closes it.
- A list's search box matches the list after Back.
- A poll that answers after the user left the page logs no script error.
- The "New items" prompt keeps a gap from the panel below it.

A host that overrides `_panel_base.html` and polls copies the new classes: `space-y-6` on a polled panel's section and `empty:hidden` on the prompt slot, which stays empty, with no whitespace inside. Any other host changes nothing.

## [0.52.0] - 2026-12-28

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - cotton/panel-button-table-cell.html
  - cotton/panel-close-button.html
  - panel_framework/navigation_response.html
  - panel_framework/partials/post_menu_item.html
  - panel_framework/partials/post_trigger.html
  - panel_framework/partials/row_actions.html
  - panel_framework/partials/toast.html
  - panel_framework/partials/toast_card.html
  - panel_framework/reference/_examples.html
  - panel_framework/shell/toasts.html
requires_settings_change: false
requires_tailwind_rebuild: true
```

### Added

- Actions can say what they did. `PostOnClickAction`, `ConfirmAction` and `EditAction` take `success_message`, or `get_success_message(ctx, changed)` to name the record. A `ConfirmAction` subclass ends its `handle_submit` with `success_response(ctx, changed)`. Another action gets the same from `SuccessMessageMixin`. See [Success messages and Undo](docs/reference.md#success-messages-and-undo).
- Undo for post-on-click actions. Set `PostOnClickAction.undo_action` to the `action_name` of an action listed beside it, and the toast has an Undo button for a user who may run that action. `get_undo(ctx, changed)` returns a `panel_framework.undo.Undo` when the undo acts on another row or none. An undo is refused, with a dialog saying why, when a watched record has changed or gone since.
- The default toast is a styled card with an icon, the text, Undo when there is one, and a Close button. A success or info toast goes away after 6 seconds, or 10 with Undo, and a new one replaces the earlier one. Warnings and errors stay until closed. The time stands still while the pointer or focus is on the card, the window has no focus, a modal dialog is open or its Undo is running.
- F8 moves focus to the toast's Undo button, or to its Close button when it has none. Escape inside a card closes it.
- While a toast shows, the page has empty space at its foot as tall as the toasts, so what is at the end of a list can be scrolled clear of them.
- A post-on-click or Undo request that gets a server error, times out or reaches no server shows the toast "Your changes could not be saved. Try again." The next successful post removes it.
- A `PostOnClickAction` whose `perform` raises `ValidationError` is refused: nothing it wrote or queued is kept, and the dialog shows the error's messages. Any other error it raises drops what it queued too.
- `<c-panel-close-button>` has a slot, drawn after its icon.
- The reference page shows a toast at each level, and one with Undo.

### Changed

- **Breaking:** messages queued with Django's `messages` during an htmx request are now added to its response as toasts, with no host middleware. A redirect, a refresh, an error response, a live form's save and a row move leave them queued. After an `HX-Location` response, the navigation it starts shows them.
- **Breaking:** an htmx response that was a 204 and now carries a toast is a 200 with `HX-Reswap: none`. This covers a `DeleteAction` with no `success_url`, a confirmed `EditableListRemoveAction`, and any other action that answers 204 after queueing a message. A 204 with no message, or with `HX-Location`, `HX-Redirect` or `HX-Refresh`, is unchanged.
- `DeleteAction` now says "Deleted <label>." and `EditableListRemoveAction` "Removed <title>.". Set `success_message`, or override `get_success_message`, to say something else.
- **Breaking:** `success_message`, `get_success_message` and `success_response` are now the framework's names on `PostOnClickAction`, `ConfirmAction` and `EditAction` and their subclasses, and `undo_action` and `get_undo` on `PostOnClickAction`. Rename a host's own attribute or method that uses one of them for something else.
- `PostOnClickAction.handle_submit` runs `perform` in a transaction and answers through `success_response`. An override of `handle_submit` gets no success message and no Undo from the framework.
- A full page draws Django's messages as toast cards in the two toast regions, not as a list. A success or info message there goes away by itself, as does the notice after a scope switch. With JavaScript off, a message takes its own place at the top of the page and covers nothing.
- A removal from an editable list is announced to screen readers by its toast. The script no longer announces "Removed <title>." as well.

### Fixed

- A button that posts on click keeps focus after its request, where focus dropped to the page.

Upgrade:

- A host with its own `panel_framework/partials/toast_card.html` draws the Undo button and the attributes and `<kbd>` elements listed in [Overriding toasts](panel_framework/CUSTOMISING.md#overriding-toasts), or removes the override. An old card shows the message with no Undo and never goes away by itself.
- A host with its own `panel_framework/shell/toasts.html` adds `data-toast-stack` to the element around the two regions and adds the `<template data-post-failed>` card. Without them the page gets no space at its foot and a failed save shows nothing.
- A host middleware that attaches queued messages to htmx responses is no longer needed. One that stays must skip a response with `HX-Location`, or the message is lost, and add nothing when the storage is already `used`.
- An override of `success_response` accepts `changed: Model | None`.
- An action that already queues its own message for a delete or a removal now shows two. Remove that message, or set it as `success_message`.
- Update tests that expect a 204 from an action that now has a message.
- If you override `c-panel-close-button`, draw `{{ slot }}` in it, or its "F8" hint is missing.
- If you have your own Tailwind build, rebuild it.

If you shadow one of these templates, copy the change across:

- `cotton/panel-button-table-cell.html` adds `data-post-on-click` to the `post` button. The script finds a button that posts on click by it: without it a failed save shows no toast and focus is not put back.
- `cotton/panel-close-button.html` draws the slot, and grows past its square when the slot is filled.
- `panel_framework/navigation_response.html` passes `level="info"` to the toast.
- `panel_framework/partials/post_menu_item.html` adds `data-post-on-click`.
- `panel_framework/partials/post_trigger.html` adds `data-post-on-click`.
- `panel_framework/partials/row_actions.html` adds `data-post-on-click` to a row button that posts.
- `panel_framework/partials/toast.html` sends an error or warning to `#toast-region-assertive` and anything else to `#toast-region-polite`. An old copy announces errors politely.
- `panel_framework/partials/toast_card.html` is the new card: see Upgrade above.
- `panel_framework/reference/_examples.html` gains the toast examples.
- `panel_framework/shell/toasts.html` floats the two regions at the foot of the page, draws a full page's messages in them and holds the failed-save `<template>`.

## [0.51.0] - 2026-12-28

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - cotton/panel-action-menu.html
  - cotton/panel-dropdown-menu.html
  - panel_framework/modal/form.html
  - panel_framework/partials/entry_toggle.html
  - panel_framework/partials/table_empty.html
requires_settings_change: false
requires_tailwind_rebuild: true
```

### Added

- `PanelAction.trigger_id`, default `""`, is the `id` of the action's button, drawn by `{% render_action %}` and by page and panel headers. `{% render_action %}`'s `trigger_id` argument wins over it, and `trigger_id=""` draws none.
- `FormPanelAction.get_notice(ctx, form)`, default `""`, returns a sentence that a form dialog shows above its fields. Errors and a status message take its place. The dialog's context holds it as `form_notice`.
- `<c-panel-action-menu>` takes menu items in its default slot, for a template that draws its own menu. They also show in the menu that opens without JavaScript.

### Changed

- "Show more" on an entry of an entry stream is muted text with a chevron that turns over while the entry is open, like `<c-panel-entry-disclosure>`. It was a `link` button. An override of `partials/entry_toggle.html` keeps working.

### Fixed

- A dropdown menu stayed open, away from its button, when a box around the button scrolled, such as an entry stream's. It now closes. A menu laid out in flow, such as the scope switcher in the phone navigation sheet, stays open.
- An entry stream moved the focus to its box when a swap renamed the focused control. A control with an `id` now keeps the focus, found by that `id`. When it comes back disabled or hidden, the box takes the focus.

If you shadow one of these templates, copy the change across:

- `cotton/panel-action-menu.html` draws `{{ slot }}` in both copies of the menu. Without it, items written in the slot do not show.
- `cotton/panel-dropdown-menu.html` listens with `x-on:scroll.window.capture`. Without `.capture` a box's scroll does not close the menu.
- `panel_framework/modal/form.html` draws `form_notice`. Without it `get_notice` shows nothing.
- `panel_framework/partials/table_empty.html` passes `trigger_id=""` to `{% render_action %}`. Without it, an empty table repeats the `id` of an action that sets `trigger_id`.

## [0.50.2] - 2026-12-27

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - panel_framework/reference/_examples.html
requires_settings_change: false
requires_tailwind_rebuild: false
```

### Fixed

- The reference page's PDF preview and lazy region load in every host.

A host changes nothing.

## [0.50.1] - 2026-12-27

```yaml
requires_migrations: false
requires_template_review: false
changed_template_paths: []
requires_settings_change: false
requires_tailwind_rebuild: true
```

### Fixed

- Closing a dialog by keyboard no longer draws the browser's outline round the whole page when the button that opened it is gone. No element that takes focus only by script shows an outline. Buttons, links and fields keep theirs.

## [0.50.0] - 2026-12-27

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - cotton/data-table-card.html
  - cotton/data-table.html
  - cotton/panel-form-field.html
  - cotton/panel-list-row.html
  - cotton/panel-table-card.html
  - cotton/quick-view-trigger.html
  - panel_framework/panels/_data_table_region_base.html
  - panel_framework/panels/_editable_list_base.html
  - panel_framework/partials/inline_record_form.html
  - panel_framework/partials/sortable_handle.html
  - panel_framework/partials/table_row.html
  - panel_framework/partials/table_selection_bar.html
  - panel_framework/partials/table_toolbar.html
  - panel_framework/reference/_examples.html
requires_settings_change: false
requires_tailwind_rebuild: true
```

### Added

- Widgets in `panel_framework.widgets` for editor forms: `SliderInput`, `PositionPicker` (with `GridPosition`), `SegmentedControl`, `CountedTextInput` and `CountedTextarea`.
- `panel_framework.forms.SwatchField` picks one of a set of named colours (`Swatch`), or with `allow_custom` any colour. A stored colour that is no longer offered stays a choice, so a save does not wipe it.
- `panel_framework.forms.TileChoiceField` and `TileMultipleChoiceField` pick rows of a queryset from a grid of pictures. A subclass implements `get_tile(obj)`, which returns a `panel_framework.tiles.Tile`. `TilePicker` and `TileMultiplePicker` do the same for fixed choices.
- `DataTable.layouts`, default `("table",)`, and `DataTable.get_tile(row)` draw a table as tiles. A table that lists both layouts has a switch. System check `panel_framework.E014` reports a table that tiles cannot draw.
- `EditableListPanel.reorder_action_class`, a subclass of `EditableListReorderAction`, lets people put the entries in order, in the `"list"` layout only.
- `EditableListSummary.image_url` draws a small picture before an entry's title.
- `<c-panel-list-row>` and `<c-panel-table-card>` take a `leading` slot. `<c-panel-list-row>` also takes `sortable_key` and `sortable_label`.
- `{% panel_icon %}`, from `component_tags`, draws an icon in a widget template, where `<c-...>` tags are not compiled. Pass it literal arguments only.

### Changed

- A field whose widget sets `use_fieldset`, such as radios, a checkbox group or a `MultiWidget`, is drawn by `<c-panel-form-field>` as a `<fieldset>` with its label as the `<legend>`. It was a `<label>` that pointed at nothing. The bulk picker is unchanged.
- `layout` is a reserved filter key, beside `q`, `sort`, `page`, `export`, `children`, `all` and `entry`.
- `image` is a required icon name.
- "Select all on this page" and the selection bar's page tick box have larger click targets, and below `md` the bar's wrapped lines sit further apart.

### Fixed

- In a live form, a saved radio or checkbox group kept the error that an earlier 422 had drawn.
- Saving an inline form whose first field is a radio or checkbox group dropped focus. It goes to the picked control, or the first one.
- A table that refreshed while a move was saving kept showing the order from before the move, and said nothing when that move was refused.
- Unticking the last box of a checkbox group named in `refresh_on_change` put the dialog back to its initial values.

Upgrade:

- Rename a table filter whose key is `layout`, or `panel_framework.E007` reports it.
- If you override `c-panel-icon`, make it draw `image`. `manage.py check` reports a missing one as `panel_framework.W003`, or `E010` if drawing it raises.
- Update tests and styles that look for a `<label>` on a radio or checkbox group.
- If you have your own Tailwind build, rebuild it.

If you shadow one of these templates, copy the change across:

- `partials/table_selection_bar.html`, for every table with bulk actions: the page tick box sits in a `<label>` that is its click target, and the wrapping group gains `max-md:gap-y-4.5`.
- `cotton/data-table.html` draws the cards' "Select all on this page" with the new `partials/table_select_all.html`, which carries its larger click target. It draws `partials/table_tiles.html` when `table_layout` is `"tiles"`, takes `table_layout` and `layout_links`, and includes `partials/reorder_messages.html`.
- `panels/_data_table_region_base.html` passes `table_layout` and `layout_links` to `c-data-table`. Without them the table has no tile layout and no switch.
- `partials/table_toolbar.html` draws `partials/table_layout_switch.html` in its desktop and phone rows, and shows the Sort menu at every width in tile layout. Its `layout` condition gives a tile table with nothing but that menu the padded row.
- `cotton/panel-form-field.html` draws the `<fieldset>`, with `data-field-group="{{ field.auto_id }}"`, `aria-describedby` and `{% marked_legend_tag field %}` from `panel_tags`. The framework's scripts find a group's error and focus through `data-field-group`.
- `partials/inline_record_form.html` sets `data-refocus-id` to `auto_id` when the first field is a group.
- `cotton/panel-list-row.html` draws the `leading` slot, and with `sortable_key` the `data-sortable-item` and `data-sortable-label` attributes and `partials/sortable_dragging.html`. `cotton/panel-table-card.html` draws the `leading` slot. Without these a list loses its pictures and move controls.
- `panels/_editable_list_base.html` draws the pictures and, for a reorderable list, `data-reorder-region` on the panel, the `tableReorder` and `panelSortable` wrappers, the messages, the handles and the move buttons.
- `partials/sortable_handle.html` takes `label` and falls back to `row.label`. An override that reads only `row.label` leaves an editable list's handles unnamed.
- `cotton/data-table-card.html` and `partials/table_row.html` moved markup into `partials/sortable_dragging.html`, `sortable_move_buttons.html` and `row_checkbox.html`. A copy of the old markup still works.
- `cotton/quick-view-trigger.html` adds `data-quick-view-trigger`, which tile layout uses to place the button on the picture.
- `reference/_examples.html` gains the examples of the new controls.

## [0.49.1] - 2026-12-27

```yaml
requires_migrations: false
requires_template_review: false
changed_template_paths: []
requires_settings_change: false
requires_tailwind_rebuild: false
```

### Fixed

- A click on a dropdown menu's button while the menu was still fading out did nothing: the menu opened and closed again in the same click. It now opens.

## [0.49.0] - 2026-12-27

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - cotton/data-table.html
  - cotton/panel-applied-filter.html
  - cotton/panel-filter-toggle.html
  - panel_framework/panels/_data_table_region_base.html
  - panel_framework/panels/_entry_stream_base.html
  - panel_framework/panels/_entry_stream_region_base.html
  - panel_framework/partials/entry_target_link.html
  - panel_framework/partials/filter_free_input.html
  - panel_framework/partials/table_empty.html
  - panel_framework/partials/table_toolbar.html
  - panel_framework/reference/_examples.html
  - panel_framework/reference/_stream_entry.html
requires_settings_change: false
requires_tailwind_rebuild: true
```

### Added

- `EntryStream.searchable`, default `False`, shows the search box in an entry stream's toolbar. `search_fields` is still refused on a sequence, so the panel narrows its own rows by `self.table_query.search`. The box keeps what is being typed through polls, refreshes and "Load older". A filter change, a clear, a link to a target entry, Back and Forward set it to the search in the address.
- An entry stream can open at a target entry, named in the address by its row key as `<table>-entry`. `EntryStreamPanel.get_row_position(row_key)` returns how many rows are newer than that one, or `None`, the default. The stream then shows every entry down to the target and one page of older ones, scrolls to it, outlines it and gives it focus. Other links and forms the framework builds for the stream drop it from the address.
- `panel_framework/partials/entry_target_link.html` is the link to a target entry. Include it in your entry template with `text`, what the link reads, and `label=entry.label`. It clears the search and filters, and sets a multiple-choice filter with a default to all of its choices. Any other filter with a default goes back to it, so an entry that default hides is not found. It shows progress and ignores a second click, and a toast says when it fails. Back returns to the address it was followed from, with the followed link in view and in focus.
- `DataTablePanel.get_table_filters()` returns the panel's filters. Override it when they depend on the panel's `instance`. It is called once in a request.
- `DataTable.clears_search`, default `False` and `True` on `EntryStream`, makes "Clear all", the phone sheet's "Reset" and the empty state's button clear the search as well as the filters.

### Changed

- `DataTable.parse_query`, `filter_queryset`, `get_context` and `applied_filter_text` take an optional `filters` argument, the filters to use in place of the table's own. `DataTablePanel` passes it only when the panel overrides `get_table_filters()`, so an override with the old signature works until its panel does.
- **Breaking:** `entry` is now a reserved filter key. `manage.py check` reports `panel_framework.E007` for a table that declares it in its own filters. A filter with that key from `get_request_filters` or `get_table_filters` raises `ImproperlyConfigured` when the table is requested.
- On every entry stream, "Clear all" also shows at phone width, beside the applied filters. The empty state's button reads "Clear all", not "Clear filters". On a searchable stream, "Clear all" shows when only a search is set. Data tables keep their old behaviour.
- A date range filter's chip writes its dates as "1 Mar 2026 to 31 Mar 2026". The address still holds ISO dates.

### Fixed

- A range filter with From later or larger than To vanished without a word. It is now refused before it is sent, and the To field says "To must be after From." for dates or "To must be greater than From." for numbers. A reversed range typed into the address is still ignored.
- A date range in a toolbar popover cut its dates short. From now sits above To.
- The remove link on an applied filter's chip took clicks only on its 12px icon. It now takes them over 24px square.
- A toolbar filter's popover, and "Add filter", could cross the right edge of the window. Both now stay inside it.

Upgrade:

- Before a panel overrides `get_table_filters()`, or to satisfy a type checker, add `filters: list[TableFilter] | None = None` to its table's overrides of `parse_query`, `filter_queryset`, `get_context` and `applied_filter_text`, and pass it to `super()`. An override that reads filters itself uses `filters` when it is not `None`.
- Rename any filter keyed `entry`, with any link that sets it.
- Update tests that look for "Clear filters" on an entry stream, or for ISO dates in a date range chip.
- If you have your own Tailwind build, rebuild it.

If you shadow one of these templates, copy the change across:

- `cotton/panel-applied-filter.html` gives the remove link `-m-1.5 size-6 items-center justify-center`.
- `partials/filter_free_input.html` gives each range its `data-range-error` element, with the `id` and `entry.filter.range_error`. Without it, a reversed range is sent and ignored, as before. Also copy the one-column layout for a date range outside the sheet.
- `panels/_data_table_region_base.html` passes `clears_search` and `can_clear` to `c-data-table`, or no table draws "Clear all".
- `cotton/data-table.html` declares `clears_search` and `can_clear`, both `""`.
- `partials/table_toolbar.html` draws "Clear all" when `can_clear`, and again in the `mobile` slot when `clears_search and can_clear`.
- `partials/table_empty.html` labels its button "Clear all" when `clears_search`.
- `cotton/panel-filter-toggle.html` adds `x-data="filterPopover"`, `x-on:toggle.capture="place"` and `x-on:resize.window="place"` to both popover `<details>`.
- `panels/_entry_stream_region_base.html` adds `data-entry-target` and the outline classes to the `<article>` when `entry.is_target`.
- `panels/_entry_stream_base.html` adds the `<template data-entry-stream-target-failed>` toast, or a failed link to a target entry shows no toast.
- `reference/_examples.html` adds `hx-disable` to the entry stream example. `reference/_stream_entry.html` includes the target link.

## [0.48.0] - 2026-12-27

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - cotton/data-table-card.html
  - cotton/data-table.html
  - cotton/modal-footer.html
  - cotton/panel-action-menu.html
  - panel_framework/panels/_data_table_region_base.html
  - panel_framework/panels/_panel_base.html
  - panel_framework/partials/header_actions.html
  - panel_framework/partials/modal_menu_item.html
  - panel_framework/partials/post_menu_item.html
  - panel_framework/partials/row_actions.html
  - panel_framework/partials/table_row.html
  - panel_framework/reference/_examples.html
  - panel_framework/views/_instance_header.html
  - panel_framework/views/_list_view_base.html
requires_settings_change: false
requires_tailwind_rebuild: true
```

This release breaks hosts by changing two defaults. The deprecation rule above keeps a renamed name, path or setting working for one tag. Changed defaults get no warning period.

- `PanelAction.variant` is `"secondary"`, not `"primary"`. An action that set no variant and should stay primary sets `variant = "primary"`.
- `CreateInstanceAction` offers no "Add and add another". One that should still offer it sets `add_another = True`.

### Added

- `DataTable.row_actions` names actions of the table's panel. Each row draws them in a last column, and a card in its footer: up to two buttons, then a menu with the rest. See the `tables-and-filters` skill, "Row actions".
- `PanelAction.show`: `"always"`, the default, draws a button, and `"menu"` puts the action in the row's menu or the header's More menu.
- `PanelAction.destructive` puts the action last in that menu, in the error colour, whatever `show` says.
- `PanelAction.is_offered_for_row(ctx, row)` says whether one row draws the action.
- `PanelAction.menu_item_template_name` names the template that draws the action in a menu.
- `Column.align="right"` lines a column's header and cells up on the right, with digits of equal width.
- `{% render_header_actions actions ctx menu_key %}` in `panel_tags` draws a header's buttons and More menu.
- `manage.py check_panel_conventions` lists where a project breaks the conventions for row and header actions. It changes nothing and always exits 0. The plugin's update command runs it.
- The row menu and the More menu work without JavaScript. After a dialog or a post from a menu, keyboard focus returns to the menu's button.

### Changed

- The default `variant` and "Add and add another", as above.
- Page, record and panel headers draw their actions through `render_header_actions`, so an action with `show = "menu"` or `destructive = True` is in the More menu and not a button.
- `DeleteAction` and `EditableListRemoveAction` are `destructive`, so in a header they are in the More menu.
- An action with its own `trigger_template_name` that lands in a menu, such as a subclass of `DeleteAction` in a header, raises `ImproperlyConfigured` until it sets `menu_item_template_name`.
- `FormPanelAction.wants_add_another` is `False` for a dialog that has no "Add and add another" button, whatever was posted.
- On a card, the buttons of a hand-written actions column sit in `<c-data-table-actions>`, in one footer with the row's actions and the move arrows.

### Fixed

- When a dialog's footer buttons wrapped, the button at the left did not stay level with the primary button. It now does, and two actions beside it take less padding, so that longer labels share one line.
- Deleting a row could scroll the page, when focus fell back to the top of a table above the window.
- The component reference page drew its editable list's Add button as secondary, unlike a real panel.

Upgrade: set `variant = "primary"` on each action that should stay primary and `add_another = True` on each `CreateInstanceAction` that should still offer "Add and add another". Run `manage.py check_panel_conventions` to list what to look at. Give an action with its own trigger template a `menu_item_template_name` if it is destructive in a header or goes in a menu. Move a hand-written actions cell that runs panel actions to `row_actions`, with `is_offered_for_row` for a button only some rows have. A host that shadows `cotton/data-table.html` declares `has_row_actions` and copies the last column's header, the `data-align` attribute and the hidden post form. One that shadows `panels/_data_table_region_base.html` passes `has_row_actions` on to `c-data-table`. One that shadows `partials/table_row.html` copies the `data-row-actions` cell and the `data-align` attributes, and one that shadows `cotton/data-table-card.html` draws `row.actions_html` in the item footer. A host that shadows `panels/_panel_base.html`, `views/_instance_header.html` or `views/_list_view_base.html` draws its actions with `render_header_actions`, or `show` and `destructive` do nothing there. One that shadows `cotton/modal-footer.html` changes `items-center` to `items-end` and drops `max-sm:flex-wrap`. The other templates listed are new, or the reference page's own. A host with its own Tailwind build rebuilds it.

## [0.47.0] - 2026-12-27

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - cotton/data-table-card.html
  - cotton/panel-card.html
  - panel_framework/partials/action_button.html
  - panel_framework/partials/editable_list_add_trigger.html
  - panel_framework/partials/modal_trigger.html
  - panel_framework/partials/post_trigger.html
  - panel_framework/reference/_examples.html
requires_settings_change: false
requires_tailwind_rebuild: false
```

### Added

- `PanelAction.get_disabled_reason(ctx)`, default `""`, draws an action's trigger disabled with the reason beside it. Use it for an action that applies but cannot be used until something the person can change does. It changes only the trigger, so the submit still makes its own check. The framework's triggers in page headers, panel headers and panel footers draw the reason. Rows, menus and a `trigger_template_name` of your own do not.
- `SectionConfigBase.menu_parent`, default `""`, names the section whose menu item stays marked on the pages of a section with `in_menu = False`. A name no section has raises `ImproperlyConfigured`.
- `Column.has_value`, default `None`, takes a row and says whether it has a value for the column. When it answers `False`, the row's card leaves the column out and the table keeps the cell. A table's own `card_template_name` ignores it.

### Changed

- A scope switch from a section outside the menu lands on its `menu_parent`'s list when the menu shows the parent in the new scope. From a record's page, a toast says that the record is not in the new scope. Without a parent it still lands on the first section the menu shows.
- An empty table does not offer a `creates_record` action that has a disabled reason.

### Fixed

- Back or Forward to a page that no longer exists, such as a deleted record's, shows "Page not found" inside the shell. It left the previous page on screen at the missing page's address. Every other request for that address is still a 404.
- A panel card's header action shrinks and wraps on a phone. A long one scrolled the page sideways.

If you shadow one of these templates, copy the change across:

- The four trigger partials (`action_button.html`, `editable_list_add_trigger.html`, `modal_trigger.html` and `post_trigger.html`) include `partials/disabled_trigger.html` when there is a `disabled_reason`. Without it the trigger works as if there were no reason.
- `cotton/data-table-card.html` asks `card_leaves_out`, not `column_has_no_badge`, whether to draw a labelled value.
- `cotton/panel-card.html` gives the header action's wrapper `min-w-0` in place of `shrink-0`.

## [0.46.1] - 2026-12-26

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - cotton/data-table.html
  - panel_framework/partials/table_toolbar.html
requires_settings_change: false
requires_tailwind_rebuild: false
```

### Changed

- A link or button that opens the shared dialog shows the pending spinner of a navigation link, `data-navigation-pending`, from the click until its request ends. That covers create buttons, the "?" beside a heading, row actions and bulk actions.

### Fixed

- When a changed field refreshes a dialog, focus stays on the control the user has moved to, such as Cancel, or goes to the nearest one the refreshed dialog still has. It went to the dialog's title in a bulk action's dialog, and back to the first field in a form dialog.
- A table with bulk actions and no rows no longer shows "Select all on this page", in its header row or above its cards.

If you shadow one of these templates, copy the change across:

- `cotton/data-table.html` draws both checkboxes only when there are `rows`, with an empty `<td>` in the header row in their place.
- `partials/table_toolbar.html` sets `mobile_rule` when there are no `rows`, so the toolbar keeps its rule on a phone.

## [0.46.0] - 2026-12-26

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - cotton/data-table.html
  - cotton/panel-form-field.html
  - panel_framework/modal/confirm.html
  - panel_framework/modal/delete_confirmation.html
  - panel_framework/modal/help.html
  - panel_framework/panels/_data_table_region_base.html
  - panel_framework/panels/_entry_stream_region_base.html
  - panel_framework/partials/bulk_confirmation_message.html
  - panel_framework/partials/bulk_picker.html
  - panel_framework/partials/table_empty.html
  - panel_framework/partials/table_toolbar.html
  - panel_framework/reference/_examples.html
  - panel_framework/views/_list_view_base.html
requires_settings_change: false
requires_tailwind_rebuild: true
```

### Added

- `PanelAction.creates_record`, default `False`, says that an action adds a record to the table it sits with. `CreateInstanceAction` sets it to `True`. While a table or entry stream has nothing yet, it offers that action in a small secondary button under its empty message. The button shows only when the viewer may use exactly one of the list page's, tab's or panel's actions that has `creates_record`. Row actions do not count. There is no button when a search, a filter or a filter's default hides every row, or on a table with its own empty-state template.
- `DataTable.search_placeholder`, default `"Search..."`, says what the search field covers.
- `ListViewConfig.get_subtitle(request)` puts a short line of plain text under a list page's heading. `ListTab.subtitle` replaces it on one tab: `None` keeps the section's and `""` shows none.
- `HelpAction(title, body_template_name)`, returned among a list page's or tab's actions, draws a "?" beside the heading. It opens a dialog with the title, your body template and "Close".
- A form's `no_optional_marker` names the fields that must not be marked "(optional)", such as one that `clean` requires in some cases. `panel_framework.forms.marked_label` gives a template of your own the same label.
- `DeleteAction.get_known_blockers(ctx, instance)` lists what stands behind `get_known_blocked_reason`, one line each. `_blocked_response` takes the same list as `blockers`. Both are empty by default.
- System check `panel_framework.W005` warns about each table with a blank `empty_message`, except `EntryStream` itself and a table with its own empty-state template.

### Changed

- A visible optional field reads "(optional)" after its label, in dialog and panel forms and in the bulk picker. Single checkboxes and disabled fields are not marked. `field.label` is unchanged, so error lines read as before.
- `ReasonForm.reason_label` and `reason_detail_label` are now "Reason" and "Details". The marker adds "(optional)", so people read what they read before.
- `DataTable.empty_message` defaults to `""`, not "Nothing to see", and reads "No {noun} yet". A blank `empty_no_results` reads "No {noun} match your search or filters." `<c-data-table>` used on its own says "Nothing here yet" instead of "No data available" when it has no noun.
- A bulk action that words no title of its own asks its label, the count of rows that will change and the table's noun, such as "Tag 12 people?". With nothing to change, or on an error, the title is still the label with a question mark.
- "This will affect ..." is gone from the default confirmation, including a background run's. The reason shown when there is nothing to change, and the "selected" line of an unfinished picker, count with the table's noun.
- `BulkAction.confirmation_title` returns `""` and `ConfirmationWording.sentence` defaults to `""`. Code that calls `super()` and builds on either string now gets nothing.
- A delete that a protected relation blocks says "This {noun} can't be deleted because it still has:" and lists one count to a line below it. Every blocked delete's footer button reads "Close", not "Cancel".
- From the `xl` breakpoint the table search field keeps its full 22rem, and filters that do not fit beside it wrap to a second row. Below `xl` it still shrinks first.
- A link button (`.panel-btn-link`) is at least 1.5rem wide.
- When a refresh removes the button that opened a dialog, as the first row does to the button under an empty message, focus moves to the same action's button elsewhere on the page. The match ignores the `next` parameter in the two links.

### Deprecated

- `intro_template_name`, on a `ListViewConfig` or a `ListTab`, and `ListViewConfig.get_intro_context`. Use a subtitle and a `HelpAction`. Using either of the old ones emits `panel_framework.deprecation.PanelFrameworkDeprecationWarning`. The intro still renders, and the next tag removes it.

Upgrade:

- Set `creates_record = True` on each of your actions that adds a record to its table. `CreateInstanceAction` subclasses have it already, so their empty tables gain the button with no change.
- Run `manage.py check` and set `empty_message` on each table that `panel_framework.W005` names.
- Remove "(optional)" from labels you wrote, including an override of `reason_label` or `reason_detail_label`, or it shows twice. List in `no_optional_marker` the fields that are not `required` but are refused blank.
- Review an override of `get_blocked_reason`. It now words only the line above the list, so counts it includes appear twice.
- Move each list intro to `get_subtitle`, `ListTab.subtitle` or a `HelpAction`. A test run that turns warnings into errors fails until you do.
- Update tests that look for the old empty, bulk or blocked-delete wording. A browser test that clicks a create button by its name can now find two on an empty list.
- If you have your own Tailwind build, rebuild it.

If you shadow one of these templates, copy the change across:

- `partials/table_empty.html`, or a template of your own that prints `{{ empty_message }}` or `{{ empty_no_results }}`. It draws no create button, and shows a blank for a table that sets no message.
- `cotton/data-table.html` or `panels/_entry_stream_region_base.html`, for the default messages. `panels/_data_table_region_base.html` passes `search_placeholder` to `c-data-table`, and `partials/table_toolbar.html` uses it and carries the new width classes.
- `views/_list_view_base.html` passes `subtitle` to the page header and fills its `title_actions` slot, or neither the subtitle nor the "?" shows.
- `modal/delete_confirmation.html` draws `blockers`, or the dialog ends at "because it still has:". `modal/confirm.html` labels the button "Close" when `blocked_reason` is set.
- `cotton/panel-form-field.html` and `partials/bulk_picker.html` draw the marker with `{% marked_label_tag field %}` and `{% marked_label field %}` from `panel_tags`. Without it a reason field no longer says it is optional.
- `partials/bulk_confirmation_message.html` no longer has a fallback built from `count` and `noun`.

## [0.45.0] - 2026-12-26

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - cotton/panel-avatar-chip.html
  - cotton/panel-list-row.html
  - panel_framework/panels/_editable_list_base.html
  - panel_framework/partials/form.html
requires_settings_change: false
requires_tailwind_rebuild: true
```

### Added

- `SearchChoiceField(search_with=(...))` names other fields of the same form whose current values travel with a search, so a search can be narrowed by them. The form that answers such a search is bound to the query and not validated, so its `__init__` can read `self["<name>"].value()`. A field without it behaves as before.
- `EditableListSummary(body=...)` draws plain text under an entry's detail, with its line breaks kept, in the list, the table and its phone cards. `<c-panel-list-row>` takes the same text as `body`. An entry without it draws as before.
- `FormPanelAction.refresh_labels` says what each refresh field's `<noscript>` submit reads, by field name. An empty string leaves that field's submit out. A form that includes `partials/form.html` itself may pass `refresh_labels`.

### Changed

- The `<noscript>` refresh submit of a form dialog reads "Update the fields below" instead of "Show what changes", and sits clear of the control above it. The bulk picker's button is unchanged.

### Fixed

- The fallback icon of `<c-panel-avatar-chip>` stayed 16px in the `lg` and `xl` circles. It is now 24px and 64px.

Upgrade: a host that shadows `cotton/panel-avatar-chip.html` adds the two `[&_svg]` size classes. A host that shadows `panel_framework/partials/form.html` copies the refresh submit's markup, which uses the `refresh_label` filter. A host that shadows `cotton/panel-list-row.html` or `panel_framework/panels/_editable_list_base.html` copies the body's markup. A host with its own Tailwind build rebuilds it.

## [0.44.1] - 2026-12-26

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - cotton/panel-button-table-cell.html
requires_settings_change: false
requires_tailwind_rebuild: false
```

### Fixed

- A list refetched by a `refresh_events` event closed every open row detail. The rows that were open are open again.
- A `<c-panel-button-table-cell post>` button dropped a refusal answered to its post. The refusal now opens in the app modal, and the button is disabled while its request runs.

Upgrade: a host that shadows `cotton/panel-button-table-cell.html` copies the new `hx-target`, `hx-swap` and `hx-disabled-elt` attributes.

## [0.44.0] - 2026-12-26

```yaml
requires_migrations: false
requires_template_review: false
changed_template_paths: []
requires_settings_change: false
requires_tailwind_rebuild: false
```

### Added

- `current_page_within` takes `keep_query=True`, which keeps the page's query, so an action that re-renders the page leaves its tables on the same page, sort and filters. The default is unchanged.

### Fixed

- An action confirmed in a dialog opened in its own tab sent the browser back to the dialog's address, which drew the dialog in place of the page. `current_page_within` now returns the page under the dialog.
- After a dialog the server rendered open was closed with JavaScript on, the page behind it stayed inert until a reload.

## [0.43.0] - 2026-12-26

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - panel_framework/panels/_tab_nav.html
  - panel_framework/panels/_tab_set_base.html
  - panel_framework/partials/breadcrumbs.html
  - panel_framework/partials/navigation_feedback.html
  - panel_framework/partials/panel_toggle.html
  - panel_framework/partials/table_toolbar.html
  - panel_framework/shell/overlays.html
requires_settings_change: false
requires_tailwind_rebuild: true
```

### Added

- Navigation feedback. It covers an htmx GET the user starts that replaces `#main-content`, a tab region, a table region or an entry stream region, and the page loads that follow a saved action or Back and Forward. A link a host writes itself gets it with no extra markup.
- The clicked link or button shows a spinner at once, in the place of the icon on a tight control that holds only one. After 300 ms the old content dims under a second spinner and "Loading…" is announced. Tabs, the back link, the navigation toggle and list toolbars stay usable.
- A navigation that fails now says so in the area it was loading. After a saved action, the message also says the change was saved.

### Changed

- The last click wins: a newer navigation aborts an older one whose area is the same, contains it or sits inside it. Clicking a pending link again sends nothing.
- Back and Forward abort the navigation in flight.
- Closing the phone navigation sheet, or any other side panel sheet, leaves the page as it is. The `popstate` this causes stops at the package's listener, so a `popstate` listener added after `shell-components.js` does not see it.
- A tab region spaces its children as the page canvas does.

### Fixed

- Opening or closing a sheet while a page was loading could wipe the navigation.
- A tapped or keyboard-focused tab could stop under the tab row's edge fade, which hid its spinner and the end of its label. The row now scrolls it clear of the fade, and for a pointer it scrolls on the click, not on the press.
- A ctrl, cmd, shift or alt click on an htmx link into one of those areas loaded in the current tab. The browser now handles it.
- Text typed into a table or entry stream search just before its results arrived was never searched.
- On a panel with refresh events, the "New items" prompt kept the current page instead of loading the first.

Upgrade: a host with its own Tailwind build rebuilds it. A host with its own shell that does not include `panel_framework/shell/overlays.html` includes `panel_framework/partials/navigation_feedback.html`, or it gets no spinners and no failure message. A host that shadows `shell/overlays.html` adds that include. One that shadows `panels/_tab_nav.html`, `partials/breadcrumbs.html`, `partials/panel_toggle.html` or `partials/table_toolbar.html` copies the `data-navigation-keep` attribute, or that control dims with the old content and cannot be clicked. A shadowed `cotton/panel-toolbar.html` must still render `{{ attrs }}`, which carries the attribute. A shadowed `panels/_tab_nav.html` also copies `x-on:click="showClickedTab"`, or a tapped tab is not scrolled clear of the fade. One that shadows `panels/_tab_set_base.html` copies `class="space-y-6"` on the tab region.

## [0.42.1] - 2026-12-25

```yaml
requires_migrations: false
requires_template_review: false
changed_template_paths: []
requires_settings_change: false
requires_tailwind_rebuild: false
```

### Fixed

- When an action is refused on submit and answers with a message dialog, keyboard focus goes to its Close button. It used to land on the dialog's heading.

## [0.42.0] - 2026-12-25

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - panel_framework/partials/bulk_confirmation_message.html
  - panel_framework/partials/bulk_result_body.html
requires_settings_change: false
requires_tailwind_rebuild: true
```

### Changed

- A bulk confirmation shows its skip lines and consequences as one bulleted list, skip lines first. A lone consequence with no skip lines is still a paragraph.

### Fixed

- A bulk picker showed an error on a field that was still empty as soon as another field was filled in. An empty field now shows no error until the dialog is confirmed.
- The bulleted lists in the bulk dialogs were indented twice in a host that styles bare lists. They now set their own margin and padding.

Upgrade: a host that shadows either partial copies the new list markup. A host with its own Tailwind build rebuilds it.

## [0.41.0] - 2026-12-25

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - cotton/data-table-card.html
  - cotton/data-table.html
  - panel_framework/child_rows_response.html
  - panel_framework/panels/_data_table_region_base.html
  - panel_framework/partials/child_rows_status.html
  - panel_framework/partials/child_rows_toggle.html
  - panel_framework/partials/row_indent.html
  - panel_framework/partials/table_row.html
requires_settings_change: false
requires_tailwind_rebuild: true
```

### Added

- `DataTable.child_rows_on_open`, default `False`. A table that sets it leaves a closed group's rows out of the page and fetches them when the group is opened, showing "Loading rows…" meanwhile. A failed fetch leaves an error row with "Try again", with no dialog and no page reload. Both rows line up with the child rows. `?<table_key>-all=1` renders every row. No table changes until it sets this. See "Row detail, child rows and computed rows" in `docs/reference.md`.
- `DataTable.get_group_key(row)`, the hook an opted-in table names its group rows with.
- In an opted-in table, open groups stay open over a refresh, sort, filter or page change. The request names them in the `X-Panel-Open-Groups` header, at most 200, so the ones opened longest ago come back closed. Panel responses vary on that header.
- A "Show all rows" link for readers without JavaScript, above an opted-in table that has rows left out.
- Cell, card and note-row templates get `group_id` and `group_open`, and the `childRows` component gains `whileClosed`, `whileOpen` and `openGroup`.

### Changed

- `children` and `all` are reserved filter keys, so `manage.py check` reports `panel_framework.E007` for a filter that uses either.
- The markup of a data table's row moved from `cotton/data-table.html` to `panel_framework/partials/table_row.html`.
- `DataTable.get_context` takes `open_groups`, which `DataTablePanel` passes on every render.
- From `sm` up, child rows shown as cards are indented further, in every table with child rows.

### Fixed

- A link that holds focus keeps it when its table region refreshes, such as a dialog's trigger focused again before the refresh arrived.
- Pressing Esc while a save was on its way no longer leaves the dialog or quick view asking to discard changes that were then saved: a successful save closes it, and a refused one brings the form back.

Upgrade: a host that shadows `cotton/data-table.html` reviews it, and moves any row markup it changed to an override of `panel_framework/partials/table_row.html`; an old override cannot open the groups of an opted-in table. The same holds for one that shadows `cotton/data-table-card.html` or `partials/child_rows_toggle.html`: the chevron is drawn for `row.is_group` and `aria-expanded` follows `row.is_open`. One that shadows `panels/_data_table_region_base.html` passes `child_rows_on_open` and `all_rows_changes` on to `c-data-table`. One that shadows `partials/row_indent.html` adds the wider indent for `in_cards`. A host that renders `<c-data-table-card>` with its own row objects gives a group row `is_group`. A host that overrides `DataTable.get_context` accepts `open_groups` and passes it on. A host with a filter keyed `children` or `all` renames it, with any link that sets it. A host with its own Tailwind build rebuilds it.

## [0.40.2] - 2026-12-25

```yaml
requires_migrations: false
requires_template_review: false
changed_template_paths: []
requires_settings_change: false
requires_tailwind_rebuild: false
```

### Changed

- Ten framework templates gained a `data-testid` attribute that only the framework's own tests read. A host's override need not carry it.
- The framework's tests were rewritten to stop asserting fixed wording, classes and markup.

## [0.40.1] - 2026-12-24

```yaml
requires_migrations: false
requires_template_review: false
changed_template_paths: []
requires_settings_change: false
requires_tailwind_rebuild: false
```

### Added

- `FAILED_REASON` is in `panel_framework.bulk_actions.__all__`.

### Changed

- The package's modules import each other in one order, declared under `[tool.layers]` in `pyproject.toml`. `tests/invariants/test_layers.py` fails on an import that breaks it.
- `Selection`, `parse_selection` and `resolve_selection` moved from `panel_framework.bulk_actions` to the internal module `panel_framework.bulk_selection`. They were never in `__all__`, and the old path no longer has them. Every name in a module's `__all__` still imports from that module.

### Fixed

- `bulk_actions`, `bulk_runs` and `tasks` no longer import each other in a loop.

## [0.40.0] - 2026-12-24

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - cotton/data-table.html
  - cotton/panel-callout-form.html
  - cotton/panel-callout-page.html
  - cotton/panel-callout-text.html
  - cotton/panel-callout.html
  - cotton/panel-card.html
  - panel_framework/modal/confirm.html
  - panel_framework/modal/delete_confirmation.html
  - panel_framework/modal/form.html
  - panel_framework/partials/bulk_confirmation.html
  - panel_framework/partials/bulk_confirmation_form.html
  - panel_framework/partials/bulk_confirmation_message.html
  - panel_framework/partials/bulk_run_stopped.html
  - panel_framework/partials/error_summary.html
  - panel_framework/partials/field_error.html
  - panel_framework/partials/form.html
  - panel_framework/partials/inline_record_form.html
  - panel_framework/partials/request_error.html
  - panel_framework/partials/shell_notices.html
  - panel_framework/reference/_examples.html
requires_settings_change: false
requires_tailwind_rebuild: true
```

### Added

- One callout for each place a message sits: `<c-panel-callout-text>` among other values, `<c-panel-callout-form>` at the top of a form or dialog body, `<c-panel-callout>` inside a panel or card body and `<c-panel-callout-page>` on the canvas. See "Callouts by place" in `panel_framework/CUSTOMISING.md`.
- `ShellNotice` takes `problem`, `item` and `several`. Notices with the same `problem` show as one card that lists each `item` under the `several` heading. `problem` without both of the others, or a `several` without `{count}`, raises `ValueError`. Notices with one `problem` and different links raise `ImproperlyConfigured`.
- Template rules in `panel_framework.testing.template_rules`: `block_callouts_in_rows_or_fields`, `stacked_callouts` and `callouts_styled_by_the_caller`. A host's tests run them over its own templates.
- A `message` block in `panel_framework/modal/confirm.html`, for the one message at the top of the dialog.

### Changed

- `<c-panel-callout>` has no icon, outline, tint or padding, so every callout a host draws with it changes unless the host overrides `cotton/panel-callout.html`. With a `title`, only the title takes the tone's colour.
- `<c-panel-callout>`, `<c-panel-callout-form>`, `<c-panel-callout-page>` and `<c-panel-callout-text>` carry `data-tone`, as a status badge does. A host test that finds a status badge by `data-tone` alone narrows its selector.
- Error text in a callout is darker: `--color-error` mixed with black, to meet WCAG AA on white.
- Shell notices are page callouts and come most severe first: error, warning, info, success. `resolve_shell_notices` returns a `MergedShellNotice`, which has `title` and `items` and no `text`, for notices it merges. `data-panel-box` is on each card, no longer on `#shell-notices`.
- The form, confirm, delete and bulk dialogs show one message at a time at the top of the body. A failed request's message hides the other form callouts until the next request.
- The bulk dialog draws `notice` in `partials/bulk_confirmation.html`, above the picker, and no longer in `partials/bulk_confirmation_message.html`. A disabled reason replaces it.
- In `modal/delete_confirmation.html`, `blocked_reason` is in the `message` block, not `body`. The list of what else is deleted is no longer a callout: it has a line in the error colour at its left.
- Non-field errors in `partials/form.html` are above the fields, and so is the request error of an inline form. A live form has no request error.
- `partials/field_error.html` draws a text callout. The element with the field's error id is a `<div>`, not a `<p>`.
- A `<c-panel-card>` footer centres its items on each other.

### Fixed

- A confirm or delete dialog whose request failed showed no message.

### Removed

- The `extra_class` context variable of `partials/request_error.html`.

`class` on `<c-panel-callout>` is deprecated and the next release removes it. It still works, without a warning.

Upgrade: a host that overrides `cotton/panel-callout.html` passes `{{ attrs }}` to its root. Its override also draws the form and page callouts, so a box it draws shows inside the page callout's card until restyled; it does not reach the text callout. A caller that passes `class` to `<c-panel-callout>` wraps the callout instead. A host that shadows `partials/request_error.html` uses `<c-panel-callout-form>`, and one that shadows `cotton/data-table.html` and reorders rows copies the spacing classes on the `data-table-region` element, which replace `extra_class`. A host that shadows `modal/confirm.html`, `modal/form.html` or `partials/bulk_confirmation.html` takes over the new message order, and one that shadows `partials/bulk_confirmation_message.html` drops its `notice` callout. A template that extends `modal/delete_confirmation.html` and replaces its `body` block tests `blocked_reason` there and leaves the message to `message`. A host that shadows `partials/shell_notices.html` draws `notice.title` and `notice.items` before it sets `problem` on any notice. A host with its own Tailwind build rebuilds it.

## [0.39.0] - 2026-12-24

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - cotton/modal-trigger.html
  - cotton/panel-card.html
  - cotton/panel-page-header.html
  - panel_framework/partials/action_button.html
  - panel_framework/partials/modal_trigger.html
  - panel_framework/partials/post_trigger.html
  - panel_framework/reference/_examples.html
  - panel_framework/views/_instance_header.html
requires_settings_change: false
requires_tailwind_rebuild: true
```

### Added

- `InstanceView.get_title_actions()`, default `[]`, picks the actions drawn as text buttons directly after an instance page's title, for an action that changes what the title says. Each stays in `get_actions()`, and `get_header_actions()` leaves it out.
- `PanelAction.accessible_name` becomes the trigger's `aria-label`, for a label such as "Edit" that does not say what it acts on.
- `<c-panel-page-header>` has a `title_actions` slot, and `<c-modal-trigger>` takes an `id`.
- `{% render_action %}` takes `variant` and `trigger_id`. The `id` lets htmx return focus to a trigger that a swap re-rendered.
- A title action example on the component reference page.

### Changed

- The buttons in a card's footer wrap onto a second row when they do not fit one.
- A `link` button has a minimum width below md, so a short label such as "Edit" is wide enough to tap.

### Fixed

- A dialog no longer opens again after a save that answers `HX-Reswap: none` with a toast out of band.

Upgrade: a host that shadows `views/_instance_header.html` or `cotton/panel-page-header.html` adds the `title_actions` slot, or title actions are not drawn. One that shadows `cotton/modal-trigger.html` or a trigger partial passes `id` and `aria_label` to the button. A host with its own button class copies the `link` variant's minimum width from `.panel-btn-link` in `css/panel_framework.css`. A host with its own Tailwind build rebuilds it.

## [0.38.0] - 2026-12-24

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - cotton/panel-entry-disclosure.html
  - panel_framework/panels/_entry_stream_base.html
  - panel_framework/panels/_entry_stream_region_base.html
  - panel_framework/panels/entry_stream.html
  - panel_framework/panels/entry_stream_region.html
  - panel_framework/partials/entry_toggle.html
  - panel_framework/partials/load_older.html
  - panel_framework/partials/table_empty.html
  - panel_framework/partials/table_toolbar.html
  - panel_framework/partials/toast.html
  - panel_framework/partials/toast_card.html
  - panel_framework/reference/_examples.html
  - panel_framework/reference/_stream_entry.html
  - panel_framework/table_response.html
requires_settings_change: false
requires_tailwind_rebuild: true
```

### Added

- Entry streams. `EntryStreamPanel` (`panel_framework.panels`) shows computed rows as boxed entries in time order, the oldest at the top, in a scrolling box that opens at its end, with "Load older" in place of a pager. Its `data_table` is an `EntryStream` (`panel_framework.tables`), and one `entry_template_name` draws each entry. Polls and refreshes swap in place without moving a reader who has scrolled up. See "Entry streams" in `docs/reference.md`.
- The `entryStream` Alpine component, and `panel_framework/partials/entry_toggle.html`, an entry's "Show more" button.
- The `X-Panel-Oldest-Entry` request header, by which a poll, a refresh and "Load older" say how far back the entries on screen reach. A request that carries it adds no history step.
- An entry stream example on the component reference page.
- `panel_framework/partials/toast_card.html` draws one toast card from `message` and `level` (`info` or `error`), and `partials/toast.html` includes it. A host overrides it to draw its own card, which also covers the error toast an entry stream shows when "Load older" fails.
- `<c-panel-entry-disclosure label="…" :entry_label="entry.label">` is a `<details>` inside an entry stream's entry. It opens without moving the entry's top, stays open through every swap and works without JavaScript.

### Changed

- `panel_framework/table_response.html` adds the announcement only when it is not empty.
- "Clear all", the empty state's "Clear filters" or "Clear search", and the phone "Filter" button carry `data-clear-filters` and `data-table-sheet-trigger`, marks for tests to find them by.

Upgrade: a host that shadows `partials/toast.html` with its own card moves that markup to `partials/toast_card.html`, or the error toast of a failed "Load older" keeps the default card. A host that shadows `table_response.html` guards its announcer include with `{% if announcement %}`. A host with its own Tailwind build rebuilds it.

## [0.37.0] - 2026-12-24

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - cotton/data-table.html
  - cotton/data-table-card.html
  - panel_framework/panels/_data_table_region_base.html
requires_settings_change: false
requires_tailwind_rebuild: true
```

### Added

- Table row reordering. A `DataTable` that names a `ReorderRowAction` in `reorder_action` lets whoever may run the action move rows by a handle, with a mouse, pen, finger or the keyboard; the narrow cards also have up and down arrows. The table holds every row on one page, so it suits short ordered lists. A move that is refused or gets no answer is put back, and the table says it was not saved. No table changes until it sets `reorder_action`. See "Row reordering" in `docs/reference.md`.
- `ReorderRowAction` (`panel_framework.actions`): the action that saves a move. A host overrides `perform(ctx, row, anchor, position)`; `anchor_param` and `get_anchor_object(ctx)` name and look up the row the moved one was dropped beside.
- `DataTable.is_row_reorderable(row)`, default `True`, withholds a row's handle.
- `DataTablePanel.table_refresh_events()`, the domain events that refresh the panel's table.
- `panel_framework.E013`: a table with `reorder_action` has a sortable column, a `default_sort` or `has_child_rows`.
- A `reorder` icon, added to `REQUIRED_ICON_NAMES`.
- `PanelAction.get_row_value(row)`, the value `row_param` carries to name a row.
- `changed_response` takes `close_modal`, default `True`.
- The `panelSortable` and `tableReorder` Alpine components.

Upgrade: a host that overrides `c-panel-icon` draws `reorder`, whether or not it reorders a table, or `manage.py check` reports `panel_framework.E010` or `W003`. A host that shadows `panels/_data_table_region_base.html` passes `reorder` on to `c-data-table`. One that shadows `cotton/data-table.html` or `cotton/data-table-card.html` and turns reordering on keeps the hooks in `panel_framework/CUSTOMISING.md`, "Overriding a reorderable table". A host with its own Tailwind build rebuilds it.

## [0.36.0] - 2026-12-23

```yaml
requires_migrations: false
requires_template_review: false
changed_template_paths: []
requires_settings_change: false
requires_tailwind_rebuild: false
```

### Added

- `FormPanelAction.get_refresh_fields(ctx, form) -> Mapping[str, RefreshScope]` chooses the refresh fields and each field's scope per request, from the form the request builds. The default is each `refresh_on_change` name with `refresh_scope`, so an action that sets only the class attributes behaves as before. Each field gets the `hx-target`, `hx-select` and `hx-swap` of its own scope, the `<noscript>` refresh submits follow the names, and a refresh GET is bound as the scope of the field named in `HX-Trigger-Name` says, or `refresh_scope` without the header.
- `RefreshScope` (`panel_framework.actions`) is `Literal["dialog", "after_fields"]`, the type of `refresh_scope`.
- `ListTab.model`: the one model a tab's table covers, on a section whose `models` lists several. The tab's rows come from its own `list_view` queryset, with search, filters and paging, instead of the section's mixed rows.
- `PostOnClickAction` draws a header trigger when `renders_in_footer` and `renders_in_header` are both True: `panel_framework/partials/post_trigger.html`, a button that posts to the action and shows a refusal in the modal. Row use is unchanged, and any `PanelAction` may name the partial as its `trigger_template_name`.

## [0.35.0] - 2026-12-23

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - cotton/data-table.html
  - cotton/panel-file-card.html
  - cotton/panel-file-preview.html
  - cotton/panel-lazy-region.html
  - panel_framework/partials/modal_host.html
requires_settings_change: false
requires_tailwind_rebuild: true
```

### Added

- `<c-panel-file-card download="true">` puts the `download` attribute on the Download link, so the browser saves the file instead of opening it.
- `<c-panel-file-card preview_url="...">` turns the format, name and size into one link that opens the file in the shared dialog; Download stays a separate button.
- `<c-panel-file-preview url name kind="image">` shows a file in a dialog body, with a notice and no new-tab link when the image cannot load.
- `<c-panel-file-preview kind="pdf">` frames a PDF in the browser's own viewer, and shows the same notice when the browser has no viewer. In the shared dialog the frame shrinks to keep the controls under it in view.
- `<c-panel-lazy-region url link_url link_label>` fills a region of a dialog or page from a fragment once it loads, with a skeleton and `aria-busy` until then, and a notice when the fragment cannot be fetched.

### Fixed

- With JavaScript off, a data table's row details show, in the table and on the narrow cards. They stayed hidden with no toggle to open them. A host with its own Tailwind build rebuilds it.
- In a wide data table, an open row detail has the same space above its content as below it. A bordered card or photo shown first lay on the divider under its row.

## [0.34.0] - 2026-12-23

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - panel_framework/widgets/search_choice_input.html
  - panel_framework/partials/modal_host.html
requires_settings_change: false
requires_tailwind_rebuild: true
```

### Added

- `ListViewConfig.get_instance_redirect(request, pk)`, default `None`. A GET or HEAD for an instance that is not there is sent to the pk it returns: a 302 to the same path and query string, or `HX-Redirect` to the replacement's instance page for an htmx request. Other methods stay a 404.
- `ListTab.row_sequence`, a tab's own computed rows, over a sequence table.
- `ListTab.bulk_actions`, a tab's own bulk actions in place of the section's `get_bulk_actions`.
- `ListTab.intro_template_name`, a tab's own intro in place of the section's.
- `PanelAction.find_row(ctx, key)` and `PanelAction.get_row(ctx)`, a row action over rows that are not model instances. `find_row` defaults to the `get_row_queryset` lookup, and `get_row_object` is the model-typed form of `get_row`.

### Fixed

- A bulk action on a tabbed list section fired the section's `refresh_events`, not the tab's, so the tab's table did not refresh.
- A `SearchChoiceField` named in `refresh_on_change` could not be searched: the refresh attributes landed on its text box and replaced the search request. They are now on the hidden input (`SearchChoiceInput.value_attrs`), which fires `change` when an option is picked, and the refresh leaves the typed search term off its query. A host that shadows `search_choice_input.html` renders `widget.value_attrs` on the hidden input.
- Emptying a picked `SearchChoiceField`, or typing over its pick, sent no refresh, so what depended on the old pick stayed on screen. The hidden input now fires `change` when the text box is left with the pick dropped. A host that shadows `search_choice_input.html` adds `x-on:blur="onBlur"` to the text box.
- A dialog refresh that turned the focused field into a hidden input, such as a choice offered only while something is picked, dropped focus to the page body, outside the dialog. A hidden input is no longer taken for the field that had focus, so the fragment's `[autofocus]` field takes it.
- The fade at the bottom of a scrolling dialog body sat the body's bottom padding above the footer, so the last visible line showed unfaded below it. `appModal` now measures that padding into `--modal-pad-bottom` and the fade's sticky offset takes it back. A host that shadows `modal_host.html` sets `bottom: calc(-1 * var(--modal-pad-bottom, 0px))` on the fade.
- A dialog's scrolling body clipped the result list of a `SearchChoiceField`, so a short dialog showed about one result. Inside a `<dialog>` the list now takes space in the flow, the dialog grows while it is open, and `searchChoice` scrolls it into view; elsewhere it still overlays the page. A host that shadows `search_choice_input.html` adds `in-[dialog]:static in-[dialog]:scroll-mb-12` to the listbox. Rebuild the host stylesheet to pick up the new classes.

## [0.33.1] - 2026-12-23

```yaml
requires_migrations: false
requires_template_review: false
changed_template_paths: []
requires_settings_change: false
requires_tailwind_rebuild: false
```

### Fixed

- Audio or video playing in a polled panel is no longer cut off by a poll. While it plays `panelPoller` sends no poll and swaps none in, and the change shows once playback pauses or ends.

## [0.33.0] - 2026-12-22

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - panel_framework/partials/modal_host.html
requires_settings_change: false
requires_tailwind_rebuild: false
```

### Added

- `data-modal-size="full"`, a dialog that fills the screen but for a 1rem margin at any content length, for a document with a second column beside it. `dialogs_declaring_the_wide_size` lists a dialog that declares either size.
- When a table region is refreshed while a dialog is open, or by the save that closes it, focus goes to the same row's new trigger (matched by `href`) instead of the table's anchor. A trigger the new region lacks falls back to the anchor as before.
- `childRows` remembers the groups a reader opened or closed, per table region, until the page is left, and restores them when a refresh swaps the region. A row the new region lacks is forgotten.

### Changed

- The fade at the bottom of a dialog's body reaches the footer; it stopped 1.25rem short.
- The dirty-form guard covers every form in a fragment, not the first alone, and a swap that replaces a region holding a form takes a fresh baseline.

### Fixed

- A dialog or quick view whose forms a script reorders no longer asks to discard changes when nothing was edited. A form added, removed or edited still does.

## [0.32.0] - 2026-12-22

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - cotton/panel-callout.html
  - panel_framework/views/_main_base.html
requires_settings_change: false
requires_tailwind_rebuild: true
```

### Added

- Shell notices: page-wide notices a host shows on every shell page. `PANEL_FRAMEWORK_SHELL_NOTICES` is the dotted path of a callable that takes the request and returns a sequence of `panel_framework.shell_notices.ShellNotice(tone, text, link_label=None, link_url=None)`. Each draws as a one-line callout with an optional link button in `#shell-notices`, under the page title and tabs, and swaps with `#main-content`. Every one is announced as a status, an error included. The default, `None`, draws nothing. A path that cannot be imported or is not callable raises `ImproperlyConfigured`. A host that shadows `panel_framework/views/_main_base.html` adds the include of `panel_framework/partials/shell_notices.html`, and a host does not reuse the `#shell-notices` id.
- `<c-panel-file-card>` shows one file a record carries: `name`, `file_format`, `size` and `href`, which adds a Download button. Without `href`, `note` says why the file cannot be downloaded.
- `<c-panel-callout>` takes `role`, which overrides the role its tone implies. A host that shadows the component adds the prop, or its shell notices keep the tone's role.

### Changed

- A callout's content fills the callout's width, so a control in it can sit at the far end.

## [0.31.0] - 2026-12-21

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - cotton/panel-form-field.html
  - panel_framework/partials/form.html
requires_settings_change: false
requires_tailwind_rebuild: false
```

### Added

- `DataTablePanel.get_poll_row_marker(row)`, default `""`. A polling table's marker hashed only the first page's row keys and the row count, so a row that changed in place (a status, say) did not move it. A panel returns a value from the hook that changes when such a row changes, and the marker then hashes `key:value` for that row. A panel that does not override it keeps its markers.

### Fixed

- A hidden form field left a dead gap at the top of a dialog form. Its empty wrapper still took the stack's spacing, so the first visible field sat lower than in a form with no hidden field. The wrapper is now `hidden` (the input still submits), unless the field has an error, which still shows. A form with no visible field, no field heading and no error also hides its stack, so the content after the fields starts at the dialog body's own padding. A hidden field listed in `refresh_on_change` no longer gets the noscript "Show what changes" button. A host that shadows either template makes the same change.
- Changing a select listed in a form action's `refresh_on_change` threw a `TypeError` in the dialog refresh, because the kept-focus step called `setSelectionRange` on a select. The step now sets a caret only on a control that reports one, and the rest of the swap handling runs.

## [0.30.0] - 2026-12-21

```yaml
requires_migrations: false
requires_template_review: false
changed_template_paths: []
requires_settings_change: false
requires_tailwind_rebuild: false
```

### Added

- A list section can poll. `ListViewConfig.poll_seconds` and `ListViewConfig.poll_prompt_label` work as `Panel.poll_seconds` and `Panel.poll_prompt_label` do, for tabbed and untabbed lists alike. `ListViewConfig.get_poll_marker(rows, count)` builds the marker; by default it covers the first page's row keys and the row count, and a section whose rows show more than their key overrides it. `poll_marker_digest(parts)` is the shared hash and is public. `panel_framework.E012` now also checks a `ListViewConfig`'s `poll_seconds`.
- `<c-panel-time-since :value="moment" />` shows the time since a moment in words, as Django's `timesince` does ("3 hours, 5 minutes"), and its `panelTimeSince` Alpine component keeps the words counting while the page stays open, so a list that is not re-rendered still reads true. A table column shows it with `template_name="cotton/data-table-cells/time_since.html"`.

## [0.29.5] - 2026-12-21

```yaml
requires_migrations: false
requires_template_review: false
changed_template_paths: []
requires_settings_change: false
requires_tailwind_rebuild: true
```

### Fixed

- Scrolled to the bottom of a long page with a footer, the docked navigation sidebar was pushed up by the footer's height and slid under a sticky site header. `sidePanel` now keeps `--sidebar-bottom-gap` at how far the grid's bottom sits above the viewport's, and `side_panel.css` takes that from the docked panel's height, so the panel keeps its top at `--sidebar-top` and ends where the footer starts. Rebuild the host stylesheet to pick up the new rule.
- `PermittedBulkAction.not_permitted_reason()` returned a noun phrase, so the skip lines read "1 is learners you don't have permission to change and will be skipped." It is now the predicate "not yours to change", like every other skip reason: "1 is not yours to change and will be skipped." and "1 was not yours to change." A host test that asserts the old reason text changes with it.

## [0.29.4] - 2026-12-20

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - cotton/data-table-card.html
  - cotton/data-table.html
  - panel_framework/partials/child_rows_toggle.html
requires_settings_change: false
requires_tailwind_rebuild: false
```

### Fixed

- A table that switches between its table and its cards (below `md`, or on its container's width with `cards_when_narrow`) lost the state of the layout it left. A group opened or closed in one layout read as its starting state in the other, and rows ticked in one showed unticked in the other with the selection bar counting only the visible layout. Both layouts now share one `childRows` instance and one selection: `cotton/data-table.html` puts `x-data="childRows"` (and `data-child-rows-collapsed`) on the `data-table-layout` wrapper around the `<table>` and the card list, the chevron's `data-row` and the card's `data-parents` no longer carry the `-card` suffix, and a row's two checkboxes carry `data-key`. Only the table's checkbox is named `keys`, so a submit posts each key once; the card's checkbox mirrors it, and the count and "select all" read the table's boxes. A host that overrides `data-table.html`, `data-table-card.html` or `child_rows_toggle.html` makes the same changes.

## [0.29.3] - 2026-12-20

```yaml
requires_migrations: false
requires_template_review: false
changed_template_paths: []
requires_settings_change: false
requires_tailwind_rebuild: false
```

### Fixed

- "Add and add another" closed a dialog the server rendered open (a page loaded at an action's URL, such as `/people/__actions/add_person?next=...`). The list refresh behind the dialog pushed the page's URL, which closed the dialog and put the action's `next` parameter on the list URL. A table refresh answered while the address bar holds an action's URL now leaves history alone, so the dialog stays open with a blank form and the "Added ..." notice.

## [0.29.2] - 2026-12-20

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - panel_framework/partials/bulk_confirmation_form.html
  - panel_framework/partials/bulk_picker.html
requires_settings_change: false
requires_tailwind_rebuild: false
```

### Fixed

- A bulk action's picker lost what the user typed. Confirm posted hidden copies of the picker's fields as of its last refresh, so text typed after that refresh (a reason typed just before Confirm) was sent empty. A refresh that answered while the user was typing overwrote the field with what had been posted, then moved focus to Cancel. Now:
  - With JavaScript, the confirm form in `partials/bulk_confirmation_form.html` posts the picker's live fields (`hx-include="#bulk-picker"`). It is `novalidate`, so a value the browser would refuse still reaches the server and comes back with its own error. It carries `data-bulk-confirm`, and renders the hidden copies only for the JavaScript-off page (`page_url` set).
  - `partials/bulk_picker.html` gives the picker form `id="bulk-picker"` and `data-bulk-picker`.
  - `appModal` puts back each picker field the user changed after a refresh left, with its caret, then sends one more refresh so the title, preview, count and errors are worded from the values on screen, the ones Confirm sends. Refreshes stop once one lands with nothing changed since it left. A refresh moves no focus, on a 422 too: the error shows under its field and the user stays in the field they are in.
  - A picker refresh that answers after the dialog closed, while a confirm is under way, or after the confirm's answer replaced the picker is dropped. It no longer opens the dialog again or puts the confirm back over the result. Nothing is aborted, so htmx logs no error.

Upgrade: a host that overrides `partials/bulk_picker.html` keeps `id="bulk-picker"` and `data-bulk-picker` on the picker form. One that overrides `partials/bulk_confirmation_form.html` copies `novalidate`, `hx-include="#bulk-picker"` and `data-bulk-confirm` onto its form and wraps the hidden picker copies in `{% if page_url and form.is_bound %}`. Left as they were, the copies take precedence over the live fields and the typed text is still lost.

## [0.29.1] - 2026-12-20

```yaml
requires_migrations: false
requires_template_review: false
changed_template_paths: []
```

### Fixed

- A dialog refreshed by a `refresh_on_change` field (the default `refresh_scope = "dialog"`) no
  longer loses what was typed while the refresh was out. A field edited since the request was sent
  keeps its new value when the refreshed form still has it, and the focus and caret stay on the
  field the user was in. Before, those fields went back to the values the refresh was sent, and the
  focus moved to the first field.

## [0.29.0] - 2026-12-19

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - panel_framework/modal/confirm.html
  - panel_framework/panels/_data_table_base.html
  - panel_framework/table_response.html
```

### Added

- `DataTablePanel.header_template_name` names a template rendered above the table's toolbar, inside
  the card, with the panel's context. An event refresh, search, sort, filter or page change replaces
  it along with the table. Use it for content that describes the rows, such as totals or a warning,
  in place of a `region_template_name` that adds an out-of-band element.

### Changed

- A disabled confirm's `confirm_disabled_reason` renders as a warning `<c-panel-callout>` with
  `id="confirm-disabled-reason"` instead of a muted paragraph. The confirm button still names it
  with `aria-describedby`.

## [0.28.1] - 2026-12-19

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - panel_framework/modal/form.html
requires_settings_change: false
requires_tailwind_rebuild: false
```

### Fixed

- Submitting a dialog while a `refresh_on_change` field's refresh was still out could leave the dialog open over a finished save. 0.28.0 stopped a refresh disabling the submit buttons, so the submit posted at once, the refresh then replaced the form, and the save's `closeModal` was lost. A submit, or a newer refresh of the same form, now cancels a refresh still out, and no refresh starts while the submit is out (`hx-sync="closest form:abort"` on the field).
- The component reference page's after-fields example sent nothing on submit when the host's `panel_framework/reference/base.html` holds no `#app-modal`, because its form targeted `#app-modal-body`. `modal/form.html` takes an optional `dialog_body_id`, the id of the element the form swaps into (`app-modal-body` when unset), and the example names its own wrapper.

## [0.28.0] - 2026-12-19

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - panel_framework/modal/form.html
requires_settings_change: false
requires_tailwind_rebuild: false
```

### Fixed

- Pressing Enter in a `refresh_on_change` field of a dialog opened over htmx refreshed the region and never submitted the form. htmx parses the field's `<noscript>` refresh submit as a live button, and it came before the hidden default submit in tree order, so Enter pressed it instead. `modal/form.html` now renders the hidden default submit before the fields. The refresh field also inherited the form's `hx-disabled-elt`, so its own request disabled every submit button just as Enter looked for the default one; the field now sets `hx-disabled-elt="unset"`.
- A `refresh_on_change` field's refresh waits for the pointer to be released when the change came from pressing a button. The refreshed region could change height between the press and the release and move the button, losing the click so the form needed a second one. A refresh field carries `data-refresh-field`; a refresh whose form or dialog the click replaced or closed is dropped.

### Added

- `FormPanelAction.after_fields_template` renders a template in the dialog body after the fields, in `<div id="app-modal-after-fields" aria-live="polite">` (`AFTER_FIELDS_ID` in `panel_framework.actions`), with the dialog's context plus `FormPanelAction.get_after_fields_context(ctx, form)`. `FormPanelAction.refresh_scope = "after_fields"` makes a `refresh_on_change` field refresh only that region: the field's `hx-target` and `hx-select` are the region and `hx-swap` is `outerHTML`, so the other fields keep their values and the focus. The refresh GET binds the form to the query whether valid or not and clears its errors. The default, `"dialog"`, and an action without `after_fields_template` behave as before; the noscript refresh submit still re-renders the whole dialog. A host that overrides `panel_framework/modal/form.html` renders the region after `partials/form.html` to get it.
- The component reference page shows a live after-fields dialog, drawn by a `FormPanelAction` with `refresh_scope = "after_fields"`.

## [0.27.0] - 2026-12-19

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - cotton/data-table.html
  - cotton/data-table-card.html
  - panel_framework/panels/_data_table_region_base.html
  - panel_framework/panels/_panel_base.html
  - panel_framework/partials/sidebar_nav.html
requires_settings_change: false
requires_tailwind_rebuild: false
```

### Added

- Panel polling. `Panel.poll_seconds` (`None` or a positive integer, checked by `panel_framework.E012`) and `Panel.poll_prompt_label` (default `"New items"`) poll a panel's region while the tab is visible, through the new `panelPoller` Alpine component. A poll sends the marker it last saw in `X-Panel-Poll-Marker`; `Panel.get_poll_marker()` computes it (a `DataTablePanel` hashes the first page's row keys under the current filters, plus the count) and an unchanged marker gets a 204. On the first page with no search or filter (`swaps_poll_in_place()`) the region swaps in place and open row details stay open, matched by `data-row-key`; elsewhere only a `poll_prompt_label` button is shown. New items are announced once through a `role="status"` element, and polling stops when the session ends. A host that overrides `_data_table_region_base.html` or `cotton/data-table.html` passes `panel.poll_marker` through to the table's root element as `poll_marker`, which carries it as `data-poll-marker`. The templates read the polling attributes from `panel`, so a panel whose own context holds a `poll_seconds` or `poll_marker` key is unaffected. A polling `DataTablePanel` derives its marker from the first page the render already fetched, so polling adds no row-sequence or query work to a render of the first page; `DataTable.get_context` takes an optional `page_obj` for a page the caller already fetched.

- `SectionConfigBase.get_menu_count_tone(request)` returns a `panel-status-badge` tone for a section's menu count, or `None` (the default) for muted text. A toned count renders as a badge and shows nothing for zero; a tone outside the badge tones raises `ImproperlyConfigured`. `menu_count_fragment(request, section, count)` is the response a `get_menu_count_url` view returns, and `panel_framework/partials/menu_count.html` renders it.
- A `ListViewConfig` can list rows from more than one model in one table. Set `models` to the model classes and override `get_row_sequence(request)` to return the merged rows; the table is a sequence table, so it has no search, sort, export or bulk actions. A row is named by a `RowKey` (`panel_framework.row_keys`), written `app_label.model:pk`, in its instance URL and in a row action's row parameter. `get_instance` resolves a key through `get_model_queryset(request, model)`, the one place each model is scoped, then runs `check_access`. A malformed key, a key for a model outside `models` and a key for a row the scope does not reach are a 404.
- `PanelAction.row_model` limits a row action to one model of such a list: its row parameter carries a `RowKey`, and a key for any other model, or a bare pk, is a 404. `get_hidden_fields` posts the key, and `get_success_events` names the row by it.
- The `row_key` template filter (`{{ row.object|row_key }}`) and the `{row_key}` placeholder of `Column.url_path_template` write a row's key.

### Fixed

- A `panelPoller` poll or a `refreshTimer` poll (the sidebar menu count) answered after the session ended no longer navigates the tab. A 401 with an `HX-Redirect` header (a host's login-required middleware) used to send the whole page to the login page, because htmx acts on `HX-Redirect` before `htmx:beforeSwap`. Both components now share one helper, `stopPollOnSessionEnd` in `shell-components.js`, that cancels `htmx:beforeOnLoad` for the poll's own request (whether the load, the timer or a refresh event sent it), drops the response, stops the poll and cancels its later requests, so the page and any open dialog's input stay as they were. Other requests keep htmx's `HX-Redirect` handling.

## [0.26.0] - 2026-12-19

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - cotton/data-table.html
  - panel_framework/panels/_data_table_region_base.html
  - panel_framework/partials/table_empty.html
  - panel_framework/partials/table_footer.html
requires_settings_change: false
requires_tailwind_rebuild: false
```

### Added

- `DataTable.get_end_note(request, query, page_obj)`, a classmethod returning `""` by default. A non-empty line shows as a muted `data-testid="table-end-note"` paragraph below the footer's count and pager on the last page, and under the empty-state message when the table has no rows. A host that shadows `partials/table_footer.html`, `partials/table_empty.html`, `cotton/data-table.html` or `panels/_data_table_region_base.html` passes `end_note` through and renders it.

## [0.25.0] - 2026-12-17

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - cotton/modal-trigger.html
  - panel_framework/modal/confirm.html
  - panel_framework/modal/form.html
  - panel_framework/modal/message.html
  - panel_framework/panels/_panel_base.html
  - panel_framework/partials/error_summary.html
  - panel_framework/partials/form.html
  - panel_framework/partials/modal_host.html
  - panel_framework/partials/table_sheet.html
  - panel_framework/partials/table_toolbar.html
  - panel_framework/shell/base.html
requires_settings_change: false
requires_tailwind_rebuild: false
```

### Added

- `panel_framework.return_url` holds `validated_return_url(request, page_url)` and `current_return_url(request)`, the page a dialog's links lead back to when JavaScript is off. The `return_url_tags` template library gives a hand-written dialog template `{% panel_return_url as return_url %}` and `{% url_with_return_url url as trigger_url %}`.
- `REFRESH_SUBMIT_NAME` (`panel_framework.actions`) is the name of the submit that re-renders a dialog without running its action. `partials/form.html` renders a `<noscript>` "Show what changes" button with it after each `refresh_on_change` field. `FormPanelAction.handle_submit` and `ReasonMixin.handle_submit` answer a POST that carries it with the dialog bound to what was posted, no errors and status 200. A form that includes `partials/form.html` itself passes `refresh_fields` (the field names) and `refresh_name` to get the button.
- `panel_framework.testing.template_rules.dialog_forms_that_cannot_post_plainly(paths)` reports each `<form hx-post>` in the given templates that lacks `method="post"`, an `action` or a `{% csrf_token %}`, the three a browser needs to submit it without JavaScript. A host runs it over its own hand-written dialog templates.

### Fixed

- With JavaScript off below `md`, a table's filter sheet rendered open in flow under the search box, ahead of the rows. It is now closed on load behind a native `<details class="table-sheet-disclosure">` "Filter" disclosure that `partials/table_toolbar.html` renders beside the inert Filter button (hidden by CSS when scripting is on and from `md` up), and `side_panel.css` (`@media (scripting: none)`) shows the sheet in flow while it is open. Submitting still filters by a plain GET. The sheet `<dialog>` in `partials/table_sheet.html` gained a `table-sheet` class and lost its inline `<style>`; a host that overrides either template keeps the disclosure and the class to get the behaviour.
- With JavaScript off below `lg`, the shell navigation rendered open in flow above the page content on every page. It now sits behind a "Menu" disclosure, closed on load: a native `<details class="side-panel-menu group"><summary>Menu <c-panel-icon name="dropdown" /></summary></details>` with a chevron that flips while it is open, which `shell/base.html` and `shell/navigation.html` render just before the navigation `<dialog>`, with CSS in `side_panel.css` (`@media (scripting: none)`) that shows the dialog while the disclosure is open. With JavaScript on, and at `lg` and up, the disclosure is hidden and nothing changes. A host shell that does not extend `shell/base.html` and writes its own navigation puts the same `<details>` immediately before its dialog to get the disclosure.
- A table that refreshes itself when one of its `refresh_events` fires (a dialog's success, say) lost its sort, page, search and filters: it asked for the bare panel URL, rendered page 1 in default order and pushed that URL into the address bar, adding a history entry. The panel's `<section>` now carries `data-panel-event-refresh`, `alpine-components.js` marks that request with an `X-Panel-Event-Refresh` header, and the table takes its own state from `HX-Current-URL` when the header is present. The address bar is left alone and no history entry is added. A link whose query is empty, such as Clear filters, still resets the table.

### Changed

- `<c-modal-trigger>`, and so every dialog trigger button, renders an `<a href>` that carries the page it was rendered on as `next`, in `hx-get` as well. Following it with JavaScript off renders that page with the dialog open over it, filters, sort and page kept. With JavaScript on, htmx fetches the same URL into the modal as before. A disabled trigger renders a disabled button with no `href` and no `hx-*` attributes. A test that looked for a `button` with `hx-get` looks for a link.
- A plain GET of a single-record action's URL answers the page it came from with the action's dialog open over it, not the bare fragment. An htmx GET still answers the fragment.
- `modal/confirm.html` links Close and Cancel to the return URL and posts it back as a hidden `next` field. It no longer reads a `page_url` context value for this.
- A plain POST of a dialog's form, from a browser with JavaScript off, reads the headers htmx would have acted on: it answers a 303 to the action's `HX-Location` or `HX-Redirect` target, or to the return URL when the response only closes the dialog (a 204, or a `closeModal` event in `HX-Trigger`). A response that shows a dialog again, whether a 422 re-render, a refusal or an "add another" step, answers the page with that dialog open over it, at the response's status. An htmx POST is unchanged.
- `modal/form.html` and `modal/message.html` link Close and Cancel to the return URL. The form dialog posts plainly (`method`, `action`, a CSRF token) and carries the return URL as a hidden `next` field. With htmx these are all absent or ignored, so the dialog behaves as before.
- `current_page_within` reads the request's validated `next` when there is no `HX-Current-URL` header.
- `FormPanelAction.is_inline` says whether a form renders in a panel. A row action's form, which has a `row_param` and no footer trigger, is a dialog, so a plain POST of it no longer redirects to the page as an inline form does.
- A dialog the server renders open (JavaScript off) takes focus itself: the error summary when it has errors (a confirm's `refusal` or its reason form's errors, a form's summary), the first field of a form without errors, otherwise Cancel or Close. The summary gets `autofocus` only then; an htmx render marks the same elements as before. `partials/error_summary.html` takes `autofocus_summary` and renders its body from the new `partials/error_summary_body.html`.
- With a dialog open over its page, `shell/base.html` marks `<main id="interface-main">` and the navigation dialog `inert`, and `partials/modal_host.html` adds `aria-modal="true"` to `#app-modal`. `shell/navigation.html` sets `inert` on its own dialog when `main.server_modal_html` is set, so a host shell that includes it needs no change there. A host's own `<main>` still needs ` inert` when `main.server_modal_html` is set, and a host that writes its own navigation does the same.

Upgrade: a hand-written dialog `<form hx-post>` needs `method="post"`, an `action`, `{% csrf_token %}`
and, so a plain POST can lead back to the page, a hidden `next` field. Load `return_url_tags` and
write `{% panel_return_url as return_url %}`, then `{% if return_url %}<input type="hidden"
name="next" value="{{ return_url }}">{% endif %}`. Add `template_rules.dialog_forms_that_cannot_post_plainly`
to your invariant tests; it checks the first three, not `next`. A host shell that does not extend
`shell/base.html` puts `inert` on its `<main>` (and on its own navigation) when
`main.server_modal_html` is set, as in `CUSTOMISING.md`.

## [0.24.0] - 2026-12-17

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - cotton/panel-avatar-chip.html
  - cotton/panel-person-link.html
  - panel_framework/panels/_tab_nav.html
requires_settings_change: false
requires_tailwind_rebuild: false
```

### Added

- `Panel.get_tab_counts()` returns a sequence of `TabCount(count, label="")`, so a tab can show several labelled counts, such as `2 open` and `3 closed`, with a separator between them that screen readers skip. It defaults to the single unlabelled number from `get_tab_count()`, so a tab that only defines `get_tab_count()` renders as before. `TabSet.tabs` carries `counts` in place of `count`. A host that shadows `_tab_nav.html` reads `tab.counts`, a sequence or `None`, in place of `tab.count`.
- `<c-panel-avatar-chip>` and `<c-panel-person-link>` take `name_wrap`. Off by default, so the name and second line still truncate; on, they wrap onto further lines, for a row with room for the whole name. A host that overrides either template adds the attribute.

## [0.23.0] - 2026-12-17

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - panel_framework/panels/_tab_nav.html
  - panel_framework/partials/form.html
  - panel_framework/views/_list_view_base.html
requires_settings_change: false
requires_tailwind_rebuild: false
```

### Added

- `ListTab` and `ListViewConfig.get_tabs(request)`: a list section can show several tables, one per tab, each with its own `table_key`, header actions and refresh events. The first tab is served at the section's own URL and the others at `<section>/__tab/<name>`; an unknown name is a 404. The tab row sits at the foot of the page header band and a click swaps the whole `#main-content`.
- A form class may set `field_headings`, a dict from a field name to a heading. The default form template draws each one as an `<h3>` panel heading before its field.

### Changed

- `_tab_nav.html` takes `swap_main`; when true its links swap `#main-content` instead of the tab region. A host that overrides `_tab_nav.html` passes it through.
- `_list_view_base.html` draws the tab row in the header band when the section has more than one tab, and `partials/form.html` draws field headings. A host that overrides either keeps these.

## [0.22.0] - 2026-12-17

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - panel_framework/partials/scope_switcher.html
  - panel_framework/icons/unknown.html
requires_settings_change: false
requires_tailwind_rebuild: false
```

### Added

- `ScopeConfig.initials_of` takes a scope and returns the letters the switcher's tile draws when the scope has no image, drawn as given. `ScopeSwitcher.initials` and `ScopeOption.initials` carry them to the template. Unset, the tile keeps the first letters of the label's first and last words.
- The switcher's tile draws the `unknown` icon when a scope has no image and no initials, with or without `initials_of`, where it was an empty tile before.

### Changed

- The `scope_tile` partial in `scope_switcher.html` takes `initials` in place of `label`, so a host that overrides `scope_switcher.html` passes `initials`.
- `unknown` joins the required icon names, so a host that overrides `c-panel-icon` must draw `unknown`, or `panel_framework.E010` fires.

## [0.21.0] - 2026-12-17

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - cotton/data-table-cells/link.html
  - cotton/panel-person-link.html
requires_settings_change: false
requires_tailwind_rebuild: true
```

### Changed

- A person link with no second line in a data-table cell keeps a smaller minimum width (`min-w-56`, 14rem), enough for an ordinary two-word name beside the avatar chip. Without it the name collapsed to an ellipsis beside wide sibling columns. The floor with a second line (`min-w-84`) is unchanged, a longer name still truncates, a card is unaffected, and `[td_&]:min-w-0!` in `class` still opts a cell out. A host that shadows `cotton/panel-person-link.html` adds `[td_&]:min-w-56` to its root span when there is no second line and rebuilds its Tailwind output.

### Added

- A `ChoiceFilter` over a boolean field works: it reads each value as the field's own type, so `"true"` and `"false"` (any case) narrow a `BooleanField`, where the raw strings used to raise a validation error. Other field types are coerced through the field's `to_python` too.
- A link column (`cotton/data-table-cells/link.html`) whose text is a date or date-time shows it through `<c-panel-date>` or `<c-panel-datetime>`, in the same format as every other table, instead of the raw value.
- `<c-panel-copy-value value="..." label="...">` draws a read-only input holding a value and a Copy button. Its `panelCopyValue` Alpine component copies the value with the clipboard API, selects the input when the clipboard is unavailable, and announces "Copied" in a polite live region.

## [0.20.1] - 2026-12-17

```yaml
requires_migrations: false
requires_template_review: false
changed_template_paths:
  - cotton/panel-callout.html
requires_settings_change: false
requires_tailwind_rebuild: true
```

### Fixed

- `panel-callout` showed a bullet before a list in its slot even when the list held a single item, such as Django's one-item `non_field_errors` list. A one-item `<ul>` or `<ol>` now renders without a marker, level with the title text; a list of two or more items keeps its markers. A host that overrides the callout or builds its own stylesheet from the framework's templates rebuilds it.

## [0.20.0] - 2026-12-17

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - panel_framework/panels/_tab_nav.html
requires_settings_change: false
requires_tailwind_rebuild: true
```

### Added

- `ScopeConfig.refuse` lets a host say why a user is refused a scope. The framework calls it with the request and the slug just before it answers 404 for a scope the user cannot reach, and with `None` where the user reaches no scope and may not create one. It may raise `PermissionDenied` to give a reason; returning lets the 404 stand. Unset keeps the 404.
- A tab row fades an edge that has tabs past it, so a reader can tell there are more tabs to swipe to. `tabStrip` sets `data-overflow-start` and `data-overflow-end` on the strip as it scrolls and resizes, and the new `.panel-tab-strip` class draws the fade with a mask, which hides no tab from the keyboard. A host that shadows `panel_framework/panels/_tab_nav.html` adds `panel-tab-strip`, `x-on:scroll.passive="updateOverflow"` and `x-on:focusin="showFocusedTab"` to its `<ul x-data="tabStrip">`, and rebuilds its Tailwind output.

### Fixed

- A keyboard-focused tab with only a sliver showing under the strip's edge now scrolls fully into view.

## [0.19.0] - 2026-12-16

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - panel_framework/navigation_response.html
  - panel_framework/partials/toast.html
requires_settings_change: false
requires_tailwind_rebuild: false
```

### Fixed

- The notice a scope switch shows when the object belongs to another scope (`Switched to <scope> — that <model> isn't in this <noun>`) reached nobody: the reply was an htmx fragment with no place for Django's messages, and the queued message appeared as a toast on the next full page load. The response now carries it as an out-of-band toast appended to `#toast-region-polite`, drawn by the new `panel_framework/partials/toast.html`, which a host can override to draw its own toast card. No message is queued.

### Added

- `scope_redirect_view` redirects an unscoped path, query string kept, to the same path under the remembered scope, else the first accessible one, with a 302. It answers GET and HEAD and raises `Http404` for other methods, and shares its scope choice with `scope_root_view`.
- `ScopeConfig.no_scope_url_name` names a URL for a user who reaches no scope and may not create one. `scope_root_view` and `scope_redirect_view` redirect there (`HX-Redirect` for an htmx request) in place of the 404; unset keeps the 404.
- `ScopeConfig.activate` takes a scope and returns a context manager that `panel_framework_view` holds open around the rest of a scoped request, for example to activate the scope's timezone. The root, create and redirect views do not enter it.
- `ScopeConfig.create_form_kwargs` takes the request and returns extra keyword arguments that `scope_create_view` passes to `create_form_class` on GET and POST, so a form that must grant its creator access can learn who that is. Setting it without `create_form_class` raises `ImproperlyConfigured`.

## [0.18.1] - 2026-12-16

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - cotton/panel-person-link.html
requires_settings_change: false
requires_tailwind_rebuild: true
```

### Fixed

- A person link with a second line (an email) in a data-table cell keeps a minimum width (`min-w-84`, 21rem), enough for an ordinary two-word name and a 30-character email each whole on its line, beside the quick-view trigger. The name and email truncate, so without a floor an auto-layout table gave the row's spare width to wider sibling cells and cut them short. A longer name or email still truncates, a name with no second line takes no floor, a card is unaffected, and a host needs no classes. A host opts a cell out by passing `[td_&]:min-w-0!` in the component's `class`. A host that shadows `cotton/panel-person-link.html` adds `[td_&]:min-w-84` to its root span and rebuilds its Tailwind output.

## [0.18.0] - 2026-12-16

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - cotton/panel-form-field.html
  - cotton/panel-page.html
  - panel_framework/panels/_editor_layout_base.html
  - panel_framework/panels/_panel_base.html
  - panel_framework/panels/editor_layout.html
  - panel_framework/panels/form_panel.html
  - panel_framework/partials/form.html
  - panel_framework/partials/inline_record_form.html
  - panel_framework/partials/live_form_status.html
  - panel_framework/reference/_editor_layout.html
  - panel_framework/reference/_examples.html
requires_settings_change: false
requires_tailwind_rebuild: true
```

### Added

- `EditorLayout`, a container panel that places up to three children side by side: a `rail`, a `main` area and a `pane`, named by the keys of `children`. The areas sit side by side when the layout itself is wide enough, measured with a container query rather than the viewport, since a shell sidebar or an instance view's tabs can leave it much narrower than the window. Three areas need a container of about 1152 px: the rail is 280 px, the pane 320 px, and `main` takes the rest. Narrower, they stack in DOM order, which is also the tab order. A layout with no shown `main` hides itself. Its children are addressed under the URL segment `__areas`. Put the layout in `<c-panel-page width="full">`. The new classes need `npm run panel_framework_css`, and a host that builds its own Tailwind stylesheet rebuilds it.
- `panel_framework.E011` reports an `EditorLayout` whose `children` has a key other than `rail`, `main` and `pane`, or has no `main`.
- `FormPanel.live`, a form that saves as the user edits it. The new `liveForm` Alpine component posts the inline action 500 ms after the last keystroke, long enough that a pause mid-word does not save, and at once on a change or Enter. It never saves during an IME composition. A successful save does not swap the form, so focus, caret and text typed after the request left stay put. Saves queue rather than abort, a save that gets no answer in 10 seconds counts as failed, a failed save is shown and retried, and leaving the page with a save pending or failed asks first. The footer shows the save status, and the Save button renders only inside `<noscript>`. A live form refuses a file field, an `EditAction` with `success_message`, and a `refresh_events` entry that its own action fires; each raises `ImproperlyConfigured`.
- `<c-panel-page width="full">`: no maximum width, for a page whose content sets its own widths. Any other unknown value is still treated as `wide`.
- `<c-panel-form-field :field="field" />`, one form field with its label, control, help text and error. A checkbox sits on one row before its label; every other control has its label above it. A hidden field renders its input alone. Its slot renders inside the field's block, after the error.
- The reference page shows a live form beside a preview panel that follows it, in an `EditorLayout` with all three areas.

### Changed

- `panel_framework/partials/form.html` and `panel_framework/partials/inline_record_form.html` draw each field with `<c-panel-form-field>`. A checkbox now sits before its label in both, and the dialog form's help text gains the `<field id>_helptext` id the inline form already had. A host that overrides either template keeps its own markup and does not get the change.
- A panel with `refresh_events` carries `hx-sync="this:replace"`, so a burst of events ends on the newest render: the older refresh is aborted instead of landing after a newer one. `hx-disinherit="hx-sync"` keeps the section's descendants (a form's POST, a dialog's GET) from inheriting it. A host that overrides `panel_framework/panels/_panel_base.html` adds both attributes.
- `_panel_base.html` gains a `panel_attrs` block inside the `<section>` tag, for a subclass template that needs an attribute on the element holding both the body and the footer.
- `FormPanelAction` reads a hidden `live` field on a POST, so a live form's 422 re-renders as the live form. A host that overrides `panel_framework/panels/form_panel.html` or `inline_record_form.html` compares its copy with the new one for the live branch.
- Panel resolution accepts any container's own `child_segment`, not only `__panels` and `__tabs`.

## [0.17.0] - 2026-12-15

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - cotton/panel-button-table-cell.html
  - panel_framework/partials/table_toolbar.html
  - panel_framework/partials/table_sheet.html
  - panel_framework/partials/filter_free_input.html
requires_settings_change: false
requires_tailwind_rebuild: true
```

### Added

- `TextFilter`, `NumberRangeFilter` and `DateRangeFilter` are free-input filters: a typed text-contains match and number and date ranges, with `widget` values `"text"` and `"range"`. They render in the toolbar, "Add filter" and the phone filter sheet, and always render, since they have no choices. A range's two ends travel as `from:<value>` and `to:<value>` values of one `<table>-<filter>` parameter, handled by the new `rangeFilter` Alpine component. A number end too large for a float is dropped.
- `TableFilter.chip_text(values, labels)` builds a filter's applied chip text; a filter overrides it to word its chip.
- `PostOnClickAction`, a row action with no dialog: its row button posts straight to the action, whose `perform` returns the changed row so `success_events` fire for it. `<c-panel-button-table-cell>` gains a `post` attribute that renders this button (`hx-post` to `url`, nothing swapped).
- `DataTable.get_request_columns(request)` and `DataTable.get_request_filters(request)` let a table vary its columns and filters per request. Both return `get_columns()` / `get_filters()` by default. Every request-time read uses them; the system checks still read the static sets. A request filter key that breaks the filter-key rules raises `ImproperlyConfigured`.

### Changed

- `table_region_context` takes the `request` as a required keyword argument, so a host that calls it directly passes it.
- `DataTable.parse_query` drops NUL characters from the search term, which PostgreSQL refuses in a string. A host table that stripped them itself no longer needs to.

### Fixed

- A row action reads its row parameter from the query string of a POST when the body has none, so a post-on-click row button no longer answers 404.

## [0.16.0] - 2026-12-15

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - panel_framework/partials/table_empty.html
requires_settings_change: false
requires_tailwind_rebuild: false
```

### Fixed

- A searchable data table that declares no filters labels its no-results reset link "Clear search" instead of "Clear filters". A table with filters keeps "Clear filters", and the link clears the same things as before. The table context gains `has_filters`; a custom `empty_state_template_name` can read it.

- A data table's "nothing yet" empty state shows only its `empty_message`. It used to repeat the page header's add action beneath the message. The "Clear filters" and "Show all" states are unchanged. The table's context no longer carries `header_actions`, so a custom `empty_state_template_name` that rendered it must drop that loop.

- A dialog no longer takes focus back from a control the user has already moved to. `appModal` applies a fragment's initial focus once, as it lands, and then removes the fragment's `autofocus` attributes, so htmx's own `[autofocus]` focus when the swap settles finds nothing. Text typed at once into a second field of a form dialog used to land in the autofocused first field.

## [0.15.1] - 2026-12-15

```yaml
requires_migrations: false
requires_template_review: false
changed_template_paths: []
requires_settings_change: false
requires_tailwind_rebuild: false
```

### Fixed

- A host that imports `panel_framework.forms` passes mypy again. In 0.15.0 the `SearchCallable` type alias was written with `QuerySet[M]`, and mypy with django-stubs leaked its type variable into every `QuerySet` the host checked, failing unrelated code with `expected "QuerySet[X, M]"`. The alias now writes both parameters, `QuerySet[M, M]`. Nothing changes at runtime.

## [0.15.0] - 2026-12-15

```yaml
requires_migrations: false
requires_template_review: false
changed_template_paths: []
requires_settings_change: false
requires_tailwind_rebuild: true
```

### Added

- `panel_framework.forms.SearchChoiceField` picks one row by typing. A `FormPanelAction` answers its search at the action's own URL, and `SearchChoiceInput` is a combobox with list autocomplete: Up and Down move through the options, Enter picks, Esc closes the list and a click picks. `max_results`, `min_term_length` and `no_results_message` shape the answer. The search term is stripped of surrounding spaces before the length check and the search, as the table search strips its term. The component reference page shows it.

## [0.14.0] - 2026-12-13

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - panel_framework/partials/bulk_confirmation_form.html
requires_settings_change: false
requires_tailwind_rebuild: false
```

### Added

- `BulkAction.failure_reason(exc, cleaned_data)` words the reason a row is recorded as failed when its `apply` raises one of `failure_exceptions`. It returns a phrase that follows a count ("2 could not be changed because the tag no longer exists."), shown on the count line and beside each named row, so it must not echo raw exception text. The default returns `FAILED_REASON`, so an action that does not override it behaves as before.

### Fixed

- A bulk action's picker no longer loses a value that fails validation. A refresh with a non-empty invalid value re-renders the picker bound, with the typed value and its field error shown; an empty picker still renders with no error. The confirm form now carries the picker's values whenever the picker is bound, so confirming after an invalid refresh answers 422 with the field's real error instead of "This field is required.". A multi-value field is carried as one hidden input per value.

## [0.13.0] - 2026-12-12

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - cotton/data-table.html
  - panel_framework/panels/_data_table_region_base.html
requires_settings_change: false
requires_tailwind_rebuild: true
```

### Added

- `DataTable.align_top` puts every cell, the row-detail toggle's included, at the top of its row, for rows whose cells wrap to different heights. Off, cells sit in the middle as before.
- A table served by `get_row_sequence` may declare filters. The toolbar, chips and filter sheet render as for any table. A filter's `apply` is never called for it: the panel reads the validated selection from the new `DataTablePanel.table_query` and returns only the rows it keeps. Search, sorting, export and bulk actions stay refused.

## [0.12.0] - 2026-12-12

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - panel_framework/partials/scope_switcher.html
  - panel_framework/views/_instance_header.html
requires_settings_change: false
requires_tailwind_rebuild: true
```

### Added

- `ScopeConfig.image_url_of` takes a scope and returns the URL of an image, such as its logo. The scope switcher draws that image beside the scope's name, on the trigger and on each option, in place of the initials tile. `ScopeSwitcher.image_url` and `ScopeOption.image_url` carry it to the template. Unset, every scope keeps its initials tile.

### Fixed

- A saved edit on a page whose `get_document_heading()` names the page no longer writes the instance label over the tab title's first segment. `#instance-header` carries `data-keeps-document-title` on such a page, and the `instanceTitleChanged` listener then changes only the heading.

## [0.11.0] - 2026-12-12

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - panel_framework/shell/base.html
  - panel_framework/shell/document.html
requires_settings_change: false
requires_tailwind_rebuild: true
```

### Added

- `PANEL_FRAMEWORK_SHELL_PARENT` names the document `shell/base.html` extends, so the default shell can render inside a host's own base template. The host's template defines a `document_body` block, and the host adds `panel_framework.context_processors.shell_parent` to its template backend. The default, `panel_framework/shell/document.html`, renders the same page as before.
- `panel_framework.W004`: `PANEL_FRAMEWORK_SHELL_PARENT` is set but no template backend runs the `shell_parent` context processor.
- `shell/document.html` holds the doctype, `<head>` and `<body>`, with the `head_title`, `styles`, `scripts`, `alpine_components`, `head_extra` and `messages` blocks that were in `shell/base.html`, and two empty blocks around the page, `site_header` and `site_footer`.
- Hooks in `shell/base.html`: `wrapper_class`, `wrapper_attrs`, `navigation_storage_key`, `grid_class`, `navigation_variant`, `navigation_label`, `navigation_body_class`, `navigation_content` and `main_class`. Each defaults to the markup the shell rendered before.
- `data-htmx-no-reload` on an element keeps a page inside it from reloading when a user's own request gets an unmarked 403 or 404. A form that includes `partials/request_error.html` shows its error callout instead.
- The side-panel layout rules live in `css/side_panel.css`. `write_panel_framework_css` now imports it into the host's Tailwind build, so a host that builds its own stylesheet gets the navigation layout.

### Changed

- `shell/base.html` extends the parent document and fills `document_body`. A host that overrides `shell/base.html` moves anything it put in `<head>` or around the page into the document's blocks, or into its own parent document.

### Fixed

- The docked navigation's height is capped at its grid row, so on a short page the host's footer sits at the bottom of the viewport.
- Moving focus after an htmx swap no longer throws on a page with no `#main-content`.

## [0.10.0] - 2026-12-12

```yaml
requires_migrations: false
requires_template_review: false
changed_template_paths: []
requires_settings_change: false
requires_tailwind_rebuild: false
```

### Added

- `InstanceView.get_document_heading()` returns the first segment of an instance page's browser tab title. It returns the section's instance label by default, so no tab title changes. A page whose instance is also the current scope overrides it to name the page, so the tab does not repeat the scope's name.

## [0.9.0] - 2026-12-11

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - panel_framework/shell/base.html
  - panel_framework/navigation_response.html
  - panel_framework/views/_main_base.html
  - panel_framework/partials/breadcrumbs.html
  - panel_framework/partials/table_toolbar.html
requires_settings_change: false
requires_tailwind_rebuild: true
```

### Changed

- An instance page's back link renders at the top of the page header band, in `views/_main_base.html`, so it starts at the heading's left edge and swaps with `#main-content`. Before, it sat in the shell above `#main-content`, outside the band's padding.
- The full-page shell and the navigation response pass `breadcrumbs` to `main_template_name`. A host that overrides `shell/base.html` or `navigation_response.html` removes its `partials/breadcrumbs.html` include and adds `breadcrumbs=breadcrumbs` to its `main_template_name` include. A host main template that does not extend `views/_main_base.html` includes `partials/breadcrumbs.html` in its own header, or the back link no longer shows.

### Removed

- The out-of-band swap of `#breadcrumbs` on navigation, and the `oob` argument of `partials/breadcrumbs.html`.

### Fixed

- A table toolbar's filter popover has a surface background, border, radius and shadow. It used the undefined `surface` class and rendered without a box. The option check mark is centred in its box.

## [0.8.1] - 2026-12-11

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - cotton/panel-applied-filter.html
  - cotton/panel-person-link.html
requires_settings_change: false
requires_tailwind_rebuild: true
```

### Fixed

- An applied-filter chip naming many values no longer runs past the table card's edge or pushes the toolbar onto a second row. The chip is capped in width, its label is truncated with an ellipsis and carries the full text as a `title` tooltip, and the remove link and chevron never shrink.
- `c-panel-person-link` passes `name`, `user_id`, `secondary` and `size` to the avatar chip as bound values. It used to pass the already HTML-escaped name, so a name word starting with `<` took the `&` of `&lt;` as its initial.

## [0.8.0] - 2026-12-09

```yaml
requires_migrations: false
requires_template_review: false
changed_template_paths: []
requires_settings_change: false
requires_tailwind_rebuild: false
```

### Added

- `DataTable.prepare_export_rows(request, rows)`, a classmethod the CSV export calls once for each chunk of 500 rows, before it reads that chunk's cells. A table can use it to load related data for the whole chunk and set the per-row attributes its export columns read, instead of running a query per row. By default it does nothing. It runs while the CSV streams, after the request's middleware has finished, so a lookup that relies on request-scoped state must scope itself.

## [0.7.0] - 2026-12-08

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - panel_framework/shell/sidebar.html
  - cotton/panel-dropdown-menu.html
requires_settings_change: false
requires_tailwind_rebuild: true
```

### Added

- Scoped interfaces. A host describes the scope its interface works inside with a `ScopeConfig` (importable from `panel_framework.scoping`) and passes it to `panel_framework_view` as `scope_config`. The URL carries the scope's slug. The view matches it against what `accessible_to(user)` returns, so a slug the user cannot reach and one that does not exist both give a 404. The match is one query on the slug. The full list of accessible scopes, `request.panel_accessible_scopes`, is a sequence fetched the first time something reads it, so a page that draws no switcher never loads it. It then remembers the scope in the session, sets it on the request as `request_attr`, and names it in the sidebar and the document title.
- `scope_root_view` redirects an interface's bare root to the remembered scope, or the first accessible one. A user who reaches no scope but may create one gets a landing page that offers to create it. Otherwise it is a 404.
- The scope switcher, drawn above the sidebar menu. It is a dropdown when the user reaches two or more scopes or may create one, and plain text otherwise. A switch keeps the visitor on the section they were on. When their roles in the new scope do not show that section, they land on one that is shown. When the object they were viewing belongs to another scope, they land on the section's list with a notice. A switch is an HTMX request that carries the `X-Scope-Switch: true` header, and the page announces the new scope to screen readers.
- `scope_create_view` and the `may_create`, `create_form_class` and `create_url_name` settings on `ScopeConfig`. The switcher's last item opens a dialog that creates a scope and moves the user into it. The framework never grants access to a scope it creates: the form's `save` must leave the new scope in `accessible_to` for its creator, or the view rolls the save back and raises `ImproperlyConfigured`. A save that clashes with a scope another request has just saved, as a double submit does, gives a 422 with a form error instead of a server error.
- `ScopeDenied`, an `Http404` a panel raises for an object that belongs to another scope.
- `trigger_class` on `c-panel-dropdown-menu` replaces the trigger's default classes.

### Changed

- `panel_framework/shell/sidebar.html` includes the scope switcher above the menu when the request carries a scope. A host that overrides it needs to add the include.
- A dialog opened from a dropdown menu item returns focus to the menu's button, found by its ARIA markup rather than by the `panelDropdownMenu` component name, so a host's own dropdown gets the same behaviour.

## [0.6.0] - 2026-12-07

```yaml
requires_migrations: false
requires_template_review: false
changed_template_paths: []
requires_settings_change: false
requires_tailwind_rebuild: false
```

### Added

- A Claude Code plugin, `panel-framework`, under `claude_plugins/panel-framework/`, with a marketplace entry in `.claude-plugin/`. Its skills cover the host contract, defining a panel, tables and filters, actions and bulk actions, dialogs and quick views, testing panels, and components and templates. It also has a visual checklist, `/panel-framework:init` and `/panel-framework:update`.
- `docs/reference.md`, the API reference, shipped in the sdist.
- `scripts/run_consumer_suites.py` runs each consumer listed in `consumers.local.txt` against this working copy before a release.

### Changed

- The release check reads the plugin manifest's version, which must match the package version.

## [0.5.2] - 2026-12-07

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - panel_framework/partials/table_empty.html
requires_settings_change: false
requires_tailwind_rebuild: false
```

### Fixed

- A data table's "nothing yet" empty state shows only its `empty_message`. It used to repeat the page header's add action beneath the message. The "Clear filters" and "Show all" states are unchanged. The table's context no longer carries `header_actions`, so a custom `empty_state_template_name` that rendered it must drop that loop.

- A confirm that closes the app modal and refreshes the panel holding its trigger (a `closeModal` and a refresh event in one `HX-Trigger`) no longer drops focus to `#main-content` when the refresh swaps in before the dialog's `close` event. `closeModal` now puts focus back on the trigger straight after closing, and the `close` handler leaves focus alone when the trigger is gone and focus already sits on a live element outside the dialog.

## [0.5.1] - 2026-12-06

```yaml
requires_migrations: false
requires_template_review: false
changed_template_paths: []
requires_settings_change: false
requires_tailwind_rebuild: false
```

### Changed

- Documentation only. `RELEASING.md` says how a release is cut, and `DEVELOPING_WITH_A_HOST.md` describes one paired package worktree per host branch.

## [0.5.0] - 2026-12-05

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - cotton/panel-attention-row.html
requires_settings_change: false
requires_tailwind_rebuild: true
```

### Added

- `EditAction.success_message`. A save queues it with Django's `messages` and answers 200 with `HX-Reswap: none` instead of 204, so the message can reach the page as a toast. A dialog edit still closes, and a form in a panel stays where it is. A host that wrapped `EditAction.form_valid` to do the same can set the attribute instead.
- `panel_framework.panels.region_id_for(panel_url)`: the DOM id of the region the panel at that URL renders in, the same id `Panel.region_id` gives. A host that links to a page at one of its panels builds the fragment with it instead of repeating the rule.

### Changed

- A save from an `EditAction` with an `inline_form_id` (a form in a panel) no longer sends `closeModal` in its `HX-Trigger`. No dialog is open to close.

### Fixed

- `panel-attention-row`: below md the quick view icon is now level with the name's first line. The 44px trigger used to hang below it.

## [0.4.0] - 2026-12-03

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - cotton/panel-card.html
  - panel_framework/panels/_panel_base.html
  - panel_framework/panels/_editable_list_base.html
  - panel_framework/partials/table_selection_bar.html
requires_settings_change: false
requires_tailwind_rebuild: true
```

A panel's add/create actions sit in the panel header, beside the heading.

Added:

- `PanelAction.renders_in_header`. An action that sets it renders in the panel header instead of
  the footer. The panel's context holds those actions as `panel_header_actions`, and
  `_panel_base.html` fills the `panel_header_action` block with them by default. A page header
  still renders it like any other panel-level action.
- `INLINE_FORM_TEMPLATE` joins `panel_framework.actions.__all__`. A host's own inline form action
  already imported it.
- `panel_framework.testing.action_rules`: `add_actions_not_in_header(actions, verbs, exempt)`
  reports each action whose label starts with an add verb (Add, Create, Register, Import, New)
  and that still renders in the footer. `subclasses_of(PanelAction)` gathers the actions to check.

Changed:

- `CreateInstanceAction` and `EditableListAddAction` set `renders_in_header = True`.
- An editable list's Add trigger sits in the panel header whether or not the list has entries.
  The empty state shows its message alone. At the cap the footer still shows the cap line.
- `c-panel-card`'s header wraps: on a narrow card the `header_action` slot drops under the heading.
- The selection bar is one row as tall as the toolbar between `md` and `lg`. The promoted action
  buttons are hidden there and every action sits in the More menu, promoted ones first. Below `md`
  and from `lg` up it is unchanged. A host that overrides `table_selection_bar.html` should copy the
  `md:max-lg:hidden` and `lg:hidden` classes.

Upgrade: set `renders_in_header = True` on each of your panel's add/create actions. Remove any
`panel_header_action` override that rendered one by hand, and add
`action_rules.add_actions_not_in_header` to your invariant tests.

## [0.3.0] - 2026-12-02

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - cotton/data-table.html
  - cotton/panel-button.html
  - cotton/panel-empty-state.html
  - cotton/panel-list-row.html
  - cotton/panel-toolbar.html
  - panel_framework/partials/bulk_confirmation.html
  - panel_framework/partials/bulk_confirmation_message.html
  - panel_framework/partials/inline_record_form.html
  - panel_framework/partials/table_footer.html
  - panel_framework/partials/table_selection_bar.html
  - panel_framework/partials/table_sheet.html
  - panel_framework/partials/table_toolbar.html
requires_settings_change: false
requires_tailwind_rebuild: true
```

A panel that holds a form has one layout, a button takes its size from where it sits, and bulk
dialogs say less.

Added:

- `FormPanel` in `panel_framework.panels`, with the template
  `panel_framework/panels/form_panel.html`. It renders the form of its inline `FormPanelAction` in
  the body and the submit in the card footer. The action sets `renders_in_footer = False`,
  `template_name = INLINE_FORM_TEMPLATE` and `inline_form_id`. `submit_label` words the button. A
  subclass template fills `panel_form_before` or `panel_form_after`. A `FormPanel` with no
  available inline form action, or one with no `inline_form_id`, raises `ImproperlyConfigured`.
- Four buttons named after their place: `c-panel-button-table-cell`, `c-panel-button-footer`,
  `c-panel-button-header` and `c-panel-button-dialog`. The first three are small and `secondary`.
  The dialog button is full size and `primary`. Each takes `variant`, forwards every other
  attribute to the button, and opens a dialog when given `url` and `label`. A template never passes
  `size`. It takes the wrapper for the place.
- `c-panel-button` takes `tone="error"` outside a dropdown menu too. It colours the label and
  leaves the variant alone.
- `c-panel-list-row` has a `trigger` slot for the record's quick view trigger. The row renders it
  directly after the title, in `[data-row-trigger]`.
- `list_page_links(page_obj, param="page")` in `panel_framework.tables` builds the pagination links
  of a paged list that is not a `DataTable`. Pass the result to `partials/table_footer.html` as
  `pagination`, with `flush="true"` inside a padded card body.
- A filter with more than `FILTER_SEARCH_THRESHOLD` (8) choices opens with a search box that
  narrows its options by label, in the toolbar popover and in the filter sheet's grouped checklist.
  The new `filterSearch` Alpine component in `alpine-components.js` does the narrowing. The search
  box has no `name`, so no form submits it.
- Two rules in `panel_framework.testing.template_rules` for a host's own invariant tests:
  `buttons_setting_their_own_size` and `inline_forms_outside_a_form_panel`.

Changed:

- The fields of `partials/inline_record_form.html` stack in one column capped at `max-w-md`. Each
  field's help text and error sit under that field. Before, the fields wrapped side by side and the
  errors came after all of them.
- A bulk action with a picker no longer shows "Choose a … first." and no longer disables the
  confirm button before a choice. Confirming with nothing chosen answers 422 with the field's own
  error. `BulkAction.picker_prompt()` is gone, so delete any override.
- A bulk dialog's body no longer repeats its title. When the title is the confirmation sentence
  asked as a question, the body leaves the sentence out. An action that words its own title still
  gets the sentence.
- When no selected row would change, the bulk dialog's title is the action's label and the body is
  one warning callout, `#bulk-confirm-reason`, that lists the skip reasons.
- Below md the selection bar lists every bulk action as a button on its own line, destructive ones
  last in error text. The More menu shows from md up only.
- With bulk actions, the card list's "Select all on this page" row is a header row above a rule,
  `[data-card-select-all]`. The toolbar's mobile row leaves its own rule out there
  (`mobile_rule` on `c-panel-toolbar`).
- `c-panel-empty-state` pads itself: 24px above and below, 16px each side. A table's empty row
  adds no padding of its own around an empty state template.

## [0.2.0] - 2026-11-28

```yaml
requires_migrations: false
requires_template_review: true
changed_template_paths:
  - panel_framework/minimal_shell.html
  - panel_framework/reference/base.html
requires_settings_change: false
requires_tailwind_rebuild: true
```

The framework works as installed. A host adds the apps and one URL that calls
`panel_framework_view`.

- `panel_framework_view` no longer needs `template_name`. It defaults to the new shell,
  `panel_framework/shell/base.html`. `url_name` is now keyword-only.
- The shell is split into templates under `panel_framework/shell/`, each overridable by path.
  `panel_framework/minimal_shell.html` still renders the shell for this release and goes in the
  next.
- The package ships a compiled stylesheet, `static/panel_framework/css/panel_framework.css`, with
  the default colour roles as CSS variables. `write_panel_framework_css` stays for a host that
  compiles the framework into its own Tailwind build.
- The package ships htmx 2.0.8 and Alpine's CSP build 3.15.8 in `static/panel_framework/vendor/`.
- `alpine-components.js` now swaps a 422, a marked 403 or 404, and an error response that carries a
  toast. A host no longer needs its own `htmx:beforeSwap` listener for them.
- `css/panel_framework.css` now defines `[x-cloak]` and hides `[data-selection-bar-pending]`. A host
  that compiles the framework can delete its own copies.
- Renamed: `css/reference_theme.css` to `css/default_theme.css`, `css/minimal_shell.css` to
  `css/shell.css`, and `HOST_CONTRACT.md` to `CUSTOMISING.md`. The check hint for
  `panel_framework.E010` follows.

## [0.1.0] - 2026-11-27

```yaml
requires_migrations: true
requires_template_review: false
changed_template_paths: []
requires_settings_change: true
requires_tailwind_rebuild: true
```

First release.

- Import prefix: `panel_framework`. The distribution is `django-panel-framework`.
- App label: `panel_framework`. Its migrations create the bulk action run table.
- System check ids: `panel_framework.E001` to `E010`, and `W001` to `W003`.
- Settings: `BULK_BACKGROUND_THRESHOLD`, `PANEL_TABLE_PAGE_SIZE` and
  `PANEL_FRAMEWORK_SITE_RESOLVER`.
- Run `write_panel_framework_css` before every Tailwind build.
