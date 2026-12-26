"""System checks that validate every `Panel` subclass reachable from the project."""

from __future__ import annotations

import re
from collections.abc import Sequence
from importlib import import_module

from django import forms
from django.apps import AppConfig
from django.conf import settings
from django.contrib.sites.models import Site
from django.core.checks import CheckMessage, Error, Warning
from django.core.exceptions import FieldDoesNotExist
from django.db import models
from django.template import TemplateDoesNotExist, TemplateSyntaxError
from django.utils.module_loading import import_string

from panel_framework.config import PanelFrameworkConfig, config
from panel_framework.field_display import label_for_field
from panel_framework.panels import (
    DataTablePanel,
    EditableListPanel,
    EditorLayout,
    EntryStreamPanel,
    Panel,
)
from panel_framework.tables import (
    TABLE_LAYOUTS,
    DataTable,
    EntryStream,
    filter_key_hint,
    filter_key_message,
    is_valid_filter_key,
    primary_column_of,
)
from panel_framework.templatetags.component_tags import panel_icon

# Deferred: views.py imports panels.py and tables.py, not this module, so
# importing it here carries no cycle.
from panel_framework.views import ListViewConfig, ListViewPanel

_TABLE_KEY_PATTERN = re.compile(r"^[a-z0-9_]+$")

EDITABLE_LIST_PANEL_ERROR_ID = "panel_framework.E009"
EDITOR_LAYOUT_ERROR_ID = "panel_framework.E011"
POLL_SECONDS_ERROR_ID = "panel_framework.E012"
REORDER_TABLE_ERROR_ID = "panel_framework.E013"
TILE_LAYOUT_ERROR_ID = "panel_framework.E014"
EMPTY_MESSAGE_WARNING_ID = "panel_framework.W005"

# Backends that run a task inline or never: Django's own and the django_tasks
# backport's. The backport is optional, so a path that does not import is
# skipped.
_NON_DURABLE_BACKEND_PATHS = (
    "django.tasks.backends.immediate.ImmediateBackend",
    "django.tasks.backends.dummy.DummyBackend",
    "django_tasks.backends.immediate.ImmediateBackend",
    "django_tasks.backends.dummy.DummyBackend",
)

# Every icon name the framework's templates and primitives draw. The framework
# ships a body for each in templates/panel_framework/icons/, and a host's
# override of `c-panel-icon` must draw each one. Names bound at runtime
# (`:name="item.icon"`) are the host's own and are not listed.
REQUIRED_ICON_NAMES: frozenset[str] = frozenset(
    {
        "add",
        "boolean_false",
        "boolean_true",
        "check",
        "close",
        "download",
        "dropdown",
        "error",
        "filter",
        "image",
        "info",
        "loading",
        "menu",
        "more_options",
        "next",
        "open_page",
        "previous",
        "quick_view",
        "reorder",
        "retry",
        "search",
        "settings",
        "sort_asc",
        "sort_desc",
        "sort_neutral",
        "success",
        "trend_down",
        "trend_up",
        "unknown",
        "user",
        "warning",
    }
)


def _importable_classes(paths: Sequence[str]) -> tuple[type, ...]:
    classes: list[type] = []
    for path in paths:
        try:
            imported = import_string(path)
        except ImportError:
            continue
        if isinstance(imported, type):
            classes.append(imported)
    return tuple(classes)


def check_task_backend(
    *,
    app_configs: Sequence[AppConfig] | None,
    databases: Sequence[str] | None = None,
    **kwargs: object,
) -> list[CheckMessage]:
    """Warn when background bulk actions would run inline or not at all."""
    backend = settings.TASKS.get("default", {}).get("BACKEND", "")
    if settings.DEBUG or not backend:
        return []
    try:
        backend_class = import_string(backend)
    except ImportError:
        # Django's own task setup reports a backend that does not import.
        return []
    non_durable = _importable_classes(_NON_DURABLE_BACKEND_PATHS)
    if not (isinstance(backend_class, type) and issubclass(backend_class, non_durable)):
        return []
    return [
        Warning(
            f"TASKS['default'] uses {backend}.",
            hint=(
                "Bulk actions over BULK_BACKGROUND_THRESHOLD rows run as background "
                "tasks and need a durable backend with a worker. Add "
                "panel_framework.W001 to SILENCED_SYSTEM_CHECKS if "
                "this is intended."
            ),
            id="panel_framework.W001",
        )
    ]


