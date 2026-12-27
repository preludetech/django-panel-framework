# Customising

The framework works as installed. The default shell (`panel_framework/shell/base.html`) loads the
framework's stylesheet and scripts and renders every region a panel page needs, and
`panel_framework_view` uses it unless you name another template. Nothing on this page is required.
Each section covers one thing you can change.

## Colours

The compiled stylesheet declares each colour role as a CSS variable on `:root`. To change a colour,
set the variable in a stylesheet loaded after the framework's:

```css
:root {
    --color-primary: #7c3aed;
    --color-sidepanel: #f5f3ff;
}
```

Load that stylesheet from the `head_extra` block of a template that extends
`panel_framework/shell/base.html`. `on-*` is the foreground on the matching background. The hover
roles and `focus-ring` follow the role they are mixed from unless you set them.
`css/default_theme.css` holds the default values. A test keeps this block equal to that file.

```
--color-primary
--color-on-primary
--color-secondary
--color-accent
--color-on-accent
--color-success
--color-on-success
--color-warning
--color-error
--color-on-error
--color-info
--color-success-light
--color-warning-light
--color-error-light
--color-info-light
--color-on-success-light
--color-on-warning-light
--color-on-error-light
--color-on-info-light
--color-primary-hover
--color-accent-hover
--color-success-hover
--color-error-hover
--color-surface
--color-surface-2
--color-on-surface
--color-border
--color-muted
--color-focus-ring
--color-sidepanel
```

`--panel-table-head`, `--sidebar-top`, `--sidebar-bottom-gap` and the `--modal-*` variables are internal to the framework.

## Templates

Django uses the first template it finds for a path: a `DIRS` entry beats every app, and apps resolve
in `INSTALLED_APPS` order. To replace a framework template, add one at the same path in an app
listed before `panel_framework`. An override need not carry `data-testid`, which only the
framework's own tests read.

The shell is built from small templates in `panel_framework/shell/`, so you override the piece you
want to change:

