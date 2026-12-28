---
name: components-and-templates
description: "How django-panel-framework's cotton components, template tags and Alpine components are inventoried and overridden: the panel-* primitives, the template path override, controls are components (links, buttons, people), callouts by place (which callout a message takes, and its tone, title, action and length), padding, gaps and phone rules, the stylesheet build (npm run panel_framework_css) and the package-owned Alpine components no other skill covers (panelDropdownMenu, sidePanel, refreshTimer, eventRefresh, panelPoller, refocusAfterRequest, tabStrip, liveForm, filePreview, lazyRegion, panelSortable, tableReorder), and which form control to use (slider, colour swatches, position picker, segmented control, counted text, tile picker). Use when adding or restyling a template, overriding a framework template, choosing a component or form field widget for a control, adding or rewording a callout, warning, error or notice, making a list draggable, writing a navigation link, or when a framework class or stylesheet change is not showing."
allowed-tools: Read, Grep, Glob, Skill
---

# Components and templates

## Where the inventory lives

The framework's templates are in `panel_framework/templates/` inside the installed package;
`panel_framework.__file__` locates it. Do not copy a component list into a host's docs: read the
directory, which is always current.

- `panel_framework/templates/cotton/`: the cotton components. `data-table`, `data-table-card`,
  `data-table-actions` and `data-table-cells/` draw tables; `modal-header`, `modal-body`,
  `modal-footer`, `modal-trigger` and `quick-view-trigger` draw dialogs; the `panel-*` set draws
  everything else (page, header, toolbar, card, file card, file preview, entry disclosure, lazy region, list, the four callouts,
  button, chip, badge, date, pagination, dropdown menu, skeleton, stat tiles, definition lists).
- `panel_framework/templates/panel_framework/`: `partials/` (the page chrome: toolbar, footer,
  selection bar, empty state, modal host, quick view host, discard prompt, error summary,
  breadcrumbs), `modal/` (the dialog shapes), `shell/` (the default shell, see "The shell" below), `views/` and `panels/`.
- `panel_framework/templatetags/panel_tags.py` and `data_table_tags.py`: the tags and filters
  the templates load. They are private: a host calls the components, not the tag modules.
- `panel_framework/templatetags/return_url_tags.py` is public: `{% panel_return_url as return_url %}`
  gives a dialog template the page it opened over, for its Close and Cancel links, and
  `{% url_with_return_url url as trigger_url %}` builds a trigger URL that carries the page it is on as `next`.
- `panel_framework/CUSTOMISING.md` lists every primitive, the shell pieces and the hooks an
  override keeps. When the file is not on disk, read
  `https://raw.githubusercontent.com/preludetech/django-panel-framework/v<plugin version>/panel_framework/CUSTOMISING.md`,
  with `<plugin version>` read from `${CLAUDE_PLUGIN_ROOT}/.claude-plugin/plugin.json`.
- `panel_framework/reference.py` builds the reference page from
  `panel_framework/templates/panel_framework/reference/_examples.html`: one rendered example of
  each component, the quickest way to see one.

A component tag is a template file: `<c-panel-callout>` is `cotton/panel-callout.html`. A tag with
no file behind it renders nothing and fails the framework's cotton name check, so look the file up
before writing a tag.

## Overriding a template

Django uses the first template it finds for a path. To replace a framework template, add one at
the same path (`panel_framework/partials/modal_host.html`, `cotton/panel-card.html`) in a
directory listed in the host's template `DIRS`, or in an app listed before `panel_framework` in
the settings' installed-apps list. Override the smallest piece: the shell is split into small templates for that
reason (`panel_framework/CUSTOMISING.md`, "Templates"). An override keeps the ids, `data-*`
attributes and Alpine names the original carries, because the framework's scripts find elements
through them (`panel-framework:host-contract` lists the ids). It need not carry `data-testid`,
which only the framework's own tests read.

