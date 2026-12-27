from __future__ import annotations

import csv
import itertools
import json
import re
import warnings
from collections.abc import Callable, Iterator, Sequence
from contextlib import nullcontext
from copy import copy
from dataclasses import dataclass, field, replace
from typing import Literal, Protocol, cast
from urllib.parse import urlsplit

from django import forms
from django.contrib import messages
from django.core.exceptions import (
    ImproperlyConfigured,
    PermissionDenied,
    ValidationError,
)
from django.core.signing import BadSignature
from django.db import IntegrityError, transaction
from django.db.models import Model, QuerySet
from django.http import (
    Http404,
    HttpRequest,
    HttpResponse,
    HttpResponseBadRequest,
    HttpResponseNotAllowed,
    HttpResponseRedirect,
    QueryDict,
    StreamingHttpResponse,
)
from django.http.response import HttpResponseRedirectBase
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.cache import patch_vary_headers
from django.utils.datastructures import MultiValueDict
from django.utils.safestring import SafeString
from django.utils.text import slugify
from django.views.decorators.http import require_http_methods

from panel_framework.actions import (
    FormPanelAction,
    HelpAction,
    PanelAction,
    PostOnClickAction,
    ReorderRowAction,
    count_noun,
    count_phrase,
    denied_response,
    form_fragment_context,
    navigation_response,
    refusal_response,
)
from panel_framework.bulk_actions import (
    NO_SITE_ERROR,
    BackgroundRun,
    BulkAction,
    BulkConfirmForm,
    BulkOutcome,
    BulkResult,
    ConfirmationWording,
    RecordedBulkAction,
)
from panel_framework.bulk_runs import (
    action_for,
    run_label,
    run_summary,
    stopped_after,
)
from panel_framework.bulk_selection import (
    Selection,
    parse_selection,
    resolve_selection,
)
from panel_framework.context import PanelContext
from panel_framework.csv_safety import UTF8_BOM, EchoWriter
from panel_framework.deprecation import PanelFrameworkDeprecationWarning
from panel_framework.events import (
    BULK_RUN_STARTED_EVENT,
    CLOSE_MODAL_EVENT,
    build_hx_trigger,
)
from panel_framework.models import BulkActionRun, RunStatus, scope_lookup
from panel_framework.panels import (
    OLDEST_ENTRY_HEADER,
    DataTablePanel,
    FormPanel,
    Panel,
    TabSet,
    _check_sequence_table,
    poll_marker_digest,
)
from panel_framework.quick_view import QuickView
from panel_framework.return_url import FRAGMENT_SEGMENTS, validated_return_url
from panel_framework.row_keys import RowKey, row_key_of
from panel_framework.scoping import (
    ScopeConfig,
    ScopeDenied,
    attach_scope,
    remember_scope,
    resolve_scope,
    scope_url,
)
from panel_framework.sections import SectionConfigBase
from panel_framework.sites import resolve_site
from panel_framework.status_badge import StatusBadge
from panel_framework.tables import DataTable
from panel_framework.templatetags.panel_tags import TONES
from panel_framework.toasts import (
    UndoButton,
    attach_queued_toasts,
    drop_queued_on_error,
    drop_queued_since,
    offered_undo,
    queue_success,
    waiting_count,
    withdraw_undo,
)
from panel_framework.undo import (
    UNDO_TOKEN_PARAM,
    UndoTarget,
    UndoToken,
    read_undo_token,
)

__all__ = [
    "BaseViewConfig",
    "HeaderStat",
    "InstanceView",
    "ListTab",
    "ListViewConfig",
    "ListViewPanel",
    "NavGroup",
    "ObjectViewConfig",
    "SectionConfig",
    "SectionConfigBase",
    "StatusBadge",
    "build_breadcrumbs",
    "build_menu_items",
    "first_visible_section",
    "menu_count_fragment",
    "panel_framework_view",
    "scope_create_view",
    "scope_redirect_view",
    "scope_root_view",
    "sections_by_url_name",
]


@dataclass(frozen=True)
class HeaderStat:
    """One labelled figure shown inline under an instance heading."""

    label: str
    value: str


class InstanceView:
    """Used for displaying specific instances. For example one User, Cohort, etc.

    `panel` is the root panel, usually a `PanelStack` or `TabSet`, bound to
    the instance on every request. `get_actions()` holds the actions that
    belong to the instance as a whole rather than to one panel, and owns
    their URLs. Two methods pick which of them the page header draws:
    `get_header_actions()` the buttons at the far right of the band, and
    `get_title_actions()` the text buttons directly after the title, for an
    action that changes what the title says. An action in neither stays
    reachable, so a Settings panel can offer it instead.
    """

    panel: type[Panel]
    #: Domain events that make the page header (stats and tab counts)
    #: re-fetch itself.
    header_refresh_events: tuple[str, ...] = ()

    #: The section this view is mounted in, set when a request resolves to it.
    section: type[SectionConfigBase] | None = None

    def __init__(self, instance: Model):
        self.instance = instance

    def get_document_heading(self) -> str:
        """The first segment of the browser tab title. The instance label by
        default; a page whose instance is also the current scope overrides it to
        name the page instead of repeating the scope."""
        if self.section is None:
            return str(self.instance)
        return self.section.get_instance_label(self.instance)

    def get_actions(self) -> list[PanelAction]:
        return []

    def get_header_actions(self) -> list[PanelAction]:
        """The actions the header renders, in order; every action by default."""
        return self.get_actions()

    def get_title_actions(self) -> list[PanelAction]:
        """The actions drawn beside the title, in order; none by default. Each
        is also in `get_actions()`, which owns its URL, and is left out of
        `get_header_actions()` so it is not drawn twice."""
        return []

    def get_status_badge(self) -> StatusBadge | None:
        """A badge beside the heading, or None for none."""
        return None

    def get_stats(self) -> list[HeaderStat]:
        """Inline figures under the heading, in order. Empty for none."""
        return []

    def get_subtitle(self) -> str:
        """One muted line under the heading, or an empty string for none."""
        return ""

    def get_action(self, action_name: str) -> PanelAction | None:
        return _find_action(self.get_actions(), action_name)


#: The URL segment before a tab's name: `<section>/__tab/<name>`. It starts
#: with two underscores so it can never be an instance's primary key.
TAB_SEGMENT = "__tab"


def _no_actions(request: HttpRequest) -> list[PanelAction]:
    return []


@dataclass(frozen=True)
class ListTab:
    """One tab of a list section: its own table, query parameters, actions and
    refresh events.

    `name` is the URL segment and must be unique within the section. The
    first tab is served at the section's own URL, the others at
    `<section>/__tab/<name>`. `table_key` namespaces the tab's query
    parameters, so switching tabs never shares search, filter, sort or page
    state. `actions` is called once per request and returns that tab's
    action instances, so one action class can serve two tabs with different
    constructor arguments; a header action shows only on the tab that
    returns it. Deprecated: `intro_template_name` is rendered on this tab in
    place of the section's own intro, with the section's `get_intro_context`;
    None keeps the section's intro. Use `subtitle` and a `HelpAction`.
    `subtitle` replaces the section's `get_subtitle` on
    this tab: None keeps it, and "" shows none.

    `row_sequence` supplies this tab's rows when they are computed rather
    than a queryset. The tab's table is then a sequence table, with no
    search, sort, export or bulk actions. `bulk_actions` returns this tab's
    bulk actions in place of the section's `get_bulk_actions`; None keeps the
    section's, so a sequence tab of a section that has some must return an
    empty list.
    """

    name: str
    label: str
    list_view: type[DataTable]
    table_key: str
    actions: Callable[[HttpRequest], list[PanelAction]] = _no_actions
    refresh_events: tuple[str, ...] = ()
    #: The one model this tab's table covers, on a section whose `models`
    #: lists several. The rows then come from the tab's own `list_view`
    #: queryset instead of the section's mixed row sequence.
    model: type[Model] | None = None
    intro_template_name: str | None = None
    subtitle: str | None = None
    row_sequence: Callable[[HttpRequest], Sequence[object]] | None = None
    bulk_actions: Callable[[HttpRequest], list[BulkAction]] | None = None

    def __post_init__(self) -> None:
        if self.intro_template_name:
            warnings.warn(
                f'ListTab "{self.name}": intro_template_name is deprecated. '
                "Use ListTab.subtitle and a HelpAction.",
                PanelFrameworkDeprecationWarning,
                # Past this method and the generated __init__, to the call.
                stacklevel=3,
            )


