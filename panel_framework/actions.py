from __future__ import annotations

import json
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from typing import Literal, Protocol, cast
from urllib.parse import urlencode, urlsplit, urlunsplit

from django import forms
from django.contrib import messages
from django.core.exceptions import (
    NON_FIELD_ERRORS,
    ImproperlyConfigured,
    ValidationError,
)
from django.db import transaction
from django.db.models import Model, QuerySet
from django.db.models.deletion import ProtectedError, RestrictedError
from django.http import (
    Http404,
    HttpRequest,
    HttpResponse,
    HttpResponseNotAllowed,
    HttpResponseRedirect,
)
from django.shortcuts import get_object_or_404, render
from django.template.loader import render_to_string

from panel_framework.context import PanelContext
from panel_framework.editable_list import EditableList
from panel_framework.events import build_hx_trigger
from panel_framework.forms import ReasonForm, SearchChoiceField
from panel_framework.return_url import is_fragment_path, validated_return_url
from panel_framework.row_keys import RowKey
from panel_framework.toasts import (
    UndoButton,
    drop_queued_on_error,
    forget_queued_success,
    offer_undo,
    queue_success,
)
from panel_framework.undo import UNDO_TOKEN_PARAM, Undo, undo_token
from panel_framework.widgets import (
    SEARCH_SUFFIX,
    PanelClearableFileInput,
    SearchChoiceInput,
)

__all__ = [
    "ADD_ANOTHER_BUTTON",
    "AFTER_FIELDS_ID",
    "CHOOSE_AGAIN_MESSAGE",
    "FRAMEWORK_TRIGGER_TEMPLATES",
    "INLINE_FORM_TEMPLATE",
    "REFRESH_SUBMIT_NAME",
    "ConfirmAction",
    "CreateInstanceAction",
    "DeleteAction",
    "EditAction",
    "EditableListAddAction",
    "EditableListEditAction",
    "EditableListRemoveAction",
    "EditableListReorderAction",
    "FormPanelAction",
    "HelpAction",
    "ModalPanelAction",
    "PanelAction",
    "PostOnClickAction",
    "ReasonMixin",
    "RefreshScope",
    "ReorderRowAction",
    "SuccessMessageMixin",
    "changed_response",
    "count_noun",
    "count_phrase",
    "current_page_within",
    "denied_response",
    "field_error_count",
    "form_fragment_context",
    "join_prose",
    "navigation_response",
    "refusal_response",
]

#: What a refresh field's change re-renders: the whole dialog body, or only the
#: region after the fields.
RefreshScope = Literal["dialog", "after_fields"]

CHOOSE_AGAIN_MESSAGE = "Choose the file again. It is not kept when the form has errors."

#: The submit button that adds the entry and reopens the dialog empty. A form
#: dialog offers it ahead of its plain "Add" button.
ADD_ANOTHER_BUTTON: dict[str, str] = {
    "label": "Add and add another",
    "variant": "secondary",
    "name": "action",
    "value": "add_another",
    "loading_text": "Adding…",
}

#: The name of the submit that re-renders a dialog with the choice made so far
#: and runs nothing. A `<noscript>` button after each `refresh_on_change` field
#: carries it, standing in for the change event JavaScript listens for. It is
#: prefixed so no form field can share it.
REFRESH_SUBMIT_NAME = "__refresh"

#: The id of the region a `FormPanelAction` renders after its fields when it has an
#: `after_fields_template`. A `refresh_scope` of `"after_fields"` swaps this element alone.
AFTER_FIELDS_ID = "app-modal-after-fields"

_BUTTON_TRIGGER_TEMPLATE = "panel_framework/partials/action_button.html"
_POST_TRIGGER_TEMPLATE = "panel_framework/partials/post_trigger.html"
_MODAL_TRIGGER_TEMPLATE = "panel_framework/partials/modal_trigger.html"

#: The trigger templates the framework draws itself. An action with any other
#: one names its own menu item template too.
FRAMEWORK_TRIGGER_TEMPLATES = frozenset(
    {_BUTTON_TRIGGER_TEMPLATE, _POST_TRIGGER_TEMPLATE, _MODAL_TRIGGER_TEMPLATE}
)


def _model_capability(model: type[Model] | Model, verb: str) -> str:
    """The capability string for `verb`-ing `model`, in `app_label.codename` form."""
    meta = model._meta
    return f"{meta.app_label}.{verb}_{meta.model_name}"


def navigation_response(path: str) -> HttpResponse:
    """204 that closes the modal and navigates the main content to `path`."""
    response = HttpResponse(status=204)
    response["HX-Trigger"] = build_hx_trigger({}, close_modal=True)
    response["HX-Location"] = json.dumps(
        {"path": path, "target": "#main-content", "swap": "outerHTML"}
    )
    return response


def current_page_within(
    request: HttpRequest, root: str, *, keep_query: bool = False
) -> str:
    """The path of the page the request was made from, when it lies
    under `root`; otherwise `root`. A browser with JavaScript off sends no
    header, so the page is the request's `next`; so is the page under a dialog
    opened at its own address, such as in a new tab. The header is
    client-supplied, so only its path is used and only within the page the
    action belongs to. Its host is not checked: a proxy that rewrites Host
    would fail that check for every request, and the path alone names nothing
    off-site.

    `keep_query` adds the page's query, so its tables keep their page, sort
    and filters. Leave it off when the action removes what the query names."""
    current = request.headers.get("HX-Current-URL")
    if current is None or is_fragment_path(urlsplit(current).path):
        current = validated_return_url(request, root)
    parts = urlsplit(current)
    path = parts.path
    if not (path == root or path.startswith(root.rstrip("/") + "/")):
        return root
    return urlunsplit(("", "", path, parts.query if keep_query else "", ""))


def changed_response(
    events: dict[str, list[str]], *, close_modal: bool = True
) -> HttpResponse:
    """204 that fires the domain events and, unless `close_modal` is False,
    closes the modal."""
    response = HttpResponse(status=204)
    response["HX-Trigger"] = build_hx_trigger(events, close_modal=close_modal)
    return response


def refusal_response(
    ctx: PanelContext, *, title: str, message: str, status: int = 422
) -> HttpResponse:
    """A message dialog saying a change was not made, and why."""
    return render(
        ctx.request,
        "panel_framework/modal/message.html",
        {"title": title, "message": message},
        status=status,
    )


def count_phrase(count: int, singular: object, plural: object) -> str:
    """A count and a noun, singular for exactly one."""
    return f"{count} {singular if count == 1 else plural}"


def count_noun(model: type[Model], count: int) -> str:
    """A count and the model's name, singular for exactly one."""
    return count_phrase(
        count, model._meta.verbose_name, model._meta.verbose_name_plural
    )


def join_prose(parts: list[str]) -> str:
    """Run a list into readable prose: a, then a and b, then a, b and c."""
    if len(parts) < 2:
        return "".join(parts)
    return f"{', '.join(parts[:-1])} and {parts[-1]}"


class _Row(Protocol):
    """What a row action needs of a row, a model instance or not."""

    @property
    def pk(self) -> object: ...


