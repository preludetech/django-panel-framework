# Success messages and Undo in code

## Queueing the message from your own code

A `ConfirmAction` subclass ends `handle_submit` with `return self.success_response(ctx, changed)`.
An override of `success_response` that navigates instead calls `super()` first, to queue the
message.

## Declaring an Undo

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
