## Visual checklist

What a review checks in a screenshot of a panel-framework page, at every viewport.

- A link that acts as a control (a name, a back link, a row, "Edit", a choice in a filter menu)
  has the look of that control, with the prose underline absent.
- Row, card, toolbar and pager buttons are the small size at every width, with no taller look on a
  phone; a dialog footer's buttons are full size from `md` up and small below it. Each button's
  variant matches its place (outline in rows, cards, toolbar and pager, a Remove or Delete trigger
  included, never red; text-only in the selection bar). Buttons that sit together have a gap between them.
- The selection bar is one row, as tall as the toolbar it replaced, from `md` up; at 768 it shows
  the count, "Select all N", More and Clear, with no promoted action buttons.
- A panel's Add, Create, Register and Import buttons sit in the panel header, to the right of the
  heading (below it on a narrow card), never in the footer under the list.
- A list row's or card's Edit, Remove and other entry buttons sit in a footer under the entry's
  title and detail: every entry's buttons start at the title's left edge, the same distance under
  its text, side by side, each as wide as its label.
- Every control has padding on all sides and a select's chevron sits clear of its edge; at the
  phone viewport a button is as wide as its label.
- At the phone viewport a standalone text link (a name in a row) has a 44px-tall tap area that
  does not overlap its neighbouring icon's; a link inside a sentence or a comma list is exempt.
  Every status badge sits on one line inside its card, no edge past the card's border.
- In a card, the fields have clear space between them, more than between the items of one value,
  and the title block stands apart from the fields.
- A dialog's Cancel sits at the left and its actions at the right (a stepping dialog has Previous
  at the left and Next at the right, and no Close); two buttons in one row never share a bare verb.
- A panel that lists things to act on has those actions on the panel, and each row links to its own
  page.
- The table footer states the entry count at the left, in line with the pager, on a single-page
  table and a paged static table too; hovering an empty table's message tints nothing.
- A list of records in a panel has the same fields in the same places on every row, never
  dash-joined sentences; a row of figures lines its labels up in columns at every width; a person
  in a list row has a small name and a small avatar centred on the name's first line; a person's
  badges sit on a line under the name and email, their left edge on the name's left edge; an
  expanded row that names the parent row's person again shows the name with no second avatar.
- A bulk confirm that runs in the request shows its Cancel and close control disabled and the
  "This is running and can't be stopped" line until it ends; Esc does nothing meanwhile.
- An error or a warning is a toned callout box with its icon, in a dialog, a panel, a sheet and
  the quick view, never a bare red or muted line; a field's own error, one line under its field,
  is the exception. A dialog whose request fails (a 5xx, a network error, a timeout) shows an
  error callout in its body and unlocks; a failure is never silent.
- A disclosure, filter chip or menu button shows the icon chevron, never the browser's triangle,
  and the chevron turns up while open; a group opened inside a popover draws no second box.
- A confirmation shows as a modal over the page it came from, JavaScript on or off; body text in a
  dialog is one size.
- A bulk picker dialog with nothing chosen shows no prompt and an enabled confirm; submitted
  empty, it shows the field's error under the picker. A confirm with nothing to change is disabled
  under a warning callout, and its footer holds Cancel and the confirm on one line.
- Fields in a panel form sit one under another in a narrow column; none shares a row or runs the
  panel's width.
- A quick view eye sits right after its record's name, level with the name's first line at every
  width, never at the row's far end.
- A list that has more records than fit shows a pager, never a bare "Showing N of M".
- No badge is followed by a sentence saying the same thing, and no two badges on one row say the
  same thing.
- A long filter list has a search field above its options.
- On cards, "Select all on this page" sits above a rule, clear of the first card. On a card with
  per-item buttons, one rule the width of the card's content separates them from the whole-row
  buttons below.
- An empty state has even padding on all sides and is no taller than a few rows of the list it
  stands in for.
- A bulk result shows counts ("N records changed", "N records already up to date") and names only
  failed rows.
- The selection bar sits above the table, in the toolbar's place, at every viewport, and stays in
  view while the page scrolls. On a phone its actions are one per line on one left edge, with no
  "More".
- The table toolbar is one row at tablet and desktop widths; the search field is the part that
  shrinks.
- A sheet on a phone has rounded top corners and a header with a close control. A quick view
  leaves the page behind it undimmed and tappable, a modal dims it. A quick view has one link to
  the record's full page, the header's "Open full page" icon, and none in its body.
- A dialog, sheet, table or selection bar (More menu included) stays inside the viewport at every
  width, title and every button included. A table with action columns is cards at 768 and beside
  an open quick view, with no button cut off or behind a sideways scroll. In a table that scrolls
  sideways in its own region, every person's name is readable and no badge wraps; at the phone
  viewport no column is cut off, and no row-header column is pinned.
- A page header states each fact once and shows a state badge only for a state that differs from
  the default; a list page starts at its heading and toolbar, with help in a dialog or the docs
  rather than a paragraph above the list.
- A list value in a details panel has its bullets in line with the start of its label, and its
  items sit close together, with less gap than between two rows.
- A control sits beside the thing it changes; a Settings panel holds only actions that have no
  home beside the thing they change.
- Each panel does one job: no panel holds a second heading for a different job, and no panel
  header has a rule under it.
- Every dialog has a header, a body and a footer, with the header and footer rules running the
  full width of the dialog, edge to edge, and the footer buttons lined up with the body text and
  the close control. The body's padding is the same left and right, and only the body scrolls.
- A heading, notice or error summary that takes focus so a screen reader announces it shows no
  focus box; a button, link or field does.
- A field error in an inline panel form is one line under its field, without the field's label.
- A panel that holds a form shows its Save (or other submit) in the card footer, right-aligned
  under the footer rule, never on the field row or under the fields.
- At phone and tablet widths the navigation toggle sits at the left of the page heading, on the
  heading's line; it never has a row of its own above the heading.
- Nothing sits on the grey canvas except bordered boxes: no loose text, notice, date line, button,
  stepper or empty state between or beside the cards. A notice is inside the card it is about, and
  the date a card's figures are from is the muted line under the card's title.
- Every page of a panel-built area shows the header band, the grey canvas and bordered cards; no
  page shows its content bare on white in the content column.
- A list of records the person acts on has each row's actions on that row's line, with no radio
  column.
- Options in a dialog (radio choices, search results) are separated by space, with no box around
  each option and no line between them; an empty result list draws nothing.
- A table row's per-item buttons sit on their item's line in their own column, and the
  whole-row buttons sit in the last column.
- On a card, each item's buttons sit under that item; no card lists every item's buttons together
  under one label.
- Content embedded in a panel shows no second header or rule, starts on the panel's left padding,
  and a bottom bar keeps the card's rounded corners.
- A row the viewer cannot act on shows its fields and an empty buttons column, with no
  explanatory note or link in its place; where the page deliberately keeps a withheld action, it is a disabled
  button with a short label ("Needs permission") and no text beside it. Clicking it does nothing.
- No cell or card footer that holds a button also holds a sentence; no text wraps beside a button.
- Every card value but the title has its column header before it ("Type: Form"), and the card's
  buttons sit 12px under the last field.
- A sentence standing in for withheld panel content is plain body text, with no callout box or
  icon.
