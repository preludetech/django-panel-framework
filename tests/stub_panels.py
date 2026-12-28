"""Shared stub Panel/DataTable/InstanceView definitions for panel_framework tests.

These exist only so panel_framework tests can exercise the framework without
depending on any consumer app. They are imported by both pytest modules and
the Django URL config under ``tests/urls.py``.

Note on lazy ``StubModel`` lookup
---------------------------------
``StubModel`` is defined in ``stub_models.py``. Django's URL resolver loads
``urls.py`` (and therefore this module) during URL resolution, which can be
before the ``_registered_stub_models`` fixture has registered the stub models, and a
module-level import of ``stub_models`` there would register the model at an
unexpected moment. Fetching the model through the registry at call time, under
the ``panel_framework`` app label, avoids that.
"""

from __future__ import annotations

import functools
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, ClassVar, Literal, cast, overload

from django import forms
from django.apps import apps
from django.contrib import messages
from django.contrib.auth.base_user import AbstractBaseUser
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import ValidationError
from django.db.models import Field, Model, QuerySet
from django.http import (
    Http404,
    HttpRequest,
    HttpResponse,
    JsonResponse,
    QueryDict,
    StreamingHttpResponse,
)
from django.shortcuts import get_object_or_404
from django.template import engines
from django.template.response import TemplateResponse
from django.utils.datastructures import MultiValueDict
from django.utils.text import slugify

from panel_framework.actions import (
    ADD_ANOTHER_BUTTON,
    INLINE_FORM_TEMPLATE,
    ConfirmAction,
    CreateInstanceAction,
    DeleteAction,
    EditableListEditAction,
    EditableListReorderAction,
    EditAction,
    FormPanelAction,
    HelpAction,
    PanelAction,
    PostOnClickAction,
    ReasonMixin,
    RefreshScope,
    ReorderRowAction,
    changed_response,
    navigation_response,
    refusal_response,
)
from panel_framework.bulk_actions import (
    BulkAction,
    BulkOutcome,
    RecordedBulkAction,
)
from panel_framework.context import PanelContext
from panel_framework.filters import (
    BooleanFilter,
    ChoiceFilter,
    RelatedChoiceFilter,
    TableFilter,
    ToggleFilter,
)
from panel_framework.forms import (
    SearchChoiceField,
    SwatchField,
    TileChoiceField,
    TileMultipleChoiceField,
)
from panel_framework.models import BulkActionRun
from panel_framework.panels import (
    DataTablePanel,
    EditableListPanel,
    EditableListSummary,
    EditorLayout,
    EntryBackground,
    EntryPlacement,
    EntryStreamPanel,
    FormPanel,
    Panel,
    PanelStack,
    TabSet,
    poll_marker_digest,
)
from panel_framework.quick_view import QuickView
from panel_framework.row_keys import row_key_of
from panel_framework.scoping import ScopeDenied
from panel_framework.tables import Column, DataTable, EntryStream, ExportColumn
from panel_framework.tiles import Tile
from panel_framework.undo import UNDO_TOKEN_PARAM, Undo
from panel_framework.views import (
    BaseViewConfig,
    InstanceView,
    ListTab,
    ListViewConfig,
    NavGroup,
    SectionConfigBase,
    StatusBadge,
)
from panel_framework.widgets import (
    CountedTextarea,
    CountedTextInput,
    PositionPicker,
    SegmentedControl,
    SliderInput,
    Swatch,
)

if TYPE_CHECKING:
    from tests.stub_models import StubModel, Workspace


class RecordingCapabilityConfig(SectionConfigBase):
    """A `has_capability` that records every (capability, scope) it is asked
    and answers a class-level canned decision, so a permission test can
    assert on both without a real role config behind it.

    ``reset()`` clears the recording and sets the answer and scope for one
    test; the autouse fixture in conftest.py calls it between every test so
    none of this state leaks across the suite.
    """

    answer: ClassVar[bool] = True
    scope: ClassVar[Model | None] = None
    asked: ClassVar[list[tuple[str, Model]]] = []

    @classmethod
    def reset(cls, *, answer: bool = True, scope: Model | None = None) -> None:
        cls.answer = answer
        cls.scope = scope
        cls.asked = []

    @classmethod
    def get_scope(cls, request: HttpRequest) -> Model | None:
        return cls.scope

    @classmethod
    def has_capability(
        cls, request: HttpRequest, capability: str, scope: Model
    ) -> bool:
        cls.asked.append((capability, scope))
        return cls.answer


def _stub_model() -> type[Model]:
    from tests.stub_models import StubModel

    return StubModel


def _stub_entry_model() -> type[Model]:
    from tests.stub_models import StubEntry

    return StubEntry


@functools.cache
def _stub_entry_form_class() -> type[forms.ModelForm]:
    """Built on first use, so importing this module does not import the stub models."""

    class _StubEntryForm(forms.ModelForm):
        class Meta:
            model = _stub_entry_model()
            fields = ["title", "detail"]

    return _StubEntryForm


def _stub_child_model() -> type[Model]:
    from tests.stub_models import StubChild

    return StubChild


def _build_stub_create_form(
    data: QueryDict | None = None,
    instance: Model | None = None,
    files: MultiValueDict | None = None,
) -> forms.ModelForm:
    """Build a ModelForm instance for StubModel, resolved lazily via the app registry."""
    StubModelCls = _stub_model()

    class _StubModelForm(forms.ModelForm):
        class Meta:
            model = StubModelCls
            fields = ["name"]

    return _StubModelForm(data, files, instance=instance)


class StubCreateAction(CreateInstanceAction):
    form_title = "Create Item"
    label = "Create Item"
    action_name = "create_item"
    success_events = ("itemChanged",)
    # Wrapped in staticmethod so `self.form_class` returns the plain function
    # unbound: assigned bare, Python's function descriptor would bind it to
    # the action instance and inject self as its first positional argument.
    # has_permission is still overridden below: the base implementation reads
    # form_class.Meta.model, which only a ModelForm subclass has.
    form_class = staticmethod(_build_stub_create_form)
    add_another = True

    def has_permission(self, ctx: PanelContext) -> bool:
        # Stub: always allow in tests so the create button appears in playwright tests
        # without needing login. Permission enforcement is tested separately in
        # test_panel_actions.py using its own StubCreateAction.
        return True

    def get_success_url(self, ctx: PanelContext, instance: Model) -> str:
        # A real, reachable page under this app's own test URLconf, so a
        # browser test can follow the HX-Location this action's "Save"
        # sends and see actual content, not a 404.
        return f"/test-panel/framework/stubs/{instance.pk}"


class StubDataTable(DataTable):
    search_fields = ["name"]
    default_sort = "name"

    @staticmethod
    def get_queryset(request: HttpRequest) -> QuerySet:
        return cast(QuerySet, _stub_model().objects.order_by("name"))

    @staticmethod
    def get_columns() -> list[Column]:
        return [
            Column(
                header="Name",
                template_name="cotton/data-table-cells/link.html",
                text_attr="name",
                url_name="panel_framework_test:framework",
                url_path_template="stubs/{pk}",
                quick_view=True,
                sortable=True,
                card="primary",
            ),
            Column(
                header="Kind",
                template_name="cotton/data-table-cells/text.html",
                attr="get_kind_display",
                card="secondary",
            ),
            Column(
                header="SAT score",
                template_name="cotton/data-table-cells/text.html",
                attr="sat_score",
                card="md_only",
            ),
        ]

    @staticmethod
    def get_filters() -> list[TableFilter]:
        kind_field = cast(Field, _stub_model()._meta.get_field("kind"))
        kind_choices = list(kind_field.choices or [])
        return [
            ChoiceFilter(
                "kind", "Kind", lookup="kind", choices=kind_choices, always_shown=True
            ),
            BooleanFilter("active", "Active only", lookup="is_active"),
        ]

    @staticmethod
    def get_export_columns() -> list[ExportColumn]:
        return [
            ExportColumn("Name", "name"),
            ExportColumn("Kind", lambda row: row.get_kind_display()),
        ]


class _StubRenameForm(forms.Form):
    name = forms.CharField()

    def clean_name(self) -> str:
        # Checked on the server only, so a browser's own validation cannot
        # stop the submit before the dialog's 422 page is reached.
        name = self.cleaned_data["name"]
        if _stub_model().objects.filter(name=name).exists():
            raise forms.ValidationError("Another stub has this name.")
        return name


class StubRenameAction(FormPanelAction):
    """A row action whose dialog form renames the stub it was opened on."""

    label = "Rename"
    action_name = "rename"
    row_param = "item"
    form_class = _StubRenameForm
    form_title = "Rename stub"
    renders_in_footer = False

    def has_permission(self, ctx: PanelContext) -> bool:
        return True

    def get_row_queryset(self, ctx: PanelContext) -> QuerySet:
        return _stub_model().objects.all()

    def form_valid(self, ctx: PanelContext, form: forms.BaseForm) -> HttpResponse:
        row = self.get_row_object(ctx)
        row.name = form.cleaned_data["name"]
        row.save(update_fields=["name"])
        messages.success(ctx.request, f"Renamed to {row.name}.")
        return changed_response({})


class StubRenameDataTable(StubDataTable):
    """The stub table with a Rename button on each row."""

    @staticmethod
    def get_columns() -> list[Column]:
        return [
            *StubDataTable.get_columns(),
            Column(
                header="Actions",
                template_name="panel_framework/test_rename_cell.html",
                card="secondary",
            ),
        ]


class StubBulkAction(BulkAction):
    label = "Mark processed"
    action_name = "stub_bulk"

    def apply(
        self,
        user: AbstractBaseUser | AnonymousUser,
        obj: Model,
        cleaned_data: dict[str, object],
    ) -> BulkOutcome:
        type(obj)._default_manager.filter(pk=obj.pk).update(is_active=False)
        return BulkOutcome("changed")


class StubClassifyingBulkAction(StubBulkAction):
    """Skips rows that are already inactive, so a confirmation has both
    changed and skipped counts to show."""

    label = "Mark processed (classified)"
    action_name = "stub_classifying_bulk"

    def confirmation_title(self, count: int, cleaned_data: dict[str, object]) -> str:
        return f"Mark {count} processed?"

    def classify_all(
        self,
        request: HttpRequest,
        queryset: QuerySet,
        cleaned_data: dict[str, object],
    ) -> dict[str, BulkOutcome] | None:
        return {
            str(obj.pk): (
                BulkOutcome("changed")
                if obj.is_active
                else BulkOutcome("skipped", "already processed")
            )
            for obj in queryset
        }

    def apply(
        self,
        user: AbstractBaseUser | AnonymousUser,
        obj: Model,
        cleaned_data: dict[str, object],
    ) -> BulkOutcome:
        if not obj.is_active:
            return BulkOutcome("skipped", "already processed")
        return super().apply(user, obj, cleaned_data)


class StubArchiveBulkAction(StubBulkAction):
    label = "Archive"
    action_name = "stub_archive_bulk"


class StubExportBulkAction(StubBulkAction):
    """A third permitted action, so the selection bar has a "More actions" menu."""

    label = "Export"
    action_name = "stub_export_bulk"


class StubDiscardBulkAction(StubBulkAction):
    """A destructive action, so the selection bar lists it last under More."""

    label = "Discard"
    action_name = "stub_discard_bulk"
    variant = "error"


class StubPurgeBulkAction(StubBulkAction):
    """A second destructive action, so More holds a destructive group."""

    label = "Purge"
    action_name = "stub_purge_bulk"
    variant = "error"


class StubRecordedBulkAction(RecordedBulkAction):
    """A recorded action over stub rows, with no host behind it: the hooks
    only note which runs reached them."""

    label = "Deactivate"
    action_name = "stub_recorded"
    table_key = "stubs"
    finished: ClassVar[list[object]] = []
    shown: ClassVar[list[object]] = []

    def __init__(self) -> None:
        self.noun_model = _stub_model()

    def row_label(self, obj: Model) -> str:
        return cast(str, obj.name)

    def apply(
        self,
        user: AbstractBaseUser | AnonymousUser,
        obj: Model,
        cleaned_data: dict[str, object],
    ) -> BulkOutcome:
        type(obj)._default_manager.filter(pk=obj.pk).update(is_active=False)
        return BulkOutcome("changed")

    def on_finished(self, run: BulkActionRun) -> None:
        type(self).finished.append(run.pk)

    def on_result_shown(self, request: HttpRequest, run: BulkActionRun) -> None:
        type(self).shown.append(run.pk)


class StubForbiddenBulkAction(BulkAction):
    label = "Forbidden bulk action"
    action_name = "stub_forbidden_bulk"

    def has_permission(self, request: HttpRequest) -> bool:
        return False


class StubDataTablePanel(DataTablePanel):
    title = "Stub"
    data_table = StubDataTable
    table_key = "stub"
    refresh_events = ("itemChanged",)

    def get_bulk_actions(self) -> list[BulkAction]:
        return [
            StubBulkAction(),
            StubClassifyingBulkAction(),
            StubForbiddenBulkAction(),
        ]


class StubTileDataTable(StubDataTable):
    """The stub table as tiles first, with the switch to rows. A small page,
    so a journey reaches a second one with few rows."""

    layouts = ("tiles", "table")
    page_size = 3

    @staticmethod
    def get_columns() -> list[Column]:
        # An htmx link, so that a press shows the navigation spinner.
        name, *others = StubDataTable.get_columns()
        return [replace(name, htmx_nav=True), *others]

    @staticmethod
    def get_tile(row: object) -> Tile:
        return Tile("", cast("StubModel", row).get_kind_display())


class StubTileTablePanel(DataTablePanel):
    title = "Tile table"
    data_table = StubTileDataTable
    table_key = "tiles"
    refresh_events = ("itemChanged",)

    def get_bulk_actions(self) -> list[BulkAction]:
        return [StubBulkAction()]


class StubPlaceholderDataTable(StubDataTable):
    """A searchable table that says what its search covers."""

    search_placeholder = "Search stubs by name"


class StubPlaceholderTablePanel(DataTablePanel):
    title = "Placeholder"
    data_table = StubPlaceholderDataTable
    table_key = "placeholder"


class _StubExtendForm(forms.Form):
    days = forms.IntegerField(min_value=1)
    reason = forms.CharField(widget=forms.Textarea, required=False)


class StubExtendBulkAction(StubBulkAction):
    """A bulk action whose picker holds a number and a free-text reason, the
    shape where text typed during a refresh can be lost. Its title names the
    days, so a stale preview shows. It records each reason it applies."""

    label = "Extend"
    action_name = "stub_extend_bulk"
    form_class = _StubExtendForm
    reasons: ClassVar[list[object]] = []

    def confirmation_title(self, count: int, cleaned_data: dict[str, object]) -> str:
        days = cleaned_data.get("days")
        return f"Extend by {days} days?" if days else f"{self.label}?"

    def apply(
        self,
        user: AbstractBaseUser | AnonymousUser,
        obj: Model,
        cleaned_data: dict[str, object],
    ) -> BulkOutcome:
        type(self).reasons.append(cleaned_data["reason"])
        return BulkOutcome("changed")