class PanelAction:
    """A button on a panel, list or instance view, and what submitting it does.

    It renders through `template_name` with `get_context_data(ctx)`, and its
    URL is the owner's `ctx.base_url` plus `/__actions/<action_name>`.
    """

    label: str = ""
    variant: str = "secondary"
    action_name: str = ""
    #: Where the action shows on a row or in a header: as a button, or in the menu.
    show: Literal["always", "menu"] = "always"
    #: The action removes, disconnects or revokes something. On a row or in a header
    #: it is always in the menu, whatever `show` says. Never read from a variant.
    destructive: bool = False
    #: The trigger's `aria-label`, for a label that does not say what it acts
    #: on. It starts with the visible label, so the name still matches what is
    #: on screen. Empty gives the button none.
    accessible_name: str = ""
    #: The trigger's `id`, for code that has to name the button, such as a
    #: `data-refocus-id`. Empty gives it none. It is for an action whose
    #: trigger renders once on a page.
    trigger_id: str = ""
    #: Rendered by {% render_action %} from get_trigger_context(ctx): cheap,
    #: never form- or cascade-related.
    trigger_template_name: str = _BUTTON_TRIGGER_TEMPLATE
    #: The action's fragment, rendered only by _handle_action on GET, from
    #: get_context_data(ctx). An action that only takes a POST leaves it None.
    template_name: str | None = None
    #: The template that draws the action in a menu. None: the framework's, which
    #: an action with its own `trigger_template_name` cannot use.
    menu_item_template_name: str | None = None
    #: The capability this action asks about, or None to allow it whenever
    #: the config lets the action render at all.
    capability: str | None = None
    #: Domain events this action's mutation fires on success. An action whose
    #: mutation touches an entity other than its own instance overrides
    #: get_success_events instead of relying on the default mapping.
    success_events: tuple[str, ...] = ()
    #: False for a row-scoped action: it still resolves on its panel's URL,
    #: but its trigger renders per row (the panel exposes its URL through
    #: `row_action_urls`) rather than in the panel's footer.
    renders_in_footer: bool = True
    #: True for an add/create action (Add, Create, Register, Import, New): its
    #: trigger renders in the panel header, beside the heading, instead of the
    #: footer. Read only while `renders_in_footer` is True; a page header
    #: still renders it like any other panel-level action.
    renders_in_header: bool = False
    #: True for an action that adds a record to the table it sits with. While
    #: that table has nothing yet, its empty state offers the action too, when
    #: it is the only one, `renders_in_footer` is True and it has no disabled
    #: reason.
    creates_record: bool = False
    #: The request parameter naming the row a row-scoped action acts on.
    row_param: str | None = None
    #: The one model this row action acts on, for a list over several models.
    #: Set, the row parameter carries a `RowKey` instead of a pk, and a key
    #: for any other model is a 404, so the action limits itself to the rows
    #: of one model. `get_row_queryset` then returns that model's rows.
    row_model: type[Model] | None = None

    def get_row_queryset(self, ctx: PanelContext) -> QuerySet[Model]:
        """The rows this action may act on, already narrowed to what the
        request may reach. It has no default: a row action must state its
        scope, so the lookup never runs against an unscoped manager."""
        raise NotImplementedError

    def get_row(self, ctx: PanelContext) -> object:
        """The row `row_param` names, from `find_row`, asked once per request.
        The parameter is read from the body of a POST or else the query
        string."""
        if self.row_param is None:
            raise ImproperlyConfigured(f"{type(self).__name__} sets no row_param.")
        # A post-on-click button posts to the row URL with an empty body, so
        # the row parameter is in the query string; a form posts it as a
        # hidden input in the body, which wins.
        value = ""
        if ctx.request.method == "POST":
            value = ctx.request.POST.get(self.row_param, "")
        value = value or ctx.request.GET.get(self.row_param, "")
        return ctx.once(
            (type(self), ctx.base_url, self.row_param, value),
            lambda: self.find_row(ctx, value),
        )

    def find_row(self, ctx: PanelContext, key: str) -> object:
        """The row `key`, the row parameter's value, names. By default the row
        of `get_row_queryset` with that pk, and a missing, malformed or
        out-of-scope value is a 404. An action over rows that are not model
        instances, the computed rows of a sequence table, overrides it: it
        answers with any object that has a `pk`, raises `Http404` for a key
        that names no row the request may reach, and narrows to that reach
        itself. `key` is request input, and empty when none was sent."""
        pk = self._row_pk(key)
        # A value the pk field cannot parse is the same miss as an unknown one.
        try:
            return get_object_or_404(self.get_row_queryset(ctx), pk=pk)
        except (ValueError, ValidationError):
            raise Http404 from None

    def get_row_object(self, ctx: PanelContext) -> Model:
        """`get_row`, typed for an action whose rows are model instances."""
        return cast(Model, self.get_row(ctx))

    def _row_pk(self, value: str) -> str:
        """The pk the row parameter's `value` names. The value itself for a
        list over one model; for `row_model`, the pk of a key for that model."""
        if self.row_model is None:
            return value
        try:
            key = RowKey.parse(value)
        except ValueError:
            raise Http404 from None
        if not key.names(self.row_model):
            raise Http404
        return key.pk

    def get_hidden_fields(self, ctx: PanelContext) -> dict[str, str]:
        """Row parameters the submit needs, posted as hidden inputs: the row
        `row_param` names, for a row-scoped action."""
        if self.row_param is None:
            return {}
        return {self.row_param: self.get_row_value(self.get_row(ctx))}

    def get_row_value(self, row: object) -> str:
        """The value `row_param` carries to name `row`."""
        if self.row_model:
            return str(RowKey.of(cast(Model, row)))
        return str(cast(_Row, row).pk)

    @property
    def opens_dialog(self) -> bool:
        """Its control opens a dialog. False: the control posts. A subclass may
        set it as a class attribute."""
        return self.trigger_template_name == _MODAL_TRIGGER_TEMPLATE

    def get_capability(self, ctx: PanelContext) -> str | None:
        return self.capability

    def permission_object(self, ctx: PanelContext) -> Model | None:
        """The object a capability is asked about: the instance, or, on a
        list-level action, the list's own scope."""
        return ctx.scope_object()

    def has_permission(self, ctx: PanelContext) -> bool:
        capability = self.get_capability(ctx)
        if capability is None:
            return True
        scope = self.permission_object(ctx)
        if scope is None:
            return False
        return ctx.config.has_capability(ctx.request, capability, scope)

    def is_offered(self, ctx: PanelContext) -> bool:
        """Whether the trigger renders. An action that is permitted but not
        offered still resolves, so a stale submit reaches handle_submit and
        is refused with a reason instead of a 404."""
        return True

    def is_available(self, ctx: PanelContext) -> bool:
        """Whether the trigger renders for this request: permitted and offered."""
        return self.has_permission(ctx) and self.is_offered(ctx)

    def get_disabled_reason(self, ctx: PanelContext) -> str:
        """Why the trigger is drawn disabled, shown beside it, or empty for a
        working trigger. It changes only the trigger: a request to the action's
        URL still reaches the action, whose submit does its own checks."""
        return ""

    def is_offered_for_row(self, ctx: PanelContext, row: object) -> bool:
        """Whether `row` draws the action. An action that is permitted but not
        offered still resolves, so a stale submit reaches handle_submit and
        is refused with a reason instead of a 404. It is called once per
        action per row, so an override reads the loaded row and runs no
        query."""
        return True

    def acts_on(self, row: object) -> bool:
        """Whether `row` is of `row_model`. True for every row when there is
        none."""
        if self.row_model is None:
            return True
        return isinstance(row, Model) and RowKey.of(row).names(self.row_model)

    def get_success_events(self, instance: Model | None) -> dict[str, list[str]]:
        ids = []
        if instance is not None:
            ids = [str(RowKey.of(instance) if self.row_model else instance.pk)]
        return {name: list(ids) for name in self.success_events}

    def get_action_url(self, ctx: PanelContext) -> str:
        return f"{ctx.base_url}/__actions/{self.action_name}"

    def get_trigger_context(self, ctx: PanelContext) -> dict[str, object]:
        action_url = self.get_action_url(ctx)
        return {
            "label": self.label,
            "variant": self.variant,
            "action_url": action_url,
            "aria_label": self.accessible_name,
            "disabled_reason": self.get_disabled_reason(ctx),
            # Unique per action, and free of the whitespace that would split
            # an `aria-describedby` value.
            "disabled_reason_id": f"disabled-reason{action_url.replace('/', '-')}",
        }

    def get_row_action_url(self, ctx: PanelContext, row: object) -> str:
        """The action's URL with `row_param` naming `row`."""
        if self.row_param is None:
            raise ImproperlyConfigured(f"{type(self).__name__} sets no row_param.")
        query = urlencode({self.row_param: self.get_row_value(row)})
        return f"{self.get_action_url(ctx)}?{query}"

    def get_row_trigger_context(
        self, ctx: PanelContext, row: object, row_label: str
    ) -> dict[str, object]:
        """`get_trigger_context` for one row: its URL, and a name that says which row."""
        return {
            **self.get_trigger_context(ctx),
            "action_url": self.get_row_action_url(ctx, row),
            "aria_label": f"{self.accessible_name or self.label}: {row_label}",
        }

    def get_menu_item_template_name(self) -> str:
        """The template that draws the action in a menu."""
        if self.menu_item_template_name:
            return self.menu_item_template_name
        if self.trigger_template_name not in FRAMEWORK_TRIGGER_TEMPLATES:
            raise ImproperlyConfigured(
                f"{type(self).__name__} has its own trigger_template_name, so it "
                "must set menu_item_template_name to be drawn in a menu."
            )
        if self.opens_dialog:
            return "panel_framework/partials/modal_menu_item.html"
        return "panel_framework/partials/post_menu_item.html"

    def get_context_data(self, ctx: PanelContext) -> dict[str, object]:
        return self.get_trigger_context(ctx)

    def render_fragment(self, ctx: PanelContext) -> HttpResponse:
        """The response to a GET: the action's template with its context. An
        action that can refuse the dialog before it opens overrides this. An
        action with no template only takes a POST."""
        if self.template_name is None:
            return HttpResponseNotAllowed(["POST"])
        return render(
            ctx.request, self.get_fragment_template_name(), self.get_context_data(ctx)
        )

    def get_fragment_template_name(self) -> str:
        if self.template_name is None:
            raise ImproperlyConfigured(
                f"{type(self).__name__} has no template_name, so it has no "
                "fragment to render."
            )
        return self.template_name

    def handle_submit(self, ctx: PanelContext) -> HttpResponse:
        """Process action submission. Override in subclasses."""
        raise NotImplementedError