A host's own wrapper around a primitive (its button, its back link) is the host's. A framework
template never includes a host component or template: it draws every control with its own
`panel-*` primitive.

## The shell

- `shell/document.html` is the document: doctype, `<head>`, `<body>` and the blocks `head_title`,
  `styles`, `scripts`, `alpine_components`, `head_extra`, `site_header`, `messages`,
  `document_body` and `site_footer`.
- `shell/base.html` extends it by default, or the template `PANEL_FRAMEWORK_SHELL_PARENT` names
  (`panel-framework:host-contract`), and fills `document_body` with the page: the `sidePanel`
  wrapper, the navigation `<dialog>`, `<main id="interface-main">` and the overlays.
- Hooks in `shell/base.html` change one part of the page without an override of the whole shell:
  `wrapper_class`, `wrapper_attrs`, `navigation_storage_key`, `grid_class`, `navigation_variant`,
  `navigation_label`, `navigation_body_class`, `navigation_content` and `main_class`.
  `panel_framework/CUSTOMISING.md`, "Hooks in `shell/base.html`", has each one's place and default.
  Filling `navigation` replaces the whole `<dialog>`, hooks included.
- Without JavaScript the shell navigation stays a docked left column from `lg` up. Below `lg` it
  collapses behind a "Menu" disclosure that works without script, closed on load, so the page's
  content comes first; opened, it shows the navigation in flow above the content. Its summary
  lines up with the page header and ends in the dropdown chevron, which flips while it is open.
- A page whose forms must keep what the user typed puts `data-htmx-no-reload` in `wrapper_attrs`:
  inside it an unmarked 403 or 404 does not reload the page.

The framework shows the Django messages an action queues as toasts
(`panel-framework:actions-and-bulk-actions`, "Success messages and Undo"). A toast's card is
`partials/toast_card.html`, drawn from `message`, `level` (`success`, `info`, `warning` or `error`)
and, when it offers Undo, `undo_url` and `undo_values`. Override it, not `partials/toast.html`, to
restyle a toast: the failure toasts, such as a failed "Load older", are drawn from it too. An
override keeps the hooks in `panel_framework/CUSTOMISING.md`, "Overriding toasts".

## Controls are components

Framework templates draw their buttons, chips, callouts, dates, pagination and dropdown menus with
the package's primitives: `panel-button`, `panel-button-group`, `panel-chip`, `panel-callout`,
`panel-callout-text`, `panel-callout-form`, `panel-callout-page`, `panel-back-link`, `panel-date`, `panel-datetime`, `panel-time-since`, `panel-pagination`, `panel-dropdown-menu`,
`panel-dropdown-menu-separator`, `panel-icon` and `panel-page`. The framework's own styles
(`.panel-surface`, `.panel-canvas`, `.panel-heading`, `.panel-btn`, the modal host, the selection
bar and the compact table) live in the package's compiled stylesheet, not in a host's component
CSS.

`panel-page` takes `width`: `wide` (the default, `max-w-7xl`), `narrow` (`max-w-4xl`) or `full`, which
sets no maximum width, for a page whose content sets its own widths, such as one holding an
`EditorLayout`. `full` keeps `mx-auto w-full`, the vertical padding, and the horizontal padding
unless `flush="true"`. Any other value renders as `wide`.

A file a record carries is `<c-panel-file-card>` (`name`, `file_format`, `size`, `href`, `note`).
Its `preview_url` opens the file in the shared dialog, and its `download` puts the `download`
attribute on the Download link: set it only when the view at `href` never redirects, or the browser
saves the page it lands on. The file itself is shown with `<c-panel-file-preview>` (`url`, `name`,
`kind` of `image` or `pdf`), and a slow region of a dialog or page is `<c-panel-lazy-region>`
(`url`, `link_url`, `link_label`); `panel-framework:dialogs-and-quick-view` has what their views
must answer.