class StubBulkPickerTablePanel(StubDataTablePanel):
    """The stub table with one bulk action that asks for input first."""

    title = "Bulk picker"
    table_key = "bulkpicker"

    def get_bulk_actions(self) -> list[BulkAction]:
        return [StubExtendBulkAction()]


class StubChildDataTable(DataTable):
    """A table over StubChild, whose one filter narrows by its parent —
    the RelatedChoiceFilter case, scoped to a subset of StubModel rows."""

    @staticmethod
    def get_queryset(request: HttpRequest) -> QuerySet:
        return cast(
            QuerySet,
            _stub_child_model().objects.select_related("parent").order_by("pk"),
        )

    @staticmethod
    def get_columns() -> list[Column]:
        return [
            Column(
                header="Parent",
                template_name="cotton/data-table-cells/text.html",
                attr="parent",
            ),
        ]

    @staticmethod
    def get_filters() -> list[TableFilter]:
        return [
            RelatedChoiceFilter(
                "parent",
                "Parent",
                lookup="parent",
                queryset=_stub_model().objects.filter(name__startswith="in-scope"),
            ),
        ]


class StubChildTablePanel(DataTablePanel):
    title = "Children"
    data_table = StubChildDataTable
    table_key = "children"


class StubATablePanel(DataTablePanel):
    title = "A"
    data_table = StubDataTable
    table_key = "a"


class StubPlainDataTable(DataTable):
    """The same rows as StubDataTable, with no filters and no sortable
    columns — table b's role in the mobile toolbar tests, where the Filter
    and Sort buttons must not render."""

    @staticmethod
    def get_queryset(request: HttpRequest) -> QuerySet:
        return cast(QuerySet, _stub_model().objects.order_by("name"))

    @staticmethod
    def get_columns() -> list[Column]:
        return [
            Column(
                header="Name",
                template_name="cotton/data-table-cells/text.html",
                attr="name",
                card="primary",
            ),
        ]


class StubDetailDataTable(StubPlainDataTable):
    """The plain table with a row detail shown only for kind "a" rows."""

    row_detail_template_name = "panel_framework/test_row_detail.html"

    @staticmethod
    def has_row_detail(row: object) -> bool:
        return cast(str, cast(Model, row).kind) == "a"


class StubDetailTablePanel(DataTablePanel):
    title = "Detail"
    data_table = StubDetailDataTable
    table_key = "detail"


class StubPollDataTable(StubDataTable):
    """Newest rows first, two to a page, with a row detail holding media on every
    row."""

    page_size = 2
    default_sort = ""
    row_detail_template_name = "panel_framework/test_poll_row_detail.html"

    @staticmethod
    def get_queryset(request: HttpRequest) -> QuerySet:
        return cast(QuerySet, _stub_model().objects.order_by("-pk"))


class StubPollTablePanel(DataTablePanel):
    title = "Polled"
    data_table = StubPollDataTable
    table_key = "polled"
    poll_seconds = 1
    poll_prompt_label = "New stubs"

    def get_actions(self) -> list[PanelAction]:
        return [StubCreateAction()]


class StubPollConfig(RecordingCapabilityConfig, BaseViewConfig):
    url_name = "stub-poll"
    menu_label = "Stub poll"
    panel = StubPollTablePanel


POLL_CONFIG = [NavGroup("Poll", [StubPollConfig])]


class StubPollListConfig(RecordingCapabilityConfig, ListViewConfig):
    """A list section that polls, with the default marker."""

    url_name = "stub-poll-list"
    menu_label = "Stub poll list"
    list_view = StubPollDataTable
    table_key = "polledlist"
    poll_seconds = 1
    poll_prompt_label = "New listed stubs"


class StubPollNamesListConfig(StubPollListConfig):
    """A polling list whose marker also covers each row's name."""

    url_name = "stub-poll-names-list"
    menu_label = "Stub poll names list"

    @classmethod
    def get_poll_marker(cls, rows: Sequence[Model], count: int) -> str:
        return poll_marker_digest(
            [
                *(f"{row.pk}:{cast(str, cast(Model, row).name)}" for row in rows),
                str(count),
            ]
        )


POLL_LIST_CONFIG = [
    NavGroup("Poll list", [StubPollListConfig, StubPollNamesListConfig])
]


class StubRowMarkerPollTablePanel(StubPollTablePanel):
    """Polls, and marks each first-page row with its kind."""

    table_key = "polled"

    def get_poll_row_marker(self, row: object) -> str:
        return cast(str, cast(Model, row).kind)


class StubRowMarkerPollConfig(RecordingCapabilityConfig, BaseViewConfig):
    url_name = "stub-poll-row-marker"
    menu_label = "Stub poll row marker"
    panel = StubRowMarkerPollTablePanel


ROW_MARKER_POLL_CONFIG = [NavGroup("Poll", [StubRowMarkerPollConfig])]


class StubOwnPollContextPanel(DataTablePanel):
    """Does not poll, but adds context keys of its own whose names match the
    panel's polling attributes, as a host with its own poller may."""

    title = "Own poll context"
    data_table = StubPollDataTable
    table_key = "ownpoll"

    def get_context_data(self) -> dict[str, object]:
        return {
            **super().get_context_data(),
            "poll_seconds": 3,
            "poll_marker": "host-marker",
        }


class StubOwnPollContextConfig(RecordingCapabilityConfig, BaseViewConfig):
    url_name = "stub-own-poll-context"
    menu_label = "Stub own poll context"
    panel = StubOwnPollContextPanel


OWN_POLL_CONTEXT_CONFIG = [NavGroup("Own poll context", [StubOwnPollContextConfig])]


class StubCountedConfig(RecordingCapabilityConfig, BaseViewConfig):
    """A section whose menu count is a polled fragment, polled every second."""

    url_name = "stub-counted"
    menu_label = "Stub counted"
    panel = StubDataTablePanel

    @classmethod
    def get_menu_count_url(cls, request: HttpRequest) -> str | None:
        return "/test-panel/counted-count/"

    @classmethod
    def get_menu_count_poll_seconds(cls) -> int:
        return 1


COUNTED_CONFIG = [NavGroup("Counted", [StubCountedConfig])]


class StubBTablePanel(DataTablePanel):
    title = "B"
    data_table = StubPlainDataTable
    table_key = "b"


class StubPairStack(PanelStack):
    title = "Pair"
    children = {"a": StubATablePanel, "b": StubBTablePanel}


@dataclass(frozen=True)
class StubSequenceRow:
    """One row of a table whose rows are computed, not stored."""

    name: str
    kind: str
    children: tuple[StubSequenceRow, ...] = ()


STUB_SEQUENCE_ROWS: list[StubSequenceRow] = [
    StubSequenceRow(name=f"sequence-{index}", kind="a") for index in range(7)
]


class StubSequenceDataTable(DataTable):
    """A table over a list of `StubSequenceRow`, so it has no model."""

    page_size = 5
    noun = "stub items"
    noun_singular = "stub item"

    @staticmethod
    def get_columns() -> list[Column]:
        return [
            Column(
                header="Name",
                template_name="cotton/data-table-cells/text.html",
                attr="name",
                card="primary",
            ),
        ]


class StubSequenceTablePanel(DataTablePanel):
    title = "Sequence"
    data_table = StubSequenceDataTable
    table_key = "sequence"

    def get_row_sequence(self, request: HttpRequest) -> Sequence[object]:
        return STUB_SEQUENCE_ROWS


class CountingRows(Sequence[StubSequenceRow]):
    """Rows that record each slice taken from them, so a test can see how many
    times a table built its page."""

    slices: list[slice] = []

    def __init__(self, rows: list[StubSequenceRow]) -> None:
        self._rows = rows

    def __len__(self) -> int:
        return len(self._rows)

    @overload
    def __getitem__(self, index: int) -> StubSequenceRow: ...

    @overload
    def __getitem__(self, index: slice) -> list[StubSequenceRow]: ...

    def __getitem__(
        self, index: int | slice
    ) -> StubSequenceRow | list[StubSequenceRow]:
        if isinstance(index, slice):
            type(self).slices.append(index)
        return self._rows[index]


class StubPollSequenceTablePanel(DataTablePanel):
    title = "Polled sequence"
    data_table = StubSequenceDataTable
    table_key = "polledseq"
    poll_seconds = 1
    rows = CountingRows(STUB_SEQUENCE_ROWS)

    def get_row_sequence(self, request: HttpRequest) -> Sequence[object]:
        return self.rows


class StubPollSequenceConfig(RecordingCapabilityConfig, BaseViewConfig):
    url_name = "stub-poll-sequence"
    menu_label = "Stub poll sequence"
    panel = StubPollSequenceTablePanel


POLL_SEQUENCE_CONFIG = [NavGroup("Poll sequence", [StubPollSequenceConfig])]


@dataclass(frozen=True)
class StubPersonRow:
    """One row of a table whose first column is a person."""

    pk: int
    name: str
    email: str
    courses: str


STUB_PERSON_ROWS: list[StubPersonRow] = [
    StubPersonRow(
        pk=1,
        name="Thabo Mokoena",
        email="thabo.mokoena@mylearners.co.za",
        courses="Introduction to Workplace Safety and Compliance Practice, "
        "Advanced Logistics Operations and Supply Chain Management",
    ),
    StubPersonRow(
        pk=2,
        name="Naledi Khumalo",
        email="naledi.khumalo@mylearners.co.za",
        courses="Introduction to Workplace Safety and Compliance Practice, "
        "Advanced Logistics Operations and Supply Chain Management",
    ),
    StubPersonRow(
        pk=3,
        name="Margaret Wanjiru",
        email="a.very.long.email.address.that.exceeds.any.sensible.floor@mylearners.co.za",
        courses="Introduction to Workplace Safety and Compliance Practice, "
        "Advanced Logistics Operations and Supply Chain Management",
    ),
]


class StubPersonDataTable(DataTable):
    """A person column beside two wide columns, over a list of `StubPersonRow`."""

    noun = "people"
    noun_singular = "person"

    @staticmethod
    def get_columns() -> list[Column]:
        return [
            Column(
                header="Person",
                template_name="cotton/data-table-cells/stub_person.html",
                card="primary",
            ),
            Column(
                header="Cohorts",
                template_name="cotton/data-table-cells/stub_wide_text.html",
                attr="courses",
            ),
            Column(
                header="Courses",
                template_name="cotton/data-table-cells/stub_wide_text.html",
                attr="courses",
            ),
        ]


class StubPersonTablePanel(DataTablePanel):
    title = "People"
    data_table = StubPersonDataTable
    table_key = "people"

    def get_row_sequence(self, request: HttpRequest) -> Sequence[object]:
        return STUB_PERSON_ROWS


STUB_FILTERED_SEQUENCE_ROWS: list[StubSequenceRow] = [
    *(StubSequenceRow(name=f"a-{index}", kind="a") for index in range(6)),
    StubSequenceRow(name="b-0", kind="b"),
    StubSequenceRow(name="hidden", kind="b"),
]


class StubFilteredSequenceDataTable(StubSequenceDataTable):
    """A sequence table with filters, which its panel applies itself."""

    empty_message = "Nothing yet."
    empty_no_results = "No stub items match."

    @classmethod
    def get_filters(cls) -> list[TableFilter]:
        return [
            ChoiceFilter("kind", "Kind", choices=[("a", "Kind A"), ("b", "Kind B")]),
            ToggleFilter("visible", "Hide hidden items"),
        ]


class StubFilteredSequenceTablePanel(DataTablePanel):
    title = "Filtered sequence"
    data_table = StubFilteredSequenceDataTable
    table_key = "filtered"

    def get_row_sequence(self, request: HttpRequest) -> Sequence[object]:
        filters = self.table_query.filters
        kinds = filters.get("kind")
        return [
            row
            for row in STUB_FILTERED_SEQUENCE_ROWS
            if (not kinds or row.kind in kinds)
            and not ("visible" in filters and row.name == "hidden")
        ]


STUB_CHILD_ROWS: list[StubSequenceRow] = [
    StubSequenceRow(
        name="group",
        kind="a",
        children=(
            StubSequenceRow(
                name="inner-group",
                kind="a",
                children=(
                    StubSequenceRow(name="leaf-one", kind="a"),
                    StubSequenceRow(name="leaf-two", kind="a"),
                ),
            ),
            StubSequenceRow(name="middle-leaf", kind="a"),
            StubSequenceRow(name="note", kind="note"),
        ),
    ),
    StubSequenceRow(name="top-leaf", kind="a"),
]


class StubCompactDataTable(StubSequenceDataTable):
    """A sequence table at the compact density."""

    compact = True


class StubCompactTablePanel(DataTablePanel):
    title = "Compact"
    data_table = StubCompactDataTable
    table_key = "compact"

    def get_row_sequence(self, request: HttpRequest) -> Sequence[object]:
        return STUB_SEQUENCE_ROWS


class StubChildRowsDataTable(StubSequenceDataTable):
    """A sequence table whose rows nest three levels deep."""

    has_child_rows = True

    @staticmethod
    def get_child_rows(row: object) -> Sequence[object]:
        return cast(StubSequenceRow, row).children

    @staticmethod
    def get_row_label(row: object) -> str:
        return cast(StubSequenceRow, row).name

    @staticmethod
    def get_row_template_name(row: object) -> str | None:
        if cast(StubSequenceRow, row).kind == "note":
            return "panel_framework/test_row_template.html"
        return None


class StubCollapsedChildRowsDataTable(StubChildRowsDataTable):
    """A child-rows table whose groups start collapsed."""

    child_rows_collapsed = True


class StubCollapsedChildRowsTablePanel(DataTablePanel):
    title = "Collapsed child rows"
    data_table = StubCollapsedChildRowsDataTable
    table_key = "collapsedchildrows"

    def get_row_sequence(self, request: HttpRequest) -> Sequence[object]:
        return STUB_CHILD_ROWS


class StubChildRowsTablePanel(DataTablePanel):
    title = "Child rows"
    data_table = StubChildRowsDataTable
    table_key = "childrows"

    def get_row_sequence(self, request: HttpRequest) -> Sequence[object]:
        return STUB_CHILD_ROWS


class StubNarrowGroupsDataTable(StubCollapsedChildRowsDataTable):
    """A grouped table that swaps to cards on the width of its own container."""

    cards_when_narrow = True


class StubNarrowGroupsTablePanel(DataTablePanel):
    title = "Narrow groups"
    data_table = StubNarrowGroupsDataTable
    table_key = "narrowgroups"

    def get_row_sequence(self, request: HttpRequest) -> Sequence[object]:
        return STUB_CHILD_ROWS


def _on_open_group(name: str, *children: StubSequenceRow) -> StubSequenceRow:
    return StubSequenceRow(name=name, kind="a", children=children)


def _on_open_leaf(name: str) -> StubSequenceRow:
    return StubSequenceRow(name=name, kind="a")