def field_error_count(form: forms.BaseForm) -> int:
    """How many fields of a bound form carry an error."""
    return sum(1 for name in form.errors if name != NON_FIELD_ERRORS)


def form_fragment_context(
    form: forms.BaseForm,
    *,
    form_title: str,
    action_url: str,
    submit_buttons: list[dict[str, str]],
    empty_message: str | None = None,
    autofocus: bool = True,
    refresh_fields: tuple[str, ...] = (),
    refresh_labels: Mapping[str, str] | None = None,
) -> dict[str, object]:
    """Mark the form's first visible field for autofocus and build the
    context `modal/form.html` renders.

    Skipped when the form carries errors: a browser moves focus to a
    freshly-inserted `autofocus` field as soon as it renders, which would
    override the error-summary focus appModal sets for a 422 re-render.
    Skipped too with `autofocus` off, for a form rendered as part of a page
    rather than a dialog, which must not take focus on load.

    `empty_message`, when set, replaces the form with that sentence and a
    Close button, for a picker with nothing to offer.

    `refresh_fields` names the fields that get a `<noscript>` refresh submit
    after them. `refresh_labels` says what a named field's button reads, and
    an empty string leaves that button out.
    """
    fields = form.visible_fields()
    if autofocus and fields and not form.errors:
        fields[0].field.widget.attrs["autofocus"] = True
    return {
        "form": form,
        "field_error_count": field_error_count(form),
        "form_title": form_title,
        "action_url": action_url,
        "submit_buttons": submit_buttons,
        "empty_message": empty_message,
        "refresh_fields": refresh_fields,
        "refresh_labels": refresh_labels or {},
        "refresh_name": REFRESH_SUBMIT_NAME,
    }


def denied_response(ctx: PanelContext, action: PanelAction) -> HttpResponse:
    """The 403 fragment for an action the user may not perform."""
    context = {
        "action_label": action.label,
        **ctx.config.get_denied_context(
            ctx.request, action.get_capability(ctx), action.permission_object(ctx)
        ),
    }
    return render(
        ctx.request, "panel_framework/partials/action_denied.html", context, status=403
    )


class SuccessMessageMixin(PanelAction):
    """An action that can say what it did. The message is queued with Django's
    messages framework, and the view shows it as a toast over htmx."""

    #: Empty queues none.
    success_message: str = ""

    def get_success_message(self, ctx: PanelContext, changed: Model | None) -> str:
        """The message for this run. Override to name the record."""
        return self.success_message

    def success_response(
        self, ctx: PanelContext, changed: Model | None
    ) -> HttpResponse:
        """Queues the message, then closes the dialog, fires the success events
        and swaps nothing."""
        message = self.get_success_message(ctx, changed)
        if message:
            queue_success(ctx.request, message)
        return changed_response(self.get_success_events(changed))


class PostOnClickAction(SuccessMessageMixin):
    """A row action with no dialog: its row button posts straight to the action.

    `perform` does the work and returns the changed row, so `success_events`
    fire for it. Raising `ValidationError` there refuses the action: nothing it
    wrote or queued is kept, and the modal says why. The trigger renders as `<c-panel-button-table-cell post>`,
    which posts to the row URL (its query string names the row through
    `row_param`) and shows a refusal in the modal. There is no template,
    so a GET answers 405.

    Set `undo_action` to the `action_name` of an action listed beside this one
    and the message offers Undo, which posts to that action.

    A panel-level one (`renders_in_footer` True, with `renders_in_header`
    for the page header) renders `post_trigger.html` instead: a button that
    posts to the action and shows a refusal in the modal.
    """

    renders_in_footer = False
    template_name = None
    trigger_template_name = _POST_TRIGGER_TEMPLATE
    #: Empty offers no Undo.
    undo_action: str = ""

    def perform(self, ctx: PanelContext) -> Model | None:
        """Do the action's work and return the row it changed, if any."""
        raise NotImplementedError

    def get_undo(self, ctx: PanelContext, changed: Model | None) -> Undo | None:
        """How this run is reversed, or None to offer no Undo. By default
        `undo_action` acts on the changed row, or on the page's instance, and a
        run that changed no row offers none."""
        if not self.undo_action or changed is None:
            return None
        return Undo(row=None if changed == ctx.instance else changed)

    def handle_submit(self, ctx: PanelContext) -> HttpResponse:
        # One transaction, so the token describes what this action left, and a
        # misdeclared undo keeps nothing.
        try:
            with drop_queued_on_error(ctx.request), transaction.atomic():
                changed = self.perform(ctx)
                button = self._undo_button(ctx, changed)
        except ValidationError as error:
            return refusal_response(
                ctx, title=self.label, message=" ".join(error.messages)
            )
        forget_queued_success(ctx.request)
        response = self.success_response(ctx, changed)
        if button is not None:
            offer_undo(ctx.request, button)
        return response

    def _undo_button(
        self, ctx: PanelContext, changed: Model | None
    ) -> UndoButton | None:
        # An undo is not itself undone.
        if UNDO_TOKEN_PARAM in ctx.request.POST:
            return None
        undo = self.get_undo(ctx, changed)
        if undo is None:
            return None
        message = self.get_success_message(ctx, changed)
        target = ctx.undo_target
        watched = undo.unchanged
        if watched is None:
            default = undo.row if undo.row is not None else ctx.instance
            watched = () if default is None else (default,)
        if not message or target is None or not watched:
            raise ImproperlyConfigured(
                f"{type(self).__name__} gives an Undo, which needs a success "
                "message, an undo_action, and a record to watch."
            )
        values = {**undo.data, UNDO_TOKEN_PARAM: undo_token(message, watched)}
        if undo.row is not None and target.row_param is not None:
            values[target.row_param] = target.row_value(undo.row)
        return UndoButton(target.url, values)


class ReorderRowAction(PanelAction):
    """Moves one row of a table directly before or after another.

    A table names it in `reorder_action`. The POST carries the row in
    `row_param`, the row it was dropped beside in `anchor_param`, and
    `position`. A move the action refuses answers a bare 422.
    """

    label = "Reorder"
    renders_in_footer = False
    anchor_param: str = "anchor"

    def get_anchor_object(self, ctx: PanelContext) -> Model:
        """The row `anchor_param` names, looked up as the moved row is."""
        value = ctx.request.POST.get(self.anchor_param, "")
        return cast(
            Model,
            ctx.once(
                (type(self), ctx.base_url, self.anchor_param, value),
                lambda: self.find_row(ctx, value),
            ),
        )

    def perform(
        self,
        ctx: PanelContext,
        row: Model,
        anchor: Model,
        position: Literal["before", "after"],
    ) -> Model | None:
        """Moves `row` beside `anchor` and returns the changed row. Raising
        `ValidationError` refuses the move."""
        raise NotImplementedError

    def handle_submit(self, ctx: PanelContext) -> HttpResponse:
        row = self.get_row_object(ctx)
        anchor = self.get_anchor_object(ctx)
        position = ctx.request.POST.get("position", "")
        if position not in ("before", "after") or anchor.pk == row.pk:
            return HttpResponse(status=422)
        try:
            changed = self.perform(
                ctx, row, anchor, cast(Literal["before", "after"], position)
            )
        except ValidationError:
            return HttpResponse(status=422)
        return changed_response(self.get_success_events(changed), close_modal=False)