class ListViewConfig(SectionConfigBase):
    """A section that lists rows in a table, each linking to an instance view."""

    model: type[Model] | None = None
    instance_view: type[InstanceView] | None = None
    list_view: type[DataTable] | None = None
    #: The list page's own table key. Required whenever `list_view` is set.
    table_key: str
    #: Domain events that make the list's table region re-fetch itself.
    refresh_events: tuple[str, ...] = ()
    #: Seconds between polls of the list's table while the tab is visible, or
    #: None to never poll.
    poll_seconds: int | None = None
    #: The label of the button a poll shows when the new rows cannot be
    #: swapped in place.
    poll_prompt_label: str = "New items"
    #: The drawer a row's quick-view trigger opens. None means rows have no
    #: quick view and the __quick-view route 404s.
    quick_view: type[QuickView] | None = None
    #: The models a list over several models draws its rows from. Set, the
    #: section names a row by `RowKey` instead of pk, `get_row_sequence`
    #: supplies the rows and `get_model_queryset` scopes each model's lookup.
    #: `model` is then unused. Empty for a list over one model.
    models: tuple[type[Model], ...] = ()

    def __init_subclass__(cls, **kwargs: object) -> None:
        super().__init_subclass__(**kwargs)
        # Only what this class sets itself, so its subclasses do not repeat it.
        own = cls.__dict__
        if own.get("intro_template_name") or "get_intro_context" in own:
            warnings.warn(
                f"{cls.__qualname__}: intro_template_name and get_intro_context "
                "are deprecated. Use get_subtitle and a HelpAction.",
                PanelFrameworkDeprecationWarning,
                stacklevel=2,
            )

    @classmethod
    def get_poll_marker(cls, rows: Sequence[Model], count: int) -> str:
        """A string that changes when the list has something new: by default
        the first page's row keys and the row count. Override to include what
        a row shows that its key does not."""
        return poll_marker_digest([*(row_key_of(row) for row in rows), str(count)])

    @classmethod
    def get_actions(cls, request: HttpRequest) -> list[PanelAction]:
        return []

    @classmethod
    def get_tabs(cls, request: HttpRequest) -> list[ListTab]:
        """The section's tabs, in order. Empty means one table, from
        `list_view`, `table_key`, `get_actions` and `refresh_events`. With
        tabs, each tab's own table, key, actions and refresh events replace
        those, and `list_view` may stay unset. A tab may also give its own
        rows and bulk actions."""
        return []

    @classmethod
    def get_row_sequence(cls, request: HttpRequest) -> Sequence[object] | None:
        """The rows of a list over several models, merged and ordered, each
        row an instance of one of `models`. A list over several models must
        override this: its rows are not one queryset. The table behind it is
        a sequence table, with no search, sort, export or bulk actions."""
        return None

    @classmethod
    def get_model_queryset(cls, request: HttpRequest, model: type[Model]) -> QuerySet:
        """The rows of `model` this request may reach, for a list over
        several models. Every lookup of a row by key starts here, so this is
        where each model is scoped. All of the model's rows by default."""
        return model._default_manager.all()

    @classmethod
    def get_bulk_actions(cls, request: HttpRequest) -> list[BulkAction]:
        return []

    @classmethod
    def get_back_link(
        cls, request: HttpRequest, instance: Model
    ) -> tuple[str, str] | None:
        """The (label, URL) of an instance page's back link, or None for the
        section's list. A record reached from another page's row returns
        that page, so going back returns to where the reader came from."""
        return None

    @classmethod
    def get_subtitle(cls, request: HttpRequest) -> str:
        """One or two short sentences of plain text under the page's heading,
        or "" for none."""
        return ""

    @classmethod
    def get_intro_context(cls, request: HttpRequest) -> dict[str, object]:
        """Deprecated: use `get_subtitle` and a `HelpAction`. Context the intro
        template renders with, empty by default."""
        return {}

    @classmethod
    def get_cell_context(cls, request: HttpRequest) -> dict[str, object]:
        """Extra context every cell template of this list renders with,
        computed once per request rather than once per row. Empty by default."""
        return {}

    @classmethod
    def get_export_queryset(cls, request: HttpRequest) -> QuerySet:
        """The rows the CSV export narrows. Defaults to the list's own rows."""
        if cls.list_view is None:
            raise ValueError(f"{cls.__name__} must define list_view")
        return cls.list_view.get_queryset(request)

    @classmethod
    def before_export(cls, request: HttpRequest, rows: QuerySet) -> QuerySet:
        """Runs once before the CSV streams, while the request's site is
        still the ambient scope. Returns the rows to stream."""
        return rows

    @classmethod
    def get_export_scope_slug(cls, request: HttpRequest) -> str:
        """A URL-safe fragment naming the list's scope in its export
        filename. The list page has no instance, so the config is the only
        place that knows it. Empty by default."""
        return ""

    @classmethod
    def get_action(cls, request: HttpRequest, action_name: str) -> PanelAction | None:
        return _find_action(cls.get_actions(request), action_name)

    @classmethod
    def get_instance_view(cls, request: HttpRequest, pk: str) -> InstanceView:
        if cls.instance_view is None:
            raise Http404(f"{cls.__name__} has no instance pages")
        return cls.instance_view(cls.get_instance(request, pk))

    @classmethod
    def get_instance_redirect(cls, request: HttpRequest, pk: str) -> str | None:
        """The pk of the row that replaced the one `pk` names, or None.

        Asked when `get_instance_view` raises Http404 on a GET or HEAD, after
        `check_request` has passed. `pk` is the raw, visitor-supplied URL
        segment, and the host scopes the lookup to what this request may reach:
        answering for a row outside that reach would disclose it.
        """
        return None

    @classmethod
    def get_instance(cls, request: HttpRequest, pk: str) -> Model:
        """The row `pk` names, once check_access has passed it. The instance
        page and, for a section with no instance pages, the quick view both
        reach a row through here."""
        if cls.models:
            return cls._get_keyed_instance(request, pk)
        if cls.model is None:
            raise ValueError(f"{cls.__name__} must define model")
        # pk is a raw, visitor-supplied URL segment, so one that isn't a
        # well-formed key fails in the field rather than the query: a UUID
        # field raises ValidationError and an integer one ValueError.
        # get_object_or_404 only turns DoesNotExist into Http404, so either
        # would escape as a 500. A guessed or mistyped URL is a missing page,
        # not a server error.
        try:
            instance = get_object_or_404(cls.model, pk=pk)
        except (ValidationError, ValueError) as err:
            raise Http404(f"'{pk}' is not a valid identifier") from err
        cls.check_access(request, instance)
        return instance

    @classmethod
    def _get_keyed_instance(cls, request: HttpRequest, value: str) -> Model:
        """The row a `RowKey` names, from its model's scoped queryset. A key
        that is malformed, names a model outside `models` or names a row the
        scope does not reach is a 404."""
        try:
            key = RowKey.parse(value)
        except ValueError as err:
            raise Http404(f"'{value}' is not a valid row key") from err
        for model in cls.models:
            if key.names(model):
                break
        else:
            raise Http404(f"'{key.model_label}' is not listed here")
        try:
            instance = get_object_or_404(
                cls.get_model_queryset(request, model), pk=key.pk
            )
        except (ValidationError, ValueError) as err:
            raise Http404(f"'{key.pk}' is not a valid identifier") from err
        cls.check_access(request, instance)
        return instance


class ObjectViewConfig(SectionConfigBase):
    """A section that is the instance view of one object, with no list.

    Its section URL is that instance view's URL.
    """

    instance_view: type[InstanceView] | None = None

    @classmethod
    def get_object(cls, request: HttpRequest) -> Model:
        """The one object this section shows. Called after check_request, so
        it may dereference required_request_attrs; the framework then runs
        check_access on the object."""
        raise NotImplementedError

    @classmethod
    def get_instance_view(cls, request: HttpRequest) -> InstanceView:
        if cls.instance_view is None:
            raise ValueError(f"{cls.__name__} must define instance_view")
        cls.check_request(request)
        instance = cls.get_object(request)
        cls.check_access(request, instance)
        return cls.instance_view(instance)


class BaseViewConfig(SectionConfigBase):
    """A section that renders one root panel with no instance and no table."""

    panel: type[Panel]


class ListViewPanel(DataTablePanel):
    """The table a ListViewConfig's list page renders.

    The framework binds it as a root panel and sets `data_table` from the
    config's `list_view` on the bound instance, so every list refreshes the
    same way a table panel does. `bulk_actions` is set the same way, from the
    config's `get_bulk_actions`. `cell_context` is set from the config's
    `get_cell_context` and merged into the context the cell templates render
    with. `config` is the bound ListViewConfig, and the export hooks
    (`get_export_queryset`, `before_export`, `get_export_scope_slug`) forward
    to it.
    """

    title = ""
    actions: list[PanelAction] = []
    bulk_actions: list[BulkAction] = []
    cell_context: dict[str, object] = {}
    config: type[ListViewConfig]
    #: The tab this table belongs to, or None on an untabbed section.
    tab: ListTab | None = None
    #: One entry per tab of the section (name, title, url, active, count),
    #: for the header band's tab strip. Empty on an untabbed section.
    tabs: list[dict[str, object]] = []

    def get_row_sequence(self, request: HttpRequest) -> Sequence[object] | None:
        if self.tab is not None and self.tab.row_sequence is not None:
            return self.tab.row_sequence(request)
        if not self.config.models or (self.tab is not None and self.tab.model):
            return None
        rows = self.config.get_row_sequence(request)
        if rows is None:
            raise ImproperlyConfigured(
                f"{self.config.__name__} lists several models, so it must "
                "override `get_row_sequence`."
            )
        return rows

    def get_export_queryset(self, request: HttpRequest) -> QuerySet:
        if self.tab is not None:
            return self.tab.list_view.get_queryset(request)
        return self.config.get_export_queryset(request)

    def before_export(self, request: HttpRequest, rows: QuerySet) -> QuerySet:
        return self.config.before_export(request, rows)

    def get_export_scope_slug(self, request: HttpRequest) -> str:
        return self.config.get_export_scope_slug(request)

    def get_poll_marker(self) -> str:
        return self.config.get_poll_marker(
            list(self._first_page.object_list), self._first_page.paginator.count
        )

    def get_actions(self) -> list[PanelAction]:
        return self.actions

    def table_refresh_events(self) -> tuple[str, ...]:
        if self.tab is not None:
            return self.tab.refresh_events
        return self.config.refresh_events

    def get_bulk_actions(self) -> list[BulkAction]:
        return self.bulk_actions

    def get_context_data(self) -> dict[str, object]:
        context = super().get_context_data()
        context.update(self.cell_context)
        # The page header renders the panel-level actions, so the card must
        # not repeat them in its own header or footer.
        context["panel_header_actions"] = []
        context["actions"] = []
        return context


type SectionConfig = (
    type[ListViewConfig] | type[ObjectViewConfig] | type[BaseViewConfig]
)


@dataclass(frozen=True)
class NavGroup:
    """A headed group of sections in the sidebar."""

    heading: str
    sections: list[SectionConfig]


def sections_by_url_name(config: list[NavGroup]) -> dict[str, SectionConfig]:
    """Every section in `config`, keyed by url_name, which must be unique."""
    sections: dict[str, SectionConfig] = {}
    for group in config:
        for section in group.sections:
            if section.url_name in sections:
                raise ImproperlyConfigured(
                    f"Two sections share the url_name '{section.url_name}'."
                )
            sections[section.url_name] = section
    for section in sections.values():
        if section.menu_parent and section.menu_parent not in sections:
            raise ImproperlyConfigured(
                f"{section.__name__} names the menu parent "
                f"'{section.menu_parent}', which no section has as its url_name."
            )
    return sections


def _menu_parent(
    section: SectionConfig, sections: dict[str, SectionConfig]
) -> SectionConfig | None:
    """The section whose menu item stands for `section`, when it has none of its own."""
    if section.in_menu or not section.menu_parent:
        return None
    return sections[section.menu_parent]


def first_visible_section(
    config: list[NavGroup], request: HttpRequest
) -> SectionConfig | None:
    """The first section the menu shows `request`, or None when it shows none."""
    for group in config:
        for section in group.sections:
            if section.is_in_menu(request):
                return section
    return None


@dataclass(frozen=True)
class _ResolvedAction:
    action: PanelAction | BulkAction
    ctx: PanelContext
    #: The action that reverses `action`, when it names one and this is a submit.
    undo: _ResolvedAction | None = None


@dataclass(frozen=True)
class _Resolved:
    section: SectionConfig
    root: Panel
    panel: Panel
    instance: Model | None = None
    instance_view: InstanceView | None = None
    parents: tuple[Panel, ...] = field(default_factory=tuple)
    action: _ResolvedAction | None = None
    #: True when the path addresses an instance's quick-view drawer rather
    #: than any panel or action, so panel_framework_view can branch to it
    #: before touching the panel tree at all.
    quick_view: bool = False
    #: The id of the recorded bulk run whose status the path polls, on
    #: `panel`, the table it was started from.
    run_id: str | None = None


class _NamedAction(Protocol):
    action_name: str


def _find_action[T: _NamedAction](actions: list[T], name: str) -> T | None:
    for action in actions:
        if action.action_name == name:
            return action
    return None


def _resolve_action(
    request: HttpRequest,
    section: SectionConfig,
    instance_view: InstanceView | None,
    root: Panel,
    current: Panel,
    name: str,
) -> _ResolvedAction:
    """The action `name` addresses. For a submit of one that names an undo
    action, that action too, checked before anything is written."""

    def find(action_name: str) -> _ResolvedAction:
        return _find_addressed_action(
            request, section, instance_view, root, current, action_name
        )

    resolved = find(name)
    action = resolved.action
    if not (
        request.method in ("POST", "DELETE")
        and isinstance(action, PostOnClickAction)
        and action.undo_action
    ):
        return resolved
    declared = f"{type(action).__name__}.undo_action is {action.undo_action!r}"
    try:
        undo = find(action.undo_action)
    except Http404 as err:
        raise ImproperlyConfigured(
            f"{declared}, which is not listed beside it."
        ) from err
    if isinstance(undo.action, BulkAction):
        raise ImproperlyConfigured(f"{declared}, which is a BulkAction.")
    row_params = {action.row_param, undo.action.row_param} - {None}
    if len(row_params) > 1:
        raise ImproperlyConfigured(f"{declared}, whose row_param differs from its own.")
    target = UndoTarget(
        url=undo.action.get_action_url(undo.ctx),
        row_param=undo.action.row_param,
        row_value=undo.action.get_row_value,
    )
    return _ResolvedAction(action, replace(resolved.ctx, undo_target=target), undo)