#: Six top-level groups and a top-level leaf. "beta" holds a nested group and
#: "empty" holds only a note.
STUB_ON_OPEN_ROWS: list[StubSequenceRow] = [
    _on_open_group("alpha", _on_open_leaf("alpha-one"), _on_open_leaf("alpha-two")),
    _on_open_group(
        "beta",
        _on_open_group("beta-inner", _on_open_leaf("beta-inner-one")),
        _on_open_leaf("beta-leaf"),
    ),
    _on_open_group("empty", StubSequenceRow(name="nothing here", kind="note")),
    _on_open_group("delta", _on_open_leaf("delta-one")),
    _on_open_group("epsilon", _on_open_leaf("epsilon-one")),
    _on_open_group("zeta", _on_open_leaf("zeta-one")),
    _on_open_leaf("top-leaf"),
]


class StubOnOpenDataTable(StubCollapsedChildRowsDataTable):
    """A child-rows table that fetches a group's rows when it is opened."""

    child_rows_on_open = True
    cards_when_narrow = True
    page_size = 20

    @staticmethod
    def get_group_key(row: object) -> str:
        return cast(StubSequenceRow, row).name


class StubOnOpenTablePanel(DataTablePanel):
    title = "Rows on open"
    data_table = StubOnOpenDataTable
    table_key = "onopen"
    # Gives the section an `hx-target` that a chevron would inherit.
    refresh_events = ("stubOnOpenChanged",)

    def get_row_sequence(self, request: HttpRequest) -> Sequence[object]:
        return STUB_ON_OPEN_ROWS


class StubRefusedOnOpenTablePanel(StubOnOpenTablePanel):
    table_key = "refusedonopen"

    def has_permission(self, request: HttpRequest) -> bool:
        return False


STUB_MANY_GROUPS: list[StubSequenceRow] = [
    _on_open_group(f"many-{number:03}", _on_open_leaf(f"many-{number:03}-leaf"))
    for number in range(205)
]


class StubManyGroupsDataTable(StubOnOpenDataTable):
    """More groups than a refresh can name as open, all on one page."""

    page_size = 300


class StubManyGroupsTablePanel(StubOnOpenTablePanel):
    title = "Many groups"
    data_table = StubManyGroupsDataTable
    table_key = "manygroups"

    def get_row_sequence(self, request: HttpRequest) -> Sequence[object]:
        return STUB_MANY_GROUPS


class StubOnOpenQueryDataTable(DataTable):
    """An opted-in table over StubModel: each stub's children are under it,
    and each child's grandchildren under that."""

    has_child_rows = True
    child_rows_collapsed = True
    child_rows_on_open = True
    page_size = 3

    @staticmethod
    def get_queryset(request: HttpRequest) -> QuerySet:
        return (
            _stub_model()
            .objects.prefetch_related("stubchild_set__stubgrandchild_set")
            .order_by("pk")
        )

    @staticmethod
    def get_columns() -> list[Column]:
        return [
            Column(
                header="Name",
                template_name="panel_framework/test_on_open_cell.html",
                sortable=True,
                sort_field="name",
                card="primary",
            ),
            Column(
                header="Actions",
                template_name="panel_framework/test_rename_cell.html",
                card="secondary",
            ),
        ]

    @staticmethod
    def get_filters() -> list[TableFilter]:
        return [BooleanFilter("active", "Active", lookup="is_active")]

    @staticmethod
    def get_child_rows(row: object) -> Sequence[object]:
        for relation in ("stubchild_set", "stubgrandchild_set"):
            if hasattr(row, relation):
                return list(getattr(row, relation).all())
        return ()

    @staticmethod
    def get_group_key(row: object) -> str:
        return f"{type(row).__name__}-{cast(Model, row).pk}"


class StubOnOpenQueryTablePanel(DataTablePanel):
    title = "Stored rows on open"
    data_table = StubOnOpenQueryDataTable
    table_key = "onopenquery"
    refresh_events = ("stubOnOpenChanged",)

    def get_actions(self) -> list[PanelAction]:
        return [StubRenameAction()]


class StubNarrowSelectDataTable(StubDataTable):
    """A selectable table that swaps to cards on the width of its own container,
    with a button on its active rows only."""

    cards_when_narrow = True

    @staticmethod
    def get_columns() -> list[Column]:
        return [
            *StubDataTable.get_columns(),
            Column(
                header="",
                template_name="panel_framework/test_active_row_cell.html",
            ),
        ]


class StubNarrowSelectTablePanel(DataTablePanel):
    title = "Narrow select"
    data_table = StubNarrowSelectDataTable
    table_key = "narrowselect"

    def get_bulk_actions(self) -> list[BulkAction]:
        return [StubBulkAction()]


class StubLeadingColumnChildRowsDataTable(StubChildRowsDataTable):
    """The child rows table with a narrow marker column before the name and a kind column after it."""

    @staticmethod
    def get_columns() -> list[Column]:
        return [
            Column(
                header="Marker",
                template_name="cotton/data-table-cells/text.html",
                attr="kind",
                cell_class="w-12",
                card="md_only",
            ),
            *StubSequenceDataTable.get_columns(),
            Column(
                header="Kind",
                template_name="cotton/data-table-cells/text.html",
                attr="kind",
            ),
        ]


class StubLeadingColumnChildRowsTablePanel(DataTablePanel):
    title = "Leading column child rows"
    data_table = StubLeadingColumnChildRowsDataTable
    table_key = "leadingchildrows"

    def get_row_sequence(self, request: HttpRequest) -> Sequence[object]:
        return STUB_CHILD_ROWS


class StubLeadingColumnOnOpenDataTable(StubOnOpenDataTable):
    """The rows on open table with a narrow marker column before the name and a
    kind column after it."""

    @staticmethod
    def get_columns() -> list[Column]:
        return StubLeadingColumnChildRowsDataTable.get_columns()


class StubLeadingColumnOnOpenTablePanel(StubOnOpenTablePanel):
    title = "Leading column rows on open"
    data_table = StubLeadingColumnOnOpenDataTable
    table_key = "leadingonopen"


class StubSortOnlyDataTable(StubDataTable):
    """The same rows and sortable column as StubDataTable, with no filters
    declared, so the filter and sort sheet shows its Sort section alone."""

    @staticmethod
    def get_filters() -> list[TableFilter]:
        return []


class StubSortOnlyTablePanel(DataTablePanel):
    title = "Sort only"
    data_table = StubSortOnlyDataTable
    table_key = "sortonly"


class StubCardDataTable(StubDataTable):
    """The same rows and columns as StubDataTable, with its default card
    body replaced by a custom template."""

    card_template_name = "panel_framework/test_stub_card.html"


class StubCardTablePanel(DataTablePanel):
    title = "Cards"
    data_table = StubCardDataTable
    table_key = "cards"


class StubDeleteAction(DeleteAction):
    def has_permission(self, ctx: PanelContext) -> bool:
        # Stub: always allow in tests, the way StubCreateAction does.
        return True


class StubRefusedDeleteAction(StubDeleteAction):
    """A delete that is always refused on submit, as if a dependent row had
    appeared since the dialog opened."""

    label = "Delete Refused"
    action_name = "delete_refused"

    def before_delete(self, ctx: PanelContext, instance: Model) -> HttpResponse:
        return self._blocked_response(ctx, instance, "It still has 1 learner.")


class StubUndeclaredDestructiveAction(ConfirmAction):
    """Confirms in the error tone without saying whether it removes anything,
    which `check_panel_conventions` reports. No panel offers it."""

    action_name = "stub_undeclared_destructive"
    label = "Purge"
    confirm_variant = "error"


class StubConfirmReasonAction(ReasonMixin, ConfirmAction):
    """A test-only confirm dialog with a reason field, reachable by URL."""

    label = "Retire Item"
    action_name = "retire_item"
    template_name = "panel_framework/test_reason_dialog.html"

    def has_permission(self, ctx: PanelContext) -> bool:
        return True

    def handle_confirmed_submit(self, ctx: PanelContext) -> HttpResponse:
        return changed_response({})


class StubRequiredReasonAction(StubConfirmReasonAction):
    """A test-only confirm dialog whose reason must be filled in; confirming
    marks the instance inactive."""

    label = "Suspend Item"
    action_name = "suspend_item"
    reason_required = True

    def handle_confirmed_submit(self, ctx: PanelContext) -> HttpResponse:
        assert ctx.instance is not None
        type(ctx.instance)._default_manager.filter(pk=ctx.instance.pk).update(
            is_active=False
        )
        return changed_response({})


class StubReadOnlyAction(PanelAction):
    """A test-only read-only modal fragment: a heading with no form, proving
    that a PanelAction needs neither a form nor a delete confirmation to open
    the shared modal."""

    label = "View Info"
    action_name = "view_info"
    trigger_template_name = "panel_framework/partials/modal_trigger.html"
    template_name = "panel_framework/test_read_only_fragment.html"


class StubWaitingAction(PanelAction):
    """A test-only action that cannot be used yet, so its trigger is disabled."""

    label = "Publish Item"
    action_name = "publish_item"

    def get_disabled_reason(self, ctx: PanelContext) -> str:
        return "Add a title first."


class StubDetailsPanel(Panel):
    """A leaf that prints its instance's name through a template of its own."""

    title = "Details"
    template_name = "panel_framework/test_stub_details.html"

    def get_actions(self) -> list[PanelAction]:
        return [
            StubDeleteAction(success_url="/test-panel/framework/stubs"),
            StubRefusedDeleteAction(success_url="/test-panel/framework/stubs"),
            StubReadOnlyAction(),
            StubConfirmReasonAction(),
            StubRequiredReasonAction(),
        ]


class _StubUploadForm(forms.Form):
    title = forms.CharField()
    attachment = forms.FileField(required=False)


class StubUploadAction(FormPanelAction):
    """A dialog form with a file field, answering 204 once it is valid."""

    label = "Upload"
    action_name = "upload"
    form_class = _StubUploadForm
    form_title = "Upload"

    def has_permission(self, ctx: PanelContext) -> bool:
        return True

    def form_valid(self, ctx: PanelContext, form: forms.BaseForm) -> HttpResponse:
        return changed_response({})


class StubInlineUploadAction(StubUploadAction):
    """The same form posted inline from a panel instead of a dialog."""

    action_name = "upload_inline"
    template_name = "panel_framework/test_inline_upload_form.html"
    renders_in_footer = False
    autofocus_first_field = False

    def get_form_kwargs(self, ctx: PanelContext) -> dict[str, object]:
        # The dialog form shares the page, and a label's `for` resolves to the
        # first element with that id.
        return {**super().get_form_kwargs(ctx), "auto_id": "inline_%s"}


class StubUploadPanel(Panel):
    """A panel holding the dialog upload action and the inline upload form."""

    title = "Upload"
    template_name = "panel_framework/test_stub_upload_panel.html"

    def get_actions(self) -> list[PanelAction]:
        return [StubUploadAction(), StubInlineUploadAction()]

    def get_context_data(self) -> dict[str, object]:
        context = super().get_context_data()
        context["upload"] = self.available_actions[1].get_context_data(self.ctx)
        return context


def _search_stub_names(queryset: QuerySet, term: str) -> QuerySet:
    return queryset.filter(name__icontains=term).order_by("name")


class _StubPickForm(forms.Form):
    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        # The model resolves lazily, so the field cannot be declared on the class.
        self.fields["parent"] = SearchChoiceField(
            _stub_model().objects.all(), search=_search_stub_names, max_results=5
        )


class StubPickAction(FormPanelAction):
    """A dialog form that picks a stub by searching its name, answering 204
    once a stub is chosen."""

    label = "Pick"
    action_name = "pick"
    form_class = _StubPickForm
    form_title = "Pick a stub"

    def has_permission(self, ctx: PanelContext) -> bool:
        return True

    def form_valid(self, ctx: PanelContext, form: forms.BaseForm) -> HttpResponse:
        return changed_response({})


class StubRefreshingPickAction(StubPickAction):
    """The pick dialog, re-rendered when a stub is picked, with a line naming
    the pick."""

    label = "Pick and preview"
    action_name = "pick_and_preview"
    refresh_on_change = ("parent",)
    after_fields_template = "panel_framework/test_picked.html"

    def get_after_fields_context(
        self, ctx: PanelContext, form: forms.BaseForm
    ) -> dict[str, object]:
        if not (form.is_bound and form.is_valid()):
            return {}
        return {"picked": form.cleaned_data["parent"]}


class _StubPickKeepForm(_StubPickForm):
    """The pick field and a choice offered only once a stub is picked. With
    nothing picked the choice is a hidden input of the same name."""

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        keep = forms.ChoiceField(
            choices=[("older", "Older"), ("newer", "Newer")], required=False
        )
        if not self.data.get("parent"):
            keep.widget = forms.HiddenInput()
        self.fields["keep"] = keep


class StubPickKeepAction(StubRefreshingPickAction):
    """The re-rendering pick dialog with a field that depends on the pick."""

    label = "Pick and keep"
    action_name = "pick_and_keep"
    form_class = _StubPickKeepForm


class _StubLongPickForm(_StubPickForm):
    """The pick field after enough others that the dialog is at its height cap."""

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        earlier = [f"note_{number}" for number in range(1, 9)]
        for name in earlier:
            self.fields[name] = forms.CharField(required=False)
        self.order_fields(earlier)


class StubLongPickAction(StubPickAction):
    """The pick dialog with the search field last of several."""

    label = "Pick after notes"
    action_name = "pick_after_notes"
    form_class = _StubLongPickForm


def _search_stub_names_of_kind(queryset: QuerySet, term: str, kind: str) -> QuerySet:
    return _search_stub_names(queryset, term).filter(kind=kind)


class _StubPickByKindForm(forms.Form):
    """A kind, and a pick among the stubs of that kind."""

    kind = forms.ChoiceField(choices=[("a", "Kind A"), ("b", "Kind B")])

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        self.fields["parent"] = SearchChoiceField(
            _stub_model().objects.all(),
            search=functools.partial(
                _search_stub_names_of_kind, kind=self["kind"].value() or "a"
            ),
            search_with=("kind",),
            # Not required, so a change of kind re-renders the dialog with it kept.
            required=False,
        )


class StubPickByKindAction(StubPickAction):
    """The pick dialog whose search is narrowed by the kind, re-rendered when
    the kind changes."""

    label = "Pick by kind"
    action_name = "pick_by_kind"
    form_class = _StubPickByKindForm
    refresh_on_change = ("kind",)


class StubPickPanel(Panel):
    """A panel holding the search-to-pick dialog actions."""

    title = "Pick"

    def get_actions(self) -> list[PanelAction]:
        return [
            StubPickAction(),
            StubRefreshingPickAction(),
            StubPickKeepAction(),
            StubLongPickAction(),
            StubPickByKindAction(),
        ]


class _StubCountForm(forms.Form):
    name = forms.CharField()
    note = forms.CharField(required=False, widget=CountedTextInput(limit=20))
    kind = forms.ChoiceField(choices=[("a", "Kind A"), ("b", "Kind B")], required=False)
    colour = SwatchField(
        [Swatch("ink", "Ink", "#1f2937")], allow_custom=True, required=False
    )


