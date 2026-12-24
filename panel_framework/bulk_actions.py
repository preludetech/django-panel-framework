"""Bulk actions: the action that runs once over the selected rows."""

from __future__ import annotations

from typing import cast

from django import forms
from django.contrib.auth.base_user import AbstractBaseUser
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import (
    PermissionDenied,
)
from django.db.models import Model, QuerySet
from django.http import HttpRequest

from panel_framework.bulk_action_base import (
    FAILED_REASON,
    BackgroundRun,
    BulkAction,
    BulkCount,
    BulkOutcome,
    BulkResult,
    BulkResultEntry,
    ConfirmationWording,
    RebuildableBulkAction,
    count_outcomes,
    run_apply,
)
from panel_framework.bulk_runs import run_bulk_action
from panel_framework.config import config
from panel_framework.context import PanelContext
from panel_framework.models import BulkActionRun, RunStatus
from panel_framework.sites import resolve_site

__all__ = [
    "BULK_ACTIONS",
    "FAILED_REASON",
    "BackgroundRun",
    "BulkAction",
    "BulkCount",
    "BulkOutcome",
    "BulkResult",
    "BulkResultEntry",
    "ConfirmationWording",
    "PermittedBulkAction",
    "RecordedBulkAction",
    "bulk_actions_for_table",
    "count_outcomes",
    "register_bulk_action",
    "run_apply",
]

NO_SITE_ERROR = "This request belongs to no site."


class BulkConfirmForm(forms.Form):
    """The framework's own fields on a bulk-action POST."""

    expected_count = forms.IntegerField(min_value=0, required=False)
    confirmed = forms.BooleanField(required=False)
    refresh = forms.BooleanField(required=False)


class RecordedBulkAction(RebuildableBulkAction):
    """A bulk action whose every run is recorded as a `BulkActionRun`.

    `execute` snapshots the resolved keys into a run and either applies the
    action inside the request or hands the run to a background task, so the
    reader can leave the page and the result still lands somewhere. A host
    reacts to `on_result_shown`, for example by clearing a notification.
    """

    table_key: str = ""

    def runs_in_background(self, count: int) -> bool:
        return count > config.BULK_BACKGROUND_THRESHOLD

    def on_result_shown(self, request: HttpRequest, run: BulkActionRun) -> None:
        """The requester has seen a finished run's outcome. Nothing by default."""

    def execute(
        self,
        ctx: PanelContext,
        queryset: QuerySet,
        cleaned_data: dict[str, object],
    ) -> BulkResult | BackgroundRun:
        # Imported here because @task() validates the TASKS setting on import, and
        # a host with a wrong setting must still start.
        from panel_framework.tasks import _run_bulk_action_task

        site = resolve_site(ctx.request)
        if site is None:
            # A run belongs to exactly one site; without one it could not be
            # scoped, so nothing is recorded and nothing runs.
            raise PermissionDenied(NO_SITE_ERROR)
        user = ctx.request.user
        if isinstance(user, AnonymousUser):
            raise PermissionDenied("A run needs a signed-in user to record.")
        run = BulkActionRun.objects.create(
            site=site,
            requested_by=user,
            scope=ctx.scope,
            action_path=f"{type(self).__module__}.{type(self).__qualname__}",
            table_key=self.table_key,
            action_name=self.action_name,
            target=self.target_json(cleaned_data),
            keys=[str(pk) for pk in queryset.values_list("pk", flat=True)],
            status=RunStatus.QUEUED,
        )
        if self.runs_in_background(len(run.keys)):
            # A worker, not this request, does the work; the run record is
            # already queued.
            _run_bulk_action_task.enqueue(str(run.pk), run.site_id)
            return BackgroundRun(status_url=f"{ctx.base_url}/__runs/{run.pk}")
        return run_bulk_action(str(run.pk), run.site_id)


