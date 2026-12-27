---
name: dialogs-and-quick-view
description: "How django-panel-framework dialogs, sheets and the quick view look and behave: the three dialog parts and shapes, the footer, confirm tone and verbs, notices, the shared chrome, the quick view (QuickView, #quick-view), the modal host (#app-modal, appModal), the wide sizes, the 422 re-render and focus. Use when adding or changing a dialog, a confirm, a sheet or a quick view, when a dialog's footer, focus or close behaviour is wrong, and when capturing feedback on how one looks."
allowed-tools: Read, Grep, Glob, Skill
---

# Dialogs, sheets and the quick view

A dialog is what an action opens; the actions themselves are in
`panel-framework:actions-and-bulk-actions`. Two shared elements hold every fragment the framework
loads. `#app-modal` is the modal: it dims and blocks the page, and its behaviour is the `appModal`
Alpine component. `#quick-view` is the drawer a table row opens: the page behind it stays usable,
and its behaviour is the `quickView` component. A host's shell includes both
(`panel-framework:host-contract`).

## Dialog structure

- Every dialog is three sibling components and nothing else at the top level: `<c-modal-header>`,
  `<c-modal-body>`, `<c-modal-footer>`. The body owns the padding and the gap between its blocks;
  the footer is never inside the body or another padded element.
- A dialog takes one of three shapes. `panel_framework/modal/confirm.html` is one `<form>` holding
  the body, the reason field when `reason_form` is set, and a footer with one confirm button; a
  subclass keeps only its title, body and hidden fields, plus the `message` block when it changes
  which message shows ("Notices"). `panel_framework/modal/message.html`
  states something and ends in a Close the footer focuses (refusals, "unavailable", empty
  messages). `panel_framework/modal/form.html` is a multi-field form that renders `hidden_fields`.
  A multi-step dialog keeps its own template but still uses `<c-modal-body>`,
  `partials/error_summary.html` and `<c-panel-callout-form>`.
- The discard prompt (`panel_framework/partials/discard_prompt.html`) puts its body in
  `<c-modal-body>` and ends in the same footer.
- Every dialog, confirm or form, is a modal in `#app-modal`, never a page of its own. Without
  JavaScript the trigger (`<c-modal-trigger>`) is a plain `<a href>` to the dialog URL carrying the
  page it was on as `next`; following it renders that page, filters, sort and page kept, with the
  same chrome open over it. Close and Cancel are links back to `next`, and the form posts it back
  as a hidden `next` field. A dialog template gets that URL from
  `{% load return_url_tags %}{% panel_return_url as return_url %}`; it is empty on an htmx render.
  `next` is client-supplied: `validated_return_url` accepts only a same-site path under the page,
  else the page itself.
- A dialog the server renders open takes focus itself, with exactly one `autofocus`: the error
  summary when it has errors, else the first field of a form, else Cancel or Close. While it is
  open `<main id="interface-main">` and the navigation dialog are `inert`; a host's own `<main>`
  and hand-written navigation add `inert` when `main.server_modal_html` is set.
  With JavaScript on, closing the dialog lifts `inert` from `#interface-main` and
  `[data-shell-navigation]`, so a host's own elements need that id and attribute.

`panel_framework.testing.template_rules.dialogs_missing_a_part`,
`dialogs_with_a_footer_inside_the_body`, `dialogs_padding_their_own_body` and
`dialogs_using_a_button_group` enforce the structure.

## The footer

- `<c-modal-footer>` renders its own Cancel at the left (`cancel`, `cancel_href`, `cancel_click`,
  `focus_cancel`), the actions in the default slot at the right, the primary last; three or more
  group at the right. Actions too long to share the row wrap among themselves, and Cancel stays at
  the bottom left, level with the primary. No template writes a Cancel button or a `cancel` slot.
  `<c-button-group>` is for buttons outside a dialog.
- `<c-modal-footer stepping="true">` is the exception, for a dialog that steps through a list:
  Previous at the left (`previous` slot), Next at the right (`next` slot), no Cancel, no Close; the
  header X, Esc and the backdrop close it.