`<c-panel-entry-disclosure label="..." :entry_label="entry.label">` holds extra content inside an
entry of an entry stream (`panel-framework:tables-and-filters`). It is a `<details>`, so it works
without JavaScript, and the stream keeps it open through swaps. Use at most one per entry.

Every anchor in a panel page is a control. The base layer underlines every `<a>`, and that
underline means "a link inside prose", which these templates never hold. A control takes the
component for its job:

- A person: `<c-panel-person-link>` (avatar and name), the one way a person is linked from a row,
  a card, an attention list or a dialog. `<c-panel-avatar-chip>`, `<c-panel-person-link>` and
  `<c-panel-attention-row>` (with `user_id`) take `picture_url`, a plain URL the caller resolves
  and passes bound (`:picture_url="user.profile_picture_url"`; a quoted `{{ }}` turns `None` into
  the text "None"). Empty shows the initials, which stay under the picture as the fallback when
  the image fails to load. An avatar is drawn once per person per row group: a nested row naming
  the same person as the row it expands keeps the name and drops the avatar with
  `<c-panel-avatar-chip avatar_hidden=True>`. The avatar shows by default. The name and second line truncate by default; a row with the room
  for a long name (a record's overview at phone width) shows it whole with
  `<c-panel-avatar-chip name_wrap=True>`, which `<c-panel-person-link name_wrap=True>` passes on.
- A way back: `<c-panel-back-link>`.
- A text action ("Edit", "Change", "Clear all"): `<c-panel-button variant="link">`.
- A clickable row, a sort header or a filter choice: the row-link style (`no-underline
  text-on-surface`, or `text-muted` for a secondary one).

An anchor whose class list names neither `no-underline` nor `btn` has been forgotten.
`panel_framework.testing.template_rules.anchors_without_classes` and `hand_styled_control_links`
enforce this; the Alpine and button rules are in `panel-framework:actions-and-bulk-actions`.

## Optional fields

`<c-panel-form-field>` and the bulk picker add "(optional)" to the label of a field that can stay
blank, going by `required`, so a label's own text leaves it out.

- A form names in `no_optional_marker: tuple[str, ...]`, on its class or set in `__init__`, each
  field that is `required=False` yet refused blank in some case, such as one `clean` requires.
- A field whose widget sets `use_fieldset` (radios, a checkbox group) is a `<fieldset>` with a
  `<legend>`, `data-field-group` and `aria-describedby`.
- An override of `cotton/panel-form-field.html` keeps `{% marked_label_tag field %}`, and for a
  group `{% marked_legend_tag field %}` and those attributes, and one of
  `partials/bulk_picker.html` keeps `{% marked_label field %}`. Python that words a label itself
  calls `panel_framework.forms.marked_label(bound_field)`.

## Form controls

Choose the control by what the user picks or types. The widgets are in `panel_framework.widgets`,
and the fields in `panel_framework.forms`.

- A number within a range: `SliderInput`.
- A colour from a named set, or with `allow_custom` any colour: `SwatchField`.
- One of nine places in a 3x3 grid: `PositionPicker`.
- One of a few choices, all on show: `SegmentedControl`.
- Text with a length to aim for, which still saves when over it: `CountedTextInput` or
  `CountedTextarea`. For a hard stop, set `max_length`.
- Rows of a short queryset, told apart by picture: `TileChoiceField` or `TileMultipleChoiceField`.
  Fixed choices that are not rows take `TilePicker` or `TileMultiplePicker`. A long queryset takes
  `SearchChoiceField`.

Before using one, read "Sliders, swatches, grid positions, segments and counted text" or "Picking
by picture (tile picker)" in the framework's `docs/reference.md` (`panel-framework:panel-framework`
says where to read it). A form that skips those rules can render and still misbehave.

## Callouts by place

The place a message sits in picks its callout:

