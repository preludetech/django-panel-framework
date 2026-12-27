import datetime
import math
import re
import uuid
import zlib
from collections.abc import Mapping
from dataclasses import dataclass

from django import template
from django.db.models import Model
from django.forms import BoundField
from django.http import HttpRequest
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.safestring import SafeString

from panel_framework.action_placement import (
    render_header_actions as _render_header_actions,
)
from panel_framework.action_placement import render_trigger
from panel_framework.actions import PanelAction
from panel_framework.callouts import callout_tone as _callout_tone
from panel_framework.context import PanelContext
from panel_framework.forms import marked_label as _marked_label
from panel_framework.initials import name_initials
from panel_framework.panels import Panel
from panel_framework.row_keys import RowKey
from panel_framework.scoping import ScopeSwitcher, scope_switcher
from panel_framework.shell_notices import (
    MergedShellNotice,
    ShellNotice,
    resolve_shell_notices,
)
from panel_framework.time_since import seconds_since as _seconds_since
from panel_framework.time_since import time_since_text as _time_since_text
from panel_framework.toasts import toast_level

register = template.Library()

TONES = frozenset({"success", "warning", "error", "info", "muted"})
HEADING_LEVELS = frozenset({"1", "2", "3", "4", "5", "6"})
OFF_FLAG_STRINGS = frozenset({"", "false", "0", "none"})
DEFAULT_REFRESH_LABEL = "Update the fields below"


@register.filter
def tone(value: str) -> str:
    """Map an arbitrary tone value onto one of `c-chip`'s status variants.

    `primary` and `secondary` are chip variants but not tones, so they fall
    back to `muted` along with anything else unrecognised.
    """
    return value if value in TONES else "muted"


register.filter("toast_level", toast_level)


@register.filter
def callout_tone(value: str) -> str:
    """The tone a callout draws for `value`."""
    return _callout_tone(value)


@register.filter
def field_heading(form: object, field_name: str) -> str:
    """The heading a form names for a field in its `field_headings`, or ""."""
    headings: dict[str, str] = getattr(form, "field_headings", {})
    return headings.get(field_name, "")


@register.simple_tag
def marked_label(field: BoundField) -> str:
    """The field's label text, saying when it can stay blank."""
    return _marked_label(field)


@register.simple_tag
def marked_label_tag(field: BoundField) -> SafeString:
    """The field's `<label>`, marked as `marked_label` is, ahead of the form's
    label suffix."""
    return field.label_tag(contents=_marked_label(field))


@register.simple_tag
def marked_legend_tag(field: BoundField) -> SafeString:
    """`marked_label_tag` for a group of controls: the field's `<legend>`."""
    return field.legend_tag(contents=_marked_label(field))


@register.filter
def refresh_label(labels: object, field_name: str) -> str:
    """What the no-JavaScript refresh button of a field says, "" for a field
    that gets no button. `labels` is empty text when the including template
    passes no `refresh_labels`."""
    if not isinstance(labels, Mapping):
        return DEFAULT_REFRESH_LABEL
    return str(labels.get(field_name, DEFAULT_REFRESH_LABEL))


@register.filter
def heading_level(value: str, default: str) -> str:
    """Fall back to `default` unless `value` is a heading level 1-6."""
    return value if str(value) in HEADING_LEVELS else default


@register.filter
def flag(value: bool | int | str | None) -> bool:
    """Read a component's boolean attribute.

    Cotton renders a quoted attribute holding template syntax to a string, so
    `pressed="{{ filter.active }}"` arrives as "False". That string, like
    "false", "0", "none" and "", counts as off here.
    """
    if isinstance(value, str):
        return value.strip().lower() not in OFF_FLAG_STRINGS
    return bool(value)


@register.filter
def clamp_percentage(value: int | float | str | None) -> int:
    """Clamp a percentage to the 0-100 range the progress bar can render.

    Anything that isn't a number (None, "", "nan") renders as 0 rather than
    failing the page.
    """
    if value is None:
        return 0
    try:
        number = float(value)
    except ValueError:
        return 0
    if math.isnan(number):
        return 0
    return int(min(100.0, max(0.0, number)))


@register.filter
def avatar_slot(value: int | str | uuid.UUID) -> int:
    """Pick one of six avatar colour slots for `value`.

    `crc32` (unlike `hash()`) is stable across processes, so the same id
    always lands in the same slot for every request and every worker.
    """
    return zlib.crc32(str(value).encode()) % 6 + 1


@register.filter
def initials(name: str) -> str:
    """Derive avatar initials from the first and last words of `name`.

    One word gives one letter, and an empty name gives none.
    """
    return name_initials(name)


@register.filter
def times(value: int | str | None) -> range:
    """Turn an integer (or a numeric string) into a range for `{% for %}`.

    Anything that isn't an integer gives an empty range.
    """
    if value is None:
        return range(0)
    try:
        return range(int(value))
    except ValueError:
        return range(0)