def check_icon_names(
    *,
    app_configs: Sequence[AppConfig] | None,
    databases: Sequence[str] | None = None,
    **kwargs: object,
) -> list[CheckMessage]:
    """Report each icon name the framework draws that c-panel-icon cannot."""
    messages: list[CheckMessage] = []
    for name in sorted(REQUIRED_ICON_NAMES):
        hint = f"Make c-panel-icon draw '{name}'. See CUSTOMISING.md#icons."
        try:
            rendered = panel_icon(name)
        except (
            TemplateDoesNotExist,
            TemplateSyntaxError,
            LookupError,
            ValueError,
            OSError,
        ) as error:
            messages.append(
                Error(
                    f"c-panel-icon cannot draw the icon '{name}': {error!r}.",
                    hint=hint,
                    id="panel_framework.E010",
                )
            )
            continue
        if not rendered.strip():
            messages.append(
                Warning(
                    f"c-panel-icon draws nothing for the icon '{name}'.",
                    hint=hint,
                    id="panel_framework.W003",
                )
            )
    return messages


def check_site_resolver(
    *,
    app_configs: Sequence[AppConfig] | None,
    databases: Sequence[str] | None = None,
    **kwargs: object,
) -> list[CheckMessage]:
    """Warn when SITE_ID decides every request's site on a database that
    holds several sites.

    The default resolver follows django.contrib.sites, where SITE_ID wins
    over the request's host, so every site's bulk runs would be recorded
    under one. Counting sites needs the database, which Django offers a
    check only under `migrate` or `check --database`.
    """
    default = PanelFrameworkConfig.declared_settings[
        "PANEL_FRAMEWORK_SITE_RESOLVER"
    ].default
    resolver = config.PANEL_FRAMEWORK_SITE_RESOLVER
    site_id = getattr(settings, "SITE_ID", None)
    if databases is None or site_id is None or resolver != default:
        return []
    if not any(Site.objects.using(alias).count() > 1 for alias in databases):
        return []
    return [
        Warning(
            f"SITE_ID = {site_id!r} decides the site of every bulk-action "
            "run, but the database holds several sites.",
            hint=(
                "Set PANEL_FRAMEWORK_SITE_RESOLVER to a resolver that reads the "
                "request's host, or add panel_framework.W002 to "
                "SILENCED_SYSTEM_CHECKS if every request really is one site."
            ),
            id="panel_framework.W002",
        )
    ]


SHELL_PARENT_PROCESSOR = "panel_framework.context_processors.shell_parent"


def check_shell_parent_processor(
    *,
    app_configs: Sequence[AppConfig] | None,
    databases: Sequence[str] | None = None,
    **kwargs: object,
) -> list[CheckMessage]:
    """Without the processor the setting is silently ignored: every page
    renders inside the package document instead of the host's."""
    default = PanelFrameworkConfig.declared_settings[
        "PANEL_FRAMEWORK_SHELL_PARENT"
    ].default
    if default == config.PANEL_FRAMEWORK_SHELL_PARENT:
        return []
    for backend in settings.TEMPLATES:
        processors = backend.get("OPTIONS", {}).get("context_processors", [])
        if SHELL_PARENT_PROCESSOR in processors:
            return []
    return [
        Warning(
            "PANEL_FRAMEWORK_SHELL_PARENT is set but no template backend runs "
            f"{SHELL_PARENT_PROCESSOR}.",
            hint=(
                f"Add {SHELL_PARENT_PROCESSOR!r} to "
                "TEMPLATES[...]['OPTIONS']['context_processors']."
            ),
            id="panel_framework.W004",
        )
    ]