def _find_addressed_action(
    request: HttpRequest,
    section: SectionConfig,
    instance_view: InstanceView | None,
    root: Panel,
    current: Panel,
    name: str,
) -> _ResolvedAction:
    """An action addressed on the current panel, or on the page it roots."""
    if current is root:
        if (
            issubclass(section, ListViewConfig)
            and instance_view is None
            and not (isinstance(root, ListViewPanel) and root.tab is not None)
        ):
            action = section.get_action(request, name)
            if action is not None:
                return _ResolvedAction(action, root.ctx)
        if instance_view is not None:
            action = instance_view.get_action(name)
            if action is not None:
                return _ResolvedAction(action, root.ctx)
    panel_action = _find_action(current.get_actions(), name)
    if panel_action is not None:
        return _ResolvedAction(panel_action, current.ctx)
    if isinstance(current, DataTablePanel):
        bulk_action = _find_action(current.get_bulk_actions(), name)
        if bulk_action is not None:
            return _ResolvedAction(bulk_action, current.ctx)
    raise Http404(f"Action '{name}' not found")


def _tab_url(section_url: str, tabs: list[ListTab], tab: ListTab) -> str:
    """The URL a tab is served at: the section's own for the first tab."""
    if tab is tabs[0]:
        return section_url
    return f"{section_url}/{TAB_SEGMENT}/{tab.name}"


def _pick_tab(tabs: list[ListTab], parts: list[str]) -> tuple[ListTab, int]:
    """The tab a path addresses and the index of the first part after it.

    The section's own path addresses the first tab; `__tab/<name>` addresses
    the one named, and an unknown name is a 404.
    """
    if parts[1:2] != [TAB_SEGMENT]:
        return tabs[0], 1
    if len(parts) < 3:
        raise Http404(f"Missing name after '{TAB_SEGMENT}'")
    for tab in tabs:
        if tab.name == parts[2]:
            return tab, 3
    raise Http404(f"Unknown tab '{parts[2]}'")


class _InstanceMovedError(Exception):
    """The instance a GET asked for has a replacement. Not an Http404, so it
    passes the handling of missing pages on its way to the view."""

    def __init__(self, pk: str) -> None:
        super().__init__(pk)
        self.pk = pk


def _find_instance_view(
    request: HttpRequest, section: type[ListViewConfig], pk: str
) -> InstanceView:
    """The instance view for `pk`. A missing instance that has a replacement
    raises _InstanceMovedError."""
    try:
        return section.get_instance_view(request, pk)
    except Http404:
        if request.method in ("GET", "HEAD"):
            # Nothing is looked up for a request the section would turn away.
            section.check_request(request)
            moved_to = section.get_instance_redirect(request, pk)
            if moved_to is not None:
                raise _InstanceMovedError(moved_to) from None
        raise


def _moved_response(
    request: HttpRequest, url_name: str, parts: list[str], pk: str
) -> HttpResponse:
    """Send a request for `parts` to the same place on the instance `pk`."""
    extra_url_kwargs: dict[str, str] = getattr(request, "panel_url_kwargs", {})

    def url_of(path_parts: list[str]) -> str:
        return reverse(
            url_name,
            kwargs={"path_string": "/".join(path_parts), **extra_url_kwargs},
        )

    # htmx ignores HX-Redirect while restoring history, where it asks for a page.
    if request.headers.get("HX-Request") == "true" and not _is_history_restore(request):
        # A fragment of the old page has nowhere to go on the new one, so the
        # whole instance page loads.
        response = HttpResponse(status=204)
        response["HX-Redirect"] = url_of([parts[0], pk])
        return response
    url = url_of([parts[0], pk, *parts[2:]])
    if query := request.META.get("QUERY_STRING"):
        url = f"{url}?{query}"
    # A 302, not a 301: the replacement can itself be replaced later.
    return HttpResponseRedirect(url)


def _bind_root(
    request: HttpRequest,
    section: SectionConfig,
    parts: list[str],
    section_url: str,
) -> tuple[Panel, InstanceView | None, int]:
    """Bind the section's root panel. Returns it, the instance view if there
    is one, and the index of the first path part after the root."""
    if issubclass(section, ListViewConfig):
        if len(parts) == 1 or parts[1].startswith("__"):
            tabs = section.get_tabs(request)
            tab: ListTab | None = None
            consumed = 1
            if parts[1:2] == [TAB_SEGMENT] and not tabs:
                raise Http404(f"{section.__name__} has no tabs")
            if tabs:
                tab, consumed = _pick_tab(tabs, parts)
            elif section.list_view is None:
                # A section outside the menu is reached only from other
                # pages, so a guessed list URL is a missing page. One the
                # menu links to is misconfigured and must fail loudly.
                if section.in_menu:
                    raise ImproperlyConfigured(
                        f"{section.__name__} is in the menu but defines no "
                        "list_view; set list_view, or in_menu = False"
                    )
                raise Http404(f"{section.__name__} has no list page")
            base_url = (
                _tab_url(section_url, tabs, tab) if tab is not None else section_url
            )
            # No check_request here, as today: the list root binds (and the
            # unauthenticated stub playwright tests browse it) before any
            # access check runs.
            table = ListViewPanel(
                PanelContext(
                    request=request,
                    instance=None,
                    base_url=base_url,
                    name="",
                    config=section,
                    scope=section.get_scope(request),
                    page_url=base_url,
                )
            )
            if tab is not None:
                table.tab = tab
                table.tabs = [
                    {
                        "name": each.name,
                        "title": each.label,
                        "url": _tab_url(section_url, tabs, each),
                        "active": each is tab,
                        "count": None,
                    }
                    for each in tabs
                ]
                if tab.row_sequence is not None:
                    _check_sequence_table(tab.list_view)
                table.data_table = tab.list_view
                table.table_key = tab.table_key
                table.actions = tab.actions(request)
            else:
                if section.models:
                    _check_sequence_table(section.list_view)
                table.data_table = section.list_view
                table.table_key = section.table_key
                table.actions = section.get_actions(request)
            table.poll_seconds = section.poll_seconds
            table.poll_prompt_label = section.poll_prompt_label
            table.bulk_actions = (
                tab.bulk_actions(request)
                if tab is not None and tab.bulk_actions is not None
                else section.get_bulk_actions(request)
            )
            table.cell_context = section.get_cell_context(request)
            table.config = section
            return table, None, consumed
        instance_view = _find_instance_view(request, section, parts[1])
        instance_view.section = section
        instance_base_url = f"{section_url}/{parts[1]}"
        return (
            instance_view.panel(
                PanelContext(
                    request=request,
                    instance=instance_view.instance,
                    base_url=instance_base_url,
                    name="",
                    config=section,
                    scope=section.get_scope(request),
                    page_url=instance_base_url,
                )
            ),
            instance_view,
            2,
        )
    if issubclass(section, ObjectViewConfig):
        instance_view = section.get_instance_view(request)
        instance_view.section = section
        return (
            instance_view.panel(
                PanelContext(
                    request=request,
                    instance=instance_view.instance,
                    base_url=section_url,
                    name="",
                    config=section,
                    scope=section.get_scope(request),
                    page_url=section_url,
                )
            ),
            instance_view,
            1,
        )
    section.check_request(request)
    return (
        section.panel(
            PanelContext(
                request=request,
                instance=None,
                base_url=section_url,
                name="",
                config=section,
                scope=section.get_scope(request),
                page_url=section_url,
            )
        ),
        None,
        1,
    )


def _resolve_path(
    parts: list[str],
    sections: dict[str, SectionConfig],
    request: HttpRequest,
    section_url: str,
) -> _Resolved:
    """Walk the URL path parts down from a section to the panel or action they address.

    `<child_segment>/<name>` steps into a container's children,
    and `__actions/<name>` or `__runs/<id>` must come last.
    """
    try:
        section = sections[parts[0]]
    except KeyError as err:
        raise Http404(f"Unknown path segment '{parts[0]}'") from err
    if not (section.is_visible(request) and section.is_available(request)):
        raise Http404("Section not shown")

    if (
        issubclass(section, ListViewConfig)
        and section.instance_view is None
        and section.quick_view is not None
        and len(parts) == 3
        and parts[2] == "__quick-view"
    ):
        # A row with no page of its own still opens in the drawer. The list
        # root stands in as the root, so a non-htmx request goes back to the
        # list; get_instance runs check_access on the row.
        list_root, _, _ = _bind_root(request, section, parts[:1], section_url)
        return _Resolved(
            section=section,
            root=list_root,
            panel=list_root,
            instance=section.get_instance(request, parts[1]),
            quick_view=True,
        )

    root, instance_view, i = _bind_root(request, section, parts, section_url)
    if not root.is_shown():
        raise Http404("Panel not shown")

    # A terminal __quick-view segment addresses the instance's drawer, not
    # any panel or action, so it is matched before the loop below ever
    # starts. get_instance_view has already run check_access on instance_view
    # by this point, so the drawer route adds no authorisation of its own.
    if (
        parts[i:] == ["__quick-view"]
        and instance_view is not None
        and issubclass(section, ListViewConfig)
    ):
        return _Resolved(
            section=section,
            root=root,
            panel=root,
            instance=instance_view.instance,
            instance_view=instance_view,
            quick_view=True,
        )

    current = root
    parents: list[Panel] = []
    action: _ResolvedAction | None = None
    run_id: str | None = None
    while i < len(parts):
        segment = parts[i]
        if i + 1 >= len(parts):
            raise Http404(f"Missing name after '{segment}'")
        name = parts[i + 1]
        if segment == "__actions" and i + 2 == len(parts):
            action = _resolve_action(
                request, section, instance_view, root, current, name
            )
        elif segment == "__runs" and i + 2 == len(parts):
            run_id = name
        elif current.child_segment and segment == current.child_segment:
            parents.append(current)
            current = current.child(name)
        else:
            raise Http404(f"Cannot resolve path segment '{segment}'")
        i += 2

    return _Resolved(
        section=section,
        root=root,
        panel=current,
        instance=instance_view.instance if instance_view else None,
        instance_view=instance_view,
        parents=tuple(parents),
        action=action,
        run_id=run_id,
    )