| | Text | Form | Panel or card body | Page |
| --- | --- | --- | --- | --- |
| Component | `panel-callout-text` | `panel-callout-form` | `panel-callout` | `panel-callout-page` |
| Place | table cell or row, row detail, list row, definition row, under a field, card footer, beside a button | top of a form or dialog body, above the fields | inside a panel, card, quick view or sheet; above a table's rows | on the canvas, under the title and tabs |
| Look | toned text; a 16px icon level with the first line, which `icon="false"` drops where the row already shows one; no icon under a field | toned text, no icon, no box | same as form | white card with a toned edge, no icon |
| Title | never | none by default | optional; toned, with the text below it in the normal colour | same as panel or card body |
| Tones | error, warning, info; success only in a card footer or beside a button | all | all | all |
| Action | a link inside the sentence | none: the footer holds the buttons | one small button under the text | one small button, at the right from `md`, under the text below it |
| Length | one short sentence, two at most | one or two sentences | one or two sentences | one or two sentences |

For every kind:

- `error` means something failed or is broken, `warning` that something needs attention, `info` is
  neutral, and `success` is the result of what the user just did.
- The words say what is wrong or done, because colour alone never carries it. An icon, where there
  is one, is the tone's.
- Bold lead text is the `title`, never a `<strong>` in the slot.
- Several items are a lead line and a list. The text kind takes no list. A merged shell notice is a
  heading with its items as a list under it (`panel-framework:host-contract`).
- One message per region, and the most severe wins. A region is one form or dialog body, one panel
  or card body, one row or one field. Under the page title, each problem is its own region.
- The place owns the spacing: pass no `class`, `style` or margin, and wrap a callout that needs
  space around it.
- Instructions and steps are body text, not a callout.

`panel_framework/CUSTOMISING.md`, "Callouts by place", has what a host's override of each kind
keeps.

## Navigation feedback

A link or form of yours with `hx-get` whose `hx-target` is a loading area (`#main-content`, or a
tab, table or entry stream region) shows the framework's pending and loading states with no extra
markup. Target the area itself, not an element inside it. A link or button that opens the shared
dialog (`hx-target="#app-modal-body"`) shows the same pending state until its request ends.

Give a navigation link no `hx-indicator`, because those states already show the wait. Give it no
`hx-sync` either, because the framework already drops repeat clicks and lets the last click win,
while htmx applies `hx-sync` first and can drop the newer click, or abort the older navigation
before the user has answered an unsaved-changes prompt.

- Restyle the states through `data-navigation-pending` (the clicked link or button; its value,
  `inside`, `inside-small`, `icon` or `outside`, says where the spinner sits), `data-navigation-loading`
  (the loading area, once a request is slow) and `data-navigation-keep` (what stays usable and
  undimmed in that area).
- An override of `partials/navigation_feedback.html` keeps each `<template>`'s
  `data-navigation-template` name and single root, the `data-navigation-*` attribute on that root
  and the page callouts' `role=""`. An override of a template that carries `data-navigation-keep`
  or a loading area's attribute keeps it.

`panel_framework/CUSTOMISING.md`, "Navigation feedback", has how to write the restyling rules and
the rest of what an override keeps.

## Padding, gaps and phones

- Every control has padding on all four sides. The base `<select>` rule draws its chevron inside
  the end padding, clear of the edge.
- A menu opens over the page, with JavaScript and without: its button stays where it was, in line
  with the buttons beside it, and nothing around it moves.