def check_panels(
    *,
    app_configs: Sequence[AppConfig] | None,
    databases: Sequence[str] | None = None,
    **kwargs: object,
) -> list[CheckMessage]:
    """Validate every `Panel` and `ListViewConfig` subclass reachable from
    `settings.ROOT_URLCONF`.

    Importing the root URLconf first ensures every consumer's panel module has
    run and registered its subclasses, since the framework keeps no registry
    of its own.
    """
    import_module(settings.ROOT_URLCONF)
    errors: list[CheckMessage] = []
    for panel_class in _all_subclasses(Panel):
        errors.extend(panel_errors(panel_class))
        errors.extend(editable_list_panel_errors(panel_class))
        errors.extend(poll_seconds_errors(panel_class))
        errors.extend(table_key_errors(panel_class))
        errors.extend(filter_key_errors(panel_class))
        errors.extend(default_sort_errors(panel_class))
    for layout_class in _all_subclasses(EditorLayout):
        errors.extend(editor_layout_errors(layout_class))
    for config_class in _all_subclasses(ListViewConfig):
        errors.extend(poll_seconds_errors(config_class))
        errors.extend(table_key_errors(config_class))
        errors.extend(filter_key_errors(config_class))
        errors.extend(default_sort_errors(config_class))
    for table_class in _tables_to_check():
        errors.extend(reorder_errors(table_class))
        errors.extend(tile_layout_errors(table_class))
        errors.extend(empty_message_warnings(table_class))
    return errors


def _all_subclasses(base: type) -> list[type]:
    """Every subclass reachable from `base` itself, without duplicates."""
    seen: dict[type, None] = {}
    stack = list(base.__subclasses__())
    while stack:
        subclass = stack.pop()
        if subclass in seen:
            continue
        seen[subclass] = None
        stack.extend(subclass.__subclasses__())
    return list(seen)


def panel_errors(panel_class: type[Panel]) -> list[CheckMessage]:
    """Validate one Panel subclass's `fields`, `model` and `children` declarations."""
    errors: list[CheckMessage] = []
    # Only some panels (InstanceDetailsPanel and its kind) declare fields.
    fields: list[str] = getattr(panel_class, "fields", [])
    model = panel_class.model

    if fields and model is None:
        errors.append(
            Error(
                f"{panel_class.__name__} declares fields but no model.",
                hint=f"Set {panel_class.__name__}.model.",
                id="panel_framework.E002",
                obj=panel_class,
            )
        )
    elif model is not None:
        for i, name in enumerate(fields):
            try:
                label_for_field(name, model)
            except AttributeError:
                errors.append(
                    Error(
                        f"{panel_class.__name__}.fields[{i}] refers to '{name}', "
                        f"which is not a field, property or method on "
                        f"'{model._meta.label}'.",
                        hint="Use a field name or a '__' path through relations.",
                        id="panel_framework.E001",
                        obj=panel_class,
                    )
                )

    children: dict[str, object] = dict(panel_class.children)
    for key, value in children.items():
        if not (isinstance(value, type) and issubclass(value, Panel)):
            errors.append(
                Error(
                    f"{panel_class.__name__}.children['{key}'] is not a Panel subclass.",
                    id="panel_framework.E003",
                    obj=panel_class,
                )
            )

    return errors


def poll_seconds_errors(
    panel_class: type[Panel] | type[ListViewConfig],
) -> list[CheckMessage]:
    """Validate `poll_seconds` on one Panel or ListViewConfig subclass: None, or a positive
    integer. A zero, a negative number or a float would poll in a tight loop
    or never."""
    seconds = panel_class.poll_seconds
    if seconds is None:
        return []
    if isinstance(seconds, int) and not isinstance(seconds, bool) and seconds > 0:
        return []
    return [
        Error(
            f"{panel_class.__name__} has poll_seconds {seconds!r}.",
            hint="Set poll_seconds to None or an integer greater than 0.",
            id=POLL_SECONDS_ERROR_ID,
            obj=panel_class,
        )
    ]


#: The framework's own table panels, which declare no `table_key` or
#: `data_table`: a subclass or the request binds them.
_UNBOUND_TABLE_PANELS = (DataTablePanel, ListViewPanel, EntryStreamPanel)