class ModalPanelAction(PanelAction):
    """An action whose button opens its fragment in the app modal."""

    opens_dialog = True
    trigger_template_name = _MODAL_TRIGGER_TEMPLATE


class HelpAction(ModalPanelAction):
    """A "?" beside a list page's heading. Its dialog explains the page and
    changes nothing."""

    action_name = "help"
    label = "?"
    renders_in_header = True
    template_name = "panel_framework/modal/help.html"

    def __init__(self, title: str, body_template_name: str) -> None:
        self.title = title
        self.body_template_name = body_template_name
        self.accessible_name = f"Help: {title}"

    def get_context_data(self, ctx: PanelContext) -> dict[str, object]:
        return {
            **super().get_context_data(ctx),
            "title": self.title,
            "body_template_name": self.body_template_name,
        }

    def handle_submit(self, ctx: PanelContext) -> HttpResponse:
        return HttpResponseNotAllowed(["GET"])


def _page_redirect(ctx: PanelContext) -> HttpResponse:
    """303, so a refresh or Back cannot post the form again."""
    return HttpResponseRedirect(ctx.page_url or ctx.base_url, status=303)


def _flash_error_lines(form: forms.BaseForm) -> list[str]:
    """A refused form's errors as flash lines. Each field error names its
    field, because a flash sits away from the field it is about."""
    lines = [str(error) for error in form.non_field_errors()]
    for name, errors in form.errors.items():
        if name in form.fields:
            lines.extend(f"{form[name].label}: {error}" for error in errors)
    return lines


#: The template of a form rendered inline in a `FormPanel`.
INLINE_FORM_TEMPLATE = "panel_framework/partials/inline_record_form.html"