- Siblings sit apart through the container (`gap-*` or `space-*`); children carry no margins.
- Every control (a button, a toggle, a menu's button, a standalone link) has breathing room: at
  least 8px (`gap-2`) between it and whatever is above, below and beside it, text and other controls
  alike. A column that holds a control is `gap-y-2` or more. `gap-y-1` is for lines of text alone.
- A control that opens more content in place is muted small text ending in the dropdown chevron,
  which turns over while the content is open, with no outline or fill: `<c-panel-entry-disclosure>`,
  and `partials/entry_toggle.html` for "Show more".
- A list value in a details panel sits flush with its label: the bullets line up with the label's
  first letter. Override the base `ul` margin (`ml-0`) and keep wrapped lines under the text. Its
  items sit close together: override the base list spacing (`space-y-1`, `py-0` on each item). The
  exception is a list of rows that each carry a title, a muted line and a bar: `space-y-2`, at
  least 8px, with no rule or box between rows.
- On a phone a button is as tall as at desktop and its 44px hit area is invisible. Its width
  follows its label, down to the minimum for a `link` button
  (`panel-framework:actions-and-bulk-actions`).
- A standalone text link (a name alone on its line or in a row, not part of a sentence) gets an
  invisible 44px-tall hit area on a phone, the way a button does, and sits far enough from the
  control beside it (a quick view icon) that the two hit areas never overlap. A link inside a
  sentence or a comma-separated list stays inline text at its text height.
- A status badge stays on one line, so its label is a few words naming the state, short enough to
  fit a 375px phone card's value cell. The detail goes in the flag's reason beside it, never in the
  label. A reason shows only when it adds a fact the badge lacks (a number of days). Two badges
  never say the same thing: a badge that already covers a flag shows alone.
- Vertical space follows one scale, and the components own it:
  - 4px (`space-y-1`) inside one field: the items of one list value (8px, `space-y-2`, for rows
    that each carry a title, a muted line and a bar).
  - 8px (`gap-y-2`) at least between a control and its neighbours.
  - 12px (`gap-y-3`, `mt-3`) between the fields of a card or an inline
    `<c-panel-definition-list>`, and between a card's title block and its fields.
  - 16px (`py-4`) above and below a card's content, with the list's rule between cards.

  A card template takes this spacing from `<c-panel-definition-list>` and `<c-data-table-card>`,
  plus `mt-3` above its fields; it sets no `gap-y-1` or `mt-1` of its own.
- Every card value except the title reads `<column header>: <value>` through
  `<c-panel-definition-row label>`; no value floats under the title without its label. A custom
  `card_template_name` labels its values the same way the default card does.
- A card's buttons sit in its item footer (`data-item-footer`, `mt-3`), 12px under the last field.
  A card that holds both per-item buttons and whole-row buttons draws one rule above the whole-row
  buttons, spanning the card's content column. A card with only whole-row buttons draws no rule.

## The stylesheet

The compiled stylesheet is a build output of the package's CSS sources and of the Tailwind classes
its templates use. After any change to those sources or to a class in a framework template, run
`npm run panel_framework_css` in the package; a stale stylesheet fails the package's token and
template tests. A host that builds its own Tailwind stylesheet instead runs
`manage.py write_panel_framework_css` before each build (`panel-framework:host-contract`), and its
own build command is the `Tailwind build command` key in `.claude/panel-framework/config.md`.
When the key is blank, report it as missing.

The side-panel layout rules are `css/side_panel.css` in the package, which `css/shell.css`
imports. `write_panel_framework_css` writes an `@import` of `side_panel.css` after the one for
`panel_framework.css`, so a host build lays out the navigation without the shell's element styling.
A change to `side_panel.css` needs the same rebuild.

## The scope switcher

`panel_framework/partials/scope_switcher.html` draws `#scope-switcher` above the sidebar menu when
`request.panel_scope_config` is set. It reads `{% scope_switcher request as switcher %}`, a
`ScopeSwitcher` of `heading`, `noun`, `label`, `image_url`, `initials`, `options` and `create_url`.

- Each scope's tile is the image `ScopeConfig.image_url_of` returns for it (`img[data-scope-image]`,
  decorative, `alt=""`), else its initials (`[data-scope-initials]`): `ScopeConfig.initials_of`'s
  letters, else the first letters of the label's first and last words. With neither, it is the
  `unknown` icon (`[data-scope-icon]`). `ScopeOption.initials` carries the same for each option.