def table_key_errors(cls: type) -> list[CheckMessage]:
    """Validate `table_key` on one `DataTablePanel` or `ListViewConfig`
    subclass, and — for a container — that its descendant `DataTablePanel`s
    don't share one with each other.

    Called once per class `check_panels` finds, so a `DataTablePanel` and a
    `ListViewConfig` are each checked on their own terms: a `DataTablePanel`
    always needs one (the framework's own, `_UNBOUND_TABLE_PANELS`, excepted;
    `ListViewPanel`'s key comes from the `ListViewConfig` it binds to at request
    time), while a
    `ListViewConfig` needs one only when it declares `list_view`.
    """
    errors: list[CheckMessage] = []
    if issubclass(cls, ListViewConfig) and cls.list_view is not None:
        errors.extend(_check_table_key_format(cls, getattr(cls, "table_key", None)))
    if issubclass(cls, Panel):
        if issubclass(cls, DataTablePanel) and cls not in _UNBOUND_TABLE_PANELS:
            errors.extend(_check_table_key_format(cls, getattr(cls, "table_key", None)))
        if cls.children:
            errors.extend(_check_no_duplicate_table_keys(cls))
    return errors


def _check_table_key_format(cls: type, table_key: str | None) -> list[CheckMessage]:
    if not table_key:
        return [
            Error(
                f"{cls.__name__} has no table_key.",
                hint="Set a table_key of lowercase letters, digits and underscores.",
                id="panel_framework.E004",
                obj=cls,
            )
        ]
    if not _TABLE_KEY_PATTERN.fullmatch(table_key):
        return [
            Error(
                f"{cls.__name__}.table_key '{table_key}' must match "
                f"'{_TABLE_KEY_PATTERN.pattern}'.",
                hint="Use only lowercase letters, digits and underscores.",
                id="panel_framework.E005",
                obj=cls,
            )
        ]
    return []


def _descendant_table_keys(panel_class: type[Panel]) -> list[str]:
    """Every table_key of a DataTablePanel reachable from `panel_class`'s
    `children`, walked recursively, in the order encountered."""
    keys: list[str] = []
    children: dict[str, object] = dict(panel_class.children)
    for child_class in children.values():
        if not (isinstance(child_class, type) and issubclass(child_class, Panel)):
            continue  # Not a Panel subclass at all: already reported as E003.
        if issubclass(child_class, DataTablePanel):
            table_key = getattr(child_class, "table_key", None)
            if table_key:
                keys.append(table_key)
        if child_class.children:
            keys.extend(_descendant_table_keys(child_class))
    return keys


def _check_no_duplicate_table_keys(panel_class: type[Panel]) -> list[CheckMessage]:
    keys = _descendant_table_keys(panel_class)
    duplicates = sorted({key for key in keys if keys.count(key) > 1})
    if not duplicates:
        return []
    return [
        Error(
            f"{panel_class.__name__}'s descendant tables share the key(s) "
            f"{', '.join(duplicates)}.",
            hint="Give each DataTablePanel a unique table_key within one container.",
            id="panel_framework.E006",
            obj=panel_class,
        )
    ]


def _reachable_data_table(cls: type) -> type[DataTable] | None:
    """The `DataTable` `cls` binds, if any: a `ListViewConfig`'s `list_view`
    or a `DataTablePanel`'s `data_table`. `None` for every other class, and
    for the `DataTablePanel`s that declare none of their own."""
    if issubclass(cls, ListViewConfig) and cls.list_view is not None:
        return cls.list_view
    if (
        issubclass(cls, Panel)
        and issubclass(cls, DataTablePanel)
        and cls not in _UNBOUND_TABLE_PANELS
    ):
        return getattr(cls, "data_table", None)
    return None


def filter_key_errors(cls: type) -> list[CheckMessage]:
    """Validate every filter key a `DataTable` reachable from `cls` declares.

    Called on the same classes `table_key_errors` is, so a `DataTablePanel`
    and a `ListViewConfig` sharing one `DataTable` each report the same
    error, the way `panel_errors` repeats a fields error for two panels
    sharing a model.
    """
    data_table = _reachable_data_table(cls)
    if data_table is None:
        return []
    errors: list[CheckMessage] = []
    for table_filter in data_table.get_filters():
        if is_valid_filter_key(table_filter.key):
            continue
        errors.append(
            Error(
                filter_key_message(
                    f"{cls.__name__}'s {data_table.__name__}", table_filter.key
                ),
                hint=filter_key_hint(),
                id="panel_framework.E007",
                obj=cls,
            )
        )
    return errors


