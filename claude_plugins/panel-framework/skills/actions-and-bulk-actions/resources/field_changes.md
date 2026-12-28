# What a form does as a field changes

- `get_refresh_fields(ctx, form) -> Mapping[str, RefreshScope]` (`RefreshScope` is in
  `panel_framework.actions`) chooses the refresh fields and each one's scope per request, from the
  form that request builds. Override it when a field exists on only some forms, or when one dialog
  needs a select that re-renders everything (`"dialog"`) and a text box that keeps the focus
  (`"after_fields"`). The default is each `refresh_on_change` name with `refresh_scope`. The scope
  that applies to a refresh GET is that of the field named in `HX-Trigger-Name`, and `refresh_scope`
  without the header.
- `FormPanelAction.clear_errors_on_change` maps a field to the fields whose change removes its error
  at once, in the browser (`{"number": ("number", "country")}`). Set it when something else on the
  form answers a change as it is made, so an old error never stands beside a new answer. The error
  summary counts the errors still shown and goes with the last one. The default, `{}`, keeps every
  error until the next submit.