@dataclass(frozen=True)
class _BulkConfirmation:
    """A bulk action's confirmation or error state for a JavaScript-off
    request. Rendered as a full interface page rather than an htmx fragment,
    so the reader sees the same message with the surrounding page chrome."""

    count: int
    noun: str
    noun_singular: str
    action: BulkAction
    action_url: str
    selection: Selection
    error: str
    status: int
    wording: ConfirmationWording | None = None
    notice: str = ""
    expected_count: int = 0
    confirm_disabled: bool = False
    form: forms.Form | None = None
    cleaned_data: dict[str, object] = field(default_factory=dict)
    #: Set when the action's form has no valid choice yet, so there is no
    #: cleaned data for the action to word a title from.
    title: str = ""
    #: How many of the selected rows the action will change, once they are
    #: classified. The title counts these, as the sentence does, so the two
    #: never disagree on a mixed selection. None means every row changes.
    changed_count: int | None = None
    #: Why the confirm is disabled when no selected row would change, shown
    #: as a warning callout in the body. An `error` takes its place.
    disabled_reason: str = ""
    #: True when the confirmed run happens inside the request, so the dialog
    #: locks until it ends; a background run returns at once.
    runs_in_request: bool = False

    def _default_title(self, count: int) -> str:
        """The title of an action that words none. An error gives no count,
        since nothing is about to change."""
        if self.error:
            return f"{self.action.label}?"
        counted = count_phrase(count, self.noun_singular, self.noun)
        return f"{self.action.label} {counted}?"

    def context(self) -> dict[str, object]:
        title_count = self.count if self.changed_count is None else self.changed_count
        # With nothing to change the title is the action's label: a sentence
        # counting zero records says nothing the warning does not.
        nothing_to_change = bool(self.disabled_reason) and not self.error
        title = (
            self.title
            or (f"{self.action.label}?" if nothing_to_change else "")
            or self.action.confirmation_title(title_count, self.cleaned_data)
            or self._default_title(title_count)
        )
        sentence = self.wording.sentence if self.wording else ""
        return {
            "title": title,
            "nothing_to_change": nothing_to_change,
            # The body never repeats the title, so a sentence the title was
            # worded from is left out.
            "show_sentence": bool(sentence)
            and sentence.removesuffix(".") + "?" != title,
            "action": self.action,
            "action_url": self.action_url,
            "selection": self.selection,
            "count": self.count,
            "noun": self.noun,
            "error": self.error,
            "wording": self.wording,
            "notice": self.notice,
            "expected_count": self.expected_count,
            "confirm_disabled": self.confirm_disabled or bool(self.error),
            "confirm_disabled_reason": self.error or self.disabled_reason,
            "form": self.form,
            "runs_in_request": self.runs_in_request,
        }


#: The most row ids a bulk result's refresh events carry. Only a quick view
#: reads them, and a header of hundreds of UUIDs, once per event, can exceed
#: a proxy's header buffer; past this the events carry none, as a background
#: run's do.
REFRESH_IDS_LIMIT = 50
EXPORT_CHUNK_SIZE = 500
#: The request header a poll carries: the marker the page last saw.
POLL_MARKER_HEADER = "X-Panel-Poll-Marker"


def _result_response(
    request: HttpRequest,
    panel: DataTablePanel,
    action: BulkAction,
    result: BulkResult,
    noun: str,
    headline: str,
    selected_keys: list[str],
) -> HttpResponse:
    """The summary of a finished run.

    Over htmx it replaces the confirmation in the modal and fires the
    panel's refresh events, so the table updates behind the summary. Without
    JavaScript the table page reloads with the summary as a flash, so a
    refresh or Back cannot submit the confirmed form again.
    """
    if request.headers.get("HX-Request") != "true":
        messages.success(request, " ".join([headline, *_result_lines(action, result)]))
        return HttpResponseRedirect(_history_url(panel, request), status=303)
    ids = selected_keys if len(selected_keys) <= REFRESH_IDS_LIMIT else []
    return bulk_result_fragment(
        request,
        action,
        result,
        noun,
        headline,
        dict.fromkeys(_table_refresh_events(panel), ids),
    )


def bulk_result_fragment(
    request: HttpRequest,
    action: BulkAction,
    result: BulkResult,
    noun: str,
    headline: str,
    refresh: dict[str, list[str]],
) -> HttpResponse:
    """The result modal fragment, firing `refresh` so the table updates
    behind it. A background run's status poll answers with this too."""
    html = render_to_string(
        action.result_template_name,
        _result_context(action, result, noun, headline),
        request=request,
    )
    response = HttpResponse(html)
    response["HX-Trigger"] = build_hx_trigger(refresh)
    return response


def _table_refresh_events(panel: DataTablePanel) -> tuple[str, ...]:
    """The events that refresh `panel`'s table. A list page's table is
    refreshed by its tab's events, or its section's on an untabbed one, rather
    than the panel's own."""
    if isinstance(panel, ListViewPanel) and panel.tab is not None:
        return panel.tab.refresh_events
    config = panel.ctx.config
    if issubclass(config, ListViewConfig):
        return config.refresh_events
    return panel.refresh_events


def _result_lines(action: BulkAction, result: BulkResult) -> list[str]:
    """One sentence per kind of skip or failure."""
    return [
        action.result_line(item) for item in result.counts if item.status != "changed"
    ]


def _result_context(
    action: BulkAction, result: BulkResult, noun: str, headline: str
) -> dict[str, object]:
    return {
        "action": action,
        "result": result,
        "noun": noun,
        "headline": headline,
        "result_lines": _result_lines(action, result),
    }


def _background_response(
    request: HttpRequest, panel: DataTablePanel, action: BulkAction, run: BackgroundRun
) -> HttpResponse:
    """The reader stays on the table. Over htmx the modal closes and the
    table's selection component polls `run.status_url` until the result
    arrives; without JavaScript the table page reloads with a flash."""
    if request.headers.get("HX-Request") == "true":
        response = HttpResponse(status=204)
        response["HX-Trigger"] = build_hx_trigger(
            {},
            close_modal=True,
            signals={
                BULK_RUN_STARTED_EVENT: {
                    "region": panel.region_id,
                    "action": action.action_name,
                    "label": action.label,
                    "status_url": run.status_url,
                }
            },
        )
        return response
    messages.info(
        request,
        f"{action.label} is running in the background. "
        "You'll get a notification when it finishes.",
    )
    return HttpResponseRedirect(_history_url(panel, request), status=303)


def _confirmation_response(
    request: HttpRequest, confirmation: _BulkConfirmation
) -> HttpResponse | _BulkConfirmation:
    """The confirmation or error state: an htmx fragment, or the
    `_BulkConfirmation` itself for the page-level render."""
    if request.headers.get("HX-Request") == "true":
        html = render_to_string(
            confirmation.action.confirm_template_name,
            confirmation.context(),
            request=request,
        )
        return HttpResponse(html, status=confirmation.status)
    return confirmation


def _nothing_to_change_reason(count: int, singular: str, plural: str) -> str:
    """Why a confirmation whose every selected row would be skipped offers
    no confirm: the skip lines above it say which reasons apply."""
    selected = count_phrase(count, f"selected {singular}", f"selected {plural}")
    if count == 1:
        return f"Nothing to change: the {selected} will be skipped."
    return f"Nothing to change: all {selected} will be skipped."


def _background_wording() -> ConfirmationWording:
    """The confirmation for a run too large to preview: where the skips will be
    reported. The title gives the total."""
    return ConfirmationWording(
        consequences=[
            "It runs in the background. You'll get a notification when it finishes."
        ],
    )


def _picker_holds_a_value(picker: forms.Form) -> bool:
    """True when any field of the bound picker was submitted non-empty."""
    return any(field.value() not in field.field.empty_values for field in picker)


def _drop_errors_on_empty_fields(picker: forms.Form) -> None:
    """Clears the error of every field of the bound picker that holds no value."""
    for bound_field in picker:
        if bound_field.value() in bound_field.field.empty_values:
            picker.errors.pop(bound_field.name, None)


def _handle_bulk_action(
    request: HttpRequest, action: BulkAction, ctx: PanelContext, panel: DataTablePanel
) -> HttpResponse | _BulkConfirmation:
    """Permission, selection, resolution, confirmation and execution for one
    bulk-action POST.

    An htmx request always gets an HTML fragment back. A plain request gets
    a `_BulkConfirmation` instead, which must render with the page's own
    chrome rather than as a bare fragment, or a redirect once the action ran.
    """
    if not action.has_permission(request):
        return HttpResponse(status=403)

    action_url = action.get_action_url(ctx)
    noun = panel.noun(request)
    noun_singular = panel.noun_singular(request)

    def error_response(
        selection: Selection, count: int, error: str
    ) -> HttpResponse | _BulkConfirmation:
        # A form action words its title from the picked value, which an error
        # raised before the form is read never has.
        title = f"{action.label}?" if action.form_class is not None else ""
        return _confirmation_response(
            request,
            _BulkConfirmation(
                count,
                noun,
                noun_singular,
                action,
                action_url,
                selection,
                error,
                422,
                title=title,
            ),
        )

    selection = parse_selection(request)
    queryset = resolve_selection(panel, request, selection)
    count = queryset.count()
    if count == 0:
        if selection.mode == "keys" and selection.keys:
            # Rows were ticked but none resolves: they left the user's scope
            # after the page loaded, the same 404 a single-row action gives.
            raise Http404("None of the selected rows is available")
        return error_response(selection, count, "Nothing selected")
    if isinstance(action, RecordedBulkAction) and resolve_site(request) is None:
        # Said before the preview, not after the confirm: a run with no site
        # could never be recorded.
        return error_response(selection, count, NO_SITE_ERROR)
    in_background = action.runs_in_background(count)
    # A whole filtered table is bounded only when a task does the work.
    if count > action.max_rows and not (
        selection.mode == "all_matching" and in_background
    ):
        what = "matching" if selection.mode == "all_matching" else "selected"
        message = f"{count} {what}; the limit is {action.max_rows}"
        return error_response(selection, count, message)

    form = BulkConfirmForm(request.POST)
    if not form.is_valid():
        return error_response(selection, count, "The request was not valid")
    confirmed = bool(form.cleaned_data["confirmed"])
    expected_count = form.cleaned_data["expected_count"]
    if confirmed and expected_count is None:
        return error_response(selection, count, "The request was not valid")

    picker = action.get_form(
        request, request.POST if form.cleaned_data["refresh"] or confirmed else None
    )
    # Read once, before any error is cleared: a picker still missing a value has
    # nothing to preview, even when it shows no error.
    picker_is_complete = picker is not None and picker.is_valid()
    if (
        picker is not None
        and picker.is_bound
        and not confirmed
        and not picker_is_complete
    ):
        # A refresh previews the choice made so far. A field that is still
        # empty has not been reached yet, so it shows no error; one that holds
        # a value keeps the value and its error.
        if _picker_holds_a_value(picker):
            _drop_errors_on_empty_fields(picker)
        else:
            picker = action.get_form(request, None)
    cleaned_data: dict[str, object] = {}
    if picker is not None:
        if picker_is_complete:
            cleaned_data = picker.cleaned_data
        else:
            # Without a valid choice there is nothing to preview. That is an
            # error only when the picker shows one.
            return _confirmation_response(
                request,
                _BulkConfirmation(
                    count=count,
                    noun=noun,
                    noun_singular=noun_singular,
                    action=action,
                    action_url=action_url,
                    selection=selection,
                    error="",
                    status=422 if picker.errors else 200,
                    wording=ConfirmationWording(
                        sentence=f"{count_phrase(count, noun_singular, noun)} selected."
                    ),
                    expected_count=count,
                    # The confirm stays enabled: submitting without a choice
                    # answers with the picker's own field error.
                    form=picker,
                    title=f"{action.label}?",
                ),
            )

    classified: dict[str, BulkOutcome] | None = (
        None if in_background else action.classify_all(request, queryset, cleaned_data)
    )
    changed_count = (
        count
        if classified is None
        else sum(1 for item in classified.values() if item.status == "changed")
    )

    def confirmation(status: int = 200, notice: str = "") -> _BulkConfirmation:
        # The wording's cost grows with the selection, so it is built only
        # for a response that shows it; a confirmed run never does.
        wording = (
            _background_wording()
            if in_background
            else action.confirmation_wording(
                request, queryset, classified, cleaned_data
            )
        )
        return _BulkConfirmation(
            count=count,
            noun=noun,
            noun_singular=noun_singular,
            action=action,
            action_url=action_url,
            selection=selection,
            error="",
            status=status,
            wording=wording,
            notice=notice,
            expected_count=count,
            confirm_disabled=changed_count == 0,
            form=picker,
            cleaned_data=cleaned_data,
            changed_count=changed_count,
            runs_in_request=not in_background,
            disabled_reason=(
                _nothing_to_change_reason(count, noun_singular, noun)
                if changed_count == 0 and count
                else ""
            ),
        )

    if not confirmed:
        return _confirmation_response(request, confirmation())
    if expected_count != count:
        return _confirmation_response(
            request,
            confirmation(422, "The selection changed since you opened this."),
        )
    if changed_count == 0:
        return _confirmation_response(request, confirmation(422))

    selected_keys = [str(pk) for pk in queryset.values_list("pk", flat=True)]
    outcome = action.execute(ctx, queryset, cleaned_data)
    if isinstance(outcome, BackgroundRun):
        return _background_response(request, panel, action, outcome)
    headline = f"{count_noun(queryset.model, outcome.changed)} changed."
    return _result_response(
        request, panel, action, outcome, noun, headline, selected_keys
    )