class FormPanelAction(ModalPanelAction):
    """An action whose dialog is a form.

    Every hook reads the request through `ctx`, so an action holds no request
    state. `form_class` is any form class or factory; a `ModelForm` class
    also receives the page's instance.
    """

    template_name = "panel_framework/modal/form.html"
    form_class: Callable[..., forms.BaseForm]
    form_title: str = ""
    submit_buttons: list[dict[str, str]] = [
        {"label": "Save", "variant": "primary"},
    ]
    #: Off for a form rendered inside a panel rather than a dialog: a page
    #: must not move focus to a field as it loads.
    autofocus_first_field: bool = True
    #: Fields whose change re-renders the dialog, so later fields can depend on them.
    refresh_on_change: tuple[str, ...] = ()
    #: What each refresh field's no-JavaScript button says, by field name. A
    #: field not named gets a general label, and an empty string leaves its
    #: button out, for a field that is no use without JavaScript.
    refresh_labels: Mapping[str, str] = {}
    #: What a `refresh_on_change` field's change re-renders. `"dialog"` replaces
    #: the whole dialog body. `"after_fields"` replaces only the region after the
    #: fields, so the fields keep their values and the focus; it needs an
    #: `after_fields_template`.
    refresh_scope: RefreshScope = "dialog"
    #: A field to the fields whose change removes its error at once, without a
    #: request: the field itself, and any other its check reads. The error
    #: summary then counts only the errors still shown.
    clear_errors_on_change: Mapping[str, tuple[str, ...]] = {}
    #: A template rendered in the dialog body after the fields, in a region with the
    #: id `AFTER_FIELDS_ID` and `aria-live="polite"`. It renders with the dialog's
    #: context plus `get_after_fields_context`.
    after_fields_template: str | None = None
    #: The id of the `<form>` when the action renders inline in a `FormPanel`
    #: (`renders_in_footer = False`, with `INLINE_FORM_TEMPLATE` as its
    #: template). The panel's footer submit names the form by it.
    inline_form_id: str = ""

    def get_form_kwargs(self, ctx: PanelContext) -> dict[str, object]:
        posting = ctx.request.method == "POST"
        kwargs: dict[str, object] = {
            "data": ctx.request.POST if posting else None,
            "files": ctx.request.FILES if posting else None,
        }
        # form_class may be a factory function, which issubclass() rejects.
        if isinstance(self.form_class, type) and issubclass(
            self.form_class, forms.ModelForm
        ):
            kwargs["instance"] = ctx.instance
        return kwargs

    def get_refresh_fields(
        self, ctx: PanelContext, form: forms.BaseForm
    ) -> Mapping[str, RefreshScope]:
        """The fields of `form` whose change refreshes the dialog, each with
        what its change re-renders. The default is every `refresh_on_change`
        name with `refresh_scope`. Override it to choose per request, from the
        form this request builds: a field that exists only on some forms, or
        one field that needs `"dialog"` while another needs `"after_fields"`."""
        return dict.fromkeys(self.refresh_on_change, self.refresh_scope)

    def _request_refresh_scope(
        self,
        ctx: PanelContext,
        form: forms.BaseForm,
        refresh_fields: Mapping[str, RefreshScope],
    ) -> RefreshScope:
        """The scope of the field that made this request, named by htmx in
        `HX-Trigger-Name`. A request that names none of them has the class's
        `refresh_scope`."""
        trigger = ctx.request.headers.get("HX-Trigger-Name", "")
        for name, scope in refresh_fields.items():
            if trigger in (name, form.add_prefix(name)):
                return scope
        return self.refresh_scope

    def get_form(self, ctx: PanelContext) -> forms.BaseForm:
        """The form for this request. A GET that carries a refresh field, or
        was made by one (see `get_refresh_fields`), renders the form bound to the query when the
        query is valid, so the dialog can react to the choice; a stale choice
        is not a submission and earns no error. A GET carries no files, so a
        file field's error does not count against the query. When the field
        that made the request has the `"after_fields"` scope the form is bound
        to the query whether valid or not and its errors cleared, so
        `get_after_fields_context` reads every typed value and no error
        shows."""
        kwargs = self.get_form_kwargs(ctx)
        form = self.form_class(**kwargs)
        if ctx.request.method != "POST":
            queried = self.form_class(**{**kwargs, "data": ctx.request.GET})
            refresh_fields = self.get_refresh_fields(ctx, queried)
            trigger = ctx.request.headers.get("HX-Trigger-Name", "")
            # A cleared picker or checkbox group posts nothing, so its own
            # refresh is known by the header alone.
            if any(
                name in ctx.request.GET or trigger in (name, queried.add_prefix(name))
                for name in refresh_fields
            ):
                scope = self._request_refresh_scope(ctx, queried, refresh_fields)
                if scope == "after_fields":
                    queried.errors.clear()
                    form = queried
                else:
                    for name in list(queried.errors):
                        if isinstance(queried.fields.get(name), forms.FileField):
                            del queried.errors[name]
                    if not queried.errors:
                        form = queried
        self._mark_refresh_fields(ctx, form)
        self._mark_search_fields(ctx, form)
        self._use_framework_file_widgets(form)
        self._mark_clearing_fields(form)
        return form

    def get_after_fields_context(
        self, ctx: PanelContext, form: forms.BaseForm
    ) -> dict[str, object]:
        """Extra context for `after_fields_template`. It reads the form as it
        stands, so a refresh GET gives it every value typed so far."""
        return {}

    def get_unbound_form(self, ctx: PanelContext) -> forms.BaseForm:
        """A form with no data, for the dialog after a save that stays open."""
        form = self.form_class(
            **{**self.get_form_kwargs(ctx), "data": None, "files": None}
        )
        self._mark_refresh_fields(ctx, form)
        self._mark_search_fields(ctx, form)
        self._use_framework_file_widgets(form)
        self._mark_clearing_fields(form)
        return form

    def _use_framework_file_widgets(self, form: forms.BaseForm) -> None:
        """Give each default file widget the framework's own, which shows the
        current file's name without its storage key or a link."""
        for field in form.fields.values():
            # Exactly Django's default: a form that declares a widget of its
            # own, a subclass included, keeps it.
            if type(field.widget) is not forms.ClearableFileInput:
                continue
            widget = PanelClearableFileInput(attrs=field.widget.attrs.copy())
            widget.is_required = field.required
            field.widget = widget

    def _mark_refresh_fields(self, ctx: PanelContext, form: forms.BaseForm) -> None:
        """Make a change to each refresh field re-render the dialog from the
        action URL with the form's values, or, for a field with the
        `"after_fields"` scope, only the region after the fields. Without
        JavaScript the dialog keeps its generic form and the submit still
        works."""
        url = self.get_action_url(ctx)
        # The form's CSRF token is for its POST; in a GET query it would be
        # written to access logs. A search box's term makes the GET a search,
        # which is answered with options rather than the dialog.
        left_out = ["csrfmiddlewaretoken"] + [
            f"{form.add_prefix(name)}{SEARCH_SUFFIX}"
            for name, field in form.fields.items()
            if isinstance(field, SearchChoiceField)
        ]
        for name, scope in self.get_refresh_fields(ctx, form).items():
            if scope == "after_fields":
                selector = f"#{AFTER_FIELDS_ID}"
                target = {
                    "hx-target": selector,
                    "hx-select": selector,
                    "hx-swap": "outerHTML",
                }
            else:
                target = {"hx-target": "#app-modal-body", "hx-swap": "innerHTML"}
            widget = form.fields[name].widget
            attrs: dict[str, str] = {
                "hx-get": url,
                "hx-include": "closest form",
                "hx-params": f"not {','.join(left_out)}",
                "hx-trigger": "change",
                "data-refresh-field": "",
                # The form disables its submit buttons while it posts; the
                # field's own request must not, or Enter finds the default
                # button disabled and submits nothing.
                "hx-disabled-elt": "unset",
                # No refresh starts while the form's submit is out: its
                # answer would replace the form, and the save's answer with it.
                "hx-sync": "closest form:abort",
                **target,
            }
            # A search box's value, and so its change, is on the hidden input.
            if isinstance(widget, SearchChoiceInput):
                widget.value_attrs = attrs
            else:
                widget.attrs.update(attrs)

    def _mark_clearing_fields(self, form: forms.BaseForm) -> None:
        """Name, on each field of `clear_errors_on_change`, the inputs whose
        change removes its error."""
        for name, sources in self.clear_errors_on_change.items():
            form.fields[name].widget.attrs["data-clear-error-on"] = " ".join(
                form[source].html_name for source in sources
            )

    def _mark_search_fields(self, ctx: PanelContext, form: forms.BaseForm) -> None:
        """Point each search field's text box at this action's URL, with the
        row a row-scoped action acts on, so a search is answered by the action
        that holds the dialog, and with the fields its `search_with` names."""
        url = self.get_action_url(ctx)
        row = [f"#app-modal-body [name='{self.row_param}']"] if self.row_param else []
        form_selector = f"#{self.inline_form_id or 'app-modal-body'}"
        for field in form.fields.values():
            if isinstance(field, SearchChoiceField):
                widget = cast(SearchChoiceInput, field.widget)
                widget.search_url = url
                widget.search_include = ", ".join(
                    row
                    + [
                        f"{form_selector} [name='{form.add_prefix(name)}']"
                        for name in field.search_with
                    ]
                )

    def render_fragment(self, ctx: PanelContext) -> HttpResponse:
        """The dialog, or the options of a search field when the GET carries
        its `__search` term. A row-scoped action resolves its row first, so a
        search for a missing or out-of-scope row is a 404 like its dialog. A
        field with `search_with` is searched on a form bound to the query."""
        if not any(key.endswith(SEARCH_SUFFIX) for key in ctx.request.GET):
            return super().render_fragment(ctx)
        if self.row_param:
            self.get_row(ctx)
        form = self.get_unbound_form(ctx)
        for name, field in form.fields.items():
            key = f"{form.add_prefix(name)}{SEARCH_SUFFIX}"
            if isinstance(field, SearchChoiceField) and key in ctx.request.GET:
                if field.search_with:
                    # Never validated: the query holds only the searched
                    # fields, and nothing has been submitted.
                    form = self.form_class(
                        **{
                            **self.get_form_kwargs(ctx),
                            "data": ctx.request.GET,
                            "files": None,
                        }
                    )
                    field = cast(SearchChoiceField, form.fields[name])
                return self._search_response(
                    ctx, form, name, field, ctx.request.GET[key]
                )
        return super().render_fragment(ctx)

    def _search_response(
        self,
        ctx: PanelContext,
        form: forms.BaseForm,
        name: str,
        field: SearchChoiceField,
        term: str,
    ) -> HttpResponse:
        return render(
            ctx.request,
            "panel_framework/partials/search_choice_options.html",
            {
                "listbox_id": SearchChoiceInput.listbox_id(form.add_prefix(name)),
                "results": field.search_results(term),
                "no_results_message": field.no_results_message,
            },
        )

    def get_form_title(self, ctx: PanelContext, form: forms.BaseForm) -> str:
        return self.form_title

    def get_empty_message(self, ctx: PanelContext, form: forms.BaseForm) -> str | None:
        """The sentence that replaces a picker with nothing to offer."""
        return None

    def get_notice(self, ctx: PanelContext, form: forms.BaseForm) -> str:
        """A sentence above the fields that informs before the user submits.
        Errors and a status message take its place. Empty for none."""
        return ""

    def get_fragment_context(
        self, ctx: PanelContext, form: forms.BaseForm
    ) -> dict[str, object]:
        # Here as well as in handle_submit, so an override of either still
        # renders the message.
        if form.is_bound and form.errors:
            self._add_choose_again_errors(ctx, form)
        after_fields: dict[str, object] = {}
        if self.after_fields_template is not None:
            after_fields = {
                **self.get_after_fields_context(ctx, form),
                "after_fields_template": self.after_fields_template,
                "after_fields_id": AFTER_FIELDS_ID,
            }
        return {
            **after_fields,
            **form_fragment_context(
                form,
                form_title=self.get_form_title(ctx, form),
                action_url=self.get_action_url(ctx),
                submit_buttons=self.submit_buttons,
                # A submitted form shows its errors; the empty message stands in
                # only for the form a person has not yet filled in.
                empty_message=(
                    None if form.is_bound else self.get_empty_message(ctx, form)
                ),
                autofocus=self.autofocus_first_field,
                refresh_fields=tuple(self.get_refresh_fields(ctx, form)),
                refresh_labels=self.refresh_labels,
            ),
            "hidden_fields": self.get_hidden_fields(ctx),
            "form_notice": self.get_notice(ctx, form),
            "form_id": self.inline_form_id,
            # The action has no link to its panel on a POST, so a live form
            # says so itself, and its 422 re-renders as the live form.
            "live": ctx.request.POST.get("live") == "1",
        }

    def get_context_data(self, ctx: PanelContext) -> dict[str, object]:
        """The modal fragment for the form this request holds."""
        return self.get_fragment_context(ctx, self.get_form(ctx))

    def handle_submit(self, ctx: PanelContext) -> HttpResponse:
        """Process form submission."""
        form = self.get_form(ctx)
        if REFRESH_SUBMIT_NAME in ctx.request.POST:
            return self.refresh_response(ctx, form)
        plain_inline_post = self._is_plain_inline_post(ctx)
        if form.is_valid():
            response = self.form_valid(ctx, form)
            return _page_redirect(ctx) if plain_inline_post else response
        # Here as well as in get_fragment_context, for a form_invalid override
        # that renders without it.
        self._add_choose_again_errors(ctx, form)
        if plain_inline_post:
            for message in _flash_error_lines(form):
                messages.error(ctx.request, message)
            return _page_redirect(ctx)
        return self.form_invalid(ctx, form)

    def refresh_response(self, ctx: PanelContext, form: forms.BaseForm) -> HttpResponse:
        """The dialog again with the choices made so far, for the refresh
        submit. The form is bound to what was posted, so its dependent fields
        follow the choice, but the person has not submitted it, so no error
        shows and the action does not run."""
        form.errors.clear()
        html = render_to_string(
            self.get_fragment_template_name(),
            self.get_fragment_context(ctx, form),
            request=ctx.request,
        )
        return HttpResponse(html)

    @property
    def is_inline(self) -> bool:
        """Whether the form renders in a panel rather than a dialog. A row
        action has no footer trigger either, but its form is a dialog."""
        return not self.renders_in_footer and self.row_param is None

    def _is_plain_inline_post(self, ctx: PanelContext) -> bool:
        """Whether a form rendered in a panel was posted by the browser
        itself, with JavaScript off. The fragment an htmx post swaps in would
        then be the whole page, so the answer is the page the form sits on,
        with the outcome as a flash."""
        return self.is_inline and ctx.request.headers.get("HX-Request") != "true"

    def _add_choose_again_errors(self, ctx: PanelContext, form: forms.BaseForm) -> None:
        """A browser cannot be handed a file back, so a re-rendered file input
        is empty. Say so on each file field the user had filled in."""
        for name, field in form.fields.items():
            uploaded = form.add_prefix(name) in ctx.request.FILES
            # A field with an error of its own already says what is wrong.
            if (
                isinstance(field, forms.FileField)
                and uploaded
                and name not in form.errors
            ):
                form.add_error(name, CHOOSE_AGAIN_MESSAGE)

    def form_valid(self, ctx: PanelContext, form: forms.BaseForm) -> HttpResponse:
        raise NotImplementedError

    def has_add_another_button(self, ctx: PanelContext) -> bool:
        """Whether the dialog offers "Add and add another"."""
        return any(
            button.get("name") == ADD_ANOTHER_BUTTON["name"]
            and button.get("value") == ADD_ANOTHER_BUTTON["value"]
            for button in self.submit_buttons
        )

    def wants_add_another(self, ctx: PanelContext) -> bool:
        """False for a dialog without the button, whatever was posted."""
        return ctx.request.POST.get("action") == ADD_ANOTHER_BUTTON[
            "value"
        ] and self.has_add_another_button(ctx)

    def add_another_response(
        self,
        ctx: PanelContext,
        events: dict[str, list[str]],
        status_message: str,
        submit_buttons: list[dict[str, str]] | None = None,
    ) -> HttpResponse:
        """The dialog again with an empty form and a sentence saying what was
        just added. The events carry no closeModal, so the dialog stays open
        while the panels behind it refresh. `submit_buttons` replaces the
        dialog's buttons when the save changed which of them still apply."""
        context = {
            **self.get_fragment_context(ctx, self.get_unbound_form(ctx)),
            "status_message": status_message,
        }
        if submit_buttons is not None:
            context["submit_buttons"] = submit_buttons
        html = render_to_string(
            self.get_fragment_template_name(), context, request=ctx.request
        )
        response = HttpResponse(html)
        response["HX-Trigger"] = build_hx_trigger(events)
        return response

    def form_invalid(self, ctx: PanelContext, form: forms.BaseForm) -> HttpResponse:
        """Re-render the dialog with the form's errors and status 422."""
        html = render_to_string(
            self.get_fragment_template_name(),
            self.get_fragment_context(ctx, form),
            request=ctx.request,
        )
        return HttpResponse(html, status=422)