def default_sort_errors(cls: type) -> list[CheckMessage]:
    """Validate the `default_sort` of the `DataTable` reachable from `cls`:
    it must name a field one of the table's sortable columns sorts by, or a
    header would never read as sorted and the first click would repeat the
    order on screen."""
    data_table = _reachable_data_table(cls)
    if data_table is None or not data_table.default_sort:
        return []
    sort_field = data_table.default_sort.removeprefix("-")
    sortable_fields = {
        column.sort_field for column in data_table.get_columns() if column.sortable
    }
    if sort_field in sortable_fields:
        return []
    return [
        Error(
            f"{cls.__name__}'s {data_table.__name__} declares default_sort "
            f"'{data_table.default_sort}', but no sortable column sorts by "
            f"'{sort_field}'.",
            hint="Use the sort_field of a sortable column, with a leading '-' "
            "for descending.",
            id="panel_framework.E008",
            obj=cls,
        )
    ]


def _tables_to_check() -> list[type[DataTable]]:
    """Every table a panel or list config names, plus every `DataTable`
    subclass with no subclasses of its own, which reaches a table only a list
    tab names. A shared base that nothing names is left out: it may rely on
    attributes that only its subclasses set."""
    bound = [
        table
        for base in (Panel, ListViewConfig)
        for cls in _all_subclasses(base)
        if (table := _reachable_data_table(cls)) is not None
    ]
    leaves = [
        table for table in _all_subclasses(DataTable) if not table.__subclasses__()
    ]
    return list(dict.fromkeys([*bound, *leaves]))


def reorder_errors(table: type[DataTable]) -> list[CheckMessage]:
    """Report what a table with `reorder_action` declares that contradicts a
    stored order: another way to sort the rows, or rows nested under a group,
    where "before" and "after" have no single order to act on."""
    if not table.reorder_action:
        return []
    offences: list[str] = []
    if any(column.sortable for column in table.get_columns()):
        offences.append("has a sortable column")
    if table.default_sort:
        offences.append("has a default_sort")
    if table.has_child_rows:
        offences.append("sets has_child_rows")
    return [
        Error(
            f"{table.__name__} sets reorder_action and {offence}.",
            hint="A reorderable table shows its rows in their stored order, in "
            "one flat list. Remove that declaration or reorder_action.",
            id=REORDER_TABLE_ERROR_ID,
            obj=table,
        )
        for offence in offences
    ]


def tile_layout_errors(table: type[DataTable]) -> list[CheckMessage]:
    """Report a `layouts` that names no layout or an unknown one, and, on a
    table that lists "tiles", what a tile cannot be built from or cannot
    show."""
    known = [name for name, _label in TABLE_LAYOUTS]
    offences: list[str] = []
    if not table.layouts:
        offences.append("has an empty layouts")
    offences.extend(
        f"lists an unknown layout '{name}'"
        for name in table.layouts
        if name not in known
    )
    if "tiles" in table.layouts:
        if table.get_tile is DataTable.get_tile:
            offences.append("lists tiles without a get_tile")
        primary_column = primary_column_of(table.get_columns())
        if primary_column is None or not primary_column.is_link:
            offences.append("lists tiles but its primary column is not a link")
        if table.reorder_action:
            offences.append("lists tiles and sets reorder_action")
        if table.has_child_rows:
            offences.append("lists tiles and sets has_child_rows")
        if table.get_row_template_name is not DataTable.get_row_template_name:
            offences.append("lists tiles and overrides get_row_template_name")
    return [
        Error(
            f"{table.__name__} {offence}.",
            hint=f"layouts holds {' and/or '.join(map(repr, known))}. A tile is "
            "one record's get_tile picture under its primary column's link, so "
            "it has no handle, child rows or note rows.",
            id=TILE_LAYOUT_ERROR_ID,
            obj=table,
        )
        for offence in offences
    ]


def empty_message_warnings(table: type[DataTable]) -> list[CheckMessage]:
    """Warn about a table that words no `empty_message`, so its "nothing yet"
    state can only name its rows. A table with an empty-state template of its
    own says what it likes there, and `EntryStream` itself is a base no page
    shows."""
    own_template = table.empty_state_template_name not in (
        None,
        DataTable.empty_state_template_name,
    )
    if table.empty_message.strip() or own_template or table is EntryStream:
        return []
    return [
        Warning(
            f"{table.__name__} has a blank empty_message.",
            hint=(
                f"Set {table.__name__}.empty_message to say what the list holds "
                "when it has nothing yet."
            ),
            id=EMPTY_MESSAGE_WARNING_ID,
            obj=table,
        )
    ]