def _handle_action(
    request: HttpRequest, resolved: _ResolvedAction, panel: Panel | None = None
) -> HttpResponse | _BulkConfirmation:
    """Check permission, then submit (POST, DELETE) or render (GET) the action.

    A BulkAction runs the confirm-then-act flow instead, over `panel` — the
    DataTablePanel it was resolved on, always set by the caller for a
    BulkAction.
    """
    action = resolved.action
    ctx = resolved.ctx

    if isinstance(action, BulkAction):
        if not isinstance(panel, DataTablePanel):
            raise ImproperlyConfigured(
                "A BulkAction must resolve with its DataTablePanel."
            )
        return _handle_bulk_action(request, action, ctx, panel)

    if not action.has_permission(ctx):
        if request.headers.get("HX-Request") != "true":
            raise PermissionDenied
        return denied_response(ctx, action)

    if request.method in ("POST", "DELETE"):
        if _keeps_messages(action, panel):
            request.panel_keeps_messages = True
        if UNDO_TOKEN_PARAM in request.POST:
            return _run_undo(request, action, ctx)
        response = action.handle_submit(ctx)
        button = offered_undo(request)
        if (
            resolved.undo is not None
            and button is not None
            and not _may_press(button, resolved.undo)
        ):
            withdraw_undo(request)
        return response
    return action.render_fragment(ctx)


def _may_press(button: UndoButton, undo: _ResolvedAction) -> bool:
    """Whether the user may run the undo action as `button` posts it, so whether
    to offer it. The permission may depend on the row or the data it posts,
    which are not those of the request being answered."""
    request = copy(undo.ctx.request)
    request.method = "POST"
    request.GET = QueryDict(urlsplit(button.url).query)
    posted = QueryDict(mutable=True)
    posted.update(button.values)
    request.POST = posted
    try:
        return cast(PanelAction, undo.action).has_permission(
            replace(undo.ctx, request=request)
        )
    except Http404:
        return False


def _run_undo(
    request: HttpRequest, action: PanelAction, ctx: PanelContext
) -> HttpResponse:
    """Submit the undo action, unless what the token watches has changed."""
    try:
        token = read_undo_token(request.POST[UNDO_TOKEN_PARAM])
    except BadSignature:
        return HttpResponseBadRequest()
    # The locks are held until the action has written, so nothing changes
    # between the comparison and the write.
    with transaction.atomic():
        records = token.lock()
        if refusal := token.refusal(records):
            return _undo_refused(ctx, action, token, records, refusal)
        before = waiting_count(request)
        with drop_queued_on_error(request):
            response = action.handle_submit(ctx)
        if response.status_code >= 400:
            transaction.set_rollback(True)
            drop_queued_since(request, before)
    if response.status_code < 400 and waiting_count(request) == before:
        queue_success(request, "Undone.")
    return response


def _undo_refused(
    ctx: PanelContext,
    action: PanelAction,
    token: UndoToken,
    records: list[Model | None],
    refusal: Literal["changed", "gone"],
) -> HttpResponse:
    """A dialog saying why nothing was undone, with the events that make the
    page behind it show the record as it now stands."""
    reason = {
        "changed": "the record has changed since. Check it and make the change there.",
        "gone": "the record no longer exists.",
    }[refusal]
    done = token.message.removesuffix(".")
    response = refusal_response(
        ctx, title="Not undone", message=f'"{done}" was not undone: {reason}'
    )
    # Any of the watched records may be the one that changed.
    events = action.get_success_events(None)
    for record in records:
        if record is not None:
            for name, ids in action.get_success_events(record).items():
                events.setdefault(name, []).extend(ids)
    response["HX-Trigger"] = build_hx_trigger(events)
    return response


def _keeps_messages(action: PanelAction, panel: Panel | None) -> bool:
    """Whether the answer to `action` leaves queued messages for later: it moves
    a row, or saves a live form."""
    if isinstance(action, ReorderRowAction):
        return True
    return (
        isinstance(panel, FormPanel)
        and panel.live
        and isinstance(action, FormPanelAction)
        and action.is_inline
    )


def _is_htmx_fragment_request(request: HttpRequest, parts: list[str]) -> bool:
    """Whether htmx asked for a piece of a page (an action, a run's status, a
    quick view, a table region or the modal body) rather than the page itself."""
    if request.headers.get("HX-Request") != "true":
        return False
    hx_target = request.headers.get("HX-Target", "")
    return (
        not FRAGMENT_SEGMENTS.isdisjoint(parts)
        or hx_target.endswith("-table")
        or hx_target == "app-modal-body"
    )


def _handle_run_status(request: HttpRequest, resolved: _Resolved) -> HttpResponse:
    """Polled by the table a background run was started from: 204 while it
    runs, then the result modal, which refreshes the table behind it.

    Only the requester sees a run, and only from the table and scope it was
    started on; anyone else, and a run from elsewhere, gets the 404 a missing
    one does. The list root binds without `check_request`, so the
    authentication check is made here rather than assumed.
    """
    panel = resolved.panel
    if not isinstance(panel, DataTablePanel) or not request.user.is_authenticated:
        raise Http404("No such run")
    runs = BulkActionRun.objects.for_request(request).filter(
        requested_by=request.user,
        table_key=panel.table_key,
        **scope_lookup(panel.ctx.scope),
    )
    try:
        run = get_object_or_404(runs, pk=resolved.run_id)
    except ValidationError as err:
        raise Http404(f"'{resolved.run_id}' is not a valid identifier") from err
    if run.status in (RunStatus.QUEUED, RunStatus.RUNNING):
        return HttpResponse(status=204)
    action = action_for(run)
    if isinstance(action, RecordedBulkAction):
        action.on_result_shown(request, run)
    # Not the run's keys: a background run can cover thousands of rows,
    # more than REFRESH_IDS_LIMIT allows, and only a quick view reads the ids.
    refresh: dict[str, list[str]] = {
        event: [] for event in _table_refresh_events(panel)
    }
    if action is not None and run.status == RunStatus.DONE and run.result is not None:
        model = action.noun_model
        result = BulkResult.from_json(run.result)
        return bulk_result_fragment(
            request,
            action,
            result,
            panel.noun(request),
            f"{count_noun(model, result.changed)} changed.",
            refresh,
        )
    # A run whose action has since been renamed or removed has no result
    # template to render, so its stored outcome is summarised instead.
    summary = (
        f"Stopped {stopped_after(run, action)}."
        if run.status == RunStatus.FAILED
        else run_summary(run)
    )
    response = render(
        request,
        "panel_framework/partials/bulk_run_stopped.html",
        {"label": run_label(run, action), "run": run, "summary": summary},
    )
    response["HX-Trigger"] = build_hx_trigger(refresh)
    return response


def _handle_quick_view(
    request: HttpRequest,
    section: SectionConfig,
    instance: Model | None,
    instance_url: str,
) -> HttpResponse:
    """Render the drawer frame for `instance`, or send a non-htmx request to
    its full page.

    Called only once _resolve_path has matched a terminal __quick-view
    segment against a ListViewConfig with a bound instance, so
    get_instance_view has already run check_access (and therefore
    authorise_instance) on instance.
    """
    if not issubclass(section, ListViewConfig) or section.quick_view is None:
        raise Http404(f"{section.__name__} has no quick view")
    if instance is None:
        raise ValueError("A quick-view route must resolve to a bound instance")
    if request.headers.get("HX-Request") != "true":
        return redirect(instance_url)
    quick_view = section.quick_view(request, instance)
    return render(
        request,
        "panel_framework/quick_view/frame.html",
        {
            "quick_view": quick_view,
            "title": quick_view.get_title(),
            "subtitle": quick_view.get_subtitle(),
            # Space-separated event names: simple identifiers, so no JSON
            # escaping is needed in the data-* attribute.
            "refresh_events": " ".join(quick_view.refresh_events),
            "entity_id": str(instance.pk),
            **quick_view.get_context_data(),
        },
    )


def _poll_response(request: HttpRequest, panel: Panel) -> HttpResponse | None:
    """The answer to a poll that needs no region render, or None when the
    region should render.

    A poll names the marker it last saw. The same marker gets a 204, so
    nothing on the page changes. A new marker on a page the region cannot be
    swapped in place gets only the prompt, retargeted to the panel's prompt
    slot.
    """
    sent = request.headers.get(POLL_MARKER_HEADER)
    if sent is None or not panel.poll_seconds:
        return None
    marker = panel.poll_marker
    if marker and marker == sent:
        return HttpResponse(status=204)
    if panel.swaps_poll_in_place():
        return None
    response = render(
        request,
        "panel_framework/partials/poll_prompt.html",
        {"panel": panel, "marker": marker},
    )
    response["HX-Retarget"] = f"#{panel.region_id}-poll-prompt"
    response["HX-Reswap"] = "innerHTML"
    return response


def _vary_on_htmx(
    response: HttpResponse | StreamingHttpResponse,
) -> HttpResponse | StreamingHttpResponse:
    """One URL answers with a page, a bundle or a fragment depending on these
    headers, so a cache must key on them."""
    patch_vary_headers(
        response,
        [
            "HX-Request",
            "HX-Target",
            "HX-History-Restore-Request",
            "X-Panel-Open-Groups",
        ],
    )
    return response


def _available(actions: list[PanelAction], ctx: PanelContext) -> list[PanelAction]:
    return [action for action in actions if action.is_available(ctx)]