class StubCountAction(FormPanelAction):
    """A dialog form whose name field refreshes only a region after the
    fields, which counts the stubs whose name contains what was typed."""

    label = "Count"
    action_name = "count"
    form_class = _StubCountForm
    form_title = "Count stubs"
    refresh_on_change = ("name", "kind", "colour")
    refresh_scope = "after_fields"
    after_fields_template = "panel_framework/test_after_fields.html"

    def has_permission(self, ctx: PanelContext) -> bool:
        return True

    def get_after_fields_context(
        self, ctx: PanelContext, form: forms.BaseForm
    ) -> dict[str, object]:
        typed = str(form["name"].value() or "")
        stub_model = apps.get_model("panel_framework", "StubModel")
        return {
            "typed": typed,
            "match_count": stub_model.objects.filter(name__icontains=typed).count(),
        }

    def form_valid(self, ctx: PanelContext, form: forms.BaseForm) -> HttpResponse:
        return changed_response({})


class _StubMixedScopeForm(forms.Form):
    kind = forms.ChoiceField(choices=[("a", "Kind A"), ("b", "Kind B")])
    name = forms.CharField()
    extra = forms.CharField(required=False)


class StubMixedScopeAction(StubCountAction):
    """A form whose `kind` refreshes the whole dialog and whose `name`
    refreshes only the region after the fields. `extra` refreshes only when
    the request asks for it."""

    action_name = "mixed_scope"
    form_class = _StubMixedScopeForm
    refresh_on_change = ()

    def get_refresh_fields(
        self, ctx: PanelContext, form: forms.BaseForm
    ) -> Mapping[str, RefreshScope]:
        fields: dict[str, RefreshScope] = {"kind": "dialog", "name": "after_fields"}
        if ctx.request.GET.get("with_extra"):
            fields["extra"] = "after_fields"
        return fields


class _StubMeasureForm(forms.Form):
    label = forms.CharField()
    unit = forms.ChoiceField(choices=[("cm", "Centimetres"), ("in", "Inches")])
    size = forms.IntegerField(
        help_text="A whole number.", widget=forms.TextInput, required=False
    )
    note = forms.CharField(required=False)

    def clean(self) -> dict[str, object]:
        if self.cleaned_data.get("note") == "refuse":
            raise forms.ValidationError("This stub cannot be measured.")
        return self.cleaned_data


class StubMeasureAction(FormPanelAction):
    """A dialog form whose size error goes when the size or its unit changes."""

    label = "Measure"
    action_name = "measure"
    form_class = _StubMeasureForm
    form_title = "Measure stub"
    clear_errors_on_change = {"size": ("size", "unit")}

    def has_permission(self, ctx: PanelContext) -> bool:
        return True

    def form_valid(self, ctx: PanelContext, form: forms.BaseForm) -> HttpResponse:
        return changed_response({})


class StubCountPanel(Panel):
    """A panel holding the dialogs that react as one of their fields changes."""

    title = "Count"

    def get_actions(self) -> list[PanelAction]:
        return [StubCountAction(), StubMeasureAction()]


class StubHiddenPanel(Panel):
    title = "Hidden"

    def has_permission(self, request: HttpRequest) -> bool:
        return False


class StubEditableListPanel(EditableListPanel):
    title = "Entries"
    parent_field = "parent"
    empty_message = "No entries yet."
    refresh_events = ("entryChanged",)

    def get_form_class(self) -> type[forms.ModelForm]:
        # The stub entry model resolves only at call time, so the form cannot be a class attribute.
        return _stub_entry_form_class()

    def get_entries(self) -> QuerySet[Model]:
        return cast(
            QuerySet[Model],
            _stub_entry_model()
            .objects.filter(parent=self.instance)
            .order_by("title", "pk"),
        )

    def get_summary(self, entry: Model) -> EditableListSummary:
        return EditableListSummary(title=entry.title, detail=entry.detail)


class StubCappedEditableListPanel(StubEditableListPanel):
    max_entries = 2


class StubAddAnotherEditableListPanel(StubEditableListPanel):
    add_another = True
    max_entries = 3


class StubTableEditableListPanel(StubEditableListPanel):
    layout = "table"
    max_entries = 2


class StubNoEditEditableListPanel(StubEditableListPanel):
    """Adds and removes but never edits, as for a person who may add an
    entry but not change one."""

    def get_actions(self) -> list[PanelAction]:
        return [
            action
            for action in super().get_actions()
            if not isinstance(action, EditableListEditAction)
        ]


class StubReorderEntryAction(EditableListReorderAction):
    """Stores the moved order in `position`. An entry whose detail is "fixed"
    refuses to move."""

    def perform(
        self,
        ctx: PanelContext,
        row: Model,
        anchor: Model,
        position: Literal["before", "after"],
    ) -> Model:
        if row.detail == "fixed":
            raise ValidationError("This entry stays where it is.")
        entries = [e for e in self.panel.get_entries() if e.pk != row.pk]
        index = entries.index(anchor) + (position == "after")
        entries.insert(index, row)
        for place, entry in enumerate(entries):
            entry.position = place
        _stub_entry_model().objects.bulk_update(entries, ["position"])
        return row


class StubReorderEditableListPanel(StubEditableListPanel):
    title = "Ordered entries"
    reorder_action_class = StubReorderEntryAction

    def get_entries(self) -> QuerySet[Model]:
        return super().get_entries().order_by("position", "pk")


class StubRailPanel(Panel):
    """A rail tall enough to overflow a 1080 px viewport."""

    title = "Rail"
    template_name = "panel_framework/test_stub_area.html"

    def get_context_data(self) -> dict[str, object]:
        context = super().get_context_data()
        context["lines"] = [f"Rail line {number}" for number in range(1, 61)]
        return context


class StubPanePanel(Panel):
    title = "Pane"
    template_name = "panel_framework/test_stub_area.html"

    def get_context_data(self) -> dict[str, object]:
        context = super().get_context_data()
        context["lines"] = ["Pane line"]
        return context


class StubMainPanel(Panel):
    """A main area taller than the rail, so a sticky rail and pane have room to stay in view."""

    title = "Main"
    template_name = "panel_framework/test_stub_area.html"

    def get_context_data(self) -> dict[str, object]:
        context = super().get_context_data()
        context["lines"] = [f"Main line {number}" for number in range(1, 121)]
        return context


@functools.cache
def _stub_live_form_class() -> type[forms.ModelForm]:
    """Built on first use, so importing this module does not import the stub models."""

    class _StubLiveForm(forms.ModelForm):
        class Meta:
            model = _stub_model()
            fields = ["name", "kind", "sat_score"]

    return _StubLiveForm


class StubLiveEditAction(EditAction):
    """Saves a stub's name, kind and score inline, telling the preview to refresh."""

    template_name = INLINE_FORM_TEMPLATE
    renders_in_footer = False
    autofocus_first_field = False
    inline_form_id = "stub-live-form"

    def has_permission(self, ctx: PanelContext) -> bool:
        return True


class StubLiveFormPanel(FormPanel):
    """A live form, as tall as a main area so a sticky rail and pane have room to stay in view."""

    title = "Live form"
    live = True
    template_name = "panel_framework/test_stub_live_form_panel.html"

    def get_context_data(self) -> dict[str, object]:
        context = super().get_context_data()
        context["lines"] = [f"Main line {number}" for number in range(1, 121)]
        return context

    def get_actions(self) -> list[PanelAction]:
        instance = cast(Model, self.instance)
        return [
            StubLiveEditAction(
                form_class=_stub_live_form_class(),
                form_title=f"Edit {instance}",
                instance=instance,
                success_events=("stubLiveSaved",),
            )
        ]


class StubPreviewPanel(Panel):
    """Shows the saved stub, and refetches itself when a live save fires its event."""

    title = "Preview"
    template_name = "panel_framework/test_stub_preview_panel.html"
    refresh_events = ("stubLiveSaved",)

    def get_context_data(self) -> dict[str, object]:
        context = super().get_context_data()
        instance = cast(Model, self.instance)
        instance.refresh_from_db()
        context["stub"] = instance
        return context


@functools.cache
def _stub_widgets_form_class() -> type[forms.ModelForm]:
    """Built on first use, so importing this module does not import the stub models."""

    swatches = (
        Swatch("ink", "Ink", "#1f2937"),
        Swatch("plum", "Plum", "#7e3f8f"),
        Swatch("white", "White", "#ffffff"),
    )

    class _Pictured:
        def get_tile(self, obj: Model) -> Tile:
            return Tile("", meta=obj.get_kind_display())

    class _Background(_Pictured, TileChoiceField):
        pass

    class _Gallery(_Pictured, TileMultipleChoiceField):
        pass

    rows = apps.get_model("panel_framework", "StubModel").objects.order_by("pk")

    class _StubWidgetsForm(forms.ModelForm):
        background = _Background(rows, required=False)
        gallery = _Gallery(rows, required=False)
        background_colour = SwatchField(swatches, allow_custom=True, required=False)
        text_colour = SwatchField(swatches)
        text_size = forms.IntegerField(
            min_value=24, max_value=96, step_size=4, widget=SliderInput(unit="px")
        )

        class Meta:
            model = apps.get_model("panel_framework", "StubBanner")
            fields = [
                "label",
                "position",
                "badge_position",
                "background_colour",
                "text_colour",
                "alignment",
                "text_size",
                "title",
                "body",
                "background",
                "gallery",
            ]
            widgets = {
                "position": PositionPicker,
                "badge_position": PositionPicker,
                "alignment": SegmentedControl,
                "title": CountedTextInput(limit=60),
                "body": CountedTextarea(limit=200),
            }

    return _StubWidgetsForm


class StubWidgetsEditAction(EditAction):
    """Saves a banner inline, from the page of a stub."""

    template_name = INLINE_FORM_TEMPLATE
    renders_in_footer = False
    autofocus_first_field = False
    inline_form_id = "stub-widgets-form"

    def has_permission(self, ctx: PanelContext) -> bool:
        return True

    def get_form_kwargs(self, ctx: PanelContext) -> dict[str, object]:
        # The page's instance is a stub, not the banner this form edits.
        return {**super().get_form_kwargs(ctx), "instance": self._instance}


class StubWidgetsPanel(FormPanel):
    """A live form holding a text field and groups, over the first banner."""

    title = "Widgets"
    live = True

    def get_actions(self) -> list[PanelAction]:
        banners = apps.get_model("panel_framework", "StubBanner").objects
        return [
            StubWidgetsEditAction(
                form_class=_stub_widgets_form_class(),
                form_title="Edit banner",
                instance=banners.order_by("pk").first() or banners.model(),
            )
        ]


class _StubGroupFirstForm(forms.Form):
    """A form whose first field is a group."""

    choice = forms.ChoiceField(
        choices=[("a", "Kind A"), ("b", "Kind B")], widget=forms.RadioSelect
    )
    note = forms.CharField(required=False)
    use_required_attribute = False


class StubGroupAction(FormPanelAction):
    """A dialog form whose first field is a group."""

    label = "Choose"
    action_name = "choose"
    template_name = "panel_framework/test_group_dialog.html"
    form_class = _StubGroupFirstForm
    form_title = "Choose a kind"

    def has_permission(self, ctx: PanelContext) -> bool:
        return True

    def form_valid(self, ctx: PanelContext, form: forms.BaseForm) -> HttpResponse:
        return changed_response({})


class StubInlineGroupAction(StubGroupAction):
    """The same form posted inline from a panel, not saving as it is edited."""

    action_name = "choose_inline"
    template_name = INLINE_FORM_TEMPLATE
    renders_in_footer = False
    autofocus_first_field = False
    inline_form_id = "stub-group-form"

    def get_form_kwargs(self, ctx: PanelContext) -> dict[str, object]:
        # The dialog form shares the page, so their ids must differ.
        return {**super().get_form_kwargs(ctx), "auto_id": "inline_%s"}

    def form_valid(self, ctx: PanelContext, form: forms.BaseForm) -> HttpResponse:
        return HttpResponse(status=204)


class StubGroupFormPanel(FormPanel):
    """The group-first form, inline and in a dialog."""

    title = "Group first"

    def get_actions(self) -> list[PanelAction]:
        return [StubGroupAction(), StubInlineGroupAction()]


class StubForbiddenPanePanel(StubPanePanel):
    def has_permission(self, request: HttpRequest) -> bool:
        return False


class StubHiddenMainPanel(StubMainPanel):
    def has_permission(self, request: HttpRequest) -> bool:
        return False


class StubEditorLayout(EditorLayout):
    title = "Editor"
    # Declared out of DOM order: the layout orders the areas itself.
    children = {
        "pane": StubPreviewPanel,
        "main": StubLiveFormPanel,
        "rail": StubRailPanel,
    }


class StubEditorTwoLayout(EditorLayout):
    title = "Editor two"
    children = {"main": StubLiveFormPanel, "pane": StubPreviewPanel}


class StubEditorNoPaneLayout(EditorLayout):
    title = "Editor no pane"
    children = {
        "rail": StubRailPanel,
        "main": StubMainPanel,
        "pane": StubForbiddenPanePanel,
    }


class StubEditorNoMainLayout(EditorLayout):
    title = "Editor no main"
    children = {
        "rail": StubRailPanel,
        "main": StubHiddenMainPanel,
        "pane": StubPanePanel,
    }


class StubEditorMainOnlyLayout(EditorLayout):
    title = "Editor main only"
    children = {"main": StubMainPanel}


class StubHostLinkPanel(Panel):
    """A leaf holding a link a host wrote itself, with htmx attributes only."""

    title = "Host link"
    template_name = "panel_framework/test_host_link.html"


class StubTabSet(TabSet):
    title = "Stub sections"
    children = {
        "default": StubDataTablePanel,
        "details": StubDetailsPanel,
        "hidden": StubHiddenPanel,
        "pair": StubPairStack,
        "children": StubChildTablePanel,
        "cards": StubCardTablePanel,
        "sortonly": StubSortOnlyTablePanel,
        "detail": StubDetailTablePanel,
        "childrows": StubChildRowsTablePanel,
        "compact": StubCompactTablePanel,
        "narrowgroups": StubNarrowGroupsTablePanel,
        "onopen": StubOnOpenTablePanel,
        "onopenquery": StubOnOpenQueryTablePanel,
        "leadingonopen": StubLeadingColumnOnOpenTablePanel,
        "refusedonopen": StubRefusedOnOpenTablePanel,
        "manygroups": StubManyGroupsTablePanel,
        "narrowselect": StubNarrowSelectTablePanel,
        "people": StubPersonTablePanel,
        "upload": StubUploadPanel,
        "pick": StubPickPanel,
        "count": StubCountPanel,
        "bulk_picker": StubBulkPickerTablePanel,
        "entries": StubEditableListPanel,
        "entries_capped": StubCappedEditableListPanel,
        "entries_add_another": StubAddAnotherEditableListPanel,
        "entries_table": StubTableEditableListPanel,
        "entries_no_edit": StubNoEditEditableListPanel,
        "entries_reorder": StubReorderEditableListPanel,
        "editor": StubEditorLayout,
        "editor_two": StubEditorTwoLayout,
        "editor_no_pane": StubEditorNoPaneLayout,
        "editor_no_main": StubEditorNoMainLayout,
        "editor_main_only": StubEditorMainOnlyLayout,
        "widgets": StubWidgetsPanel,
        "group_first": StubGroupFormPanel,
        "tiles": StubTileTablePanel,
    }