class CreateInstanceAction(FormPanelAction):
    """Base class for actions that create a new instance via a modal form.

    Subclasses must define: form_class, form_title, label, action_name.
    Subclasses must implement: get_success_url(ctx, instance).
    """

    variant: str = "primary"
    renders_in_header = True
    creates_record = True
    submit_buttons: list[dict[str, str]] = [
        {"label": "Add", "variant": "primary", "loading_text": "Adding…"},
    ]
    #: Offers "Add and add another" ahead of the other submit buttons.
    add_another: bool = False

    def has_add_another_button(self, ctx: PanelContext) -> bool:
        return self.add_another or super().has_add_another_button(ctx)

    def get_fragment_context(
        self, ctx: PanelContext, form: forms.BaseForm
    ) -> dict[str, object]:
        context = super().get_fragment_context(ctx, form)
        # A button listed in `submit_buttons` is already there.
        if self.add_another and not super().has_add_another_button(ctx):
            context["submit_buttons"] = [ADD_ANOTHER_BUTTON, *self.submit_buttons]
        return context

    def get_success_url(self, ctx: PanelContext, instance: Model) -> str:
        """Return the URL to redirect to after successful creation."""
        raise NotImplementedError

    def get_form_kwargs(self, ctx: PanelContext) -> dict[str, object]:
        """The form never takes the page's instance: on an instance page it
        would open filled in with that object and save over it."""
        kwargs = super().get_form_kwargs(ctx)
        kwargs.pop("instance", None)
        return kwargs

    def get_capability(self, ctx: PanelContext) -> str | None:
        if self.capability is not None:
            return self.capability
        meta = getattr(self.form_class, "Meta", None)
        if meta is None:
            raise ValueError("form_class must define a Meta class with model")
        model: type[Model] = meta.model
        return _model_capability(model, "add")

    def form_valid(self, ctx: PanelContext, form: forms.BaseForm) -> HttpResponse:
        instance = cast(forms.ModelForm, form).save()
        events = self.get_success_events(instance)
        if self.wants_add_another(ctx):
            return self.add_another_response(ctx, events, f"Added {instance}.")
        response = navigation_response(self.get_success_url(ctx, instance))
        response["HX-Trigger"] = build_hx_trigger(events, close_modal=True)
        return response


class EditAction(SuccessMessageMixin, FormPanelAction):
    label = "Edit"
    action_name = "edit"
    submit_buttons: list[dict[str, str]] = [
        {"label": "Save", "variant": "primary"},
    ]

    def __init__(
        self,
        form_class: Callable[..., forms.ModelForm],
        form_title: str,
        instance: Model,
        success_events: tuple[str, ...] = (),
    ) -> None:
        self.form_class = form_class
        self.form_title = form_title
        self._instance = instance
        self.success_events = success_events

    def get_form_kwargs(self, ctx: PanelContext) -> dict[str, object]:
        return {
            **super().get_form_kwargs(ctx),
            "instance": ctx.instance or self._instance,
        }

    def event_instance(self, form: forms.ModelForm) -> Model:
        """The instance the success events and the page title are about.

        The form's own instance by default. An action that edits an object
        related to the page's instance returns the page's own instance here.
        """
        return cast(Model, form.instance)

    def form_valid(self, ctx: PanelContext, form: forms.BaseForm) -> HttpResponse:
        model_form = cast(forms.ModelForm, form)
        model_form.save()
        instance = self.event_instance(model_form)
        message = self.get_success_message(ctx, instance)
        if message:
            queue_success(ctx.request, message)
        response = HttpResponse(status=204)
        # The page heading is named by the section, not by str(instance), so
        # the title a save sends back has to come from the same place.
        response["HX-Trigger"] = build_hx_trigger(
            self.get_success_events(instance),
            # A form in a panel has an inline_form_id; a row action's form
            # is a dialog too.
            close_modal=not self.inline_form_id,
            title=ctx.config.get_instance_label(instance),
        )
        return response

    def get_capability(self, ctx: PanelContext) -> str | None:
        return self.capability or _model_capability(self._instance, "change")


class ConfirmAction(SuccessMessageMixin, ModalPanelAction):
    """An action that asks for one decision in a dialog before it runs.

    The dialog is `modal/confirm.html`: a title, a body, hidden fields and one
    confirm button. A subclass's template extends it and fills `body`. Its
    `handle_submit` ends with `success_response`, which says what was done.
    """

    template_name = "panel_framework/modal/confirm.html"
    #: The confirm button's label; the action's own label when empty.
    confirm_label: str = ""
    confirm_variant: str = "primary"
    loading_text: str = "Saving…"

    def get_title(self, ctx: PanelContext) -> str:
        return self.label

    def get_confirm_context(self, ctx: PanelContext) -> dict[str, object]:
        """What the dialog's body says, beyond the title and the buttons."""
        return {}

    def _dialog_context(self, ctx: PanelContext) -> dict[str, object]:
        """The dialog around the body: its title, hidden fields and button."""
        return {
            **super().get_context_data(ctx),
            "title": self.get_title(ctx),
            "hidden_fields": self.get_hidden_fields(ctx),
            "confirm_label": self.confirm_label or self.label,
            "confirm_variant": self.confirm_variant,
            "loading_text": self.loading_text,
        }

    def get_context_data(self, ctx: PanelContext) -> dict[str, object]:
        return {**self._dialog_context(ctx), **self.get_confirm_context(ctx)}

    def refuse(self, ctx: PanelContext, message: str, *, title: str) -> HttpResponse:
        """A message dialog saying the change was not made, and why."""
        return refusal_response(ctx, title=title, message=message)