- With two or more options, or a `create_url`, it is a `<c-panel-dropdown-menu>` of
  `menuitemradio` buttons that `hx-get` the same path under another scope with the
  `X-Scope-Switch: true` header, plus a create item that opens the create dialog
  (`panel-framework:dialogs-and-quick-view`). Otherwise it is static text in the same shell, so a
  later-granted second scope makes the label clickable instead of adding an element.
- Option URLs come from `request.path_string`, never `request.path`.
- It rides `request.panel_extra_oob`, so a response refreshes it out of band. A host's own entries
  in that list are kept.
- An override keeps the `#scope-switcher` id and the `X-Scope-Switch` header.

## Alpine components

The framework registers its components in `panel_framework/js/alpine-components.js` and
`panel_framework/js/shell-components.js`. The CSP build of Alpine runs no inline expression, so a
handler is a method name (`x-on:click="toggle"`), and every name a template binds is declared by
its component. Components owned by another skill: `rowDetail`, `childRows`, `tableSelection`,
`filterSearch`, `entryStream` and the `bulkRuns` store are in `panel-framework:tables-and-filters`; `appModal`,
`panelToast` and `quickView` are in `panel-framework:dialogs-and-quick-view`. The rest, with the template that
mounts each:

- `panelDropdownMenu`: opens, closes and positions a dropdown menu, moves focus into it on a
  keyboard open and closes on Esc, outside click and a scroll of the page or of a box around its
  button. Mounted by `cotton/panel-dropdown-menu.html`. A box's scroll does not bubble, so an
  override keeps `x-on:scroll.window.capture="closeOnScroll"` on the menu's panel.
- `searchChoice`: the keyboard combobox of `SearchChoiceField`: Up and Down move
  `aria-activedescendant` through the options htmx swaps into the listbox, Enter or a click picks
  (pk to the hidden input, which fires `change`; label to the text box), Esc and an outside click close, and typing clears
  the pk, with the `change` for a dropped pick sent when the text box is left. Reads `data-min-term-length` from its root. Mounted by
  `panel_framework/widgets/search_choice_input.html`.
- `sliderValue`, `countedText`, `positionPicker`, `swatchPicker` and `tilePicker`: the behaviour of
  the controls in "Form controls". Each is mounted by its template in
  `panel_framework/widgets/`. Django's form renderer draws those templates and does not process
  `<c-...>` tags, so an override uses none. Under Django's default `FORM_RENDERER` it does not read
  the template `DIRS` either, so the override sits in an app listed before `panel_framework`. A
  script that sets a control's value fires a bubbling `change`, which is what a live form saves on.
- `panelTimeSince`: rewords the time since a moment every half minute while the page stays open,
  counting on from the seconds the server rendered in `data-seconds`, so the words stay true on a
  page that is not re-rendered. Mounted by `cotton/panel-time-since.html`, used as
  `<c-panel-time-since :value="moment" />` for how long something has waited. Never re-render a
  list, or put the elapsed time in a poll marker, to keep a time since current.
- `panelCopyValue`: copies the value of a read-only input with `navigator.clipboard.writeText`
  and announces "Copied" in a polite live region; when the clipboard is unavailable it selects the
  input so the user can copy by hand. Mounted by `cotton/panel-copy-value.html`, used as
  `<c-panel-copy-value value="..." label="...">` for a value the user must carry elsewhere. The
  input's name is `label` and the button is named "Copy <label>".
- `sidePanel`: owns the navigation dialog, its toggle and the mobile sheet's open state, and
  declares `running` (always false) for the shared close control. Mounted by the shell wrapper in
  `panel_framework/shell/base.html`, and by `cotton/panel-toolbar.html` when `sheet_key` is set.
  A request from inside the sheet closes it only when a tap started it, so a poll leaves it open.
  A host control there that calls `htmx.ajax` passes its `event` in the options to close the sheet.