class StubInstanceView(InstanceView):
    panel = StubTabSet
    header_refresh_events = ("itemChanged",)

    def get_subtitle(self) -> str:
        self.instance.refresh_from_db()
        return f"Subtitle of {self.instance}"


@functools.cache
def _stub_name_form_class() -> type[forms.ModelForm]:
    """Built on first use, so importing this module does not import the stub models."""

    class _StubNameForm(forms.ModelForm):
        class Meta:
            model = _stub_model()
            fields = ["name"]

    return _StubNameForm


class StubRetitleAction(EditAction):
    """Renames a stub from beside its page's title."""

    action_name = "retitle"
    accessible_name = "Edit stub name"
    success_message = "Stub renamed"

    def has_permission(self, ctx: PanelContext) -> bool:
        return True


class StubTitleActionInstanceView(StubInstanceView):
    """A stub page whose name is edited from beside the title, which has a badge."""

    def get_status_badge(self) -> StatusBadge | None:
        return StatusBadge(label="Draft", tone="warning")

    def get_actions(self) -> list[PanelAction]:
        return [
            StubRetitleAction(
                form_class=_stub_name_form_class(),
                form_title="Edit stub",
                instance=self.instance,
                success_events=("itemChanged",),
            )
        ]

    def get_title_actions(self) -> list[PanelAction]:
        return self.get_actions()

    def get_header_actions(self) -> list[PanelAction]:
        return []


class StubQuickView(QuickView):
    template_name = "panel_framework/test_stub_quick_view.html"
    refresh_events = ("itemChanged",)


class StubListConfig(RecordingCapabilityConfig, ListViewConfig):
    url_name = "stubs"
    menu_label = "Stubs"
    list_view = StubDataTable
    table_key = "stubs"
    instance_view = StubInstanceView
    refresh_events = ("itemChanged",)
    quick_view = StubQuickView

    @classmethod
    def get_actions(cls, request: HttpRequest) -> list[PanelAction]:
        return [StubCreateAction()]

    @classmethod
    def get_bulk_actions(cls, request: HttpRequest) -> list[BulkAction]:
        return [
            StubBulkAction(),
            StubArchiveBulkAction(),
            StubExportBulkAction(),
            StubRecordedBulkAction(),
            StubDiscardBulkAction(),
        ]

    @classmethod
    def get_instance_view(cls, request: HttpRequest, pk: str) -> InstanceView:
        instance: Model = get_object_or_404(_stub_model(), pk=pk)
        assert cls.instance_view is not None
        return cls.instance_view(instance)


class StubBaseConfig(RecordingCapabilityConfig, BaseViewConfig):
    """A base view holding an instance-free table panel."""

    url_name = "stub-base"
    menu_label = "Stub base"
    panel = StubDataTablePanel


class StubMenulessConfig(RecordingCapabilityConfig, ListViewConfig):
    """A section with no list and no menu entry, reached only through its
    instance paths."""

    url_name = "menuless"
    menu_label = "Menuless"
    in_menu = False
    list_view = None
    instance_view = StubInstanceView
    quick_view = StubQuickView

    @classmethod
    def get_instance_view(cls, request: HttpRequest, pk: str) -> InstanceView:
        instance: Model = get_object_or_404(_stub_model(), pk=pk)
        assert cls.instance_view is not None
        return cls.instance_view(instance)


class StubTitleActionConfig(StubMenulessConfig):
    """Instance pages with an action beside the title, reached by URL only."""

    url_name = "title-stubs"
    menu_label = "Title stubs"
    instance_view = StubTitleActionInstanceView


class StubRenameConfig(RecordingCapabilityConfig, ListViewConfig):
    """The stub list with a rename dialog on every row, reached by URL only."""

    url_name = "rename-stubs"
    menu_label = "Rename stubs"
    in_menu = False
    list_view = StubRenameDataTable
    table_key = "rename_stubs"
    instance_view = None

    @classmethod
    def get_actions(cls, request: HttpRequest) -> list[PanelAction]:
        return [StubRenameAction()]


class _StubNotesForm(forms.Form):
    note = forms.CharField(required=False)


class StubNotesAction(FormPanelAction):
    """A row action whose dialog saves with no change to the row itself."""

    label = "Notes"
    action_name = "notes"
    row_param = "item"
    form_class = _StubNotesForm
    form_title = "Notes"
    renders_in_footer = False
    success_events = ("itemChanged",)

    def has_permission(self, ctx: PanelContext) -> bool:
        return True

    def get_row_queryset(self, ctx: PanelContext) -> QuerySet:
        return _stub_model().objects.all()

    def form_valid(self, ctx: PanelContext, form: forms.BaseForm) -> HttpResponse:
        return changed_response(self.get_success_events(self.get_row_object(ctx)))


class StubNotesDataTable(StubDataTable):
    """The stub table with a Notes button on each row."""

    @staticmethod
    def get_columns() -> list[Column]:
        return [
            *StubDataTable.get_columns(),
            Column(
                header="Actions",
                template_name="panel_framework/test_notes_cell.html",
                card="secondary",
            ),
        ]


class StubNotesConfig(RecordingCapabilityConfig, ListViewConfig):
    """The stub list whose rows open a dialog and refresh when it saves."""

    url_name = "notes-stubs"
    refresh_events = ("itemChanged",)
    menu_label = "Notes stubs"
    in_menu = False
    list_view = StubNotesDataTable
    table_key = "notes_stubs"
    instance_view = None

    @classmethod
    def get_actions(cls, request: HttpRequest) -> list[PanelAction]:
        return [StubNotesAction()]


class StubHostLinkConfig(RecordingCapabilityConfig, BaseViewConfig):
    """A page with a host-written link, reached by URL only."""

    url_name = "host-link"
    menu_label = "Host link"
    in_menu = False
    panel = StubHostLinkPanel


class StubRefusedPostAction(PostOnClickAction):
    """A row action that posts on click and is always refused."""

    label = "Stop"
    action_name = "stop"
    row_param = "item"

    def has_permission(self, ctx: PanelContext) -> bool:
        return True

    def get_row_queryset(self, ctx: PanelContext) -> QuerySet:
        return _stub_model().objects.all()

    def handle_submit(self, ctx: PanelContext) -> HttpResponse:
        return refusal_response(ctx, title="Can't stop", message="It is running.")


class StubAnnounceAction(PostOnClickAction):
    """Posts on click and says that it did."""

    label = "Announce"
    action_name = "announce"
    success_message = "Announced"
    success_events = ("announced",)
    renders_in_footer = True

    def has_permission(self, ctx: PanelContext) -> bool:
        return True

    def perform(self, ctx: PanelContext) -> Model | None:
        return None


class StubSilentAction(StubAnnounceAction):
    """Posts on click with no message of its own."""

    action_name = "silent"
    label = "Stay quiet"
    success_message = ""


class StubEveryLevelAction(StubSilentAction):
    """Queues one message at each level."""

    action_name = "every_level"
    label = "Say everything"

    def perform(self, ctx: PanelContext) -> Model | None:
        for level, text in (
            (messages.INFO, "For information"),
            (messages.SUCCESS, "It worked"),
            (messages.WARNING, "Take care"),
            (messages.ERROR, "It broke"),
        ):
            messages.add_message(ctx.request, level, text)
        return None


def _header_response(name: str, value: str) -> HttpResponse:
    response = HttpResponse(status=204)
    response[name] = value
    return response


def _unrendered(request: HttpRequest, source: str) -> TemplateResponse:
    return TemplateResponse(request, engines["django"].from_string(source))


_ANSWERS: dict[str, Callable[[HttpRequest], HttpResponse | StreamingHttpResponse]] = {
    "html": lambda request: HttpResponse("<p>Done</p>"),
    "no_content": lambda request: _header_response("HX-Trigger", "done"),
    "location": lambda request: navigation_response("/elsewhere"),
    "redirect": lambda request: _header_response("HX-Redirect", "/elsewhere"),
    "refresh": lambda request: _header_response("HX-Refresh", "true"),
    "stream": lambda request: StreamingHttpResponse(["<p>Done</p>"]),
    "json": lambda request: JsonResponse({}),
    "refused": lambda request: HttpResponse(status=422),
    "unrendered": lambda request: _unrendered(request, "<p>Done</p>"),
    "lists_messages": lambda request: _unrendered(
        request,
        "<ul>{% for message in messages %}<li>{{ message }}</li>{% endfor %}</ul>",
    ),
}


class StubAnswerAction(StubSilentAction):
    """Queues a message, then gives the kind of response the POST names."""

    action_name = "answer"
    label = "Answer"

    def handle_submit(self, ctx: PanelContext) -> HttpResponse:
        messages.success(ctx.request, "Answered")
        return cast(HttpResponse, _ANSWERS[ctx.request.POST["answer"]](ctx.request))


class StubNoisyReorderAction(ReorderRowAction):
    """Accepts every move and queues a message about it."""

    action_name = "move"
    row_param = "item"

    def has_permission(self, ctx: PanelContext) -> bool:
        return True

    def get_row_queryset(self, ctx: PanelContext) -> QuerySet:
        return _stub_model().objects.all()

    def perform(
        self, ctx: PanelContext, row: Model, anchor: Model, position: str
    ) -> Model | None:
        messages.success(ctx.request, "Moved")
        return None


class StubToastPanel(Panel):
    """A panel whose actions queue messages."""

    title = "Toasts"

    def get_actions(self) -> list[PanelAction]:
        return [
            StubAnnounceAction(),
            StubSilentAction(),
            StubEveryLevelAction(),
            StubAnswerAction(),
            StubNoisyReorderAction(),
        ]


class StubToastConfig(RecordingCapabilityConfig, BaseViewConfig):
    url_name = "toast-stubs"
    menu_label = "Toast stubs"
    panel = StubToastPanel


class StubNoisyLiveAction(FormPanelAction):
    """A live form's save that queues a message."""

    action_name = "live_save"
    renders_in_footer = False
    template_name = INLINE_FORM_TEMPLATE
    inline_form_id = "stub-noisy-live-form"
    form_class = forms.Form

    def has_permission(self, ctx: PanelContext) -> bool:
        return True

    def form_valid(self, ctx: PanelContext, form: forms.BaseForm) -> HttpResponse:
        messages.success(ctx.request, "Saved")
        return HttpResponse(status=204)


class StubNoisyLivePanel(FormPanel):
    title = "Noisy live form"
    live = True

    def get_actions(self) -> list[PanelAction]:
        return [StubNoisyLiveAction()]


class StubNoisyLiveConfig(RecordingCapabilityConfig, BaseViewConfig):
    url_name = "toast-live-stubs"
    menu_label = "Toast live stubs"
    panel = StubNoisyLivePanel


TOAST_CONFIG = [NavGroup("Toasts", [StubToastConfig, StubNoisyLiveConfig])]


class StubDetailListDataTable(StubDataTable):
    """The stub table with a row detail and a Stop button on each row."""

    row_detail_template_name = "panel_framework/test_row_detail.html"

    @staticmethod
    def get_columns() -> list[Column]:
        return [
            *StubDataTable.get_columns(),
            Column(
                header="Actions",
                template_name="panel_framework/test_stop_cell.html",
                card="secondary",
            ),
        ]


class StubDetailListConfig(RecordingCapabilityConfig, ListViewConfig):
    """A list that refetches its table on an event, reached by URL only."""

    url_name = "detail-list-stubs"
    refresh_events = ("itemChanged",)
    menu_label = "Detail list stubs"
    in_menu = False
    list_view = StubDetailListDataTable
    table_key = "detail_list_stubs"
    instance_view = None

    @classmethod
    def get_actions(cls, request: HttpRequest) -> list[PanelAction]:
        return [StubRefusedPostAction()]


STUB_CONFIG = [
    NavGroup(
        "Stubs",
        [
            StubListConfig,
            StubBaseConfig,
            StubRenameConfig,
            StubDetailListConfig,
            StubNotesConfig,
            StubTitleActionConfig,
            StubHostLinkConfig,
        ],
    )
]


class StubTabbedDataTable(StubDataTable):
    """The stub rows with plain text cells, for the tabs of a tabbed section."""

    @staticmethod
    def get_columns() -> list[Column]:
        return [
            Column(
                header="Name",
                template_name="cotton/data-table-cells/text.html",
                attr="name",
                sortable=True,
                card="primary",
            ),
            Column(
                header="Kind",
                template_name="cotton/data-table-cells/text.html",
                attr="get_kind_display",
                card="secondary",
            ),
        ]


class StubTabbedActiveDataTable(StubTabbedDataTable):
    """The second tab's table: only the active rows."""

    @staticmethod
    def get_queryset(request: HttpRequest) -> QuerySet:
        return cast(
            QuerySet, _stub_model().objects.filter(is_active=True).order_by("name")
        )


class StubTabNoteAction(PanelAction):
    """A header action built with the tab it serves, so one class serves two tabs."""

    action_name = "note"
    trigger_template_name = "panel_framework/test_action_url.html"

    def __init__(self, tab_name: str) -> None:
        self.tab_name = tab_name
        self.label = f"Note on {tab_name}"

    def handle_submit(self, ctx: PanelContext) -> HttpResponse:
        return HttpResponse(f"note for {self.tab_name}")


class StubTabRowAction(PanelAction):
    """A row-scoped action: its URL reaches each row's trigger through
    `row_action_urls`."""

    label = "Row action"
    action_name = "row_note"
    renders_in_footer = False

    def __init__(self, tab_name: str) -> None:
        self.tab_name = tab_name

    def handle_submit(self, ctx: PanelContext) -> HttpResponse:
        return HttpResponse(f"row note for {self.tab_name}")


class StubTabbedConfig(RecordingCapabilityConfig, ListViewConfig):
    """A list section with two tabs, each with its own table, key and actions."""

    url_name = "tabbed"
    menu_label = "Tabbed"
    model = None

    @classmethod
    def get_tabs(cls, request: HttpRequest) -> list[ListTab]:
        return [
            ListTab(
                name="all",
                label="All items",
                list_view=StubTabbedDataTable,
                table_key="all_items",
                actions=lambda request: [
                    StubTabNoteAction("all"),
                    StubTabRowAction("all"),
                ],
                refresh_events=("allChanged",),
            ),
            ListTab(
                name="active",
                label="Active items",
                list_view=StubTabbedActiveDataTable,
                table_key="active_items",
                actions=lambda request: [StubTabRowAction("active")],
                refresh_events=("activeChanged",),
            ),
        ]