def _main_for(
    request: HttpRequest, resolved: _Resolved
) -> tuple[str, dict[str, object], str]:
    """The view template, its context and the page heading for a resolved path."""
    root = resolved.root
    section = resolved.section
    if resolved.instance_view is not None:
        actions = _available(resolved.instance_view.get_header_actions(), root.ctx)
        title_actions = _available(resolved.instance_view.get_title_actions(), root.ctx)
        if resolved.instance is None:
            raise ValueError("An instance view must resolve with its instance")
        return (
            "panel_framework/views/instance_view.html",
            {
                "instance": resolved.instance,
                "title": section.get_instance_label(resolved.instance),
                "panel": root,
                "actions": actions,
                "title_actions": title_actions,
                "status_badge": resolved.instance_view.get_status_badge(),
                "stats": resolved.instance_view.get_stats(),
                "header_refresh_events": " ".join(
                    resolved.instance_view.header_refresh_events
                ),
                "subtitle": resolved.instance_view.get_subtitle(),
                "keeps_document_title": (
                    resolved.instance_view.get_document_heading()
                    != section.get_instance_label(resolved.instance)
                ),
                "ctx": root.ctx,
            },
            resolved.instance_view.get_document_heading(),
        )
    if issubclass(section, ListViewConfig):
        # The same instances the list panel renders, checked once for both.
        list_actions = [
            action for action in root.available_actions if action.renders_in_footer
        ]
        tab = root.tab if isinstance(root, ListViewPanel) else None
        refresh_events = tab.refresh_events if tab else section.refresh_events
        subtitle = tab.subtitle if tab else None
        if subtitle is None:
            subtitle = section.get_subtitle(request)
        intro_template_name = section.intro_template_name
        if tab is not None and tab.intro_template_name is not None:
            intro_template_name = tab.intro_template_name
        return (
            "panel_framework/views/list_view.html",
            {
                "heading": section.menu_label,
                "panel": root,
                "actions": [
                    action
                    for action in list_actions
                    if not isinstance(action, HelpAction)
                ],
                "title_actions": [
                    action for action in list_actions if isinstance(action, HelpAction)
                ],
                "subtitle": subtitle,
                "ctx": root.ctx,
                # Space-separated event names: simple identifiers, so no JSON
                # escaping is needed in the data-* attribute.
                "refresh_events": " ".join(refresh_events),
                "refresh_url": root.ctx.base_url,
                "tabs": root.tabs if isinstance(root, ListViewPanel) else [],
                "intro_template_name": intro_template_name,
                "intro": section.get_intro_context(request),
            },
            section.menu_label,
        )
    return (
        "panel_framework/views/base_view.html",
        {"heading": section.menu_label, "panel": root},
        section.menu_label,
    )


def _merge_current_url_state(
    request: HttpRequest, panel: DataTablePanel, *, keep_own_state: bool
) -> None:
    """Replace the request's sibling-table state with the browser's live state.

    A table's links are rendered once, so after a sibling table on the same
    page changes they still carry that sibling's old parameters. htmx sends
    the address bar as `HX-Current-URL`; when it names this panel's page,
    every parameter outside this table's own namespace is taken from it, and
    this table's own parameters from the request. Only the header's path and
    query are read, never its host.

    With `keep_own_state` the table's own parameters come from the address
    bar too. An event refresh and a children request have no query of their
    own and must keep the table's state. A link whose query is empty asks for
    neither and still resets the table.
    """
    current = urlsplit(request.headers.get("HX-Current-URL", ""))
    if current.path != panel.ctx.page_url:
        return
    prefix = f"{panel.table_key}-"
    merged = QueryDict(mutable=True)
    for name, values in QueryDict(current.query).lists():
        if keep_own_state or not name.startswith(prefix):
            merged.setlist(name, values)
    for name, values in request.GET.lists():
        if name.startswith(prefix):
            merged.setlist(name, values)
    query_string = merged.urlencode()
    request.GET = QueryDict(query_string)
    request.META["QUERY_STRING"] = query_string


def _is_history_restore(request: HttpRequest) -> bool:
    """Whether htmx asks for a page again because the reader went Back or Forward."""
    return request.headers.get("HX-History-Restore-Request") == "true"


def _is_plain_request(request: HttpRequest) -> bool:
    """Whether the browser followed a link or posted a form for a whole page
    rather than asking htmx for a fragment. A history restore is htmx asking
    for a page, so it counts."""
    return request.method in ("GET", "POST") and (
        request.headers.get("HX-Request") != "true" or _is_history_restore(request)
    )


def _opens_over_page(request: HttpRequest, action: PanelAction) -> bool:
    """Whether a plain request to `action` is for a dialog to open over its
    page. A form posted from inside a panel answers with a redirect to that
    page instead, and a bulk action runs its own confirmation."""
    if not _is_plain_request(request) or isinstance(action, BulkAction):
        return False
    return not (
        request.method == "POST"
        and isinstance(action, FormPanelAction)
        and action.is_inline
    )


def _shows_over_page(request: HttpRequest, result: HttpResponse) -> bool:
    """Whether an action's response is a dialog to open over its page: the
    request was plain, and the action has a template to render. An action with
    no template answers 405, which stays a 405, and a redirect the action chose
    stays that redirect."""
    return hasattr(request, "panel_return_url") and not isinstance(
        result, HttpResponseNotAllowed | HttpResponseRedirectBase
    )


def _plain_success_target(response: HttpResponse, return_url: str) -> str | None:
    """Where a browser without htmx goes after an action that succeeded, or
    None when the response is a dialog to show again. htmx reads success from
    headers a browser ignores, so they are read here. Targets from
    `HX-Location` and `HX-Redirect` are built by the server and used as they
    are."""
    if location := response.headers.get("HX-Location"):
        try:
            parsed = json.loads(location)
        except json.JSONDecodeError:
            return location
        if isinstance(parsed, dict):
            return str(parsed.get("path") or return_url)
        return str(parsed)
    if redirect := response.headers.get("HX-Redirect"):
        return redirect
    if response.status_code == 204 or _closes_modal(response):
        return return_url
    return None


def _closes_modal(response: HttpResponse) -> bool:
    """Whether the response's `HX-Trigger` carries the close-modal event,
    whether as a JSON object or as a bare comma-separated list of names."""
    header = response.headers.get("HX-Trigger", "")
    try:
        parsed = json.loads(header)
    except json.JSONDecodeError:
        return CLOSE_MODAL_EVENT in {name.strip() for name in header.split(",")}
    return isinstance(parsed, dict) and CLOSE_MODAL_EVENT in parsed


def _render_as_page_get(request: HttpRequest, return_url: str) -> None:
    """Turn a request for an action's dialog into a GET of the page behind it,
    so the page renders its tables from the return URL's query. The dialog was
    rendered before this, from the request as it arrived."""
    request.method = "GET"
    request.POST = QueryDict()
    request._files = MultiValueDict()
    query = urlsplit(return_url).query
    request.GET = QueryDict(query)
    request.META["QUERY_STRING"] = query


def _is_current_url(request: HttpRequest, url: str) -> bool:
    """Whether `url` is the path and query already in the address bar, as
    htmx reports it in `HX-Current-URL`, ignoring a trailing slash on the
    path. A swap that lands there, such as a list's refresh after a create,
    leaves history alone rather than stacking a duplicate entry."""
    current = urlsplit(request.headers.get("HX-Current-URL", ""))
    target = urlsplit(url)
    return (current.path.rstrip("/"), current.query) == (
        target.path.rstrip("/"),
        target.query,
    )


def _is_action_url(request: HttpRequest) -> bool:
    """Whether the address bar holds an action's URL, as it does while the
    server rendered that action's dialog open over its page. A refresh behind
    the dialog leaves history alone: pushing the page's URL would close the
    dialog and carry the action's `next` parameter onto the page."""
    path = urlsplit(request.headers.get("HX-Current-URL", "")).path
    return "/__actions/" in path


def _history_url(panel: DataTablePanel, request: HttpRequest) -> str:
    """The URL a table region's response pushes into the address bar: the
    page this panel's tab owns, carrying the request's full query string."""
    query_string = request.META.get("QUERY_STRING", "")
    if query_string:
        return f"{panel.ctx.page_url}?{query_string}"
    return panel.ctx.page_url


def _export_response(
    request: HttpRequest, panel: DataTablePanel
) -> StreamingHttpResponse:
    """Stream `panel`'s current rows as a formula-safe CSV.

    Honours the table's search, filters and sort but never its pagination:
    an export is every matching row, not one page of them. The queryset is
    built here, before the streaming response is returned, so it is scoped
    to the request's site while that scope is still available -- a
    `StreamingHttpResponse`'s body is read after the middleware that clears
    the site thread local has already run.
    """
    columns = panel.data_table.get_export_columns()
    if not columns:
        raise Http404("This table has no CSV export")
    if request.GET.get(f"{panel.table_key}-export") != "csv":
        raise Http404("Unsupported export format")
    _query, rows_in_scope = panel.narrow(request, panel.get_export_queryset(request))
    queryset = panel.before_export(request, rows_in_scope)

    def rows() -> Iterator[str]:
        echo = EchoWriter()
        writer = csv.writer(echo)
        yield UTF8_BOM
        yield writer.writerow([column.header for column in columns])
        for chunk in itertools.batched(
            queryset.iterator(chunk_size=EXPORT_CHUNK_SIZE),
            EXPORT_CHUNK_SIZE,
            strict=False,
        ):
            rows_in_chunk = list(chunk)
            panel.data_table.prepare_export_rows(request, rows_in_chunk)
            for row in rows_in_chunk:
                yield writer.writerow([column.cell(row) for column in columns])

    response = StreamingHttpResponse(rows(), content_type="text/csv; charset=utf-8")
    scope_slug = slugify(panel.get_export_scope_slug(request))
    scope_part = f"-{scope_slug}" if scope_slug else ""
    filename = f"{panel.table_key}{scope_part}-{timezone.localdate().isoformat()}.csv"
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


def _children_response(request: HttpRequest, panel: DataTablePanel) -> HttpResponse:
    """The rows under one group of a `child_rows_on_open` table, for both its
    layouts, under the search, filters, sort and page in the address bar.

    Reached by the same checks as the CSV export."""
    if not panel.data_table.child_rows_on_open:
        raise Http404("This table does not fetch child rows")
    param = f"{panel.table_key}-children"
    digest = request.GET[param]
    _merge_current_url_state(request, panel, keep_own_state=True)
    # Dropped so that no link in a fetched row carries it.
    query = request.GET.copy()
    del query[param]
    request.GET = query
    request.META["QUERY_STRING"] = query.urlencode()
    context = panel.get_group_context(digest)
    if context is None:
        raise Http404("No such group")
    return render(request, "panel_framework/child_rows_response.html", context)


def _respond(
    request: HttpRequest,
    resolved: _Resolved | None,
    template_name: str,
    page_context: dict[str, object],
) -> HttpResponse | StreamingHttpResponse:
    """Pick the response branch for a request that addresses a page or a panel.

    A plain GET, and a history restore, get the full page. htmx requests get
    the navigation bundle, one tab, or one panel's region, chosen by the
    target they name; an unrecognised target gets the navigation bundle, never
    a bare fragment. An instance page's header, targeted on its own, gets
    just the header. Before any of that, a table panel's export flag gets a
    streamed CSV instead, and its children parameter one group's rows.
    """
    if resolved is not None and isinstance(resolved.panel, DataTablePanel):
        table_panel = resolved.panel
        if f"{table_panel.table_key}-export" in request.GET:
            return _export_response(request, table_panel)
        if f"{table_panel.table_key}-children" in request.GET:
            return _children_response(request, table_panel)

    is_htmx = request.headers.get("HX-Request") == "true"
    is_restore = _is_history_restore(request)
    hx_target = request.headers.get("HX-Target", "")

    if not is_htmx or is_restore:
        return render(request, template_name, page_context)

    navigation_context = {
        **page_context,
        "announcement": getattr(request, "panel_announcement", None),
        "toast": getattr(request, "panel_toast", None),
        "extra_oob": getattr(request, "panel_extra_oob", []),
    }
    if resolved is None or hx_target == "main-content":
        return render(
            request, "panel_framework/navigation_response.html", navigation_context
        )
    if hx_target == "instance-header" and resolved.instance_view is not None:
        return render(
            request, "panel_framework/views/_instance_header.html", page_context
        )

    panel = resolved.panel
    parent = resolved.parents[-1] if resolved.parents else None
    if isinstance(parent, TabSet) and hx_target == parent.region_id:
        return render(
            request,
            "panel_framework/tab_response.html",
            {"panel": panel, "announcement": f"Showing {panel.title}"},
        )
    if hx_target == panel.region_id:
        is_event_refresh = request.headers.get("X-Panel-Event-Refresh") == "true"
        if isinstance(panel, DataTablePanel):
            _merge_current_url_state(request, panel, keep_own_state=is_event_refresh)
        poll_response = _poll_response(request, panel)
        if poll_response is not None:
            return poll_response
        if not isinstance(panel, DataTablePanel):
            return render(
                request,
                panel.region_template_name or panel.template_name,
                panel.get_context_data(),
            )
        response = render(
            request, "panel_framework/table_response.html", panel.get_context_data()
        )
        history_url = _history_url(panel, request)
        is_search = request.headers.get("HX-Trigger") == f"{panel.table_key}-search"
        if (
            is_event_refresh
            or POLL_MARKER_HEADER in request.headers
            or _is_current_url(request, history_url)
            or _is_action_url(request)
        ):
            # "false" skips htmx's history update, and with it the
            # beforeHistorySave that closes an open modal or quick view. The
            # user did not start a refresh or a poll and may have gone
            # elsewhere since, so neither writes the address.
            response["HX-Replace-Url"] = "false"
        elif is_search or OLDEST_ENTRY_HEADER in request.headers:
            # A search as the reader types, and a request that continues an
            # entry stream's view, add no history step.
            response["HX-Replace-Url"] = history_url
        else:
            response["HX-Push-Url"] = history_url
        return response
    return render(
        request, "panel_framework/navigation_response.html", navigation_context
    )