- A footer's Cancel or Close calls `cancel()`: it drops the input and never asks to discard. Only
  the header close control and Esc call `requestClose()`, which goes through the dirty-form guard.
- A dialog's loading text ends in the ellipsis character "…", and its `hx-disabled-elt` is
  `find button[type='submit']`. `loading_texts_ending_in_three_dots` and
  `dialogs_disabling_more_than_their_submit_buttons` enforce both.
- A button's size and variant in the footer are in `panel-framework:actions-and-bulk-actions`.

`dialog_footer_problems` enforces the footer's shape.

## Confirm tone and verbs

Hard deletes and costly actions confirm. A reversible change to one record gets no confirm: it
happens on click and offers Undo (`panel-framework:actions-and-bulk-actions`, "Success messages and
Undo").

Tone follows the effect. A confirm that deletes a row (Delete, Remove), or makes a change that
cannot be undone, is `error`; one for a reversible change that still confirms (a costly one, or a
bulk Deactivate, which has no Undo) is `primary`. It is the action's `confirm_variant`, and
`DeleteAction` sets `error`.

The verbs on a confirm and its trigger come from the skill named by the `Vocabulary skill` key in
`.claude/panel-framework/config.md`. When the key is blank, report it as missing and apply only the
rule that no two buttons in a row share a bare verb.

## Notices

- A message is one of the four callouts, picked by its place
  (`panel-framework:components-and-templates`, "Callouts by place"): in a dialog body
  `<c-panel-callout-form>`, in a sheet or the quick view `<c-panel-callout>`. No template or script
  draws one as coloured text or a hand-built box, or writes its own `role="alert"`.
- A script writes the text of one message, the failed request's, in `partials/request_error.html`:
  the one `[data-request-error]` holder, whose text the script sets without building markup. A
  field's own error is `partials/field_error.html`, a text callout under the field.
  `hand_drawn_alerts` and `request_error_holders` enforce both.
- A failed navigation also shows a callout. The script clones it, text already written, from
  `partials/navigation_feedback.html`.
- A dialog shows one form callout at a time, first in its body, above any picker or fields. The
  most severe wins, in this order: request error, refusal, a delete's blocked reason, error
  summary, disabled reason, a bulk confirm's `notice`, success (`status_message`), a form dialog's
  notice (`FormPanelAction.get_notice`). Errors under fields stay alongside it.
- The server chooses among all but the request error. When a request fails, the script hides the
  other form callouts in the dialog body, a host's included, and shows them again before the next
  request. A host's callout in a dialog's `body` block or `after_fields_template` is otherwise the
  host's to keep to one.
- A `message` block of your own in `confirm.html` keeps the ids `confirm-error` and
  `confirm-disabled-reason`, which the disabled confirm button names.
- The one callout on the canvas is `<c-panel-callout-page>`: the shell draws it for each shell
  notice (`panel-framework:host-contract`), and a host's page template may draw it for a notice
  about that page. Every other callout sits inside a card, a dialog body, a sheet or the quick
  view. Nothing sits above the page title.
- A callout says something that is still true (a connection is down). A toast says what just
  happened (saved, sent). A notice about one record goes in that record's row or card, and a shell
  notice is not repeated on the page that already shows it there.
- A toast's level decides whether it stays, so pick the level by whether it may be missed. A
  success or info toast goes away by itself, staying longer when it offers Undo (`panelToast` in
  `alpine-components.js` holds the timing), and a later response's replaces it; toasts of one
  response show together. A warning or error stays until it is closed, except the one for a
  post-on-click or Undo request that failed to save, which the next successful post removes. A
  message a full page draws follows the same rule.
- Toasts sit outside `<dialog>`, so behind an open modal: there the timer waits and F8, the key
  that reaches a toast, does nothing until the dialog closes.
- A sentence that stands in for panel content the viewer may not see ("Question detail is hidden:
  …") is a plain `<p>` in the panel body, not a callout.
- A dialog waiting on a required field (a bulk confirm's picker) shows no prompt and keeps its
  confirm enabled. Submitting without a value returns the dialog with the field's own error under
  the field, as any form does. A picker value that fails validation is kept: the refresh returns
  422 with the typed value and its error, and a confirm answers with that real error. Only a
  picker whose fields are all empty renders unbound.
- What the user types into a picker is never discarded, and the preview ends up worded from it.
  The confirm form (`form[data-bulk-confirm]`) posts the picker's live fields
  (`hx-include="#bulk-picker"`, `novalidate`); only the JavaScript-off render (`page_url` set)
  carries hidden copies of them. A refresh (`form[data-bulk-picker]`) still swaps the whole body,
  but `appModal` puts back each field the user changed after the refresh left, keeps the caret,
  leaves focus in the field the user is in (on a 422 too), and then sends one more refresh so the
  title and preview catch up; it stops once a refresh lands with nothing changed. A refresh that
  answers after the dialog closed, while a confirm is under way or after the picker was replaced
  is dropped, never aborted: an htmx abort logs a console error.
- A confirm that would change nothing is disabled, and its reason is a
  `<c-panel-callout-form tone="warning">` in the body. The disabled button names the message that
  is showing with `aria-describedby`: that reason, or the refusal or error that replaced it. A
  disabled confirm's reason is never in the footer.

## Body content

- Body text in a dialog is one size, the base size; only the title in `<c-modal-header>` and the
  callouts, which set their own, differ. Lists and consequences in the body take no `text-sm`.
- A bulk confirm reads its skip lines, then its consequences, as one bulleted list. A lone
  consequence with no skip lines stays a paragraph.
- A list of options in a dialog (radio choices, search results) is separated by space. An option
  draws no border of its own and options have no dividers between them; the group's own container
  is the one box.
- A field's hint sits directly under the field as its help text, and a search's empty message
  takes the results' place below it. An empty result list renders nothing.
- Only a dialog's body scrolls. The header and footer stay put and span the dialog's full width, so
  their rules reach both edges, and the body has the same padding left and right.
- The body shows that it scrolls: its scrollbar track is always visible, and a fade sits at the
  body's bottom edge while content lies below the fold, gone once the end is reached. `appModal`
  measures the track and keeps the fade's state current.
- The modal host and the side panel clip horizontal overflow and the title wraps, so a dialog stays
  inside the viewport at every width, 375px included, title and every button included.

## File previews and lazy bodies

- A file card's `preview_url` is a dialog URL: its view returns a dialog fragment with a wide body
  holding `<c-panel-file-preview>`. Put a Download control in the footer, because the preview draws
  none and its cannot-show callout tells the user to download.
- The view that serves the file answers `Content-Disposition: inline`. For a PDF it also allows
  same-origin framing (Django's default `X-Frame-Options: DENY` blocks it). A failed PDF request
  shows its response inside the frame, with no callout.
- A body that is slow to build goes in `<c-panel-lazy-region>`, so the dialog opens at once. Its
  fragment view answers 200 with a failure of its own written into it; an error status shows only
  the region's generic "could not be loaded" callout. `link_url` is where a browser without
  JavaScript goes.
- Around a PDF preview the dialog makes every wrapper between the body and the preview
  `display: contents`, so that the frame alone shrinks. Padding, borders and layout classes on
  those wrappers have no effect.

## Sheets and shared chrome

Every sheet and dialog shares one chrome: on a phone it rises from the bottom with rounded top
corners (`bottom-sheet` / `bottom-sheet-bare`) and opens with a header holding the title and a
close control (`aria-label="Close"`, `<c-panel-close-button>`), as `#quick-view`,
`<c-modal-header>` and the filter sheet have. A host's own navigation sheet is the host's: it is
shell navigation, not a framework sheet.

## The wide sizes

`#app-modal` has one wide size, for previews of content that needs reading width (tables, code,
images); no other dialog widens. A fragment opts in by putting `data-modal-size="wide"` on its
root. It changes the width (about `min(92vw, 64rem)` from 640px up) and the max-height (95dvh);
the height, the scrolling and the sticky header stay the shared rule's.
`data-modal-size="full"` is for a document with a second column beside it, such as comments on it. It
fills the screen but for a 1rem margin from 640px up, at any content length, so stepping from a long
document to a short one keeps the dialog still. On a phone it is the wide size's sheet.
`dialogs_declaring_the_wide_size` lists the dialogs that declare it.

## The modal host: `appModal`

`partials/modal_host.html` is the one `<dialog id="app-modal">`. Every action's fragment loads into
`#app-modal-body`; a fragment supplies its own title through `<c-modal-header>`.

- Opening. A request whose target is the body clears the previous fragment and records its
  trigger. When the fragment lands, `appModal` calls `showModal()` if the dialog is closed, so
  native autofocus picks the first focus. A `closeModal` event on `<body>` closes it. A success
  swaps nothing, so that event is how it is seen. It answers 204, which becomes a 200 with
  `HX-Reswap: none` when there is a queued message to carry as a toast; `attach_queued_toasts` in
  `panel_framework/toasts.py` has the exceptions.
- Closing returns focus to the recorded trigger. An item of a closed dropdown menu cannot take it,
  so the menu's button does. A host's own dropdown gets this when it has `role="menu"` and an
  `aria-haspopup="menu"` button. When the table or header holding the trigger is refreshed, while the
  dialog is open or by the save that closes it, focus goes to what replaced the trigger: for a link,
  the link with its address, ignoring the return URL (`next`): the same row's new link, or the same
  action's trigger elsewhere, as when the first row removes the button under an empty message; for
  an item of a row menu or a header's More menu, the new menu button of that row or header, even when
  the item is no longer offered. When nothing replaced it (the row or its menu is gone), a save's
  refresh focuses the table's anchor, else a heading of the refreshed region. Otherwise focus goes to
  `#main-content`. The dialog also closes before htmx saves history, so Back never reopens it.
- Dirty-form guard. After each fragment lands, the form's values are the baseline, so a field
  edited and changed back reads clean. Every form in the fragment counts, and a region of the
  fragment that a swap replaces takes a fresh baseline with its forms. A dirty form held by Esc or `requestClose()` shows the
  discard prompt in the fragment's place; "Keep editing" brings the form back with everything
  typed into it, and Discard closes. A save that answers while the prompt is up closes the dialog
  (or the drawer, running what its prompt held) when it succeeds and no other form holds typed text;
  a 422 brings the form back. A backdrop click closes only a fragment with no form.
- `running` is true while a confirm that runs in the request (a bulk action on
  `BULK_BACKGROUND_THRESHOLD` rows or fewer, whose form carries `data-runs-in-request`) is under
  way: from the request's start until `htmx:afterRequest` (any outcome) or the dialog's `close`.
  While it is true, the footer Cancel and the header close control are disabled, Esc does nothing,
  and a `role="status"` line in the body, `bulk-run-status`, reads "This is running and can't be
  stopped. Wait for it to finish." Cancel and the close control name it with `cancel_describedby`
  and `describedby`. Every host of those components declares `running` (the CSP Alpine build
  throws on an undeclared name), false when it has no in-request run. The picker's refresh
  requests never set it.
- `#app-modal-status` is a polite live region inside the dialog, outside the body, where a result
  that replaces the body is announced. A host that shadows the modal host keeps it.

### The 422 re-render and focus

A validation error returns HTTP 422 with the form re-rendered, and htmx swaps it into the body. A
dialog never closes on 422. `appModal` takes a fresh dirty baseline for every fragment that lands
(first open, "Add and add another", a 422), then focuses the fragment's `[data-error-summary]`, or
else its first `[aria-invalid="true"]` field, once the swap has settled; a message dialog has
neither, so its Close (the `[autofocus]` element) takes focus. A refresh, by a bulk picker or a
`refresh_on_change` field, keeps focus on the control the user is on, a button included, or moves it
to the nearest control the new body still has (a field rendered as a hidden input counts as gone).
Every other re-render focuses the fragment's `[autofocus]` element. A confirm or message dialog's Cancel carries `autofocus`
(`focus_cancel`); a form dialog's first field does, and its Cancel does not. `appModal` owns initial
focus: it applies it once as the fragment lands and then removes the fragment's `autofocus`
attributes, so htmx's `[autofocus]` focus at settle finds nothing and never takes focus back from a
control the user has already moved to.

## The create-scope dialog

`scope_create_view(request, *, config, scope_config, url_name)` serves a `modal/form.html` dialog
titled `Create <noun>`. The scope switcher's last item and the create-only landing's button open it
into `#app-modal-body`. A host mounts it at the URL `ScopeConfig.create_url_name` names, with
`create_form_class`, `may_create` and `create_url_name` set together (`ImproperlyConfigured`
otherwise).

- GET and POST both check `may_create`; a hidden menu item is not authorisation. A failed check is
  `PermissionDenied`.
- A valid form saves, remembers the new scope and navigates into its first visible section. A
  user who had no scope gets a 204 with `HX-Redirect`, because the page has no switcher to swap.
  Invalid input re-renders the form with 422 like any other dialog.
- The framework never grants access. The form's `save` must leave the new scope in
  `accessible_to` for its creator, or the view rolls the save back and raises
  `ImproperlyConfigured`. `ScopeConfig.create_form_kwargs(request)` is how the form learns its
  creator: its dict is passed to the form as keyword arguments on GET and POST.

## The quick view

`quick_view.py` holds `QuickView`, the feed for the drawer opened from one row of a
`ListViewConfig` table. A `ListViewConfig` names it in `quick_view` (`None` means rows have none,
and the quick-view route answers 404). It is bound fresh per request with `request` and
`instance`, and the framework has already authorised the instance.

- `template_name` is the template the drawer renders. It holds the body only.
- `get_title()` is the heading (`str(instance)` by default), `get_subtitle()` one muted line under
  it (empty means none), `get_context_data()` the template's context.
- `refresh_events` names domain events. When one names the shown instance in
  `event.detail.ids`, an open drawer refetches itself, and a closed or dirty one is marked stale
  so the next open refetches.

`StubQuickView` in `tests/stub_panels.py` is the worked example. A non-htmx request to the quick
view URL redirects to the instance's full page.

A row opens it through `partials/quick_view_button.html` (`href`, `url`, `label`), which wraps
`<c-quick-view-trigger>`. A plain click opens the drawer; a click with a modifier key, a middle
click and "open in new tab" reach the full page. Placement of the trigger on a row is in
`panel-framework:actions-and-bulk-actions`.

- `#quick-view` opens with `show()` at every width, never `showModal()`: no scrim, no inert page,
  the list behind it stays tappable. It is a bottom sheet below 768px, a side drawer over the page
  from 768px, and a drawer docked beside the page from 1280px.
- The header's "Open full page" icon (`#quick-view-open`, its href taken from the trigger) is the
  quick view's one link to the record's full page. A `QuickView` template's body carries no link
  of its own to that page. A trigger without `href` has no full page, and the link is hidden.
- The drawer owns its heading, subtitle, Open link and close control. The heading takes its text
  only from the loaded frame, so it never shows the previous record's name while a load is under
  way.

### `quickView`

- Opening. A trigger's request is intercepted before it is sent: the drawer opens, takes focus on
  the heading, shows a skeleton and marks the body `aria-busy`. A second click on the shown row
  closes the drawer; a click on another row loads that one. When the frame lands, the heading and
  subtitle are set, the live region `#quick-view-status` announces "Showing <title>", and each
  trigger's `aria-expanded` follows what is shown.
- A failed load replaces the body with an error callout and a Retry button, and the next open
  refetches.
- Dismissing (Esc, the close control, a second click on the shown row) goes through the same
  discard prompt as `appModal` when the body holds an edited, unsent field. Hidden inputs do not
  count. Esc steps aside when a modal dialog is open or another layer has already used the key.
- `running` is declared and always false: the shared footer and close control bind it, and the CSP
  Alpine build throws on a name no scope declares.
- The body is `data-htmx-owns-errors`: a failed request in it shows the retry callout, not a page
  reload.
- The drawer closes before htmx saves history, so Back never reopens it.