class StubHelpTabsConfig(RecordingCapabilityConfig, ListViewConfig):
    """A list section with a subtitle and help: one tab keeps the section's
    subtitle and offers the help, one words its own, and one shows none."""

    url_name = "helped"
    menu_label = "Helped"
    in_menu = False

    @classmethod
    def get_subtitle(cls, request: HttpRequest) -> str:
        return "The section's line."

    @classmethod
    def get_tabs(cls, request: HttpRequest) -> list[ListTab]:
        return [
            ListTab(
                name="kept",
                label="Kept",
                list_view=StubTabbedDataTable,
                table_key="kept_items",
                actions=lambda request: [stub_help_action(), StubAddAction()],
            ),
            ListTab(
                name="own",
                label="Own",
                list_view=StubTabbedActiveDataTable,
                table_key="own_line_items",
                subtitle="The tab's line.",
            ),
            ListTab(
                name="bare",
                label="Bare",
                list_view=StubSequenceDataTable,
                table_key="bare_items",
                row_sequence=lambda request: [],
                subtitle="",
            ),
        ]


class StubRowSourceTabsConfig(RecordingCapabilityConfig, ListViewConfig):
    """A list section whose tabs differ in where their rows come from and in
    their bulk actions: the section's, the tab's own, or a computed tab with
    none."""

    url_name = "row-sources"
    menu_label = "Row sources"
    in_menu = False

    @classmethod
    def get_bulk_actions(cls, request: HttpRequest) -> list[BulkAction]:
        return [StubBulkAction()]

    @classmethod
    def get_tabs(cls, request: HttpRequest) -> list[ListTab]:
        return [
            ListTab(
                name="shared",
                label="Shared",
                list_view=StubTabbedDataTable,
                table_key="shared_items",
                refresh_events=("sharedChanged",),
            ),
            ListTab(
                name="own",
                label="Own",
                list_view=StubTabbedActiveDataTable,
                table_key="own_items",
                bulk_actions=lambda request: [StubExtendBulkAction()],
            ),
            ListTab(
                name="computed",
                label="Computed",
                list_view=StubSequenceDataTable,
                table_key="computed_items",
                row_sequence=lambda request: STUB_SEQUENCE_ROWS,
                bulk_actions=lambda request: [],
            ),
        ]


class StubSearchedSequenceTabConfig(RecordingCapabilityConfig, ListViewConfig):
    """A tab of computed rows over a table with search fields, which a sequence
    of rows cannot serve."""

    url_name = "searched-sequence"
    menu_label = "Searched sequence"
    in_menu = False

    @classmethod
    def get_tabs(cls, request: HttpRequest) -> list[ListTab]:
        return [
            ListTab(
                name="computed",
                label="Computed",
                list_view=StubTabbedDataTable,
                table_key="searched_items",
                row_sequence=lambda request: STUB_SEQUENCE_ROWS,
            ),
        ]


TABBED_CONFIG = [
    NavGroup(
        "Tabbed",
        [
            StubTabbedConfig,
            StubHelpTabsConfig,
            StubRowSourceTabsConfig,
            StubSearchedSequenceTabConfig,
        ],
    )
]

MENULESS_CONFIG = [NavGroup("Menuless", [StubMenulessConfig, StubListConfig])]


class StubMenuParentConfig(ListViewConfig):
    """A section in the menu that other sections name as their menu parent."""

    url_name = "menu-parent"
    menu_label = "Menu parent"


class StubMenuChildConfig(ListViewConfig):
    """A section outside the menu that names a parent."""

    url_name = "menu-child"
    menu_label = "Menu child"
    in_menu = False
    menu_parent = "menu-parent"


class StubMenuOrphanConfig(ListViewConfig):
    """A section outside the menu that names no parent."""

    url_name = "menu-orphan"
    menu_label = "Menu orphan"
    in_menu = False


class StubUnknownMenuParentConfig(StubMenuChildConfig):
    """A section naming a parent that no config holds."""

    url_name = "unknown-menu-parent"
    menu_parent = "nowhere"


MENU_PARENT_CONFIG = [
    NavGroup(
        "Parents", [StubMenuParentConfig, StubMenuChildConfig, StubMenuOrphanConfig]
    )
]


class StubScopedDataTable(StubDataTable):
    """The stub list with row links that stay inside the scoped interface."""

    @staticmethod
    def get_columns() -> list[Column]:
        return [
            Column(
                header="Name",
                template_name="cotton/data-table-cells/link.html",
                text_attr="name",
                url_name="panel_framework_test:scoped_framework",
                url_path_template="scoped-stubs/{pk}",
                sortable=True,
                card="primary",
            ),
        ]


#: The workspace slug whose visitors the gated section hides itself from.
GATED_HIDDEN_IN = "beta"


def _request_workspace(request: HttpRequest) -> Workspace:
    return cast("Workspace", vars(request)["workspace"])


@functools.cache
def scoped_stub_config() -> list[NavGroup]:
    """The sections of the scoped interface: a list whose rows belong to the
    workspace their name starts with, a section a workspace can hide, and one
    section outside the menu under each of them.

    Built on first use because the list's ``model`` is the lazily fetched stub
    model."""

    class StubScopedListConfig(RecordingCapabilityConfig, ListViewConfig):
        url_name = "scoped-stubs"
        menu_label = "Scoped stubs"
        model = _stub_model()
        list_view = StubScopedDataTable
        table_key = "scoped_stubs"
        instance_view = StubInstanceView

        @classmethod
        def authorise_instance(cls, request: HttpRequest, instance: Model) -> None:
            if not str(instance).startswith(f"{_request_workspace(request).slug}-"):
                raise ScopeDenied

    class StubGatedConfig(StubBaseConfig):
        url_name = "gated"
        menu_label = "Gated"

        @classmethod
        def is_visible(cls, request: HttpRequest) -> bool:
            return _request_workspace(request).slug != GATED_HIDDEN_IN

    class StubScopedChildConfig(StubMenulessConfig):
        url_name = "scoped-children"
        menu_label = "Scoped children"
        menu_parent = "scoped-stubs"
        model = _stub_model()

    class StubGatedChildConfig(StubScopedChildConfig):
        url_name = "gated-children"
        menu_label = "Gated children"
        menu_parent = "gated"

    return [
        NavGroup(
            "Scoped",
            [
                StubScopedListConfig,
                StubGatedConfig,
                StubScopedChildConfig,
                StubGatedChildConfig,
            ],
        )
    ]


class ScopeCreationGate:
    """What the stub scope's `may_create` answers, and who a created workspace
    is made reachable to. A test sets both, then restores them."""

    allowed: ClassVar[bool] = False
    creator: ClassVar[AbstractBaseUser | None] = None


def may_create_workspace(user: AbstractBaseUser) -> bool:
    return ScopeCreationGate.allowed


@functools.cache
def workspace_create_form() -> type[forms.ModelForm]:
    """A create form whose workspace the gate's creator can reach.

    Built on first use because the form's model is the lazily fetched stub
    model."""
    workspace_model = apps.get_model("panel_framework", "Workspace")
    member_model = apps.get_model("panel_framework", "WorkspaceMember")

    class WorkspaceCreateForm(forms.ModelForm):
        class Meta:
            model = workspace_model
            fields = ["name"]

        def save(self, commit: bool = True) -> Model:
            self.instance.slug = slugify(self.cleaned_data["name"])
            workspace = super().save(commit=commit)
            if commit and ScopeCreationGate.creator is not None:
                member_model.objects.create(
                    workspace=workspace, user=ScopeCreationGate.creator
                )
            return workspace

    return WorkspaceCreateForm


class CreateFormCalls:
    """The `creator` keyword each `creator_workspace_create_form` was built with."""

    creators: ClassVar[list[AbstractBaseUser]] = []


@functools.cache
def creator_workspace_create_form() -> type[forms.ModelForm]:
    """A create form that learns its creator from `create_form_kwargs` and makes
    the workspace reachable to them."""
    workspace_model = apps.get_model("panel_framework", "Workspace")
    member_model = apps.get_model("panel_framework", "WorkspaceMember")

    class CreatorWorkspaceCreateForm(forms.ModelForm):
        class Meta:
            model = workspace_model
            fields = ["name"]

        def __init__(
            self, *args: object, creator: AbstractBaseUser, **kwargs: object
        ) -> None:
            super().__init__(*args, **kwargs)
            self.creator = creator
            CreateFormCalls.creators.append(creator)

        def save(self, commit: bool = True) -> Model:
            self.instance.slug = slugify(self.cleaned_data["name"])
            workspace = super().save(commit=commit)
            member_model.objects.create(workspace=workspace, user=self.creator)
            return workspace

    return CreatorWorkspaceCreateForm


@functools.cache
def unreachable_workspace_create_form() -> type[forms.ModelForm]:
    """A create form that saves a workspace nobody can reach."""
    workspace_model = apps.get_model("panel_framework", "Workspace")

    class UnreachableWorkspaceCreateForm(forms.ModelForm):
        class Meta:
            model = workspace_model
            fields = ["name"]

        def save(self, commit: bool = True) -> Model:
            self.instance.slug = slugify(self.cleaned_data["name"])
            return super().save(commit=commit)

    return UnreachableWorkspaceCreateForm


def _sortable_model() -> type[Model]:
    from tests.stub_models import StubSortable

    return StubSortable


def _sortables() -> QuerySet:
    return (
        _sortable_model().objects.filter(is_archived=False).order_by("position", "pk")
    )


class StubReorderAction(ReorderRowAction):
    """Renumbers the stored positions. A pinned row refuses to move."""

    action_name = "reorder_sortable"
    row_param = "sortable"
    capability = "panel_framework.change_stubsortable"
    success_events = ("sortableChanged",)

    def permission_object(self, ctx: PanelContext) -> Model | None:
        # The list has no scope of its own; the config's canned answer decides.
        return _sortable_model()()

    def get_row_queryset(self, ctx: PanelContext) -> QuerySet:
        return _sortables()

    def perform(
        self, ctx: PanelContext, row: Model, anchor: Model, position: str
    ) -> Model | None:
        if row.is_pinned:
            raise ValidationError("A pinned row can't be moved.")
        rows = [other for other in _sortables() if other.pk != row.pk]
        index = rows.index(anchor)
        rows.insert(index if position == "before" else index + 1, row)
        for number, each in enumerate(rows, start=1):
            each.position = number
        _sortable_model().objects.bulk_update(rows, ["position"])
        return row


class StubSortableDataTable(DataTable):
    search_fields = ["name"]
    reorder_action = "reorder_sortable"

    @staticmethod
    def get_queryset(request: HttpRequest) -> QuerySet:
        return _sortables()

    @staticmethod
    def get_columns() -> list[Column]:
        return [
            Column(
                header="Name",
                template_name="cotton/data-table-cells/text.html",
                attr="name",
                card="primary",
            )
        ]

    @staticmethod
    def is_row_reorderable(row: object) -> bool:
        return not row.is_pinned


class StubSortableTablePanel(DataTablePanel):
    title = "Sortables"
    data_table = StubSortableDataTable
    table_key = "sortables"
    refresh_events = ("sortableChanged",)

    def get_actions(self) -> list[PanelAction]:
        return [StubReorderAction()]


class StubReorderConfig(RecordingCapabilityConfig, ListViewConfig):
    url_name = "sortables"
    menu_label = "Sortables"
    list_view = StubSortableDataTable
    table_key = "sortables"
    refresh_events = ("sortableChanged",)
    instance_view = None

    @classmethod
    def get_actions(cls, request: HttpRequest) -> list[PanelAction]:
        return [StubReorderAction()]


class StubDetailSortableDataTable(StubSortableDataTable):
    """The reorderable table with a row detail on every row."""

    row_detail_template_name = "panel_framework/test_row_detail.html"


class StubDetailReorderConfig(StubReorderConfig):
    url_name = "detail-sortables"
    menu_label = "Detail sortables"
    list_view = StubDetailSortableDataTable
    table_key = "detailsortables"


class StubButtonSortableDataTable(StubSortableDataTable):
    """The reorderable table with a text button on every row."""

    @staticmethod
    def get_columns() -> list[Column]:
        return [
            *StubSortableDataTable.get_columns(),
            Column(
                header="", template_name="panel_framework/test_sortable_button.html"
            ),
        ]


class StubButtonReorderConfig(StubReorderConfig):
    url_name = "button-sortables"
    menu_label = "Button sortables"
    list_view = StubButtonSortableDataTable
    table_key = "buttonsortables"


class StubBulkReorderConfig(StubReorderConfig):
    url_name = "bulk-sortables"
    menu_label = "Bulk sortables"
    table_key = "bulksortables"

    @classmethod
    def get_bulk_actions(cls, request: HttpRequest) -> list[BulkAction]:
        return [StubBulkAction()]


class StubPollReorderConfig(StubReorderConfig):
    url_name = "poll-sortables"
    menu_label = "Poll sortables"
    table_key = "pollsortables"
    poll_seconds = 1


REORDER_CONFIG = [
    NavGroup(
        "Reorder",
        [
            StubReorderConfig,
            StubDetailReorderConfig,
            StubButtonReorderConfig,
            StubBulkReorderConfig,
            StubPollReorderConfig,
        ],
    )
]


class _StubRowAction(PanelAction):
    """An action on one `StubSortable` row."""

    row_param = "row"
    renders_in_footer = False
    success_events = ("sortableChanged",)

    def get_row_queryset(self, ctx: PanelContext) -> QuerySet:
        return _sortables()


class StubRowEditAction(_StubRowAction, ConfirmAction):
    label = "Edit"
    action_name = "edit_row"

    def handle_submit(self, ctx: PanelContext) -> HttpResponse:
        return changed_response(self.get_success_events(self.get_row_object(ctx)))


class StubRowPinAction(_StubRowAction, PostOnClickAction):
    """Refuses a row that is already pinned."""

    label = "Pin"
    action_name = "pin_row"

    def handle_submit(self, ctx: PanelContext) -> HttpResponse:
        row = self.get_row_object(ctx)
        if row.is_pinned:
            return refusal_response(
                ctx, title="Pin", message="This row is already pinned."
            )
        row.is_pinned = True
        row.save(update_fields=["is_pinned"])
        return changed_response(self.get_success_events(row))


class StubRowHistoryAction(StubRowEditAction):
    label = "History"
    action_name = "history_row"
    show = "menu"


class StubRowSendToEndAction(_StubRowAction, PostOnClickAction):
    label = "Send to end"
    action_name = "send_row_to_end"

    def perform(self, ctx: PanelContext) -> Model | None:
        row = self.get_row_object(ctx)
        row.position = max(each.position for each in _sortables()) + 1
        row.save(update_fields=["position"])
        return row


class StubRowDeleteAction(_StubRowAction, ConfirmAction):
    """Archives the row. It says "always", which a destructive action ignores."""

    label = "Delete"
    action_name = "delete_row"
    destructive = True

    def handle_submit(self, ctx: PanelContext) -> HttpResponse:
        row = self.get_row_object(ctx)
        row.is_archived = True
        row.save(update_fields=["is_archived"])
        return changed_response(self.get_success_events(row))


class StubRowRestrictedAction(_StubRowAction, PostOnClickAction):
    label = "Restricted"
    action_name = "restricted_row"
    show = "menu"
    capability = "panel_framework.delete_stubsortable"

    def permission_object(self, ctx: PanelContext) -> Model | None:
        # The list has no scope of its own; the config's canned answer decides.
        return _sortable_model()()

    def perform(self, ctx: PanelContext) -> Model | None:
        return self.get_row_object(ctx)


