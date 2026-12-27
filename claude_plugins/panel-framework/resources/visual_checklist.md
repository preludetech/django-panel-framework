## Visual checklist

What a review checks in a screenshot of a panel-framework page, at every viewport. The framework's
components already fix button sizes, dialog layout, the selection bar, table footers and pagers,
filter search, sheets, the quick view's frame and the canvas of its own views, and
`panel_framework.testing.template_rules` lints hand-styled links, chevrons and forms, and misplaced,
stacked or caller-styled callouts. This list is what the host's own templates, content and
configuration decide.

- A panel's Add, Create, Register and Import buttons sit in the panel header, never in the footer
  under the list. An empty list's button under its message is the exception.
- A panel that lists things to act on has those actions on the panel, and each row links to its
  own page.
- A row shows at most two buttons beside its menu, in an actions cell the host writes too. In a
  menu, a destructive item is last, in red text, below a divider when other items sit above it.
- A header shows at most one filled button, and a panel at most one outside a dialog.
- In an action column or a card the host writes, every button is outline, never red. A table row,
  as a line or a card, has no Remove, Delete, Disconnect or Revoke button: that action is in its
  menu. Per-item buttons sit on their item's line in their own column, the whole-row buttons in
  the last column, and buttons that sit together have a gap. A card shows each item's buttons
  under that item, never every item's buttons together under one label, with one rule the width
  of the card's content above the whole-row buttons.
- Every control has at least 8px of clear space above, below and beside it. No button, toggle or
  link touches the text or the control next to it.
- A 3-dot or "More" menu, opened, holds two items or more.
- A control that opens more content in place is muted text with a chevron that turns over, never an
  outlined button.
- An on/off toggle such as a pin is an icon at the entry's top right, filled when on.
- A list of records the person acts on has each row's actions on that row's line, with no radio
  column.
- A card template the host writes labels every value but the title with its column header, and
  leaves more space between fields than between the items of one value.
- A list of records has the same fields in the same places on every row, never dash-joined
  sentences. A person in a list row has a small name and a small avatar. An expanded row that names
  the parent row's person again shows no second avatar.
- Every status badge sits on one line inside its card or cell. No badge is followed by a sentence
  saying the same thing, and no two badges on one row say the same thing.
- A table with action columns has `cards_when_narrow` on: it shows as cards at 768 and beside an
  open quick view, with no button cut off or behind a sideways scroll. In a table that scrolls
  sideways, every person's name is readable.
- After a dialog's success refreshes a table, the table shows the same page, sort and filters as
  before, and the address bar keeps its query.
- The table toolbar is one row at tablet and desktop widths. If the filters wrap it, the table has
  too many filters.
- A message takes the callout of its place (`panel-framework:components-and-templates`, "Callouts
  by place"), never a bare red or muted line, and its words say what is wrong or done without the
  colour.
- In a table cell or row, row detail, list row, definition row, card footer, under a field or
  beside a button, it is a text callout: toned text with no box, one short sentence or two, with no
  icon under a field or in a row that already shows one.
- About a whole form or dialog, it is one form callout at the top of the body, above the fields:
  toned text with no icon or box.
- Inside a panel, card, quick view or sheet, or above a table's rows, it is a panel callout: toned
  text with no icon or box, one to a panel or card body. A sentence standing in for withheld
  content is plain body text, with no callout or icon.
- In a dialog the host writes: header, body and footer come from the modal components, body text
  is one size, two buttons in one row never share a bare verb, and the labels are short enough that
  Cancel and the confirm share one line at the phone viewport. Options (radio choices, search
  results) are separated by space, with no box around each and no line between them. An empty
  result list draws nothing.
- A tab row with tabs past an edge fades that edge, and the page never scrolls sideways at 375px:
  only the tab row scrolls. Tab labels stay on one line.
- A quick view's body has no link to the record's full page; the header icon is the only one.
- Nothing sits above the page title. A page-wide notice is a page callout under the title and
  tabs, one for each problem, most severe first, and is absent from a page whose own rows already
  show the same fact.
- A file a record carries is a file card with its format, name, size and a Download button, never a
  line of text.
- A page header states each fact once and shows a state badge only for a state that differs from
  the default. A list page starts at its heading, any one-line subtitle and the toolbar, with help
  behind "?" or in the docs, not an intro paragraph above the list.
- Every page of a panel-built area shows the header band, the grey canvas and bordered cards.
  Nothing sits on the canvas outside a bordered box: a notice about one card is inside that card,
  and the date a card's figures are from is the card's description line.
- Each panel does one job: no second heading for a different job, and content embedded in a panel
  shows no second header or rule.
- An action that changes what a page title says is a text button directly after the title, not a
  button at the right of the header or a settings panel.
- A control sits beside the thing it changes. A settings panel holds only actions that have no
  home beside the thing they change.
- A list value in a details panel has its bullets in line with the start of its label, and its
  items sit closer together than two rows.
- An empty state the host fills is no taller than a few rows of the list it stands in for.
- An empty list the viewer can add to in exactly one way shows that create button under its
  message, and none when a search or filter hides the rows.
- A row the viewer cannot act on shows its fields and an empty buttons column, with no note or link
  in its place. An action deliberately kept on a row or its card for show is a disabled button
  with a short label and no text beside it.
- No cell or card footer that holds a button also holds a sentence, and no text wraps beside a
  button. A text callout, an empty list's message, and the reason beside a disabled header or
  footer button, are the exceptions.
- The browser tab title names each thing once: no segment repeats, and a page whose record is the
  current scope names the page rather than the scope twice.
- With JavaScript off at the phone and tablet viewports, the shell navigation is a closed "Menu"
  disclosure above the content, lined up with the page header and ending in a chevron, never the
  full navigation list drawn above it.
- With JavaScript off at the phone viewport, a table's filter sheet is closed under the toolbar
  until Filter is pressed; the rows follow the toolbar directly.
- A menu opens over the page, with JavaScript off too: its button stays where it was, in line with
  the buttons beside it, and nothing around it moves.
- A dialog's Cancel is at the bottom left, level with the primary button, at every viewport, even
  where the other buttons wrap.
