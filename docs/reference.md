# Reference

## Settings

All optional.

| Setting | Default | Meaning |
| --- | --- | --- |
| `BULK_BACKGROUND_THRESHOLD` | `250` | A bulk action over more objects than this runs in a background task. |
| `PANEL_TABLE_PAGE_SIZE` | `10` | Rows per page for a table with no `page_size` of its own. |
| `PANEL_FRAMEWORK_SITE_RESOLVER` | `panel_framework.sites.current_site_or_none` | Dotted path of a callable that takes the request and returns its `Site`, or `None`. A project serving several sites from one process must set its own. |

## Panels and components

### Form panels

A panel that holds one form is a `FormPanel`. The fields stack in one column in the body and the
submit button sits in the card footer. The form belongs to the panel's first available
`FormPanelAction` with `renders_in_footer = False`:

```python
from panel_framework.actions import INLINE_FORM_TEMPLATE, FormPanelAction, PanelAction
from panel_framework.panels import FormPanel


class RenameAction(FormPanelAction):
    label = "Rename"
    action_name = "rename"
    form_class = RenameForm
    template_name = INLINE_FORM_TEMPLATE
    renders_in_footer = False
    autofocus_first_field = False
    inline_form_id = "rename-form"

    # has_permission and form_valid as for any FormPanelAction


class RenamePanel(FormPanel):
    title = "Name"
    submit_label = "Save name"

    def get_actions(self) -> list[PanelAction]:
        return [RenameAction()]
```

`inline_form_id` is the `<form>` element's id, and the footer button names the form by it.
`submit_label` defaults to "Save". A `FormPanel` whose request has no such action raises
`ImproperlyConfigured`, so hide the panel from a request that may not use its form.

An `EditAction` saves a model form this way too. Set `success_message` to have a save queue it
with Django's `messages`. The save then answers 200 with `HX-Reswap: none` rather than 204, because
htmx drops a 204's body. A form in a panel stays where it is, and a dialog closes. Over htmx the
message shows as a toast only where the host's middleware adds queued messages to the response, as
an out-of-band fragment appended to a toast region. With JavaScript off it shows on the page the
save redirects to.

To put content around the fields, extend `panel_framework/panels/form_panel.html` and fill
`panel_form_before` or `panel_form_after`. A panel template never includes
`partials/inline_record_form.html` itself.

### Where an action renders

A panel-level action renders in the card footer by default. A panel's add/create action (its label
starts with Add, Create, Register, Import or New) sets `renders_in_header = True` and renders in the
panel header, right of the heading. The footer is for a form's submit and for status lines. An
action with `renders_in_footer = False` renders per row instead.

```python
class RegisterForCourseAction(FormPanelAction):
    label = "Register for a course"
    action_name = "register_for_course"
    renders_in_header = True
```

`panel_framework.testing.action_rules.add_actions_not_in_header` checks this rule in a host's
invariant tests.

### Buttons

A button's size follows from where it sits. A template never passes `size`. It takes the wrapper
for the place:

| Component | Place | Default |
| --- | --- | --- |
| `c-panel-button-table-cell` | a table row or a card | small, `secondary` |
| `c-panel-button-footer` | a panel's footer | small, `secondary` |
| `c-panel-button-header` | a panel header or the page header | small, `secondary` |
| `c-panel-button-dialog` | a dialog footer | full size, `primary` |

Each takes `variant` and forwards every other attribute (`type`, `href`, `hx-*`, `data-*`) to the
button. With `url` and `label` it opens the dialog that URL returns:

```django
<c-panel-button-table-cell url="{{ edit_url }}" label="Edit" />
<c-panel-button-header variant="primary" href="{{ new_url }}">Add course</c-panel-button-header>
```

`tone="error"` on `c-panel-button` colours the label of a destructive action and leaves the
variant alone.

### List rows

`c-panel-list-row` takes a `trigger` slot for the record's quick view trigger. The row renders it
directly after the title:

```django
<c-panel-list-row title="{{ course.title }}" href="{{ course_url }}">
    <c-slot name="trigger">
        {% include "panel_framework/partials/quick_view_button.html" with href=course_url url=quick_view_url label=course.title only %}
    </c-slot>
</c-panel-list-row>
```

For a paged list that is not a `DataTable`, `list_page_links(page_obj, param="page")` from
`panel_framework.tables` builds the pagination links. Pass them to
`panel_framework/partials/table_footer.html` as `pagination`, with `entry_count`, `page_obj`,
`base_url`, `region_id` and, inside a padded card body, `flush="true"`.

### Filter search

A filter with more than 8 choices opens with a search box that narrows its options by label. The
number is the constant `panel_framework.tables.FILTER_SEARCH_THRESHOLD`, not a setting.