def _protected_dependents(error: ProtectedError | RestrictedError) -> list[str]:
    """What still depends on a row a protected or restricted relation would
    not let go: one count for each type."""
    blocking = (
        error.protected_objects
        if isinstance(error, ProtectedError)
        else error.restricted_objects
    )
    counts: Counter[type[Model]] = Counter(type(obj) for obj in blocking)
    return [
        count_noun(model, counts[model])
        for model in sorted(counts, key=lambda m: str(m._meta.verbose_name))
    ]


class DeleteAction(ConfirmAction):
    """Deletes the instance of whatever it is attached to, after confirmation.

    With a success_url, a delete navigates there and sends no domain events.
    Without one it stays on the page and sends success_events, so the panels
    still showing the deleted row can refetch themselves.
    """

    label = "Delete"
    variant = "error"
    action_name = "delete"
    destructive = True
    template_name = "panel_framework/modal/delete_confirmation.html"
    confirm_variant = "error"
    loading_text = "Deleting…"

    def __init__(self, success_url: str = "", success_events: tuple[str, ...] = ()):
        self.success_url = success_url
        self.success_events = success_events

    def get_success_message(self, ctx: PanelContext, changed: Model | None) -> str:
        """`success_message`, else the deleted record by the name its section
        gives it."""
        if self.success_message or changed is None:
            return self.success_message
        return f"Deleted {ctx.config.get_instance_label(changed)}."

    def get_cascade_summary(self, instance: Model) -> list[str]:
        """Use Django's Collector to show what will be cascade-deleted.

        Raises ProtectedError or RestrictedError when a protected or
        restricted relation blocks the delete, the same way the delete itself
        would. Callers rendering a preview catch it and show
        get_blocked_reason() in place of the summary.
        """
        from django.db.models.deletion import Collector

        db = instance._state.db or "default"
        collector = Collector(using=db)
        collector.collect([instance])
        counts: Counter[type[Model]] = Counter()
        for model, objs in collector.data.items():
            counts[model] += len(objs)
        # Rows with no signals or dependents of their own are bulk-deleted
        # later rather than loaded into collector.data.
        for fast_delete in collector.fast_deletes:
            counts[fast_delete.model] += fast_delete.count()
        return [
            count_noun(model, count)
            for model, count in counts.items()
            if count and model is not type(instance)
        ]

    def get_blocked_reason(
        self, instance: Model, error: ProtectedError | RestrictedError
    ) -> str:
        """The line that leads the list of what still depends on this
        instance."""
        return (
            f"This {instance._meta.verbose_name} can't be deleted because it still has:"
        )

    def _instance(self, ctx: PanelContext) -> Model:
        if ctx.instance is None:
            raise ImproperlyConfigured("DeleteAction needs an instance to delete.")
        return ctx.instance

    def _blocked_response(
        self,
        ctx: PanelContext,
        instance: Model,
        reason: str,
        blockers: Sequence[str] = (),
    ) -> HttpResponse:
        """The confirmation re-rendered with `reason` in place of a live
        delete button, the way a form answers an invalid submit. The reason
        is already known, so nothing collects the cascade for it."""
        context = {
            **self._dialog_context(ctx),
            **self._body_context(instance, reason, blockers),
        }
        html = render_to_string(self.template_name, context, request=ctx.request)
        return HttpResponse(html, status=422)

    def before_delete(self, ctx: PanelContext, instance: Model) -> HttpResponse | None:
        """Runs inside the delete's transaction, just before the row goes.
        Returning a response sends it instead of deleting; a subclass that
        does so must not have written anything first."""
        return None

    def get_title(self, ctx: PanelContext) -> str:
        return f"Delete {self._instance(ctx)}"

    def get_known_blocked_reason(self, ctx: PanelContext, instance: Model) -> str:
        """Why this delete is refused, when that is known without collecting
        the cascade, which loads every row the delete would remove. Empty
        when nothing is known to block it."""
        return ""

    def get_known_blockers(self, ctx: PanelContext, instance: Model) -> list[str]:
        """What to list under get_known_blocked_reason(), one line each. Asked
        for only when there is a reason."""
        return []

    def _body_context(
        self, instance: Model, blocked_reason: str, blockers: Sequence[str] = ()
    ) -> dict[str, object]:
        return {
            "instance": instance,
            "noun": instance._meta.verbose_name,
            "cascade_summary": [],
            "blocked_reason": blocked_reason,
            "blockers": list(blockers),
        }

    def get_confirm_context(self, ctx: PanelContext) -> dict[str, object]:
        """The cascade summary, or, for a delete that is known to be refused
        or that a protected or restricted relation would block, the reason in
        its place."""
        instance = self._instance(ctx)
        context = self._body_context(
            instance, self.get_known_blocked_reason(ctx, instance)
        )
        if context["blocked_reason"]:
            context["blockers"] = self.get_known_blockers(ctx, instance)
            return context
        try:
            context["cascade_summary"] = self.get_cascade_summary(instance)
        except (ProtectedError, RestrictedError) as error:
            context["blocked_reason"] = self.get_blocked_reason(instance, error)
            context["blockers"] = _protected_dependents(error)
        return context

    def handle_submit(self, ctx: PanelContext) -> HttpResponse:
        instance = ctx.instance
        if instance is None:
            return HttpResponse(status=400)
        # Read before delete(): Django sets the pk to None once the row is
        # gone, and the event and the message still need to name what was deleted.
        events = self.get_success_events(instance)
        message = self.get_success_message(ctx, instance)
        try:
            with transaction.atomic():
                refusal = self.before_delete(ctx, instance)
                if refusal is not None:
                    return refusal
                instance.delete()
        except (ProtectedError, RestrictedError) as error:
            # The render path hides the button, so reaching here means a stale
            # page or a hand-made request. Rendered after the block, since
            # a transaction marked for rollback cannot run queries.
            return self._blocked_response(
                ctx,
                instance,
                self.get_blocked_reason(instance, error),
                _protected_dependents(error),
            )
        if message:
            queue_success(ctx.request, message)
        if not self.success_url:
            response = HttpResponse(status=204)
            response["HX-Trigger"] = build_hx_trigger(events, close_modal=True)
            return response
        # htmx handles HX-Trigger before HX-Location, so domain events would
        # reach the page being left while it is still on screen, and its
        # panels would refetch URLs scoped to the row just deleted. The page
        # navigated to renders fresh and needs none of them.
        return navigation_response(self.success_url)

    def permission_object(self, ctx: PanelContext) -> Model | None:
        """The instance to delete only -- never a list-level scope fallback,
        since there is nothing to delete without one."""
        return ctx.instance

    def get_capability(self, ctx: PanelContext) -> str | None:
        if ctx.instance is None:
            return self.capability
        return self.capability or _model_capability(ctx.instance, "delete")

    def has_permission(self, ctx: PanelContext) -> bool:
        return ctx.instance is not None and super().has_permission(ctx)


class ReasonMixin(PanelAction):
    """A confirm dialog that takes a reason, which the submit reads from
    `ctx.reason`, and the value chosen from `reason_choices` from
    `ctx.reason_choice`. Set `reason_required` to refuse an empty reason. List
    it first in the bases, as RequiresActiveCohortMixin is, so the reason is
    validated before any other submit handling. An action with its own submit
    overrides handle_confirmed_submit, never handle_submit, and one that
    builds its own context calls super().get_context_data so the reason field
    is in it."""

    reason_form_class: type[ReasonForm] = ReasonForm
    reason_required: bool = False
    reason_choices: Sequence[tuple[str, str]] = ()

    def get_reason_choices(self, ctx: PanelContext) -> Sequence[tuple[str, str]]:
        """The (value, label) pairs the dialog offers. Override for a list
        computed per request."""
        return self.reason_choices

    def get_reason_form(
        self, ctx: PanelContext, data: Mapping[str, str] | None = None
    ) -> ReasonForm:
        """The dialog's form, built the same way to render and to validate, so
        the list a person chose from is the list their choice is checked
        against. An action that uses neither option passes neither, so a host
        form with its own `__init__(self, data=None)` keeps working."""
        choices = self.get_reason_choices(ctx)
        if not self.reason_required and not choices:
            return self.reason_form_class(data)
        return self.reason_form_class(
            data, required=self.reason_required, choices=choices
        )

    def get_context_data(self, ctx: PanelContext) -> dict[str, object]:
        context = super().get_context_data(ctx)
        context.setdefault("reason_form", self.get_reason_form(ctx))
        return context

    def handle_submit(self, ctx: PanelContext) -> HttpResponse:
        form = self.get_reason_form(ctx, ctx.request.POST)
        if REFRESH_SUBMIT_NAME in ctx.request.POST:
            form.errors.clear()
            context = {**self.get_context_data(ctx), "reason_form": form}
            return HttpResponse(
                render_to_string(
                    self.get_fragment_template_name(), context, request=ctx.request
                )
            )
        if not form.is_valid():
            context = {
                **self.get_context_data(ctx),
                "reason_form": form,
                "field_error_count": field_error_count(form),
            }
            html = render_to_string(
                self.get_fragment_template_name(), context, request=ctx.request
            )
            return HttpResponse(html, status=422)
        return self.handle_confirmed_submit(
            replace(
                ctx,
                reason=str(form.cleaned_data["reason"]),
                reason_choice=str(form.cleaned_data.get("reason_choice", "")),
            )
        )

    def handle_confirmed_submit(self, ctx: PanelContext) -> HttpResponse:
        """The submit once the reason is valid and on `ctx`: the next
        handle_submit in the MRO."""
        return super().handle_submit(ctx)