class PermittedBulkAction[ActorT: AbstractBaseUser](RecordedBulkAction):
    """A bulk action that changes only the rows its user may change.

    `permitted` decides which objects the user may change; it is read once
    per preview and once per run, so the preview and the run agree and the
    cost does not grow with the selection. Subclasses fill in the hooks; the
    defaults suit an action with no target picker.
    """

    capability: str
    #: The skip reason when `perform` reports nothing changed.
    unchanged_reason: str = ""
    #: The pks `permitted` returned, set by `prepare`.
    permitted_ids: frozenset[object] = frozenset()

    def scope_for_request(self, request: HttpRequest) -> Model | None:
        """What the request is scoped to, which `permitted` narrows by. No
        default: an action that is unscoped on purpose returns None itself."""
        raise NotImplementedError

    def permitted(
        self,
        user: AbstractBaseUser | AnonymousUser,
        scope: Model | None,
        queryset: QuerySet,
        cleaned_data: dict[str, object],
    ) -> QuerySet:
        """`queryset` narrowed to the objects the user may act on."""
        raise NotImplementedError

    def skip_reason(self, obj: Model, cleaned_data: dict[str, object]) -> str | None:
        """The reason this permitted object would be skipped, from its
        current state; None when it would change."""
        return None

    def prepare(
        self,
        user: AbstractBaseUser | AnonymousUser,
        scope: Model | None,
        queryset: QuerySet,
        cleaned_data: dict[str, object],
    ) -> None:
        self.permitted_ids = frozenset(
            self.permitted(user, scope, queryset, cleaned_data).values_list(
                "pk", flat=True
            )
        )

    def perform(
        self, obj: Model, cleaned_data: dict[str, object], actor: ActorT
    ) -> bool:
        """Call the service; False when it reports nothing changed."""
        raise NotImplementedError

    def not_permitted_reason(self) -> str:
        """The skip reason for an object the user may not act on: a predicate,
        like every skip reason, so it reads "1 is not yours to change and will
        be skipped." and "1 was not yours to change."."""
        return "not yours to change"

    def classify_all(
        self,
        request: HttpRequest,
        queryset: QuerySet,
        cleaned_data: dict[str, object],
    ) -> dict[str, BulkOutcome] | None:
        self.prepare(
            request.user, self.scope_for_request(request), queryset, cleaned_data
        )
        outcomes: dict[str, BulkOutcome] = {}
        for obj in self.with_related(queryset):
            if obj.pk not in self.permitted_ids:
                outcomes[str(obj.pk)] = BulkOutcome(
                    "skipped", self.not_permitted_reason()
                )
            elif (reason := self.skip_reason(obj, cleaned_data)) is not None:
                outcomes[str(obj.pk)] = BulkOutcome("skipped", reason)
            else:
                outcomes[str(obj.pk)] = BulkOutcome("changed")
        return outcomes

    def changed_count(self, classified: dict[str, BulkOutcome] | None) -> int:
        counts = count_outcomes(classified or {})
        return sum(item.count for item in counts if item.status == "changed")

    def changed_keys(self, classified: dict[str, BulkOutcome] | None) -> list[str]:
        return [
            key
            for key, outcome in (classified or {}).items()
            if outcome.status == "changed"
        ]

    def sentence(self, count: int, cleaned_data: dict[str, object]) -> str:
        """The confirmation sentence for the `count` objects that will change."""
        raise NotImplementedError

    def confirmation_title(self, count: int, cleaned_data: dict[str, object]) -> str:
        """The sentence, asked: every dialog's heading is its sentence with
        a question mark, so wording lives in one place."""
        return self.sentence(count, cleaned_data).removesuffix(".") + "?"

    def consequences(
        self,
        queryset: QuerySet,
        classified: dict[str, BulkOutcome] | None,
        cleaned_data: dict[str, object],
    ) -> list[str]:
        """What the change means beyond itself, one line each. None by default."""
        return []

    def confirmation_wording(
        self,
        request: HttpRequest,
        queryset: QuerySet,
        classified: dict[str, BulkOutcome] | None,
        cleaned_data: dict[str, object],
    ) -> ConfirmationWording:
        wording = super().confirmation_wording(
            request, queryset, classified, cleaned_data
        )
        return ConfirmationWording(
            sentence=self.sentence(self.changed_count(classified), cleaned_data),
            skip_lines=wording.skip_lines,
            consequences=self.consequences(queryset, classified, cleaned_data),
        )

    def apply(
        self,
        user: AbstractBaseUser | AnonymousUser,
        obj: Model,
        cleaned_data: dict[str, object],
    ) -> BulkOutcome:
        if obj.pk not in self.permitted_ids:
            return BulkOutcome("skipped", self.not_permitted_reason())
        if self.perform(obj, cleaned_data, cast("ActorT", user)):
            return BulkOutcome("changed")
        # The service said nothing changed, so the reason the preview gave
        # applies here too.
        return BulkOutcome("skipped", self.unchanged_reason)


BULK_ACTIONS: dict[tuple[str, str], type[PermittedBulkAction]] = {}


def register_bulk_action[ActionT: type[PermittedBulkAction]](cls: ActionT) -> ActionT:
    """Class decorator: file the action under its table and name, in
    registration order, which is the order the action bar lists them. A
    second registration of the same table and name replaces the first."""
    BULK_ACTIONS[(cls.table_key, cls.action_name)] = cls
    return cls


def bulk_actions_for_table(table_key: str) -> list[PermittedBulkAction]:
    return [
        action_class()
        for (key, _name), action_class in BULK_ACTIONS.items()
        if key == table_key
    ]