def editor_layout_errors(panel_class: type[Panel]) -> list[CheckMessage]:
    """Validate one EditorLayout subclass's `children` keys.

    Each key names the area its child fills. A key outside the areas would
    never render, and with no `main` the layout hides itself entirely, so
    both are caught here instead of showing up as an empty page.
    """
    if not issubclass(panel_class, EditorLayout) or panel_class is EditorLayout:
        return []
    allowed = ", ".join(f"'{area}'" for area in EditorLayout.AREAS)
    errors: list[CheckMessage] = [
        Error(
            f"{panel_class.__name__}.children has the key '{key}', which is not "
            f"an editor layout area.",
            hint=f"Use only these keys: {allowed}.",
            id=EDITOR_LAYOUT_ERROR_ID,
            obj=panel_class,
        )
        for key in panel_class.children
        if key not in EditorLayout.AREAS
    ]
    if "main" not in panel_class.children:
        errors.append(
            Error(
                f"{panel_class.__name__}.children has no 'main' area.",
                hint="Add a 'main' child: without one the layout never shows.",
                id=EDITOR_LAYOUT_ERROR_ID,
                obj=panel_class,
            )
        )
    return errors


def _editable_list_error(
    panel_class: type[Panel], message: str, hint: str
) -> CheckMessage:
    return Error(
        f"{panel_class.__name__} {message}",
        hint=hint,
        id=EDITABLE_LIST_PANEL_ERROR_ID,
        obj=panel_class,
    )


def _editable_list_form_errors(
    panel_class: type[EditableListPanel],
) -> list[CheckMessage]:
    form_class = getattr(panel_class, "form_class", None)
    if not (isinstance(form_class, type) and issubclass(form_class, forms.ModelForm)):
        return [
            _editable_list_error(
                panel_class,
                "has no form_class that is a ModelForm subclass.",
                f"Set {panel_class.__name__}.form_class to a ModelForm.",
            )
        ]
    parent_field = getattr(panel_class, "parent_field", None)
    try:
        field = form_class._meta.model._meta.get_field(parent_field or "")
    except FieldDoesNotExist:
        field = None
    if not isinstance(field, models.ForeignKey):
        return [
            _editable_list_error(
                panel_class,
                f"has parent_field '{parent_field}', which is not a ForeignKey "
                f"on '{form_class._meta.model._meta.label}'.",
                "Set parent_field to the ForeignKey that points an entry at its parent.",
            )
        ]
    if parent_field in form_class.base_fields:
        return [
            _editable_list_error(
                panel_class,
                f"has a form that lists the parent field '{parent_field}'.",
                "Remove it from the form's fields: the panel sets the parent itself.",
            )
        ]
    return []


def editable_list_panel_errors(panel_class: type[Panel]) -> list[CheckMessage]:
    """Validate one EditableListPanel subclass's form, parent field, cap,
    refresh events and layout.

    A subclass that overrides get_form_class() resolves its form per
    request, and a check has no bound panel to call it on, so the form
    conditions are skipped for it.
    """
    if (
        not issubclass(panel_class, EditableListPanel)
        or panel_class is EditableListPanel
    ):
        return []
    errors: list[CheckMessage] = []
    if panel_class.get_form_class is EditableListPanel.get_form_class:
        errors.extend(_editable_list_form_errors(panel_class))
    max_entries = panel_class.max_entries
    if max_entries is not None and (
        isinstance(max_entries, bool)
        or not isinstance(max_entries, int)
        or max_entries <= 0
    ):
        errors.append(
            _editable_list_error(
                panel_class,
                f"has max_entries {max_entries!r}.",
                "Set max_entries to None or an integer greater than 0.",
            )
        )
    if not panel_class.refresh_events:
        # Add, edit and remove send these events; with none, the list on
        # screen never shows the change.
        errors.append(
            _editable_list_error(
                panel_class,
                "has no refresh_events.",
                "Set refresh_events to the event its add, edit and remove "
                "send, so the list refreshes after each change.",
            )
        )
    if panel_class.layout not in ("list", "table"):
        errors.append(
            _editable_list_error(
                panel_class,
                f"has layout {panel_class.layout!r}.",
                "Set layout to 'list' or 'table'.",
            )
        )
    return errors