| Template | Holds |
| --- | --- |
| `document.html` | the document: doctype, `<head>` and `<body>`, with blocks `head_title`, `styles`, `scripts`, `alpine_components`, `head_extra`, `site_header`, `messages`, `document_body` and `site_footer` |
| `base.html` | the page, filling `document_body` of the parent document, with blocks `navigation`, `content_header`, `content`, `overlays` and the hooks in [Your own shell](#your-own-shell) |
| `styles.html` | the link to the compiled stylesheet |
| `scripts.html` | htmx, its configuration and the framework's Alpine components |
| `alpine.html` | Alpine's CSP build |
| `toasts.html` | the two toast regions, Django's `messages` and the card for a failed save: see [Overriding toasts](#overriding-toasts) |
| `partials/toast_card.html` | one toast card: in `panel_framework/partials/`, not `shell/`. See [Overriding toasts](#overriding-toasts) |
| `navigation.html` | the navigation `<dialog>` |
| `sidebar.html` | what the navigation holds: by default, the menu alone, with the scope switcher above it in a scoped interface |
| `overlays.html` | the quick view, the modal dialog, the screen-reader announcer and the [navigation feedback](#navigation-feedback) markup |
| `panels/editor_layout.html` | the `EditorLayout` panel's own template: it extends `_editor_layout_base.html` and adds nothing |
| `panels/_editor_layout_base.html` | the layout: a `@container` wrapper with a grid of the shown areas, in `rail`, `main`, `pane` order, filled through the `areas` block. The grid columns follow which areas are shown, and the areas sit side by side only when the layout is wide enough (`@4xl` for two areas, `@6xl` for three), so override this file to change a width or the gap |

Two common changes:

- A logo above the menu: override `panel_framework/shell/sidebar.html`. In a scoped interface, keep its `{% include "panel_framework/partials/scope_switcher.html" with request=request only %}` line, guarded by `{% if request.panel_scope_config %}`, or the switcher disappears.
- An Alpine component of your own: extend `base.html` and load its script in the
  `alpine_components` block. Alpine's CSP build takes no inline expressions, so a component is
  registered from a script, and that script loads before Alpine.

A template of yours that replaces one of these keeps what a page title's actions need:

- `panel_framework/views/_instance_header.html` and `cotton/panel-page-header.html` keep the
  `title_actions` slot, outside the heading element.
- `panel_framework/views/_list_view_base.html` passes `main.subtitle` to the page header and draws
  `main.title_actions` in that slot, or a list page loses its
  [subtitle and "?"](../docs/reference.md#list-page-subtitle-and-help).
- `cotton/modal-trigger.html` and the trigger partials in `panel_framework/partials/`
  (`action_button.html`, `modal_trigger.html`, `post_trigger.html`) pass `id` and `aria_label` to the
  button. The `id` returns focus to the trigger after a swap, and the `aria_label` is the action's
  `accessible_name`. The context a trigger partial gets is in `docs/reference.md`, "Actions".
- `views/_instance_header.html`, `views/_list_view_base.html` and `panels/_panel_base.html` draw
  their actions with `{% render_header_actions actions ctx menu_key %}` (`panel_tags`), which
  splits them into buttons and a "More" menu. `menu_key` is unique on the page.

An override of one of those trigger partials, or of `partials/editable_list_add_trigger.html`,
draws `disabled_reason` itself, for example by keeping the include of
`partials/disabled_trigger.html`. Without it the trigger works as if there were no reason.

An override of `cotton/panel-list-row.html` or `cotton/panel-table-card.html` draws the `leading`
slot, ahead of the title or main value. Without it an editable list loses its pictures, and a
reorderable one its handles and arrow buttons.

Context the shell reads, all optional:

- `site_name`, from a context processor of yours. The document title ends with it.
- `request.panel_scope_name`. The document title names the scope.
- `request.panel_url_kwargs`, a dict. The framework adds these kwargs whenever it reverses a panel
  URL, for a host whose panel URLs carry one (a scope slug, say). A scoped interface sets it for you.

## Scoped interfaces

A scoped interface puts the scope in the URL and shows a switcher above the menu. The switcher's
template is `panel_framework/partials/scope_switcher.html`. Override it at that path to change how
it looks. It reads `{% scope_switcher request as switcher %}`, which gives `heading`, `noun`,
`label`, `image_url`, `options` (each with `label`, `url`, `is_current` and `image_url`) and
`create_url`.

What you set in `ScopeConfig`, from `panel_framework.scoping`:

- `noun` is the word the switcher's heading, its menu label and the create dialog use. It defaults
  to the model's verbose name.
- `slug_field` and `label_field` name the fields that carry each scope's URL slug and display name.
  They default to `slug` and `name`.
- `image_url_of` takes a scope and returns the URL of the image the switcher draws beside its
  name, such as its logo, or `None` for the initials tile. Leave it unset for initials everywhere.
- `initials_of` takes a scope and returns the letters the tile draws when there is no image, or
  `None` or an empty string for none. Leave it unset for the first letters of the label's first and
  last words. A scope with no image and no letters gets the `unknown` icon.
- `no_scope_url_name` names the URL a user who reaches no scope and may not create one is sent to,
  in place of a 404. Point it at a page outside the shell.
- `activate` takes a scope and returns a context manager. `panel_framework_view` enters it once the
  scope is resolved and holds it open for the rest of the request, so `timezone.override` or a
  tenant-local setting applies to the whole page. A streamed response body is produced after the
  view returns, outside it. The root, create and redirect views do not enter it.
- `may_create`, `create_form_class` and `create_url_name` turn on the switcher's create item. Set
  all three or none.
- `create_form_kwargs` takes the request and returns extra keyword arguments for
  `create_form_class`, on GET and POST. A form whose `save` must grant its creator access needs to
  know who that is: return `{"creator": request.user}` and have the form's `__init__` accept it.
  It needs `create_form_class`.

To keep old unscoped URLs working, mount `scope_redirect_view` on a route that captures
`path_string`, ahead of the scoped route, with the same `config`, `scope_config` and `url_name` as
`scope_root_view`. It sends `<path>?<query>` to the same path under the remembered scope, else the
first accessible one, with a 302. Restrict its pattern to the paths you want redirected: it does
not check that the path exists.

The shell reads `request.panel_scope_name` for the document title and `request.panel_scope_config`
to decide whether to draw the switcher. A host that overrides `sidebar.html` keeps the include that
draws it.

## Your own shell

A project with its own base template passes it to the view:

```python
panel_framework_view(
    config,
    request,
    path_string,
    template_name="my_app/interface.html",
    url_name="my_app:interface",
)
```

That template includes the pieces in this order:

```django
<head>
    <title>{% include "panel_framework/partials/document_title.html#document-title" %}</title>
    {% include "panel_framework/shell/styles.html" %}
    {% include "panel_framework/shell/scripts.html" %}
    {# your own Alpine component scripts #}
    {% include "panel_framework/shell/alpine.html" %}
</head>
<body hx-headers='{"X-CSRFToken": "{{ csrf_token }}"}'>
    {% include "panel_framework/shell/toasts.html" %}
    <div x-data="sidePanel" data-storage-key="my-sidebar" data-desktop-lock="true">
        <div class="side-panel-grid grid relative">
            {% include "panel_framework/shell/navigation.html" %}
            <main id="interface-main"{% if main.server_modal_html %} inert{% endif %}>
                {% include "panel_framework/partials/page_title.html" %}
                {% include main_template_name with main=main breadcrumbs=breadcrumbs request=request csrf_token=csrf_token only %}
            </main>
        </div>
        {% include "panel_framework/shell/overlays.html" %}
    </div>
</body>
```

What each part is for:

- `hx-headers` on `<body>` sends the CSRF token with every htmx request. Without it every htmx POST
  answers 403.
- The `sidePanel` wrapper holds the navigation and the main region, because the menu toggle in each
  page header belongs to it.
- `{% if main.server_modal_html %} inert{% endif %}` on `<main>` keeps the page unfocusable behind a
  dialog the server rendered open. The included `navigation.html` does the same for its own dialog.
- `#interface-main` holds the page. The overlays sit outside it, so an open dialog survives an htmx
  swap of the page.
- A project that already loads htmx 2.x and Alpine's CSP build leaves out `scripts.html` and
  `alpine.html` and loads `panel_framework/js/shell-components.js`, then
  `panel_framework/js/alpine-components.js`, before Alpine.

The framework's scripts and fragments find these elements by id. Don't reuse one in your markup:
`#interface-main`, `#main-content`, `#instance-header`, `#sidebar-nav`, `#breadcrumbs`,
`#page-title`, `#app-modal`, `#app-modal-body`, `#quick-view*`, `#scope-announcer`,
`#toast-region-polite`, `#toast-region-assertive`.

### Use your own base document

If your project already has a base template with its own head, header and footer, the default
shell can render inside it. In the base template, define a `document_body` block where the page
goes. Then name the template in settings and add the context processor:

```python
PANEL_FRAMEWORK_SHELL_PARENT = (
    "base.html"  # default: "panel_framework/shell/document.html"
)

TEMPLATES = [
    {
        # ...
        "OPTIONS": {
            "context_processors": [
                # ...
                "panel_framework.context_processors.shell_parent",
            ],
        },
    },
]
```

`shell/base.html` extends `PANEL_FRAMEWORK_SHELL_PARENT` and fills `document_body` with the
`sidePanel` wrapper, the navigation, `<main id="interface-main">` and the overlays. Your template
keeps its own `<head>`, assets, header and footer. The package's `styles`, `scripts` and
`messages` blocks live in `shell/document.html` and don't render, so load htmx, Alpine's CSP
build, the stylesheet and `panel_framework/js/shell-components.js` yourself, and include
`panel_framework/shell/toasts.html` for the toasts.

`{% extends %}` can't read a Django setting, so the processor puts the path in the context as
`panel_framework_shell_parent`. A render without a request, or a backend without the processor,
falls back to the package document. If the setting is changed and no backend lists the processor,
`manage.py check` reports `panel_framework.W004`.

`document_body` is the only block the shell needs from your template. It sits outside any `<main>`,
because the shell brings `<main id="interface-main">` itself. Don't wrap the block in a second
`<main>`.

The package's own document is a ready parent to copy from. It also offers two empty blocks directly
inside `<body>`, outside `<main>`: `site_header` before the toasts and `site_footer` after
`document_body`. They suit a project that extends `shell/document.html` instead of writing its own
document.

### Hooks in `shell/base.html`

Extend `panel_framework/shell/base.html` and fill a block to change one part of the page. Each
default is the markup the shell renders when nothing is filled.

| Block | Where | Default |
| --- | --- | --- |
| `wrapper_class` | `class` of the `x-data="sidePanel"` wrapper | `px-4 sm:px-6 lg:px-8` |
| `wrapper_attrs` | extra attributes on that wrapper | empty |
| `navigation_storage_key` | the wrapper's `data-storage-key` | `panel-framework-sidebar` |
| `grid_class` | the `.side-panel-grid` element, after `side-panel-grid grid relative` | `lg:gap-12` |
| `navigation_variant` | the dialog's `data-variant` | `bottom-sheet` |
| `navigation_label` | the dialog's `aria-label` | `Navigation` |
| `navigation_body_class` | `.side-panel-body`, after its fixed classes | empty |
| `navigation_content` | the dialog's inner column | `shell/sidebar.html` |
| `main_class` | `<main id="interface-main">`, after `flex-1 min-w-0` | empty |

`wrapper_attrs` sits on the wrapper because the `sidePanel` controller reads `data-mobile-only`
from its own element. Keep each hook's value on one line, since it lands inside an attribute.

A page whose forms must keep what the user typed puts `data-htmx-no-reload` in `wrapper_attrs`.
Without it, a user's own request that gets a 403 or 404 with no `data-htmx-swap-error` fragment
reloads the page. Inside it the page stays as it is, and a form that includes
`partials/request_error.html` shows its error callout instead.
Filling `navigation` replaces the whole `<dialog>`, hooks included, and still works. `navigation.html`
holds the same dialog for a page that includes the pieces itself.
With JavaScript off below `lg`, the navigation collapses behind a "Menu" disclosure, a
`<details class="side-panel-menu group"><summary>Menu <c-panel-icon name="dropdown" /></summary></details>`, its chevron flipping while open, that comes immediately before
the dialog. `base.html` and `navigation.html` render it; a `navigation` fill or a hand-written shell
that replaces the dialog adds it itself to get the same behaviour. Without it the navigation is
hidden below `lg` when scripting is off.

The side-panel layout rules live in `css/side_panel.css`. `css/shell.css` imports it, and
`write_panel_framework_css` imports it into your own build (see below), so the navigation lays out
the same either way.

## Dialogs without JavaScript

With JavaScript off, a dialog's URL renders the page it opened over with the dialog open, and its
links and form lead back to that page. The page travels as a `next` query parameter on the trigger
and as a hidden `next` field on the form. The framework only follows a `next` that is a path on the
same site, at or under the panel page's URL, with no `.` or `..` segment and no fragment segment
(`__actions`, `__runs`, `__quick-view`). Anything else falls back to the panel page.

A plain POST of a dialog form reads the headers htmx would have acted on. A 303 goes to the
`HX-Location` or `HX-Redirect` target, or to `next` when the response only closes the dialog (a 204,
or a `closeModal` event in `HX-Trigger`). A response that shows a dialog again (a 422 re-render, a
refusal, an "add another" step) answers the page with that dialog open over it, at the response's
status. An htmx POST is unchanged.

A hand-written dialog template loads `return_url_tags`:

```django
{% load return_url_tags %}{% panel_return_url as return_url %}
<c-modal-header close_href="{{ return_url }}">Rename</c-modal-header>
<form method="post" action="{{ action_url }}" hx-post="{{ action_url }}" hx-target="#app-modal-body">
    {% csrf_token %}
    {% if return_url %}<input type="hidden" name="next" value="{{ return_url }}">{% endif %}
    ...
</form>
```

`panel_return_url` is empty for an htmx render, so the links and the field vanish there. For a link
that opens a dialog, `{% url_with_return_url url as trigger_url %}` appends the current page as
`next`. A field that refreshes the form on change (`refresh_on_change`) shows a `<noscript>`
"Update the fields below" button, or what the action's `refresh_labels` says for it; a form that
includes `partials/form.html` itself passes `refresh_fields` and `refresh_name` (the value of
`REFRESH_SUBMIT_NAME`, from `panel_framework.actions`) to get it, and may pass `refresh_labels`.
With the default `refresh_scope = "dialog"` the refresh replaces the dialog body, and the dialog
puts back whatever was typed while the refresh was out: each field edited since the request was
sent keeps its new value when the refreshed form still has the field (and, for a choice, the
option). The focus and the caret stay on the field the user was in, not the first field. When the
refreshed form no longer has that field, or renders it as a hidden input, focus goes to the field
the dialog autofocuses, which is the first one.

A form dialog can show a region after its fields that a field's change refreshes alone. Set
`after_fields_template` on the `FormPanelAction` and `modal/form.html` renders it after the fields,
in `<div id="app-modal-after-fields" aria-live="polite">` (`AFTER_FIELDS_ID`), with the dialog's
context plus whatever `get_after_fields_context(ctx, form)` returns. Set `refresh_scope =
"after_fields"` and a `refresh_on_change` field targets and selects that region with an `outerHTML`
swap, so the fields keep their values and the focus. The refresh GET binds the form to the query
whether valid or not and clears its errors, so the hook reads every typed value and no error shows.
Override `get_refresh_fields(ctx, form)` to return each refresh field with its own scope when one
dialog needs both. The noscript refresh submit still re-renders the whole dialog. A host that overrides
`modal/form.html` renders `<div id="{{ after_fields_id }}" aria-live="polite">{% include
after_fields_template %}</div>` after `partials/form.html`.

Run `template_rules.dialog_forms_that_cannot_post_plainly` over your dialog templates in an
invariant test (see `testing-panels`). It reports each `<form hx-post>` that lacks `method="post"`,
an `action` or `{% csrf_token %}`. It does not check for `next`.

## Your own Tailwind build

A project that builds its own Tailwind stylesheet can compile the framework into it, in place of
`shell/styles.html`. The framework's rules then use the project's theme tokens at build time.
Tailwind 4.1.16 or later.

1. Run `python manage.py write_panel_framework_css` before every Tailwind build. It writes
   `tailwind.panel_framework.css` into `BASE_DIR`, holding a `@source` of the framework's templates
   and an `@import` of `css/panel_framework.css` and of `css/side_panel.css`. The paths are machine-specific, so don't commit the
   file, and rerun the command after installing or upgrading the framework.
2. In the input CSS, add `@import "./tailwind.panel_framework.css";` after `@import "tailwindcss"`
   and the theme tokens, and before any rule that reopens a framework class such as
   `.panel-surface`.
3. Define every role in [Colours](#colours) in the theme, under the same `--color-<role>` names.
4. Supply base element styles for `table`, `th`, `td`, `h1` and `h2`. Framework templates leave
   cell padding and colour, and heading size and weight, to the page. The default shell's rules are
   in `css/shell.css`, under `@layer base`. Its navigation layout is in `css/side_panel.css`, which
   the Tailwind build imports for you (step 1).

## Icons

The framework draws every icon through its own `c-panel-icon` primitive, which takes `name`, `class`
and `aria_label`. The default includes the icon's paths from `panel_framework/icons/<name>.html` inside
a 24 by 24 `<svg>`. The framework ships one such body template for every name in this block. The block
equals `REQUIRED_ICON_NAMES` in `checks.py`. The bodies are Heroicons outline icons (MIT, see
`templates/panel_framework/icons/HEROICONS_LICENSE.txt`).

```
add
boolean_false
boolean_true
check
close
download
dropdown
error
filter
image
info
loading
menu
more_options
next
open_page
previous
quick_view
reorder
retry
search
settings
sort_asc
sort_desc
sort_neutral
success
trend_down
trend_up
unknown
user
warning
```

You change the icons by template path:

- To add an icon, add `panel_framework/icons/<name>.html` holding its paths. Names that host data
  supplies (a sidebar item's `icon`, an empty state's `icon`, a button's `icon_left`) belong to the
  host and need a body each. A name with no body raises `TemplateDoesNotExist`.
- To replace one icon, put a template of the same name earlier in template precedence.
- To use the host's own icon component for all of them, override `cotton/panel-icon.html` with a
  wrapper that forwards to it. The
  override must draw every name in the block.

`manage.py check` renders each name through `c-panel-icon`, the framework's or the host's override. A
name that raises is error `panel_framework.E010`. A name that renders nothing is warning
`panel_framework.W003`.

A widget template of your own cannot use `<c-...>` tags, because Django's default form renderer
does not compile them. Draw an icon there with `{% panel_icon %}`, from
[`component_tags`](templatetags/component_tags.py), and pass it literal arguments only: they go
into template source.

The same renderer does not read your project's `DIRS`. To override one of the framework's
`panel_framework/widgets/` templates, put yours in an app listed before `panel_framework`.


## Primitives

Each primitive is a Cotton component in `templates/cotton/`. A host overrides one by putting a template
of the same name earlier in template precedence: a `DIRS` entry beats every app, and apps resolve in
`INSTALLED_APPS` order. The usual override is a thin wrapper that forwards every prop, slot and
`{{ attrs }}` to the host's own component. An override keeps the hooks in its row, because the
framework's JavaScript and stylesheet select on them.

| Primitive | Props | Slots | Hooks an override keeps | Thin wrapper |
| --- | --- | --- | --- | --- |
| `panel-button` (`panel-button.html`) | `variant` `type` `href` `form` `id` `name` `value` `disabled` `autofocus` `aria_label` `aria_describedby` `dropdown` `class` `tone` `size` `icon_left` `icon_right` `loading` `loading_text` | default | classes `panel-btn`, `panel-btn-<variant>`, `panel-btn-sm`, or the host's own button classes with the framework's `.panel-btn` rules copied onto them (see below); `data-variant`; `data-loading-label` on the loading span | `<c-button :variant="variant" :href="href" :attrs="attrs">{{ slot }}</c-button>` |
| `panel-button-group` (`panel-button-group.html`) | `variant` `class` | default | none | `<c-button-group :variant="variant" :class="class">{{ slot }}</c-button-group>` |
| `panel-chip` (`panel-chip.html`) | `variant` `size` `icon` `class` | default | classes `panel-chip`, `panel-chip-<variant>`, `panel-chip-<size>` | `<c-chip :variant="variant" :size="size" :icon="icon" :attrs="attrs">{{ slot }}</c-chip>` |
| `panel-callout` (`panel-callout.html`) | `tone` `title` `class` `role` | default | `role="alert"` on `error` and `role="status"` on `success`, or the `role` prop when given; extra attributes pass through `{{ attrs }}` | `<c-callout :tone="tone" :title="title" :class="class" :role="role" :attrs="attrs">{{ slot }}</c-callout>` |
| `panel-callout-text` (`panel-callout-text.html`) | `tone` `role` `icon` | default | `role` only when given; extra attributes pass through `{{ attrs }}` | `<c-callout-text :tone="tone" :role="role" :icon="icon" :attrs="attrs">{{ slot }}</c-callout-text>` |
| `panel-callout-form` (`panel-callout-form.html`) | `tone` `title` `role` | default | `data-panel-callout-form` on the root, which the override writes itself: the framework's script finds form messages by it; extra attributes pass through `{{ attrs }}` | `<c-callout-form :tone="tone" :title="title" :role="role" data-panel-callout-form :attrs="attrs">{{ slot }}</c-callout-form>` |
| `panel-callout-page` (`panel-callout-page.html`) | `tone` `title` `role` `action` | default; `action` as a named slot | `data-panel-box` on the root; `role` is `status` unless given, and stays off the action; extra attributes pass through `{{ attrs }}` | `<c-callout-page :tone="tone" :title="title" :role="role" :attrs="attrs">{{ slot }}<c-slot name="action">{{ action }}</c-slot></c-callout-page>` |
| `panel-back-link` (`panel-back-link.html`) | `href` `class` | default | the anchor passes `hx-*` attributes through `{{ attrs }}`; `breadcrumbs.html` relies on it | `<c-back-link :href="href" :attrs="attrs">{{ slot }}</c-back-link>` |
| `panel-pagination` (`panel-pagination.html`) | `page_obj` `base_url` `table_id` `sort_by` `sort_order` `search_query` `extra_params` `page_param_name` `push_url` `links` `page_url` `class` | none | the `hx-get`, `hx-target` and `hx-push-url` attributes on each page control; class `panel-pagination` | `<c-pagination :page_obj="page_obj" :base_url="base_url" :table_id="table_id" :links="links" />` |
| `panel-dropdown-menu` (`panel-dropdown-menu.html`) | `trigger` `class` `aria_label` `menu_label` `trigger_variant` `trigger_size` `trigger_class` `panel_class` | default; `trigger` as a named slot | an Alpine component on the wrapper (`panelDropdownMenu`, or the host's own) with `x-ref` `menuButton` and `menuPanel`; the `role="menu"` wrapper; the button is `aria-haspopup="menu"` and `aria-expanded`, and is a direct child of an ancestor of the `role="menu"` element, which is how a dialog opened from a menu item returns focus to the button | `<c-dropdown-menu :aria_label="aria_label" :class="class">{{ slot }}</c-dropdown-menu>` |
| `panel-dropdown-menu-separator` (`panel-dropdown-menu-separator.html`) | none | none | `role="separator"`, which keeps it out of the arrow-key order | `<c-dropdown-menu-separator />` |
| `panel-icon` (`panel-icon.html`) | `name` `class` `aria_label` | none | `aria-hidden="true"` without `aria_label`, `role="img"` and `aria-label` with one | `<c-icon :name="name" :class="class" :aria_label="aria_label" />` |
| `panel-page` (`panel-page.html`) | `width` `flush` `class` | default | none | `<c-page :width="width" :flush="flush" :class="class">{{ slot }}</c-page>` |
| `panel-date` (`panel-date.html`) | `value` `short` | none | `<time datetime>` | `<c-date :value="value" :short="short" />` |
| `panel-datetime` (`panel-datetime.html`) | `value` | none | `<time datetime>` and the two `whitespace-nowrap` spans | `<c-datetime :value="value" />` |
| `panel-time-since` (`panel-time-since.html`) | `value` | none | `<time datetime>` with `x-data="panelTimeSince"` and `data-seconds`, the seconds from `value` to when the page rendered | `<c-time-since :value="value" />` |

Notes that do not fit a row:

- `cotton/panel-action-menu.html` is the menu of a row's or a header's actions, built on
  `panel-dropdown-menu`. An override keeps `data-action-menu="{{ menu_key }}"` around a button with
  `aria-haspopup="menu"`, which is how focus returns to the menu after a dialog or a refresh, and
  the `<noscript>` copy of the menu.
- `panel-button`: a wrapper that draws its own button classes instead of `panel-btn` copies four
  framework rules onto them, or the framework's buttons lose them: the small size inside
  `.panel-data-table td` and `.panel-data-table-card`, the small size inside `[data-modal-footer]`
  below md (`max-md:px-2 max-md:py-1.5 max-md:text-sm`, with no height set, so the footer's buttons
  match every other small button on a phone), `whitespace-nowrap` inside
  `.panel-data-table-actions`, and the `link` variant's minimum widths, at every
  width and below md (`.panel-btn-link` in `css/panel_framework.css`). A host whose button class differs copies them onto its own.
- `panel-button`: `tone="error"` adds `text-error` to the button, in a dropdown menu and outside
  one. The selection bar uses it for a destructive action below md. A wrapper keeps the colour.
- `panel-button-table-cell`, `panel-button-footer`, `panel-button-header` and
  `panel-button-dialog` are the buttons a template uses, one per place. Each forwards to
  `panel-button` (or to `modal-trigger`, given `url` and `label`) with the size for its place:
  `size="small"` for the first three and none for the dialog. An override of `panel-button`
  therefore serves all four. A template never passes `size`. It takes the wrapper for the place.
  `buttons_setting_their_own_size` in `panel_framework.testing.template_rules` lists the buttons in
  your templates that set one.
- `panel-dropdown-menu`: `trigger_class`, when set, replaces the trigger's own classes; `group/menu` stays on it. `trigger_variant` and `trigger_size` are the trigger button's `variant` and
  `size`. A wrapper maps them to whatever its own button takes. The framework passes `size="small"` to
  get the small button.
- There is one callout for each place a message sits: see [Callouts by place](#callouts-by-place).
  `tone` is `info` (default), `success`, `warning` or `error`; any other value renders as `info`. A
  template of yours shows an error, a warning or a failed request with a callout, and never writes
  `role="alert"` or error-coloured text itself. `class` on `panel-callout` is deprecated and goes in
  the next release: for space around a callout, wrap it. An override of `panel-callout` or
  `panel-callout-form` must pass `{{ attrs }}` to its root: `partials/request_error.html` sets
  `hidden`, `tabindex`, `data-request-error` and `data-request-error-message` there, and the
  framework's script shows the callout and sets the text of its `[data-request-error-text]` child. A
  form or dialog of your own includes that partial (`message` replaces the generic text) and never
  writes a holder. A field's own error is `partials/field_error.html` (`field`, optional
  `extra_class`).
- Everything on the canvas sits inside a box. `panel-card`, `panel-callout-page` and a boxed
  `panel-stat-tile` set `data-panel-box` on their root. A page template of your own shows a notice
  there as a `panel-callout-page` and puts every paragraph, button and empty state inside a box.
  `assert_canvas_holds_only_boxes` in `tests/playwright/assertions.py` checks a loaded page. A list
  page explains itself in its
  [subtitle and help dialog](../docs/reference.md#list-page-subtitle-and-help), which replace the
  deprecated `intro_template_name`.
- A form in a panel is a `FormPanel`, whose template (`panel_framework/panels/form_panel.html`)
  lays the form out. A panel template of your own extends it and fills `panel_form_before` or
  `panel_form_after`. `inline_forms_outside_a_form_panel` in the same module lists the templates
  that include `partials/inline_record_form.html` themselves.
- A `FormPanel` with `live = True` saves as the user edits, with no Save click. The `liveForm` Alpine
  component, on the panel's `<section>`, posts the inline action 500 ms after the last keystroke in
  a text-like control (never during an IME composition), and at once on a `change` or Enter. The
  form's `hx-trigger` is `liveSave`, which only that component fires, so a template of your own
  writes no `hx-post`, `hx-trigger` or debounce. Saves queue (`hx-sync="this:queue last"`), every
  save sends the whole form, and no control is disabled during one. A 2xx never swaps the form, so
  focus, caret and text typed after the request left stay put. A 422 swaps in the re-rendered
  form, unless a newer save is queued or pending or the form's values have changed since, in which
  case that newer save answers instead. The card footer shows the save state ("Saving…", "Saved",
  "Not saved. Fix the highlighted field.", or "Not saved. Check your connection." with a Retry
  button), in a `role="status"` element that announces the first save and any change to invalid or
  failed. The browser asks before leaving the page while an edit is pending, in flight or failed,
  and an htmx navigation that would remove the form asks after a failed save. With JavaScript off,
  the Save button renders inside `<noscript>` and the form posts plainly. A live panel raises
  `ImproperlyConfigured` when its form has a `FileField`, when its inline action is an `EditAction`
  that sets `success_message`, or when its `refresh_events` include an event its action fires. A
  preview beside the form refreshes through its own `refresh_events`.
- `panel-page`: `wide` (the default) is `max-w-7xl` and `narrow` is `max-w-4xl`. `full` sets no
  maximum width, for a page whose content sets its own widths, such as one holding an
  `EditorLayout`. It keeps `mx-auto w-full`, the vertical padding, and the horizontal padding
  unless `flush="true"`. Any other value renders as `wide`.
- A long filter's search box is `partials/filter_search.html`, inside an element with
  `x-data="filterSearch"`. An override of the toolbar or the sheet keeps `data-filter-option` and a
  lower-cased `data-label` on each option and `data-filter-group` on each group, because the
  script selects on them.
- `panel-date` with `short` always renders the day and month ("3 Nov") and no year. `panel-date` and
  `panel-datetime` format with Django's `date` filter (`j M Y`, and `H:i` for the time) in the current
  time zone.
- `panel-time-since` words the time since `value` as Django's `timesince` does, two adjacent
  units at most ("3 hours, 5 minutes"), with a month of 30 days and a year of 365. `panelTimeSince`
  rewords it every half minute while the page stays open, counting on from `data-seconds`. The
  units and wording live in `panel_framework/time_since.py` and again in `alpine-components.js`.
- `panel-file-card` (`panel-file-card.html`; `name` `file_format` `size` `href` `note` `download`
  `preview_url`): the format, name and size are `cotton/_panel_file_card_label.html`, the piece to
  override to change only those. An override keeps the preview link's `href`, `hx-get`,
  `hx-target="#app-modal-body"`, `hx-swap` and `aria-haspopup="dialog"`, and keeps Download outside
  that link.
- `panel-entry-disclosure` (`panel-entry-disclosure.html`; `label` `entry_label` `class`): an
  override keeps a `<details data-entry-disclosure>` with its `<summary>` as the first level child,
  `x-on:click="toggleDisclosure"` on that summary and `entry_label` in its accessible name.
- `panel-file-preview` (`panel-file-preview.html`; `url` `name` `kind`): an override keeps
  `x-data="filePreview"`, `data-file-preview="{{ kind }}"`, the `data-file-preview-frame` wrapper
  around the iframe, the iframe's `x-ref="frame"` and `data-src` (no `src`), the image's
  `x-ref="image"` and `x-on:error="fail"`, and the `frameHidden`, `failed` and `working` bindings.
  The dialog's stylesheet sizes a PDF preview by those `data-*` attributes. The iframe takes no
  `sandbox`, which loses the viewer in some browsers, and no Alpine expression, which the CSP build
  refuses on an iframe.
- `panel-lazy-region` (`panel-lazy-region.html`; `url` `link_url` `link_label`): an override keeps
  `x-data="lazyRegion"`, `data-htmx-owns-errors` (so a 403 or 404 inside the region does not
  reload the page), the `hx-*` attributes, the `.self` handlers that call `loaded` and `fail`, and
  the `busy`, `failed` and `working` bindings.

### Callouts by place

| | Text | Form | Panel or card body | Page |
| --- | --- | --- | --- | --- |
| Component | `panel-callout-text` | `panel-callout-form` | `panel-callout` | `panel-callout-page` |
| Place | table cell or row, row detail, list row, definition row, under a field, card footer, beside a button | top of a form or dialog body, above the fields | inside a panel, card, quick view or sheet; above a table's rows | on the canvas, under the title and tabs |
| Look | toned text; a 16px icon level with the first line, which `icon="false"` drops where the row already shows one; no icon under a field | toned text, no icon, no box | same as form | white card with a toned edge, no icon |
| Title | never | none by default | optional; toned, with the text below it in the normal colour | same as panel or card body |
| Tones | error, warning, info; success only in a card footer or beside a button | all | all | all |
| Action | a link inside the sentence | none: the footer holds the buttons | one small button under the text | one small button, at the right from `md`, under the text below it |
| Length | one short sentence, two at most | one or two sentences | one or two sentences | one or two sentences |

What an override changes:

- An override of `panel-callout` takes `tone`, `title`, `role`, the slot and `{{ attrs }}`. It also
  draws the form and page kinds, which render through it. If it draws a box, that box shows inside
  the page kind's card until you restyle it.
- It does not reach the text kind, which draws itself so that no box lands in a table cell or under
  a field. Restyle that one through the [colour roles](#colours) or override `panel-callout-text`.
- An override of one of the other three takes the props and hooks in its row above.


## Overriding toasts

The framework shows the Django messages an action queues as toasts, with no host code: see
[Success messages and Undo](../docs/reference.md#success-messages-and-undo).

A template of yours in place of `shell/toasts.html` keeps:

- `#toast-region-polite` and `#toast-region-assertive`, each with `aria-atomic="false"`, or every
  card is read again when one arrives.
- `data-toast-stack` on the element around the two regions. Without it the page gets no space at its
  foot, and a card can cover what is at the end of a list.
- `<template data-post-failed>`, holding an error card. Without it a post-on-click or Undo request
  that fails to save shows no toast.

`partials/toast_card.html` draws every toast, the failure toasts included. It takes `message`,
`level` (`success`, `info`, `warning` or `error`) and, when it offers Undo, `undo_url` and
`undo_values` (a JSON object). Override it, not `partials/toast.html`, to change how a toast looks.
An override keeps:

- On the root, `data-toast-level="{{ level }}"`, `data-toast-undo` when `undo_url` is passed, and
  `x-data="panelToast"`. When `still` is set, as on the reference page, `x-ignore` takes the place
  of `x-data`.
- The Undo button, with `data-post-on-click` and the `hx-*` attributes the framework's card gives
  it.
- A Close button inside a `data-toast-close` element, which is `x-cloak` unless `still`.
  `c-panel-close-button` is one.
- A `<kbd aria-hidden="true">F8</kbd>` inside each of those buttons, which the stylesheet shows on
  the one F8 reaches. `c-panel-close-button` takes it in its slot, so an override of that component
  draws `{{ slot }}`.
- The screen-reader text "Press F8 to undo." on a card with Undo.
- No `role`: the region announces the card.

## Overriding empty states, form fields and blocked deletes

For what each shows, see [Empty states](../docs/reference.md#empty-states),
[Optional fields](../docs/reference.md#optional-fields) and
[Actions](../docs/reference.md#actions) in `docs/reference.md`. A template of yours keeps these:

- `partials/table_empty.html`, or an empty-state template that prints `empty_message` or
  `empty_no_results`: either can be blank, so it words its own fallback. To offer the create button,
  draw `{% render_action panel.create_action panel.ctx variant="secondary" trigger_id="" %}` when
  `panel.create_action` is set. A table draws this state twice, and without `trigger_id=""` both
  buttons take the action's own `trigger_id`.
- `cotton/panel-form-field.html` and `partials/bulk_picker.html` draw the "(optional)" marker with
  `{% marked_label_tag field %}` and `{% marked_label field %}`, from `panel_tags`.
- `cotton/panel-form-field.html` draws a field whose `use_fieldset` is true as a `<fieldset>` with
  `data-field-group="{{ field.auto_id }}"`, `aria-describedby="{{ field.aria_describedby }}"` when
  that is not empty, and its marked legend from `{% marked_legend_tag field %}`, also in
  `panel_tags`. The framework's scripts find a group's error, and where focus goes in it, through
  `data-field-group`.
- `modal/delete_confirmation.html` draws `blockers` under `blocked_reason`, and `modal/confirm.html`
  labels its footer's cancel "Close" when `blocked_reason` is set.

## Navigation feedback

A link or form of yours with `hx-get`, whose `hx-target` is a loading area, shows the same pending
and loading states as the framework's own, with no extra markup. The loading areas are
`LOADING_AREAS` in `static/panel_framework/js/shell-components.js`. The target must be the area
itself, not an element inside it. A link or button outside the shared dialog whose request targets
`#app-modal-body` shows the same pending state until that request ends.

Restyle the states through these attributes, with rules outside any `@layer` so that they beat the
framework's in `css/panel_framework.css`:

- `data-navigation-pending` is on the clicked link or button while its request is out. Select on the
  attribute alone to match every pending control. Its value says where the spinner sits, going by
  the control's end padding and content: `inside` the padding, `inside-small` (inside, at a smaller
  size, where the padding is tight) or, where there is no room, `icon` (in the place of the icon,
  on a control that holds no text) or `outside`, just past the control's end edge.
- `data-navigation-loading` is on the loading area once a request is slow. The framework dims the
  pieces inside the area, not the area, because opacity on the area would also dim what must stay
  usable. To change the dimming, start from the framework's selector.
- `data-navigation-keep` marks what stays usable and undimmed in a loading area, such as tabs, the
  back link and a list's toolbar.

To change the spinners or the error messages, override
[`partials/navigation_feedback.html`](templates/panel_framework/partials/navigation_feedback.html).
An override keeps:

- each `<template>` with its `data-navigation-template` name and a single root element
- the `data-navigation-control-spinner`, `data-navigation-area-spinner` and `data-navigation-error`
  attribute on that root
- `role=""` on the page callouts, so that an error added to the page is announced as an alert

An override of a template that carries `data-navigation-keep` or a loading area's attribute keeps
it. A toolbar marked `data-navigation-keep` stays a direct child of its region, because the area
spinner and the error message go below it. An override of `cotton/panel-toolbar.html` passes
`{{ attrs }}` to its root, which is how the toolbar gets the mark.

## Overriding a reorderable table or list

For when a table suits reordering and how to turn it on, see "Row reordering" in
`docs/reference.md`. An override of `cotton/data-table.html`, `cotton/data-table-card.html`,
`partials/table_row.html`, `panels/_editable_list_base.html`, `cotton/panel-list-row.html`,
`partials/reorder_messages.html` or the `partials/sortable_*.html` pieces keeps these hooks, which
the `panelSortable` and `tableReorder` Alpine components and their styles depend on.

The containers:

- The region is the `[data-table-region]` element of a table, or the `[data-reorder-region]`
  element of another list, such as an editable list's panel `<section>`. It has an id.
- `x-data="tableReorder"` sits inside the region, around the table and the card list, or the
  list, with `data-reorder-url`, `data-reorder-row-param`, `data-reorder-anchor-param` and
  `data-reorder-refresh-url`.
- The table and the card list each sit in their own `x-data="panelSortable"` element, which is
  `relative` and carries `data-item-selector`, `data-handle-selector` and `data-key-attribute`.
- Each of those holds one `partials/sortable_host.html`: the `data-sortable-status` live region and
  the `data-sortable-marker` line, placed by `--sortable-marker-top`.
- The request error from `partials/request_error.html` is the first `[data-request-error]` in the
  region.

Each row, card and list entry:

- `data-sortable-item` with the row's `reorder_key` or the entry's pk, and `data-sortable-label`, the name the
  announcements use. These two names and `data-sortable-handle` stay as they are whatever the
  selectors above say, because the scripts also read them directly.
- The `data-sortable-dragging:` classes of `partials/sortable_dragging.html`, which draw the lifted
  item from `--sortable-offset`. `c-panel-list-row` draws them, and both `data-` attributes, when
  given `sortable_key` and `sortable_label`.
- A table row's detail row follows it directly, so the two move together.

The controls:

- The handle is a `<button>` with `data-sortable-handle`, `x-cloak`, and `aria-describedby` naming
  the `<region_id>-reorder-help` text in the region.
- A card's or list entry's arrow buttons (`partials/sortable_move_buttons.html`) carry `data-direction="up"` or `"down"`, `x-on:click="step"` and
  `x-cloak`. The first card's up button and the last card's down button start `disabled`.
- The handle and arrows style `in-data-sortable-disabled:`, which shows the lock while a move
  saves.

An override of `panels/_data_table_region_base.html` passes `reorder` on to `c-data-table`.

## Overriding a table with row actions

For what row actions are, see the `tables-and-filters` skill, "Row actions". An override keeps
these:

- `cotton/data-table.html` declares `has_row_actions`, and with it draws the last column's header
  and the hidden form `{{ region_id }}-post-form`, outside the bulk form. A row button or menu
  item that posts submits that form, which carries the CSRF token.
- `panels/_data_table_region_base.html` passes `has_row_actions` on to `c-data-table`.
- `partials/table_row.html` draws `row.actions_html` in that last column.
- `cotton/data-table-card.html` draws `row.actions_html` in the item footer.

The buttons and menu themselves are `partials/row_actions.html`. The menu items are
`partials/modal_menu_item.html` and `partials/post_menu_item.html`. An override of the posting item
or of the posting button in `partials/row_actions.html` keeps its `type="submit"`, `form`,
`formaction` and `hx-*` attributes, so it posts with and without JavaScript.

## Overriding an entry stream

For what an entry stream is, see "Entry streams" in `docs/reference.md`. An override of
`panels/_entry_stream_base.html`, `panels/_entry_stream_region_base.html`,
`partials/load_older.html`, `partials/entry_toggle.html` or `partials/entry_target_link.html` keeps
these hooks, which the `entryStream` Alpine component, `shell-components.js` and the styles depend
on.

Around the region, in the part that is never swapped:

- `x-data="entryStream"`, with `data-noun`, `data-noun-singular` and `data-new-label`.
- The `role="status"` element marked `data-entry-stream-status`.
- A `<template data-entry-stream-older-failed>` and a `<template data-entry-stream-target-failed>`,
  each holding an error toast. Without one, a failure of its link shows no toast.
- `data-entry-stream-embedded` on the `x-data` element is for a stream shown as an example inside a
  longer page: the box and the page's scroll are then left alone.

The region:

- Its root has `id="{{ region_id }}"`, `data-entry-stream`, `data-oldest-entry` and, when polled,
  `data-poll-marker`. It has no `data-table-region`, so the table scripts leave it alone.
- One `<template data-entry-stream-filter>` per toolbar filter, whose `data-text` is what that
  filter's button reads, so focus returns to it after a change.
- The include of `partials/table_toolbar.html`, which draws the search box. An override of that
  partial keeps the search form's `id`, ending in `-search`, or a poll or a late answer can lose
  what was typed. It keeps `hx-preserve` on the `type="search"` input, or a swap replaces the box
  while the user types.
- The box, `data-entry-stream-box`, is a `flex-col-reverse` scroller around one child, which opens
  it at its end. It has `tabindex="0"` and `x-on:scroll="onScroll"`.
- Each entry is a `data-entry` element with `id="{{ entry.id }}"` and `tabindex="-1"`.
- The entry with `entry.is_target` also has `data-entry-target` and a visible outline. Without the
  attribute the stream opens at its end, not at that entry.
- The new entries button has `data-entry-stream-new`, `x-show="hasNew"`, `x-cloak` and
  `x-on:click="goToEnd"`.

The links:

- "Load older" is a link with `data-entry-stream-older`, an `href` that works without JavaScript,
  `hx-target` naming the region, `hx-swap="outerHTML"` and `hx-sync="this:drop"`.
- The "Show more" button has `data-entry-toggle`, `aria-expanded="false"`,
  `x-on:click="toggleEntry"` and a `data-entry-toggle-label` element with `data-collapsed-text` and
  `data-expanded-text`. Its chevron turns over on `aria-expanded`.
- The link to a target entry has `data-entry-target-link` and sits inside its `data-entry` element.
  Without the attribute it counts as an ordinary [navigation](#navigation-feedback): it gets no
  toast of its own, and Back does not return to the entry that held it.
- `partials/entry_target_link.html` also keeps an `href` that works without JavaScript, built from
  `entry.target_changes`, `hx-target` naming the region, `hx-swap="outerHTML"`,
  `hx-sync="this:drop"` and `label` in the link's accessible name. It shows its own loading label
  while it has the `htmx-request` class, because the framework draws no pending state on it.

## Reference page

The DEBUG-only component reference page extends `panel_framework/reference/base.html`, which extends
the default shell. To give the page your own shell, override that template by path. The override
defines two blocks: `head_title`, the page's `<title>` text, and `content`, where the page renders.
