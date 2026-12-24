"""Bulk action base classes, outcome types and the loop that applies an action."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from typing import Literal, cast

from django import forms
from django.contrib.auth.base_user import AbstractBaseUser
from django.contrib.auth.models import AnonymousUser
from django.db import transaction
from django.db.models import Model, QuerySet
from django.http import HttpRequest, QueryDict

from panel_framework.actions import count_phrase
from panel_framework.context import PanelContext
from panel_framework.models import BulkActionRun

Status = Literal["changed", "skipped", "failed"]

RESULT_ENTRY_LIMIT = 500
FAILED_REASON = "could not be changed"


@dataclass(frozen=True)
class BulkOutcome:
    """What `BulkAction.apply` did to one object."""

    status: Status
    reason: str = ""  # empty for "changed"


@dataclass(frozen=True)
class BulkCount:
    """How many objects ended in one (status, reason) pair."""

    status: Status
    reason: str
    count: int


@dataclass(frozen=True)
class ConfirmationWording:
    """What a confirmation says before anything runs.

    Each skip reason is a predicate that follows "is" or "are" ("already
    processed", "already in the cohort"), so the same reason gives both the
    confirmation line "3 are already processed and will be skipped." through
    `BulkAction.confirmation_skip_line` and, through `BulkAction.result_line`,
    the result line "3 were already processed." `skip_lines` holds the
    finished confirmation lines.
    """

    sentence: str
    skip_lines: list[str] = field(default_factory=list)
    consequences: list[str] = field(default_factory=list)


def count_outcomes(outcomes: dict[str, BulkOutcome]) -> list[BulkCount]:
    """Tally outcomes into one count per distinct (status, reason), in the
    order the pairs first appear."""
    tallies: dict[tuple[Status, str], int] = {}
    for outcome in outcomes.values():
        pair = (outcome.status, outcome.reason)
        tallies[pair] = tallies.get(pair, 0) + 1
    return [
        BulkCount(status=status, reason=reason, count=count)
        for (status, reason), count in tallies.items()
    ]


@dataclass(frozen=True)
class BulkResultEntry:
    """One failed object, named so the reader can follow it up."""

    key: str
    row_label: str
    status: Literal["skipped", "failed"]
    reason: str


@dataclass(frozen=True)
class BulkResult:
    """What a bulk run did, in a form that survives a JSON round trip.

    `counts` has one item per distinct (status, reason), in the order the
    pairs first appeared. `entries` names at most RESULT_ENTRY_LIMIT failed
    objects (a skip is only counted); `left_out` counts those beyond the limit, so the
    stored result stays a bounded size however large the run was.
    """

    counts: list[BulkCount]
    entries: list[BulkResultEntry]
    left_out: int

    @property
    def changed(self) -> int:
        return sum(item.count for item in self.counts if item.status == "changed")

    def to_json(self) -> dict[str, object]:
        return asdict(self)

    @classmethod
    def from_json(cls, data: dict[str, object]) -> BulkResult:
        counts = cast(list[dict[str, object]], data["counts"])
        entries = cast(list[dict[str, object]], data["entries"])
        return cls(
            counts=[
                BulkCount(
                    status=cast(Status, item["status"]),
                    reason=str(item["reason"]),
                    count=cast(int, item["count"]),
                )
                for item in counts
            ],
            entries=[
                BulkResultEntry(
                    key=str(item["key"]),
                    row_label=str(item["row_label"]),
                    status=cast(Literal["skipped", "failed"], item["status"]),
                    reason=str(item["reason"]),
                )
                for item in entries
            ],
            left_out=cast(int, data["left_out"]),
        )


@dataclass(frozen=True)
class BackgroundRun:
    """Returned by `execute` when the work continues out of the request. The
    page polls `status_url`, which answers 204 until the run finishes and
    then the result fragment."""

    status_url: str


class BulkAction:
    """One action a table panel offers over a set of selected rows.

    Its URL is the table panel's own base_url plus "/__actions/<action_name>",
    the same shape a PanelAction's URL takes. Unlike a PanelAction, it never
    binds to a single instance: has_permission works over the request alone,
    and execute over the panel context and the resolved queryset.
    """

    label: str = ""
    action_name: str = ""
    #: Whether the action is destructive: "error" is, any other value is not.
    #: The selection bar never promotes a destructive action to a button; it
    #: lists it last under More, in error text.
    variant: str = "secondary"
    #: The variant of the confirm button in the dialog.
    confirm_variant: str = "primary"
    #: The confirm button's label while the request is in flight.
    loading_text: str = ""
    #: The most rows one run inside the request handles. A selection the
    #: action hands to a background task (see `runs_in_background`) is not
    #: bounded by it.
    max_rows: int = 500
    confirm_template_name: str = "panel_framework/partials/bulk_confirmation.html"
    result_template_name: str = "panel_framework/partials/bulk_result.html"
    #: Exception types `apply` may turn into a failed outcome. Any other
    #: exception propagates: a failure the action did not name is a bug.
    #: `failure_reason` words the failed row.
    failure_exceptions: tuple[type[Exception], ...] = ()
    #: A form the educator fills in before the action can run, such as a
    #: target picker. Its cleaned data becomes `cleaned_data` everywhere else.
    form_class: type[forms.Form] | None = None

    @property
    def destructive(self) -> bool:
        return self.variant == "error"

    def confirmation_title(self, count: int, cleaned_data: dict[str, object]) -> str:
        """The dialog's heading: a question naming what will change."""
        return f"{self.label}?"

    def get_form(
        self, request: HttpRequest, data: QueryDict | None
    ) -> forms.Form | None:
        """The action's own form, bound to `data` or unbound when None; None
        when the action takes no input."""
        if self.form_class is None:
            return None
        return self.form_class(data)

    def has_permission(self, request: HttpRequest) -> bool:
        return True

    def prepare(
        self,
        user: AbstractBaseUser | AnonymousUser,
        scope: Model | None,
        queryset: QuerySet,
        cleaned_data: dict[str, object],
    ) -> None:
        """Called once before `apply` runs over `queryset`, with the table's
        scope object, so an action can read what every row needs in one go
        rather than once per row. Nothing by default."""

    def apply(
        self,
        user: AbstractBaseUser | AnonymousUser,
        obj: Model,
        cleaned_data: dict[str, object],
    ) -> BulkOutcome:
        raise NotImplementedError

    def runs_in_background(self, count: int) -> bool:
        """Whether `execute` hands a run over `count` objects to a task. The
        confirmation then skips `classify_all`, whose cost grows with the
        selection, and shows only the total."""
        return False

    def classify_all(
        self,
        request: HttpRequest,
        queryset: QuerySet,
        cleaned_data: dict[str, object],
    ) -> dict[str, BulkOutcome] | None:
        """What `apply` would do to each row, keyed by `str(pk)`, without
        changing anything. None means the action does not predict, and the
        confirmation shows the plain count. Unlike `apply`, this only ever
        runs inside a request, so it gets the whole request and whatever a
        view has resolved onto it."""
        return None

    def confirmation_wording(
        self,
        request: HttpRequest,
        queryset: QuerySet,
        classified: dict[str, BulkOutcome] | None,
        cleaned_data: dict[str, object],
    ) -> ConfirmationWording:
        """The confirmation sentence and one skip line per skip reason."""
        model = queryset.model
        if classified is None:
            count = queryset.count()
            skips: list[BulkCount] = []
        else:
            counts = count_outcomes(classified)
            count = sum(item.count for item in counts if item.status == "changed")
            skips = [item for item in counts if item.status != "changed"]
        return ConfirmationWording(
            sentence=f"This will affect {count} {model._meta.verbose_name_plural}.",
            skip_lines=[self.confirmation_skip_line(item) for item in skips],
        )

    def confirmation_skip_line(self, item: BulkCount) -> str:
        """The confirmation's line for one skip reason, in the present tense:
        the twin of `result_line`."""
        return f"{count_phrase(item.count, 'is', 'are')} {item.reason} and will be skipped."

    def result_line(self, item: BulkCount) -> str:
        """The sentence a result shows for one skipped or failed count. A
        skip reason follows "was" or "were"; a failure reason is a verb
        phrase of its own ("could not be changed")."""
        if item.status == "failed":
            return f"{item.count} {item.reason}."
        return f"{count_phrase(item.count, 'was', 'were')} {item.reason}."

    def failure_reason(self, exc: Exception, cleaned_data: dict[str, object]) -> str:
        """The reason a row whose `apply` raised one of `failure_exceptions`
        is recorded as failed. The default is `FAILED_REASON`, so exception
        text never reaches the page.

        The reason is a phrase that follows a count ("{count} {reason}.") and
        is shown to the person, on the count line and beside each named row.
        An override words it itself ("could not be changed because the tag no
        longer exists") and must not echo raw exception text it does not
        control."""
        return FAILED_REASON

    def row_label(self, obj: Model) -> str:
        return str(obj)

    def execute(
        self,
        ctx: PanelContext,
        queryset: QuerySet,
        cleaned_data: dict[str, object],
    ) -> BulkResult | BackgroundRun:
        """Run the action over `queryset`. Takes the panel context rather
        than the bare request because a run that outlives the request needs
        the table's scope and URL as well."""
        return run_apply(self, ctx.request.user, ctx.scope, queryset, cleaned_data)

    def get_action_url(self, ctx: PanelContext) -> str:
        return f"{ctx.base_url}/__actions/{self.action_name}"


class RebuildableBulkAction(BulkAction):
    """A bulk action that can be rebuilt from a stored `BulkActionRun` and applied.

    The hooks rebuild what a run needs from the row alone: `resolve_target`
    turns the stored `target` back into cleaned data, and `objects_for_keys`
    turns the stored keys back into rows. A host that scopes its tables narrows
    `objects_for_keys` to its scope object, and reacts to `on_finished`, for
    example by raising a notification.
    """

    noun_model: type[Model]

    def with_related(self, queryset: QuerySet) -> QuerySet:
        return queryset

    def target_json(self, cleaned_data: dict[str, object]) -> dict[str, str]:
        """The picker's choice as JSON, stored on the run."""
        return {}

    def resolve_target(
        self, scope: Model | None, target: dict[str, str]
    ) -> dict[str, object]:
        """Rebuild `cleaned_data` from the stored target."""
        return {}

    def objects_for_keys(self, scope: Model | None, keys: list[str]) -> QuerySet:
        """The rows the stored keys name. The keys were snapshotted from the
        table's own scoped queryset, so the default trusts them; a host that
        scopes its tables narrows this to `scope` as well."""
        return self.noun_model._base_manager.filter(pk__in=keys)

    def on_finished(self, run: BulkActionRun) -> None:
        """A background run has ended, however it ended. Nothing by default."""


def run_apply(
    action: BulkAction,
    user: AbstractBaseUser | AnonymousUser,
    scope: Model | None,
    queryset: QuerySet,
    cleaned_data: dict[str, object],
    on_progress: Callable[[int], None] | None = None,
) -> BulkResult:
    """Apply `action` to each object in `queryset`, each in its own
    transaction, so one failure leaves the objects before it changed.

    A module function rather than a method so a background task can call it
    without a request.
    """
    action.prepare(user, scope, queryset, cleaned_data)
    tallies: dict[tuple[Status, str], int] = {}
    entries: list[BulkResultEntry] = []
    left_out = 0
    completed = 0
    try:
        for obj in queryset.iterator(chunk_size=200):
            try:
                with transaction.atomic():
                    outcome = action.apply(user, obj, cleaned_data)
            except action.failure_exceptions as exc:
                outcome = BulkOutcome(
                    "failed", action.failure_reason(exc, cleaned_data)
                )
            pair = (outcome.status, outcome.reason)
            tallies[pair] = tallies.get(pair, 0) + 1
            if outcome.status == "failed":
                if len(entries) < RESULT_ENTRY_LIMIT:
                    entries.append(
                        BulkResultEntry(
                            key=str(obj.pk),
                            row_label=action.row_label(obj),
                            status=outcome.status,
                            reason=outcome.reason,
                        )
                    )
                else:
                    left_out += 1
            completed += 1
            if on_progress and completed % 50 == 0:
                on_progress(completed)
    finally:
        # The final count, so a stopped run says how far it really got.
        if on_progress is not None:
            on_progress(completed)
    counts = [
        BulkCount(status=status, reason=reason, count=count)
        for (status, reason), count in tallies.items()
    ]
    return BulkResult(counts=counts, entries=entries, left_out=left_out)