_COUNT_EVENT_NAME = re.compile(r"[A-Za-z0-9_:-]+")


def _menu_count_events(section: SectionConfig) -> tuple[str, ...]:
    events = section.get_menu_count_events()
    for event in events:
        if not _COUNT_EVENT_NAME.fullmatch(event):
            raise ImproperlyConfigured(
                f"{section.__name__}.get_menu_count_events() returned {event!r}. "
                "An event name holds only letters, digits, '-', '_' and ':', "
                "because anything else would add modifiers to the htmx trigger."
            )
    return events


def _menu_count_tone(section: SectionConfig, request: HttpRequest) -> str | None:
    tone = section.get_menu_count_tone(request)
    if tone is not None and tone not in TONES:
        raise ImproperlyConfigured(
            f"{section.__name__}.get_menu_count_tone() returned {tone!r}. "
            f"A menu count tone is one of {sorted(TONES)} or None."
        )
    return tone


def menu_count_fragment(
    request: HttpRequest, section: SectionConfig, count: int
) -> HttpResponse:
    """The HTML fragment a `get_menu_count_url` view returns for `count`,
    shown the way the section's `get_menu_count_tone` asks."""
    return render(
        request,
        "panel_framework/partials/menu_count.html",
        {"count": count, "tone": _menu_count_tone(section, request)},
    )


def build_menu_items(
    config: list[NavGroup],
    url_name: str,
    request: HttpRequest,
    active_section: str = "",
    current_instance: Model | None = None,
    extra_url_kwargs: dict[str, str] | None = None,
) -> list[dict[str, object]]:
    """Build the sidebar's groups of menu items from the config."""
    extra_url_kwargs = extra_url_kwargs or {}
    sections = sections_by_url_name(config)
    active = sections.get(active_section)
    marked = (active, _menu_parent(active, sections)) if active else ()
    groups: list[dict[str, object]] = []
    for group in config:
        items: list[dict[str, object]] = []
        for section in group.sections:
            if not section.is_in_menu(request):
                continue
            is_active = section in marked
            # A section stays marked on its own instance pages and on the pages
            # of a section that names it as menu parent, but only its list is
            # the page itself.
            if not is_active:
                aria_current = ""
            elif section is active and current_instance is None:
                aria_current = "page"
            else:
                aria_current = "true"
            items.append(
                {
                    "label": section.menu_label,
                    "url": reverse(
                        url_name,
                        kwargs={"path_string": section.url_name, **extra_url_kwargs},
                    ),
                    "icon": section.icon,
                    "count": section.get_menu_count(request),
                    "count_tone": _menu_count_tone(section, request),
                    "url_name": section.url_name,
                    # Part of the polled count element's id, so switching scope
                    # (for example organisation) yields a fresh element rather
                    # than a preserved one holding the old scope's count.
                    "scope_key": "-".join(extra_url_kwargs.values()),
                    "count_url": section.get_menu_count_url(request),
                    "count_poll_seconds": section.get_menu_count_poll_seconds(),
                    "count_events": _menu_count_events(section),
                    "active": is_active,
                    "aria_current": aria_current,
                }
            )
        if items:
            groups.append({"heading": group.heading, "items": items})
    return groups


def build_breadcrumbs(
    parts: list[str],
    sections: dict[str, SectionConfig],
    url_name: str,
    request: HttpRequest,
    current_instance: Model | None = None,
    extra_url_kwargs: dict[str, str] | None = None,
) -> list[dict[str, str]]:
    """Build hierarchy-based breadcrumbs.

    Returns list of dicts: [{"label": "...", "url": "..."}, ...]
    Last item has no "url" key (current page). The partial renders the trail
    as a back link to the section (partials/breadcrumbs.html).

    Only a list section's instance page gets a second crumb. Tabs and panels
    below it add none, because the tab nav already shows where the reader is,
    and an object or base view is its section alone.
    """
    extra_url_kwargs = extra_url_kwargs or {}
    if not parts or parts[0] not in sections:
        return []

    section = sections[parts[0]]
    section_crumb: dict[str, str] = {"label": section.menu_label}
    if (
        issubclass(section, ListViewConfig)
        and len(parts) >= 2
        and current_instance is not None
    ):
        section_crumb["url"] = reverse(
            url_name, kwargs={"path_string": parts[0], **extra_url_kwargs}
        )
        back_link = section.get_back_link(request, current_instance)
        if back_link is not None:
            label, url = back_link
            section_crumb = {"label": label, "url": url}
        return [section_crumb, {"label": section.get_instance_label(current_instance)}]
    return [section_crumb]


# The page an interface renders into when the host names none.
DEFAULT_SHELL_TEMPLATE = "panel_framework/shell/base.html"


def panel_framework_view(
    config: list[NavGroup],
    request: HttpRequest,
    path_string: str,
    template_name: str = DEFAULT_SHELL_TEMPLATE,
    *,
    url_name: str,
    scope_config: ScopeConfig | None = None,
) -> HttpResponse | StreamingHttpResponse:
    """Generic dispatch view for panel-framework-based interfaces.

    Parameters:
        config: the sidebar's groups of sections
        request: the Django request
        path_string: the captured URL path (e.g. "cohorts/123/__tabs/details")
        template_name: the full-page template to render (e.g. "educator_interface/interface.html")
        url_name: the URL name used for reverse() in menu building (e.g. "educator_interface:interface")
        scope_config: when set, the interface is scoped: the URL carries the scope's slug,
            which is resolved and authorised before anything else, remembered in the
            session and named in the sidebar. An empty path redirects to the first
            section the scope shows the visitor.

    The full-page template renders the view with
    `{% include main_template_name with main=main breadcrumbs=breadcrumbs request=request only %}`.
    """
    # A history restore is htmx asking for a full page, which draws its own
    # messages.
    takes_toasts = request.headers.get(
        "HX-Request"
    ) == "true" and not _is_history_restore(request)
    waiting_before = waiting_count(request) if takes_toasts else 0
    response = _dispatch(
        config, request, path_string, template_name, url_name, scope_config
    )
    if takes_toasts:
        return attach_queued_toasts(request, response, waiting_before)
    return response


def _dispatch(
    config: list[NavGroup],
    request: HttpRequest,
    path_string: str,
    template_name: str,
    url_name: str,
    scope_config: ScopeConfig | None,
) -> HttpResponse | StreamingHttpResponse:
    """The request inside its scope, when the interface has one."""
    if scope_config is None:
        return _panel_view(config, request, path_string, template_name, url_name)
    slug = request.resolver_match.kwargs[scope_config.url_kwarg]
    scope = resolve_scope(request, scope_config, slug, url_name=url_name)
    activate = scope_config.activate
    with activate(scope) if activate is not None else nullcontext():
        return _scoped_panel_view(
            config, request, path_string, template_name, url_name, scope_config, slug
        )


def _scoped_panel_view(
    config: list[NavGroup],
    request: HttpRequest,
    path_string: str,
    template_name: str,
    url_name: str,
    scope_config: ScopeConfig,
    slug: str,
) -> HttpResponse | StreamingHttpResponse:
    """The scoped request after its scope is resolved and activated."""
    request.path_string = path_string
    remember_scope(request, scope_config, slug)
    if not path_string.strip("/"):
        landing = _landing_section(config, request)
        return redirect(scope_url(scope_config, url_name, slug, landing.url_name))
    is_switch = request.headers.get("X-Scope-Switch") == "true"
    sections = sections_by_url_name(config)
    section_name = path_string.split("/", 1)[0]
    landed_on: str | None = None
    if is_switch:
        request.panel_announcement = f"Now viewing {request.panel_scope_name}"
        # The switcher links to the section the visitor is on, which the menu
        # may not show them in the new scope. They land on its menu parent when
        # the menu shows that, and otherwise on the first section it does show.
        asked = sections.get(section_name)
        if asked is not None and not asked.is_in_menu(request):
            parent = _menu_parent(asked, sections)
            if parent is not None and parent.is_in_menu(request):
                landed_on = parent.url_name
                model: type[Model] | None = getattr(asked, "model", None)
                if model is not None and _names_an_instance(path_string):
                    _announce_not_in_scope(request, model, scope_config)
            else:
                landed_on = _landing_section(config, request).url_name
            request.path_string = landed_on
    try:
        response = _panel_view(
            config, request, landed_on or path_string, template_name, url_name
        )
    except ScopeDenied:
        # Only a switch gets the softened reply. Every other 404 from path
        # resolution propagates, switch header or not.
        if not is_switch:
            raise
        section_model = getattr(sections.get(section_name), "model", None)
        if section_model is None:
            raise Http404 from None
        _announce_not_in_scope(request, section_model, scope_config)
        landed_on = section_name
        request.path_string = landed_on
        response = _panel_view(config, request, landed_on, template_name, url_name)
    if landed_on is not None:
        response["HX-Push-Url"] = scope_url(scope_config, url_name, slug, landed_on)
    return response


def _chosen_scope(
    request: HttpRequest, scope_config: ScopeConfig
) -> tuple[Model | None, list[Model]]:
    """The scope an unscoped request goes to, and every scope the user reaches.

    The remembered scope is used when the user can still reach it, otherwise the
    first accessible one. The session value only picks a default, and is matched
    against what the user can reach now, so a scope they lost access to is
    never trusted.
    """
    accessible = list(scope_config.accessible_to(request.user))
    remembered = request.session.get(scope_config.session_key)
    chosen = next(
        (s for s in accessible if scope_config.slug_of(s) == remembered),
        accessible[0] if accessible else None,
    )
    return chosen, accessible