class StubRowLockAction(_StubRowAction, ConfirmAction):
    """Locks a row where it is, which leaves nothing more to lock."""

    label = "Lock"
    action_name = "lock_row"
    show = "menu"

    def is_offered_for_row(self, ctx: PanelContext, row: object) -> bool:
        return not row.is_pinned

    def handle_submit(self, ctx: PanelContext) -> HttpResponse:
        row = self.get_row_object(ctx)
        row.is_pinned = True
        row.save(update_fields=["is_pinned"])
        return changed_response(self.get_success_events(row))


class StubRowActionsDataTable(DataTable):
    row_actions = (
        "edit_row",
        "pin_row",
        "history_row",
        "send_row_to_end",
        "delete_row",
        "restricted_row",
    )

    @staticmethod
    def get_queryset(request: HttpRequest) -> QuerySet:
        return _sortables()

    @staticmethod
    def get_columns() -> list[Column]:
        return [
            Column(
                header="Name",
                template_name="cotton/data-table-cells/text.html",
                attr="name",
                card="primary",
            )
        ]


class StubRowActionsTablePanel(DataTablePanel):
    title = "Row actions"
    data_table = StubRowActionsDataTable
    table_key = "rowactions"
    refresh_events = ("sortableChanged",)

    def get_actions(self) -> list[PanelAction]:
        # New objects on each call, in another order than the table names them.
        return [
            StubRowDeleteAction(),
            StubRowRestrictedAction(),
            StubRowSendToEndAction(),
            StubRowHistoryAction(),
            StubRowPinAction(),
            StubRowEditAction(),
        ]


class StubRowActionsConfig(RecordingCapabilityConfig, BaseViewConfig):
    url_name = "rows"
    menu_label = "Row actions"
    panel = StubRowActionsTablePanel


class StubRowUnpinnedPinAction(StubRowPinAction):
    """Offers to pin a row that is not pinned yet."""

    def is_offered_for_row(self, ctx: PanelContext, row: object) -> bool:
        return not row.is_pinned


class StubRowOfferedDataTable(StubRowActionsDataTable):
    row_actions = ("pin_row",)


class StubRowOfferedTablePanel(DataTablePanel):
    title = "Offered row actions"
    table_key = "offered"
    refresh_events = ("sortableChanged",)
    data_table = StubRowOfferedDataTable

    def get_actions(self) -> list[PanelAction]:
        return [StubRowUnpinnedPinAction()]


class StubRowOfferedConfig(RecordingCapabilityConfig, BaseViewConfig):
    url_name = "offered"
    menu_label = "Offered row actions"
    panel = StubRowOfferedTablePanel


class StubRowBulkTablePanel(StubRowActionsTablePanel):
    """Row actions on a table whose rows sit inside the bulk action form."""

    table_key = "rowbulk"

    def get_bulk_actions(self) -> list[BulkAction]:
        return [StubBulkAction()]


class StubRowBulkConfig(RecordingCapabilityConfig, BaseViewConfig):
    url_name = "bulk"
    menu_label = "Row actions with bulk actions"
    panel = StubRowBulkTablePanel


class StubRowLockDataTable(StubRowActionsDataTable):
    row_actions = (*StubRowActionsDataTable.row_actions, "lock_row")


class StubRowLockTablePanel(StubRowActionsTablePanel):
    """Row actions where a save from the menu takes its item off the row."""

    table_key = "rowlock"
    data_table = StubRowLockDataTable

    def get_actions(self) -> list[PanelAction]:
        return [*super().get_actions(), StubRowLockAction()]


class StubRowLockConfig(RecordingCapabilityConfig, BaseViewConfig):
    url_name = "lock"
    menu_label = "Row actions with a lock"
    panel = StubRowLockTablePanel


class _StubHeaderAction(PanelAction):
    """A header action of a `StubSortable` page, or of a list or panel that has
    no row."""

    renders_in_header = True
    success_events = ("sortableChanged",)

    def __init__(self, row: Model | None = None) -> None:
        self.row = row


class StubHeaderAddAction(_StubHeaderAction, ConfirmAction):
    label = "Add"
    action_name = "header_add"
    variant = "primary"


class StubHeaderExportAction(_StubHeaderAction, PostOnClickAction):
    label = "Export"
    action_name = "header_export"
    renders_in_footer = True


class StubHeaderPinAction(_StubHeaderAction, PostOnClickAction):
    """Pins the page's row, from the menu, until it is pinned."""

    label = "Pin"
    action_name = "header_pin"
    renders_in_footer = True
    show = "menu"

    def is_offered(self, ctx: PanelContext) -> bool:
        return self.row is None or not self.row.is_pinned

    def perform(self, ctx: PanelContext) -> Model | None:
        self.row.is_pinned = True
        self.row.save(update_fields=["is_pinned"])
        return self.row


class StubHeaderArchiveAction(_StubHeaderAction, ConfirmAction):
    """It says "always", which a destructive action ignores."""

    label = "Archive"
    action_name = "header_archive"
    destructive = True


class StubHeaderRenumberAction(_StubHeaderAction, ConfirmAction):
    """Moves the row to position 9 from the menu, which leaves nothing more to
    move."""

    label = "Renumber"
    action_name = "header_renumber"
    show = "menu"

    def is_offered(self, ctx: PanelContext) -> bool:
        return self.row is None or self.row.position != 9

    def handle_submit(self, ctx: PanelContext) -> HttpResponse:
        self.row.position = 9
        self.row.save(update_fields=["position"])
        return changed_response(self.get_success_events(self.row))


class StubFooterRemoveAction(_StubHeaderAction, ConfirmAction):
    label = "Remove"
    action_name = "footer_remove"
    renders_in_header = False
    destructive = True


def _header_actions(row: Model | None = None) -> list[PanelAction]:
    return [
        StubHeaderArchiveAction(row),
        StubHeaderAddAction(row),
        StubHeaderPinAction(row),
        StubHeaderExportAction(row),
        StubHeaderRenumberAction(row),
    ]


class StubHeaderDataTable(DataTable):
    @staticmethod
    def get_queryset(request: HttpRequest) -> QuerySet:
        return _sortables()

    @staticmethod
    def get_columns() -> list[Column]:
        return StubRowActionsDataTable.get_columns()


class _StubBodyPanel(Panel):
    title = "Details"


class StubHeaderInstanceView(InstanceView):
    panel = _StubBodyPanel
    header_refresh_events = ("sortableChanged",)

    def get_subtitle(self) -> str:
        self.instance.refresh_from_db()
        pinned = "pinned" if self.instance.is_pinned else "not pinned"
        return f"Position {self.instance.position}, {pinned}"

    def get_actions(self) -> list[PanelAction]:
        return _header_actions(self.instance)


class StubHeaderListConfig(RecordingCapabilityConfig, ListViewConfig):
    """A list page and instance pages whose headers have a More menu."""

    url_name = "headers"
    menu_label = "Headers"
    list_view = StubHeaderDataTable
    table_key = "headers"
    instance_view = StubHeaderInstanceView

    @classmethod
    def get_actions(cls, request: HttpRequest) -> list[PanelAction]:
        return _header_actions()

    @classmethod
    def get_instance_view(cls, request: HttpRequest, pk: str) -> InstanceView:
        instance: Model = get_object_or_404(_sortable_model(), pk=pk)
        return StubHeaderInstanceView(instance)


class StubHeaderPanel(Panel):
    """A panel with header actions and a destructive footer action."""

    title = "Header panel"

    def get_actions(self) -> list[PanelAction]:
        return [*_header_actions(), StubFooterRemoveAction()]


class StubHeaderPanelConfig(RecordingCapabilityConfig, BaseViewConfig):
    url_name = "header-panel"
    menu_label = "Header panel"
    panel = StubHeaderPanel


ROW_ACTIONS_CONFIG = [
    NavGroup(
        "Rows",
        [
            StubRowActionsConfig,
            StubRowOfferedConfig,
            StubRowBulkConfig,
            StubRowLockConfig,
            StubHeaderListConfig,
            StubHeaderPanelConfig,
        ],
    )
]


@dataclass(frozen=True)
class StubStreamRow:
    """One entry of the stub stream."""

    pk: int | str
    at: datetime
    name: str
    side: str
    text: str
    #: A longer version of the text, which starts closed; "" when there is none.
    more: str = ""
    #: The address of an image the entry shows, "" for none.
    image: str = ""
    #: What the entry's disclosure holds; "" when it has none.
    details: str = ""
    #: Whether a narrowed stream offers the link to this entry.
    linked: bool = True
    #: The label of the entry's button, whose id stays when the label changes;
    #: "" when it has none.
    action: str = ""
    action_disabled: bool = False
    #: Whether the entry has a menu.
    menu: bool = False
    #: Whether the entry has an action menu, which also opens without JavaScript.
    action_menu: bool = False


def make_stream_rows(
    count: int, text: str = "Hello", more: str = ""
) -> list[StubStreamRow]:
    """`count` rows a minute apart, "message-0" the oldest, sides alternating."""
    start = datetime(2026, 3, 2, 9, 0, tzinfo=UTC)
    return [
        StubStreamRow(
            pk=number,
            at=start + timedelta(minutes=number),
            name=f"message-{number}",
            side="a" if number % 2 == 0 else "b",
            text=text,
            more=more,
        )
        for number in range(count)
    ]


class StubEntryStream(EntryStream):
    page_size = 3
    noun = "stub messages"
    noun_singular = "stub message"
    empty_message = "No stub messages yet."
    empty_no_results = "No stub messages match."
    searchable = True

    @classmethod
    def get_filters(cls) -> list[TableFilter]:
        return [
            ChoiceFilter(
                "side",
                "Side",
                choices=[("a", "Side A"), ("b", "Side B"), ("c", "Side C")],
                always_shown=True,
            )
        ]

    @staticmethod
    def get_row_label(row: object) -> str:
        entry = cast(StubStreamRow, row)
        return f"{entry.name} at {entry.at:%H:%M}"


class StubStreamPanel(EntryStreamPanel):
    title = "Stream"
    data_table = StubEntryStream
    table_key = "stream"
    header_template_name = "panel_framework/test_table_header.html"
    entry_template_name = "panel_framework/test_stream_entry.html"
    #: In any order; a test replaces the list to change what shows.
    rows: list[StubStreamRow] = make_stream_rows(8)

    def get_row_sequence(self, request: HttpRequest) -> Sequence[object]:
        sides = self.table_query.filters.get("side", [])
        rows = [row for row in self.rows if not sides or row.side in sides]
        search = self.table_query.search.casefold()
        rows = [row for row in rows if search in row.text.casefold()]
        return sorted(rows, key=lambda row: row.at, reverse=True)

    def get_row_position(self, row_key: str) -> int | None:
        names = [row_key_of(row) for row in self.get_row_sequence(self.request)]
        return names.index(row_key) if row_key in names else None

    def get_entry_time(self, row: object) -> datetime:
        return cast(StubStreamRow, row).at

    def get_entry_placement(self, row: object) -> EntryPlacement:
        placements: dict[str, EntryPlacement] = {"b": "end", "c": "centre"}
        return placements.get(cast(StubStreamRow, row).side, "start")

    def get_entry_background(self, row: object) -> EntryBackground:
        backgrounds: dict[str, EntryBackground] = {"b": "own", "c": "private"}
        return backgrounds.get(cast(StubStreamRow, row).side, "neutral")


class StubStreamConfig(RecordingCapabilityConfig, BaseViewConfig):
    url_name = "stub-stream"
    menu_label = "Stub stream"
    panel = StubStreamPanel


STREAM_CONFIG = [NavGroup("Stream", [StubStreamConfig])]


class StubAddAction(FormPanelAction):
    """An action that adds a row to the table it sits with."""

    label = "Add item"
    action_name = "add_item"
    form_class = _StubRenameForm
    form_title = "Add item"
    creates_record = True
    renders_in_header = True


class StubImportAction(StubAddAction):
    label = "Import items"
    action_name = "import_items"


class StubForbiddenAddAction(StubAddAction):
    action_name = "forbidden_add"

    def has_permission(self, ctx: PanelContext) -> bool:
        return False


class StubDisabledAddAction(StubAddAction):
    action_name = "disabled_add"

    def get_disabled_reason(self, ctx: PanelContext) -> str:
        return "Restore this list to add items."


class StubRowAddAction(StubAddAction):
    action_name = "copy_item"
    renders_in_footer = False
    row_param = "item"


class StubAddFirstAction(StubAddAction):
    """Adds a stub and stays on the list: "Add and add another" keeps the
    dialog open, a plain save closes it."""

    action_name = "add_first"
    submit_buttons: list[dict[str, str]] = [
        ADD_ANOTHER_BUTTON,
        {"label": "Add", "variant": "primary"},
    ]

    def form_valid(self, ctx: PanelContext, form: forms.BaseForm) -> HttpResponse:
        stub = _stub_model().objects.create(name=form.cleaned_data["name"])
        events = {"itemChanged": [str(stub.pk)]}
        if self.wants_add_another(ctx):
            return self.add_another_response(ctx, events, f"Added {stub}.")
        return changed_response(events)


class StubAddFirstConfig(RecordingCapabilityConfig, ListViewConfig):
    """A list that refreshes itself around the dialog that adds to it."""

    url_name = "adding-first"
    menu_label = "Adding first"
    list_view = StubTabbedDataTable
    table_key = "adding_first"
    refresh_events = ("itemChanged",)

    @classmethod
    def get_subtitle(cls, request: HttpRequest) -> str:
        return "Items are what this list holds."

    @classmethod
    def get_actions(cls, request: HttpRequest) -> list[PanelAction]:
        return [StubAddFirstAction(), stub_help_action()]


def stub_help_action() -> HelpAction:
    return HelpAction("What you need", "panel_framework/test_help.html")


class StubCreatingTablePanel(DataTablePanel):
    title = "Creating"
    data_table = StubDataTable
    table_key = "creating"
    actions: list[PanelAction] = [StubAddAction()]

    def get_actions(self) -> list[PanelAction]:
        return self.actions


class StubDefaultedDataTable(StubDataTable):
    """A table whose filter default can hide every row."""

    @staticmethod
    def get_filters() -> list[TableFilter]:
        return [
            ChoiceFilter(
                "kind",
                "Kind",
                lookup="kind",
                choices=[("a", "Alpha"), ("b", "Beta")],
                default=("b",),
            )
        ]


class StubDefaultedTablePanel(StubCreatingTablePanel):
    data_table = StubDefaultedDataTable


class StubCreatingStreamPanel(StubStreamPanel):
    rows: list[StubStreamRow] = []

    def get_actions(self) -> list[PanelAction]:
        return [StubAddAction()]


class StubCreatingTableConfig(RecordingCapabilityConfig, BaseViewConfig):
    url_name = "creating-table"
    menu_label = "Creating table"
    panel = StubCreatingTablePanel