- `refreshTimer`: polls its own `hx-get` while the browser tab is visible, every
  `data-poll-seconds`, through the global `visibilityPoller` helper in `shell-components.js`. When
  the session has ended (a 401, an `HX-Redirect` or a redirect to another path) it drops the
  response through a cancelled `htmx:beforeOnLoad`, so the tab never navigates to the login page,
  and stops polling on every trigger. `panelPoller` shares that check through
  `stopPollOnSessionEnd`.
  Mounted by the menu count in `panel_framework/partials/sidebar_nav.html`.
- `eventRefresh`: refetches its region when a domain event named in `data-refresh-events` fires on
  `<body>`, keeping the current query string; `data-url`, `data-target`, `data-select` and
  `data-swap` shape the request. Row details that were open in the target, named by
  `data-row-key`, are open again after the swap. Mounted by `panel_framework/partials/list_refresh.html` and
  `panel_framework/views/_instance_header.html`.
- `panelPoller`: polls a panel's region every `data-poll-seconds` (`Panel.poll_seconds`) through
  `visibilityPoller`, sending the marker it last saw. It swaps the region in place, reopening the row
  details named by `data-row-key`, or fills the `#<region>-poll-prompt` slot with a button that loads
  the first page, and writes `poll_prompt_label` into the panel's `role="status"` element. While
  `<audio>` or `<video>` plays in the region it sends no poll and swaps in no poll's answer. It stops
  on a 401, an `HX-Redirect` or a redirect to another path, dropping that response through a cancelled
  `htmx:beforeOnLoad` so the tab never navigates to the login page. Mounted on the `<section>` by
  `panel_framework/panels/_panel_base.html`.
- `refocusAfterRequest`: after an htmx request, focuses the element whose id `data-refocus-id`
  names, so a submit button disabled for its request does not drop focus to `<body>`. Mounted by
  `panel_framework/partials/inline_record_form.html`.
- `liveForm`: drives a live `FormPanel`: debounces typing, fires the `liveSave` event that is the
  form's only `hx-trigger`, tracks the save state for the card footer's status line, and guards
  navigation while a save is pending or failed. Mounted on the panel's `<section>` by
  `panel_framework/panels/form_panel.html` when `live` is true, through the `panel_attrs` block of
  `_panel_base.html`. A template of your own writes no `hx-post`, `hx-trigger` or debounce for it.
- `filePreview`: gives a PDF frame its address only when `navigator.pdfViewerEnabled` is true, and
  swaps in the cannot-show callout for a browser without a viewer or an image that fails to load.
  Mounted by `cotton/panel-file-preview.html`.
- `lazyRegion`: keeps the region `aria-busy` until its own request swaps in, and shows a callout
  when that request fails. Mounted by `cotton/panel-lazy-region.html`.
- `tabStrip`: scrolls the tab strip on a narrow screen so the active, clicked or keyboard-focused
  tab is in view, clear of the edge fades. Mounted by `panel_framework/panels/_tab_nav.html`.
- `panelSortable`: the one drag engine, for any list whose items move by a handle; never write a
  second or add a drag library. It saves nothing: a drop that moves an item dispatches a bubbling
  `sortableMove` event, and whoever listens saves the move and calls `event.detail.revert()` if the
  save fails. The comment above it has the `data-*` attributes and the event's detail. Mounted by
  `cotton/data-table.html` and `panel_framework/panels/_editable_list_base.html`.
- `tableReorder`: the listener for `sortableMove` in a table or an editable list. It posts the move
  to the `ReorderRowAction` and handles that request's failures itself. It works in any
  `[data-table-region]` or `[data-reorder-region]` element that holds a `[data-request-error]` and
  carries an id. Mounted by `cotton/data-table.html` and
  `panel_framework/panels/_editable_list_base.html`; `panel_framework/CUSTOMISING.md`,
  "Overriding a reorderable table or list", has the hooks an override keeps.

A new component is registered in one of those two files, and a template that names an
unregistered `x-data` stays inert.