def _no_scope_response(
    request: HttpRequest, scope_config: ScopeConfig, template_name: str
) -> HttpResponse:
    """The reply for a user who reaches no scope.

    A user who may create one gets the landing that offers to. Otherwise the
    host's `refuse` may raise PermissionDenied; if it returns, they go to
    `no_scope_url_name`, or get a 404 when the host names none.
    """
    create_url_name = scope_config.create_url_name
    if create_url_name is not None and scope_config.can_create(request.user):
        # No scope is resolved, so the shell draws no switcher.
        heading = f"No {scope_config.model._meta.verbose_name_plural} yet"
        return render(
            request,
            template_name,
            {
                "menu_groups": [],
                "breadcrumbs": [],
                "heading": heading,
                "main_template_name": "panel_framework/scope_landing.html",
                "main": {
                    "heading": heading,
                    "noun": scope_config.resolved_noun,
                    "create_url": reverse(create_url_name),
                },
            },
        )
    scope_config.refuse_access(request, None)
    if scope_config.no_scope_url_name is None:
        raise Http404
    url = reverse(scope_config.no_scope_url_name)
    if request.headers.get("HX-Request") == "true":
        # The target sits outside the shell, so the whole page has to load.
        response = HttpResponse(status=204)
        response["HX-Redirect"] = url
        return response
    return redirect(url)


def scope_root_view(
    request: HttpRequest,
    *,
    config: list[NavGroup],
    scope_config: ScopeConfig,
    url_name: str,
    template_name: str = DEFAULT_SHELL_TEMPLATE,
) -> HttpResponse:
    """Redirect an interface's bare root to a scope the user can reach.

    The remembered scope is used when the user can still reach it, otherwise
    the first accessible one. A user who reaches no scope but may create one
    gets a landing that offers to create it. A user who reaches no scope and
    may not create one is first passed to the host's `refuse` with a slug of
    None, which may raise PermissionDenied. Otherwise they are redirected to
    `scope_config.no_scope_url_name` when that is set, or Http404 is raised,
    as it is when the chosen scope shows them no section.
    """
    scope, accessible = _chosen_scope(request, scope_config)
    if scope is None:
        return _no_scope_response(request, scope_config, template_name)
    attach_scope(request, scope_config, scope, accessible, url_name=url_name)
    landing = _landing_section(config, request)
    return redirect(
        scope_url(scope_config, url_name, scope_config.slug_of(scope), landing.url_name)
    )


def scope_redirect_view(
    request: HttpRequest,
    *,
    config: list[NavGroup],
    scope_config: ScopeConfig,
    url_name: str,
    template_name: str = DEFAULT_SHELL_TEMPLATE,
) -> HttpResponse:
    """Redirect an unscoped path to the same path inside a scope.

    Mount it on a route that captures `path_string`. The scope is chosen as
    `scope_root_view` chooses it, and the query string is kept. The redirect is
    a 302 because the target depends on the session. It does not check that
    the path exists: the scoped view answers 404 for one that does not. A user
    who reaches no scope is answered as `scope_root_view` answers them. Only
    GET and HEAD are served; any other method raises Http404.
    """
    if request.method not in ("GET", "HEAD"):
        raise Http404
    path_string = request.resolver_match.kwargs["path_string"]
    scope, _ = _chosen_scope(request, scope_config)
    if scope is None:
        return _no_scope_response(request, scope_config, template_name)
    url = scope_url(scope_config, url_name, scope_config.slug_of(scope), path_string)
    query = request.META.get("QUERY_STRING", "")
    return redirect(f"{url}?{query}" if query else url)


@require_http_methods(["GET", "POST"])
def scope_create_view(
    request: HttpRequest,
    *,
    config: list[NavGroup],
    scope_config: ScopeConfig,
    url_name: str,
) -> HttpResponse:
    """The dialog that creates a scope, and the POST that saves it.

    A valid save remembers the new scope and navigates into its first visible
    section. A hidden menu item is not authorisation, so GET and POST both
    check `scope_config.can_create`.
    """
    if not scope_config.can_create(request.user):
        raise PermissionDenied
    form_class = scope_config.create_form_class
    create_url_name = scope_config.create_url_name
    if form_class is None or create_url_name is None:
        raise PermissionDenied
    form_kwargs = (
        scope_config.create_form_kwargs(request)
        if scope_config.create_form_kwargs is not None
        else {}
    )
    form = form_class(request.POST or None, **form_kwargs)
    status = 200
    if request.method == "POST":
        if form.is_valid():
            had_scope = scope_config.accessible_to(request.user).exists()
            try:
                with transaction.atomic():
                    scope = form.save()
                    accessible = list(scope_config.accessible_to(request.user))
                    # The framework never grants access. A form that saves a
                    # scope the host's own accessible_to does not return is a
                    # broken config, and the row must not outlive the error.
                    if scope not in accessible:
                        raise ImproperlyConfigured(
                            f"{form_class.__name__} saved a "
                            f"{scope_config.model.__name__} that accessible_to "
                            "does not return for the user who created it. The "
                            "form must grant that user access."
                        )
            except IntegrityError:
                # Another request saved a clashing scope between this form's
                # checks and its save, as a double submit does.
                form.add_error(
                    None,
                    f"That {scope_config.resolved_noun} was just created. "
                    "Check the name and try again.",
                )
            else:
                slug = scope_config.slug_of(scope)
                attach_scope(
                    request, scope_config, scope, accessible, url_name=url_name
                )
                remember_scope(request, scope_config, slug)
                url = scope_url(
                    scope_config,
                    url_name,
                    slug,
                    _landing_section(config, request).url_name,
                )
                if had_scope:
                    return navigation_response(url)
                # A user with no scope is on a page with no switcher to swap into,
                # so the whole page loads.
                response = HttpResponse(status=204)
                response["HX-Redirect"] = url
                return response
        status = 422
    return render(
        request,
        "panel_framework/modal/form.html",
        form_fragment_context(
            form,
            form_title=f"Create {scope_config.resolved_noun}",
            action_url=reverse(create_url_name),
            submit_buttons=[
                {
                    "label": "Create",
                    "variant": "primary",
                    "loading_text": "Creating…",
                }
            ],
        ),
        status=status,
    )


def _names_an_instance(path_string: str) -> bool:
    """Whether a section path goes on to one record, not to a `__` route."""
    parts = [p for p in path_string.split("/") if p]
    return len(parts) > 1 and not parts[1].startswith("__")


def _announce_not_in_scope(
    request: HttpRequest, model: type[Model], scope_config: ScopeConfig
) -> None:
    """Tell the visitor that the record they were on is not in the new scope."""
    # The reply is an htmx fragment, so the notice rides in it as a toast
    # rather than queueing for whichever full page loads next.
    request.panel_toast = (
        f"Switched to {request.panel_scope_name} — that "
        f"{model._meta.verbose_name} isn't in this "
        f"{scope_config.resolved_noun}"
    )


def _landing_section(config: list[NavGroup], request: HttpRequest) -> SectionConfig:
    """The first section the visitor sees in this scope, or a 404 when none."""
    section = first_visible_section(config, request)
    if section is None:
        raise Http404
    return section


def _panel_view(
    config: list[NavGroup],
    request: HttpRequest,
    path_string: str,
    template_name: str,
    url_name: str,
) -> HttpResponse | StreamingHttpResponse:
    sections = sections_by_url_name(config)
    parts = [p for p in path_string.split("/") if p]
    # Extra reverse() kwargs a hosting view needs on every panel_framework URL
    # (e.g. a scope segment). Read once here so every reverse() call below —
    # menu items, breadcrumbs — stays in sync without a per-call-site fix.
    extra_url_kwargs: dict[str, str] = getattr(request, "panel_url_kwargs", {})

    resolved: _Resolved | None = None
    main: dict[str, object] = {}
    main_template_name = "panel_framework/views/_main_base.html"
    heading = ""
    page_status = 200
    if parts:
        # Reversed rather than sliced off request.path: a host may render a
        # different path_string than the one it was asked for, and request.path
        # would then point every table and action URL at the wrong page.
        section_url = reverse(
            url_name, kwargs={"path_string": parts[0], **extra_url_kwargs}
        )
        result: HttpResponse | _BulkConfirmation | None = None
        try:
            resolved = _resolve_path(parts, sections, request, section_url)
            if resolved.quick_view:
                return _vary_on_htmx(
                    _handle_quick_view(
                        request,
                        resolved.section,
                        resolved.instance,
                        resolved.root.ctx.base_url,
                    )
                )
            if resolved.run_id is not None:
                result = _handle_run_status(request, resolved)
            elif resolved.action is not None:
                if _opens_over_page(request, resolved.action.action):
                    # Set before the action runs, so its dialog template can
                    # link back to the page it opened over.
                    request.panel_return_url = validated_return_url(
                        request, resolved.panel.ctx.page_url
                    )
                result = _handle_action(request, resolved.action, resolved.panel)
        except _InstanceMovedError as moved:
            return _vary_on_htmx(_moved_response(request, url_name, parts, moved.pk))
        except Http404:
            if _is_history_restore(request):
                # htmx swaps only a success into the page on Back and Forward.
                # An error would leave the last page up at this address, so
                # the shell says so with a 200.
                resolved = None
                main_template_name = "panel_framework/views/not_found_view.html"
                heading = "Page not found"
            elif _is_htmx_fragment_request(request, parts):
                # htmx drops a bare 404, so a fragment the page offered would
                # silently do nothing once its object left the user's scope, or
                # when it 404s while rendering or submitting.
                return _vary_on_htmx(
                    render(
                        request,
                        "panel_framework/partials/action_unavailable.html",
                        status=404,
                    )
                )
            else:
                raise
        if result is not None:
            if not isinstance(result, _BulkConfirmation):
                if not _shows_over_page(request, result):
                    return _vary_on_htmx(result)
                if request.method == "POST":
                    target = _plain_success_target(result, request.panel_return_url)
                    if target is not None:
                        return _vary_on_htmx(HttpResponseRedirect(target, status=303))
                # A JavaScript-off request for an action's dialog: the page
                # the person came from, with the dialog open over it.
                _render_as_page_get(request, request.panel_return_url)
                main_template_name, main, heading = _main_for(request, resolved)
                # The fragment came from the action's own template render, so
                # it is already escaped, like render_to_string's output in the
                # bulk branch.
                main = {
                    **main,
                    "server_modal_html": SafeString(
                        result.content.decode(result.charset)
                    ),
                }
                page_status = result.status_code
            else:
                # A JavaScript-off bulk-action POST: the page the action came
                # from, with the confirmation rendered into #app-modal, open
                # over it, so it reads as the same modal JavaScript would open.
                main_template_name, main, heading = _main_for(request, resolved)
                main = {
                    **main,
                    "server_modal_html": render_to_string(
                        result.action.confirm_template_name,
                        {**result.context(), "page_url": resolved.panel.ctx.page_url},
                        request=request,
                    ),
                }
                page_status = result.status
        elif resolved is not None:
            main_template_name, main, heading = _main_for(request, resolved)

    breadcrumbs = build_breadcrumbs(
        parts,
        sections,
        url_name,
        request,
        resolved.instance if resolved else None,
        extra_url_kwargs=extra_url_kwargs,
    )

    page_context: dict[str, object] = {
        "menu_groups": build_menu_items(
            config,
            url_name,
            request,
            active_section=parts[0] if parts else "",
            current_instance=resolved.instance if resolved else None,
            extra_url_kwargs=extra_url_kwargs,
        ),
        "heading": heading,
        "breadcrumbs": breadcrumbs,
        "main": main,
        "main_template_name": main_template_name,
    }
    response = _vary_on_htmx(_respond(request, resolved, template_name, page_context))
    if page_status != 200:
        response.status_code = page_status
    return response