class StubDefaultedTableConfig(RecordingCapabilityConfig, BaseViewConfig):
    url_name = "defaulted-table"
    menu_label = "Defaulted table"
    panel = StubDefaultedTablePanel


class StubCreatingStreamConfig(RecordingCapabilityConfig, BaseViewConfig):
    url_name = "creating-stream"
    menu_label = "Creating stream"
    panel = StubCreatingStreamPanel


class StubCreatingTabsConfig(RecordingCapabilityConfig, ListViewConfig):
    url_name = "creating-tabs"
    menu_label = "Creating tabs"
    model = None

    @classmethod
    def get_tabs(cls, request: HttpRequest) -> list[ListTab]:
        return [
            ListTab(
                name="all",
                label="All items",
                list_view=StubDataTable,
                table_key="creating_all",
                actions=lambda request: [StubAddAction()],
            )
        ]


CREATING_CONFIG = [
    NavGroup(
        "Creating",
        [
            StubCreatingTableConfig,
            StubDefaultedTableConfig,
            StubCreatingStreamConfig,
            StubCreatingTabsConfig,
            StubAddFirstConfig,
        ],
    )
]


class _StubSortableFlagAction(PostOnClickAction):
    """Archives or restores the sortable row it is posted for."""

    row_param = "sortable"
    success_events = ("sortableChanged",)

    def has_permission(self, ctx: PanelContext) -> bool:
        return True

    def get_row_queryset(self, ctx: PanelContext) -> QuerySet:
        return _sortable_model().objects.all()

    def set_archived(self, ctx: PanelContext, archived: bool) -> Model:
        row = self.get_row_object(ctx)
        row.is_archived = archived
        row.save(update_fields=["is_archived"])
        return row


class StubArchiveAction(_StubSortableFlagAction):
    label = "Archive"
    action_name = "archive"
    undo_action = "restore"

    def get_row_queryset(self, ctx: PanelContext) -> QuerySet:
        return _sortables()

    def get_success_message(self, ctx: PanelContext, changed: Model | None) -> str:
        return f"Archived {changed}."

    def perform(self, ctx: PanelContext) -> Model | None:
        return self.set_archived(ctx, True)


class StubRestoreAction(_StubSortableFlagAction):
    """It declares an undo action itself, which a restore run as an undo does
    not offer."""

    label = "Restore"
    action_name = "restore"
    undo_action = "archive"

    def perform(self, ctx: PanelContext) -> Model | None:
        return self.set_archived(ctx, False)


class StubRestoreAnnouncedAction(StubRestoreAction):
    action_name = "restore_announced"
    success_message = "Restored"


class StubRestoreDeniedAction(StubRestoreAction):
    action_name = "restore_denied"

    def has_permission(self, ctx: PanelContext) -> bool:
        return False


class StubRestoreHiddenAction(StubRestoreAction):
    """On a submit its permission check finds no row to ask about."""

    action_name = "restore_hidden"

    def has_permission(self, ctx: PanelContext) -> bool:
        if ctx.request.method == "POST":
            raise Http404
        return True


class StubRestoreRefusingAction(StubRestoreAction):
    """Writes, then refuses."""

    action_name = "restore_refusing"

    def handle_submit(self, ctx: PanelContext) -> HttpResponse:
        self.set_archived(ctx, False)
        messages.warning(ctx.request, "From a refused restore")
        return refusal_response(ctx, title="Can't restore", message="It is locked.")


class StubArchiveAnnouncedAction(StubArchiveAction):
    action_name = "archive_announced"
    undo_action = "restore_announced"


class StubArchiveDeniedAction(StubArchiveAction):
    action_name = "archive_denied"
    undo_action = "restore_denied"


class StubArchiveHiddenAction(StubArchiveAction):
    action_name = "archive_hidden"
    undo_action = "restore_hidden"


class StubArchiveRefusingAction(StubArchiveAction):
    action_name = "archive_refusing"
    undo_action = "restore_refusing"


class StubLockAction(_StubSortableFlagAction):
    label = "Lock"
    action_name = "lock"

    def perform(self, ctx: PanelContext) -> Model | None:
        self.set_archived(ctx, True)
        messages.success(ctx.request, "From a refused lock")
        raise ValidationError("It is locked.")


class StubRestoreInvalidAction(StubRestoreAction):
    """`perform` writes and queues a message, then refuses."""

    action_name = "restore_invalid"

    def perform(self, ctx: PanelContext) -> Model | None:
        super().perform(ctx)
        messages.success(ctx.request, "From a refused restore")
        raise ValidationError("It is locked.")


class StubArchiveInvalidAction(StubArchiveAction):
    action_name = "archive_invalid"
    undo_action = "restore_invalid"


class StubArchiveChattyAction(StubArchiveAction):
    """`perform` queues a message of its own."""

    action_name = "archive_chatty"

    def perform(self, ctx: PanelContext) -> Model | None:
        messages.warning(ctx.request, "From perform")
        return super().perform(ctx)


class StubArchiveOverriddenAction(StubArchiveChattyAction):
    """Its `success_response` queues no message."""

    action_name = "archive_overridden"

    def success_response(
        self, ctx: PanelContext, changed: Model | None
    ) -> HttpResponse:
        return changed_response(self.get_success_events(changed))


class StubArchiveNothingAction(StubArchiveAction):
    """Finds nothing to change, so returns no row."""

    action_name = "archive_nothing"

    def perform(self, ctx: PanelContext) -> Model | None:
        return None


class StubArchiveWatchingTwoAction(StubArchiveAction):
    """Its Undo also watches a record of another model."""

    action_name = "archive_watching_two"

    def get_undo(self, ctx: PanelContext, changed: Model | None) -> Undo | None:
        other = cast(Model, _stub_model().objects.last())
        return Undo(row=changed, unchanged=(other, cast(Model, changed)))


class StubLockMissingAction(_StubSortableFlagAction):
    """`perform` writes and queues a message, then finds a record gone."""

    label = "Lock missing"
    action_name = "lock_missing"

    def perform(self, ctx: PanelContext) -> Model | None:
        self.set_archived(ctx, True)
        messages.success(ctx.request, "From a lock that failed")
        raise Http404


class StubRestoreMissingAction(StubRestoreAction):
    """Its own submit queues a message, then finds a record gone."""

    action_name = "restore_missing"

    def handle_submit(self, ctx: PanelContext) -> HttpResponse:
        self.set_archived(ctx, False)
        messages.success(ctx.request, "From a restore that failed")
        raise Http404


class StubMakePrimaryAction(PostOnClickAction):
    """Pins one sortable row and unpins the rest. It is its own undo, run on the
    row that was pinned before."""

    label = "Make primary"
    action_name = "make_primary"
    row_param = "sortable"
    success_events = ("sortableChanged",)
    undo_action = "make_primary"

    def has_permission(self, ctx: PanelContext) -> bool:
        return True

    def get_row_queryset(self, ctx: PanelContext) -> QuerySet:
        return _sortables()

    def get_success_message(self, ctx: PanelContext, changed: Model | None) -> str:
        return f"{changed} is now primary."

    def earlier_primary(self, ctx: PanelContext, row: Model) -> Model | None:
        """The row pinned before this run: the first ask, made before the write,
        is the one that reads it."""
        return ctx.once(
            (type(self), "earlier"),
            lambda: _sortables().filter(is_pinned=True).exclude(pk=row.pk).first(),
        )

    def perform(self, ctx: PanelContext) -> Model | None:
        row = self.get_row_object(ctx)
        self.earlier_primary(ctx, row)
        _sortables().filter(is_pinned=True).update(is_pinned=False)
        row.is_pinned = True
        row.save(update_fields=["is_pinned"])
        return row

    def get_undo(self, ctx: PanelContext, changed: Model | None) -> Undo | None:
        earlier = self.earlier_primary(ctx, cast(Model, changed))
        if earlier is None:
            return None
        return Undo(row=earlier, unchanged=(earlier, cast(Model, changed)))


class StubMakePrimaryOwnedAction(StubMakePrimaryAction):
    """On a submit it asks for permission on the row it is posted for."""

    action_name = "make_primary_owned"
    undo_action = "make_primary_owned"

    def has_permission(self, ctx: PanelContext) -> bool:
        if ctx.request.method != "POST":
            return True
        return str(self.get_row_object(ctx)) != "Not yours"


def _reachable_parents() -> QuerySet:
    return _stub_model().objects.filter(is_active=True)


class StubRemoveEntryAction(PostOnClickAction):
    """Deletes an entry, so its undo has no row to act on and adds it back."""

    label = "Remove"
    action_name = "remove_entry"
    row_param = "entry"
    success_events = ("stubEntriesChanged",)
    undo_action = "add_entry_back"

    def has_permission(self, ctx: PanelContext) -> bool:
        return True

    def get_row_queryset(self, ctx: PanelContext) -> QuerySet:
        return _stub_entry_model().objects.filter(parent__in=_reachable_parents())

    def get_success_message(self, ctx: PanelContext, changed: Model | None) -> str:
        return f"Removed {self.get_row_object(ctx)}."

    def perform(self, ctx: PanelContext) -> Model | None:
        entry = self.get_row_object(ctx)
        # The undo watches the parent, which this does not write.
        parent = _reachable_parents().select_for_update().get(pk=entry.parent_id)
        entry.delete()
        return parent

    def get_undo(self, ctx: PanelContext, changed: Model | None) -> Undo | None:
        parent = cast(Model, changed)
        entry = self.get_row_object(ctx)
        return Undo(
            unchanged=(parent,),
            data={
                "parent": str(parent.pk),
                "title": entry.title,
                "detail": entry.detail,
            },
        )


class StubAddEntryBackAction(PostOnClickAction):
    label = "Add back"
    action_name = "add_entry_back"
    success_events = ("stubEntriesChanged",)

    def has_permission(self, ctx: PanelContext) -> bool:
        return True

    def perform(self, ctx: PanelContext) -> Model | None:
        class EntryForm(forms.Form):
            parent = forms.ModelChoiceField(queryset=_reachable_parents())
            title = forms.CharField(max_length=120)
            detail = forms.CharField(max_length=120, required=False)

        form = EntryForm(ctx.request.POST)
        if not form.is_valid():
            raise Http404
        _stub_entry_model().objects.create(**form.cleaned_data)
        return form.cleaned_data["parent"]


class StubArchiveShadowingAction(StubArchiveAction):
    """Its Undo's data uses the names of the token and the row."""

    action_name = "archive_shadowing"

    def get_undo(self, ctx: PanelContext, changed: Model | None) -> Undo | None:
        data = {UNDO_TOKEN_PARAM: "forged", "sortable": "0", "note": "kept"}
        return Undo(row=changed, data=data)


class StubUndoDataTable(DataTable):
    row_actions = ("archive", "lock")

    @staticmethod
    def get_queryset(request: HttpRequest) -> QuerySet:
        return _sortables()

    @staticmethod
    def get_columns() -> list[Column]:
        return StubSortableDataTable.get_columns()


class StubUndoConfig(RecordingCapabilityConfig, ListViewConfig):
    """A list whose Archive offers Undo."""

    url_name = "undo-stubs"
    menu_label = "Undo stubs"
    list_view = StubUndoDataTable
    table_key = "undostubs"
    refresh_events = ("sortableChanged",)

    @classmethod
    def get_actions(cls, request: HttpRequest) -> list[PanelAction]:
        return [
            StubArchiveAction(),
            StubRestoreAction(),
            StubArchiveAnnouncedAction(),
            StubRestoreAnnouncedAction(),
            StubArchiveDeniedAction(),
            StubRestoreDeniedAction(),
            StubArchiveHiddenAction(),
            StubRestoreHiddenAction(),
            StubArchiveRefusingAction(),
            StubRestoreRefusingAction(),
            StubLockAction(),
            StubArchiveInvalidAction(),
            StubRestoreInvalidAction(),
            StubArchiveChattyAction(),
            StubArchiveOverriddenAction(),
            StubArchiveShadowingAction(),
            StubArchiveNothingAction(),
            StubArchiveWatchingTwoAction(),
            StubLockMissingAction(),
            StubRestoreMissingAction(),
            StubMakePrimaryAction(),
            StubMakePrimaryOwnedAction(),
            StubRemoveEntryAction(),
            StubAddEntryBackAction(),
        ]


class StubArchiveUnlistedAction(StubArchiveAction):
    action_name = "archive_unlisted"
    undo_action = "nowhere"


class StubArchiveBulkUndoAction(StubArchiveAction):
    action_name = "archive_bulk"
    undo_action = "stub_bulk"


class StubRestoreOtherParamAction(StubRestoreAction):
    action_name = "restore_other"
    row_param = "other"


class StubArchiveClashingAction(StubArchiveAction):
    action_name = "archive_clashing"
    undo_action = "restore_other"


class StubArchiveUnsaidAction(StubArchiveAction):
    action_name = "archive_unsaid"

    def get_success_message(self, ctx: PanelContext, changed: Model | None) -> str:
        return ""


class StubArchiveUnwatchedAction(StubArchiveAction):
    """An Undo naming no row, on a list, which has no instance either."""

    action_name = "archive_unwatched"

    def get_undo(self, ctx: PanelContext, changed: Model | None) -> Undo | None:
        return Undo()


class StubArchiveWatchingNothingAction(StubArchiveAction):
    """An Undo naming a row and leaving nothing to watch."""

    action_name = "archive_watching_nothing"

    def get_undo(self, ctx: PanelContext, changed: Model | None) -> Undo | None:
        return Undo(row=changed, unchanged=())


class StubArchiveVanishingAction(StubArchiveAction):
    """An Undo watching a row that `perform` deleted."""

    action_name = "archive_vanishing"

    def perform(self, ctx: PanelContext) -> Model | None:
        row = self.get_row_object(ctx)
        row.delete()
        return row


class StubArchiveUntargetedAction(StubArchiveAction):
    """It gives an Undo and names no undo action."""

    action_name = "archive_untargeted"
    undo_action = ""

    def get_undo(self, ctx: PanelContext, changed: Model | None) -> Undo | None:
        return Undo(row=changed)


class StubMisdeclaredUndoConfig(RecordingCapabilityConfig, ListViewConfig):
    url_name = "misdeclared-undo-stubs"
    menu_label = "Misdeclared undo stubs"
    list_view = StubUndoDataTable
    table_key = "misdeclaredundostubs"

    @classmethod
    def get_actions(cls, request: HttpRequest) -> list[PanelAction]:
        return [
            StubRestoreAction(),
            StubRestoreOtherParamAction(),
            StubArchiveUnlistedAction(),
            StubArchiveBulkUndoAction(),
            StubArchiveClashingAction(),
            StubArchiveUnsaidAction(),
            StubArchiveUnwatchedAction(),
            StubArchiveWatchingNothingAction(),
            StubArchiveVanishingAction(),
            StubArchiveUntargetedAction(),
        ]

    @classmethod
    def get_bulk_actions(cls, request: HttpRequest) -> list[BulkAction]:
        return [StubBulkAction()]


UNDO_CONFIG = [NavGroup("Undo", [StubUndoConfig, StubMisdeclaredUndoConfig])]