class _EditableListAction(PanelAction):
    """What the editable-list actions share: the bound panel, its events, and
    a capability asked of the parent."""

    #: False for a host subclass that states its own `capability`, or None
    #: to allow whoever can reach the panel.
    derive_capability: bool = True
    capability_verb: str = ""

    def __init__(self, panel: EditableList) -> None:
        self.panel = panel
        self.success_events = panel.refresh_events

    def get_capability(self, ctx: PanelContext) -> str | None:
        if not self.derive_capability:
            return self.capability
        return _model_capability(self.panel.entry_model, self.capability_verb)

    def permission_object(self, ctx: PanelContext) -> Model | None:
        return ctx.instance


class EditableListAddAction(_EditableListAction, FormPanelAction):
    action_name = "add_entry"
    variant = "primary"
    capability_verb = "add"
    renders_in_header = True
    submit_buttons = [{"label": "Add", "variant": "primary", "loading_text": "Adding…"}]

    def __init__(self, panel: EditableList) -> None:
        super().__init__(panel)
        self.form_class = panel.get_form_class()
        self.label = self.form_title = f"Add {panel.get_noun()}"

    def is_offered(self, ctx: PanelContext) -> bool:
        return not self.panel.at_cap()

    def _cap_refusal(self, ctx: PanelContext) -> HttpResponse:
        return refusal_response(
            ctx, title=self.form_title, message=self.panel.get_cap_line()
        )

    def has_add_another_button(self, ctx: PanelContext) -> bool:
        return self.panel.add_another

    def _offers_add_another(self, entry_count: int) -> bool:
        """Not on the last free place: the dialog would stay open on a form that can only be refused."""
        panel = self.panel
        if not panel.add_another:
            return False
        return panel.max_entries is None or entry_count + 1 < panel.max_entries

    def _submit_buttons(self, entry_count: int) -> list[dict[str, str]]:
        if self._offers_add_another(entry_count):
            return [ADD_ANOTHER_BUTTON, *self.submit_buttons]
        return self.submit_buttons

    def get_fragment_context(
        self, ctx: PanelContext, form: forms.BaseForm
    ) -> dict[str, object]:
        return {
            **super().get_fragment_context(ctx, form),
            "submit_buttons": self._submit_buttons(len(self.panel.loaded_entries)),
        }

    def render_fragment(self, ctx: PanelContext) -> HttpResponse:
        if self.panel.at_cap():
            return self._cap_refusal(ctx)
        return super().render_fragment(ctx)

    def handle_submit(self, ctx: PanelContext) -> HttpResponse:
        # A full list answers the cap line, not the errors of a form nobody can submit.
        if self.panel.at_cap():
            return self._cap_refusal(ctx)
        return super().handle_submit(ctx)

    def get_form_kwargs(self, ctx: PanelContext) -> dict[str, object]:
        # A new entry that already belongs to the parent, so the form
        # validates what will be saved, never the parent itself.
        new_entry = self.panel.entry_model(**{self.panel.parent_field: ctx.instance})
        return {**super().get_form_kwargs(ctx), "instance": new_entry}

    def form_valid(self, ctx: PanelContext, form: forms.BaseForm) -> HttpResponse:
        parent = cast(Model, ctx.instance)
        with transaction.atomic():
            # Locks the parent so two adds for one parent run one after the other.
            type(parent)._default_manager.select_for_update().get(pk=parent.pk)
            # Counted again under the lock: the list the panel loaded may be one add out of date.
            count_before = self.panel.get_entries().count()
            if self.panel.at_cap(count_before):
                return self._cap_refusal(ctx)
            entry = cast(forms.ModelForm, form).save()
        events = self.get_success_events(entry)
        if self.wants_add_another(ctx) and self._offers_add_another(count_before):
            return self.add_another_response(
                ctx,
                events,
                f"Added {self.panel.get_summary(entry).title}.",
                submit_buttons=self._submit_buttons(count_before + 1),
            )
        return changed_response(events)


class _EditableListEntryAction(_EditableListAction):
    renders_in_footer = False
    row_param = "entry"

    def get_row_queryset(self, ctx: PanelContext) -> QuerySet[Model]:
        # Narrowed by the parent here as well, so an entry of another
        # parent is out of reach even when get_entries() forgets the filter.
        return self.panel.get_entries().filter(
            **{self.panel.parent_field: ctx.instance}
        )


class EditableListEditAction(_EditableListEntryAction, FormPanelAction):
    label = "Edit"
    action_name = "edit_entry"
    capability_verb = "change"

    def __init__(self, panel: EditableList) -> None:
        super().__init__(panel)
        self.form_class = panel.get_form_class()
        self.form_title = f"Edit {panel.get_noun()}"

    def get_form_kwargs(self, ctx: PanelContext) -> dict[str, object]:
        return {**super().get_form_kwargs(ctx), "instance": self.get_row_object(ctx)}

    def form_valid(self, ctx: PanelContext, form: forms.BaseForm) -> HttpResponse:
        model_form = cast(forms.ModelForm, form)
        # Set back before the save: an edit never moves an entry to another parent.
        setattr(model_form.instance, self.panel.parent_field, ctx.instance)
        entry = model_form.save()
        return changed_response(self.get_success_events(entry))


class EditableListReorderAction(_EditableListEntryAction, ReorderRowAction):
    """Moves one entry of an editable list before or after another."""

    action_name = "reorder_entry"
    capability_verb = "change"


class EditableListRemoveAction(_EditableListEntryAction, ConfirmAction):
    label = "Remove"
    action_name = "remove_entry"
    destructive = True
    capability_verb = "delete"
    template_name = "panel_framework/modal/editable_list_remove.html"
    confirm_variant = "error"
    loading_text = "Removing…"

    def get_success_message(self, ctx: PanelContext, changed: Model | None) -> str:
        """`success_message`, else the removed entry by its title in the list."""
        if self.success_message or changed is None:
            return self.success_message
        return f"Removed {self.panel.get_summary(changed).title}."

    def get_title(self, ctx: PanelContext) -> str:
        return f"Remove {self.panel.get_noun()}"

    def get_confirm_context(self, ctx: PanelContext) -> dict[str, object]:
        return {"entry_title": self.panel.get_summary(self.get_row_object(ctx)).title}

    def handle_submit(self, ctx: PanelContext) -> HttpResponse:
        entry = self.get_row_object(ctx)
        # Read before delete(): Django clears the pk once the row is gone.
        events = self.get_success_events(entry)
        message = self.get_success_message(ctx, entry)
        try:
            with transaction.atomic():
                entry.delete()
        except (ProtectedError, RestrictedError) as error:
            # Answered after the block: a transaction marked for rollback cannot run queries.
            return self.refuse(
                ctx,
                f"This {self.panel.get_noun()} cannot be removed because it still has "
                f"{join_prose(_protected_dependents(error))}.",
                title=self.get_title(ctx),
            )
        if message:
            queue_success(ctx.request, message)
        return changed_response(events)