@register.filter
def seconds_since(value: datetime.datetime) -> int:
    """Whole seconds from `value` to now, for `<c-panel-time-since>`."""
    return _seconds_since(value)


@register.filter
def time_since_text(seconds: int) -> str:
    """An elapsed time in words, for `<c-panel-time-since>`."""
    return _time_since_text(seconds)


@register.simple_tag
def render_panel(panel: Panel, **overrides: object) -> SafeString:
    """Render a bound panel through its own template and context.

    `{% include %}` cannot take a context dict, so this tag is how a template
    renders another panel. It renders against the panel's own request, so
    context processors run as they would for a page. Keyword arguments are
    laid over the panel's own context, for a caller that has taken over
    part of the panel's rendering (an instance page drawing a TabSet's tab
    row in its header band passes tab_nav_in_band=True).
    """
    return render_to_string(
        panel.template_name,
        {**panel.get_context_data(), **overrides},
        request=panel.request,
    )


@register.simple_tag
def render_action(
    action: PanelAction,
    ctx: PanelContext,
    variant: str = "",
    trigger_id: str | None = None,
) -> SafeString:
    """Render an action's trigger for the panel or view whose context is `ctx`.

    `variant` draws the button in that style in place of the action's own.
    `trigger_id` is the button's `id`: htmx returns focus to it after a swap
    that re-renders the trigger. Left out, it is the action's own `trigger_id`;
    blank, the button has none, for a second drawing of the same trigger.

    Its fragment (the form, the confirmation) is rendered separately, only on
    a GET of the action's own URL, so nothing here builds a form or a cascade
    summary.
    """
    context = action.get_trigger_context(ctx)
    if variant:
        context["variant"] = variant
    context["trigger_id"] = action.trigger_id if trigger_id is None else trigger_id
    return render_trigger(action, ctx, context)


@register.simple_tag
def render_header_actions(
    actions: list[PanelAction], ctx: PanelContext, menu_key: str
) -> SafeString:
    """A page or panel header's actions, as buttons and a More menu. Empty when
    there are none."""
    return _render_header_actions(actions, ctx, menu_key)


@register.filter
def row_key(instance: Model) -> str:
    """The `RowKey` naming `instance`, as a row of a list over several models.

    Usage: {{ row.object|row_key }}
    """
    return str(RowKey.of(instance))


@register.simple_tag(takes_context=True)
def resolve_url_path_template(
    context: template.Context, obj: object, url_name: str, path_template: str
) -> str:
    """Build a URL by substituting {attr} placeholders in the path template
    with attribute values from the object, then reversing the URL.

    Usage: {% resolve_url_path_template object "educator_interface:interface" "cohorts/{pk}" %}
    Produces: /educator/cohorts/42

    Merges in request.panel_url_kwargs — the same extra reverse() kwargs a
    hosting view supplies to the menu and breadcrumb builders — so a link
    built from a table cell carries whatever scope segment the current
    request needs, without this tag ever knowing what that segment means.

    `{row_key}` stands for the object's `RowKey`, for a row of a list over
    several models: `app_label.model:pk`.
    """

    def replace_attr(match: re.Match[str]) -> str:
        attr_name = match.group(1)
        if attr_name == "row_key" and isinstance(obj, Model):
            return str(RowKey.of(obj))
        value = obj
        for part in attr_name.split("."):
            value = getattr(value, part)
        if callable(value):
            value = value()
        return str(value)

    path_string = re.sub(r"\{(\w+(?:\.\w+)*)\}", replace_attr, path_template)
    request = context.get("request")
    extra_url_kwargs: dict[str, str] = getattr(request, "panel_url_kwargs", {})
    return reverse(url_name, kwargs={"path_string": path_string, **extra_url_kwargs})


@dataclass(frozen=True)
class PersonDisplay:
    """How a person reads in a list: the name, the line under it, and the
    id that picks their avatar colour."""

    name: str
    secondary: str
    id: str


@register.simple_tag
def person_display(user: object) -> PersonDisplay:
    """The one rule for showing a user as a person, for
    `{% person_display user as person %}`.

    The email is the secondary line only when the user has a first or last
    name; a user shown by their email alone would repeat it. A missing user
    gives an empty display.
    """
    if user is None or user == "":
        return PersonDisplay(name="", secondary="", id="")
    has_name = bool(getattr(user, "first_name", "") or getattr(user, "last_name", ""))
    return PersonDisplay(
        name=str(getattr(user, "display_name", "")),
        secondary=str(getattr(user, "email", "")) if has_name else "",
        id=str(getattr(user, "pk", "")),
    )


@register.simple_tag(name="scope_switcher")
def scope_switcher_tag(request: HttpRequest) -> ScopeSwitcher:
    """What the scope switcher partial draws for `request`'s resolved scope."""
    return scope_switcher(request)


@register.simple_tag
def shell_notices(
    request: HttpRequest | None,
) -> list[ShellNotice | MergedShellNotice]:
    """The shell notices for the request; none without a request."""
    return resolve_shell_notices(request) if request is not None else []
