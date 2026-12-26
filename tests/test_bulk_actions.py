"""Row selection and bulk actions: payload resolution, and the
confirm-then-act flow a bulk-action POST runs through, with JavaScript on or
off."""

from __future__ import annotations

import copy
import json
import re
import uuid
from typing import cast

import lxml.html
import pytest
from pytest_django.fixtures import SettingsWrapper

from django import forms
from django.contrib.auth.base_user import AbstractBaseUser
from django.contrib.auth.models import AnonymousUser
from django.contrib.messages import get_messages
from django.contrib.messages.storage.fallback import FallbackStorage
from django.contrib.sites.models import Site
from django.contrib.sites.requests import RequestSite
from django.core.exceptions import PermissionDenied
from django.db.models import Model, QuerySet
from django.http import Http404, HttpRequest, HttpResponse
from django.template.loader import render_to_string
from django.test import RequestFactory, override_settings

from panel_framework.bulk_actions import (
    BULK_ACTIONS,
    FAILED_REASON,
    NO_SITE_ERROR,
    BackgroundRun,
    BulkAction,
    BulkCount,
    BulkOutcome,
    BulkResult,
    BulkResultEntry,
    ConfirmationWording,
    PermittedBulkAction,
    bulk_actions_for_table,
    register_bulk_action,
)
from panel_framework.bulk_runs import run_bulk_action
from panel_framework.bulk_selection import Selection, resolve_selection
from panel_framework.context import PanelContext
from panel_framework.models import BulkActionRun, RunStatus
from panel_framework.views import (
    REFRESH_IDS_LIMIT,
    SectionConfigBase,
    _BulkConfirmation,
    _handle_action,
    _ResolvedAction,
)
from tests.helpers import make_site, make_staff_user, make_stub
from tests.stub_models import StubModel
from tests.stub_panels import (
    RecordingCapabilityConfig,
    StubBulkAction,
    StubClassifyingBulkAction,
    StubDataTable,
    StubDataTablePanel,
    StubDiscardBulkAction,
    StubRecordedBulkAction,
    StubTileTablePanel,
)
from tests.view_helpers import call_view, fetch, make_request

pytestmark = pytest.mark.django_db


def _panel_path(stub_pk: object) -> str:
    return f"stubs/{stub_pk}/__tabs/default"


def _action_path(stub_pk: object, action_name: str = "stub_bulk") -> str:
    return f"{_panel_path(stub_pk)}/__actions/{action_name}"


# -- resolve_selection ----------------------------------------------------


class _NarrowedTablePanel(StubDataTablePanel):
    """The same table, scoped to rows whose name starts with "keep"."""

    def get_queryset(self, request: HttpRequest) -> QuerySet:
        return super().get_queryset(request).filter(name__startswith="keep")


def test_keys_outside_scope_are_dropped(mock_site_context: Site) -> None:
    kept = make_stub(name="keep-me")
    outside = make_stub(name="drop-me")
    request = RequestFactory().post("/stubs")
    panel = _NarrowedTablePanel(
        PanelContext(
            request=request,
            instance=None,
            base_url="/stubs",
            name="",
            config=SectionConfigBase,
        )
    )

    queryset = resolve_selection(
        panel, request, Selection(mode="keys", keys=[str(kept.pk), str(outside.pk)])
    )

    assert list(queryset) == [kept]


def test_malformed_keys_are_dropped(mock_site_context: Site) -> None:
    kept = make_stub(name="keep-me")
    request = RequestFactory().post("/stubs")
    panel = StubDataTablePanel(
        PanelContext(
            request=request,
            instance=None,
            base_url="/stubs",
            name="",
            config=SectionConfigBase,
        )
    )

    queryset = resolve_selection(
        panel, request, Selection(mode="keys", keys=[str(kept.pk), "not-an-int"])
    )

    assert list(queryset) == [kept]


def _stub_panel(request: HttpRequest) -> StubDataTablePanel:
    return StubDataTablePanel(
        PanelContext(
            request=request,
            instance=None,
            base_url="/stubs",
            name="",
            config=SectionConfigBase,
        )
    )


def test_all_matching_resolves_through_the_tables_search(
    mock_site_context: Site,
) -> None:
    hit = make_stub(name="needle-1")
    make_stub(name="hay-1")
    request = RequestFactory().post("/stubs?stub-q=needle")

    queryset = resolve_selection(
        _stub_panel(request), request, Selection(mode="all_matching")
    )

    assert list(queryset) == [hit]


def test_all_matching_resolves_through_the_tables_filters(
    mock_site_context: Site,
) -> None:
    active = make_stub(name="a", is_active=True)
    make_stub(name="b", is_active=False)
    request = RequestFactory().post("/stubs?stub-active=1")

    queryset = resolve_selection(
        _stub_panel(request), request, Selection(mode="all_matching")
    )

    assert list(queryset) == [active]


def test_all_matching_honours_excluded_keys(mock_site_context: Site) -> None:
    kept = make_stub(name="a")
    dropped = make_stub(name="b")
    request = RequestFactory().post("/stubs")

    queryset = resolve_selection(
        _stub_panel(request),
        request,
        Selection(mode="all_matching", excluded=[str(dropped.pk), "not-an-int"]),
    )

    assert list(queryset) == [kept]


def test_all_matching_never_leaves_the_panels_scope(mock_site_context: Site) -> None:
    kept = make_stub(name="keep-me")
    make_stub(name="drop-me")
    request = RequestFactory().post("/stubs")
    panel = _NarrowedTablePanel(
        PanelContext(
            request=request,
            instance=None,
            base_url="/stubs",
            name="",
            config=SectionConfigBase,
        )
    )

    queryset = resolve_selection(panel, request, Selection(mode="all_matching"))

    assert list(queryset) == [kept]


class _NarrowedTileTablePanel(StubTileTablePanel):
    """The tile table, scoped to rows whose name starts with "keep"."""

    def get_queryset(self, request: HttpRequest) -> QuerySet:
        return super().get_queryset(request).filter(name__startswith="keep")


def test_a_bulk_action_from_tile_layout_gets_the_ticked_rows_in_scope(
    mock_site_context: Site,
) -> None:
    ticked = make_stub(name="keep-ticked")
    unticked = make_stub(name="keep-unticked")
    outside = make_stub(name="drop-me")
    request = RequestFactory().post(
        "/stubs/__actions/stub_bulk",
        {
            "mode": "keys",
            "keys": [str(ticked.pk), str(outside.pk)],
            "confirmed": "1",
            "expected_count": "1",
        },
        HTTP_HX_REQUEST="true",
    )
    request.user = make_staff_user()
    panel = _NarrowedTileTablePanel(
        PanelContext(
            request=request,
            instance=None,
            base_url="/stubs",
            name="",
            config=SectionConfigBase,
        )
    )

    _handle_action(request, _ResolvedAction(StubBulkAction(), panel.ctx), panel)

    assert list(StubModel.objects.filter(is_active=True).order_by("pk")) == [
        unticked,
        outside,
    ]


def _refusal_numbers(response: HttpResponse) -> list[str]:
    """The numbers in the reason a bulk confirmation gives for refusing."""
    document = lxml.html.fromstring(response.content.decode())
    (reason,) = document.cssselect("#bulk-confirm-reason")
    return re.findall(r"\d+", reason.text_content())


def _post_all_matching(action: BulkAction) -> HttpResponse:
    request = RequestFactory().post(
        "/stubs/__actions/stub_bulk", {"mode": "all_matching"}, HTTP_HX_REQUEST="true"
    )
    request.user = make_staff_user()
    panel = _stub_panel(request)
    response = _handle_action(request, _ResolvedAction(action, panel.ctx), panel)
    assert isinstance(response, HttpResponse)
    return response


class _PickerForm(forms.Form):
    target = forms.CharField()


class _PickerBulkAction(StubBulkAction):
    """A bulk action whose title names the picked target."""

    label = "Move to target"
    action_name = "stub_picker"
    form_class = _PickerForm

    def confirmation_title(self, count: int, cleaned_data: dict[str, object]) -> str:
        return f"Move to {cleaned_data['target']}?"


def test_empty_selection_with_a_form_action_renders_the_error_instead_of_crashing(
    mock_site_context: Site,
) -> None:
    """A form action's title needs the picked value, which an empty selection
    never reaches. The bulk POST used to raise a KeyError (HTTP 500)."""
    request = RequestFactory().post(
        "/stubs/__actions/stub_picker", {"mode": "keys"}, HTTP_HX_REQUEST="true"
    )
    request.user = make_staff_user()
    panel = _stub_panel(request)

    response = _handle_action(
        request, _ResolvedAction(_PickerBulkAction(), panel.ctx), panel
    )

    assert isinstance(response, HttpResponse)
    assert response.status_code == 422
    assert lxml.html.fromstring(response.content.decode()).cssselect(
        "#bulk-confirm-reason"
    )


def test_all_matching_over_max_rows_is_422_when_it_would_run_inline(
    mock_site_context: Site,
) -> None:
    class _LowLimitBulkAction(StubBulkAction):
        max_rows = 2

    for i in range(3):
        make_stub(name=f"row-{i}")

    response = _post_all_matching(_LowLimitBulkAction())

    assert response.status_code == 422
    assert _refusal_numbers(response) == ["3", "2"]


def test_all_matching_over_max_rows_is_allowed_when_it_runs_in_background(
    mock_site_context: Site,
) -> None:
    class _LowLimitBackgroundAction(StubBulkAction):
        max_rows = 2

        def runs_in_background(self, count: int) -> bool:
            return True

    stubs = [make_stub(name=f"row-{i}") for i in range(3)]

    response = _post_all_matching(_LowLimitBackgroundAction())

    assert response.status_code == 200
    assert f"{len(stubs)} stub models" in response.content.decode()


def test_all_matching_confirm_form_carries_mode_and_excluded(
    mock_site_context: Site,
) -> None:
    stubs = [make_stub(name=f"row-{i}") for i in range(3)]

    response = fetch(
        _action_path(stubs[0].pk),
        method="post",
        data={"mode": "all_matching", "excluded": [str(stubs[2].pk)]},
        htmx=True,
    )

    document = lxml.html.fromstring(response.content.decode())
    (mode,) = document.cssselect("input[name='mode']")
    assert mode.get("value") == "all_matching"
    excluded = [i.get("value") for i in document.cssselect("input[name='excluded']")]
    assert excluded == [str(stubs[2].pk)]
    assert not document.cssselect("input[name='keys']")
    assert "2 stub models" in document.text_content()


def test_an_in_request_confirmation_marks_its_form_and_names_a_status_line(
    mock_site_context: Site,
) -> None:
    stub = make_stub(name="row-0")

    response = fetch(
        _action_path(stub.pk),
        method="post",
        data={"keys": [str(stub.pk)]},
        htmx=True,
    )

    document = lxml.html.fromstring(response.content.decode())
    (form,) = document.cssselect("form[data-runs-in-request]")
    assert form.get("hx-disabled-elt") == "find button[type='submit']"
    (status,) = document.cssselect("[role='status']")
    assert status.get("id") == "bulk-run-status"
    assert (status.text or "").strip() == ""
    (cancel,) = document.cssselect("footer button[x-on\\:click='cancel']")
    assert cancel.get("aria-describedby") == "bulk-run-status"
    (close,) = document.cssselect("header button[x-on\\:click='requestClose']")
    assert close.get("aria-label")
    assert close.get("aria-describedby") == "bulk-run-status"


def test_a_background_confirmation_has_no_marker_status_or_description(
    mock_site_context: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(StubBulkAction, "runs_in_background", lambda *_: True)
    stub = make_stub(name="row-0")

    response = fetch(
        _action_path(stub.pk),
        method="post",
        data={"keys": [str(stub.pk)]},
        htmx=True,
    )

    document = lxml.html.fromstring(response.content.decode())
    assert not document.cssselect("form[data-runs-in-request]")
    assert not document.cssselect("[role='status']")
    assert not document.cssselect("[aria-describedby='bulk-run-status']")


def test_all_matching_confirmed_post_changes_only_unexcluded_rows(
    mock_site_context: Site,
) -> None:
    stubs = [make_stub(name=f"row-{i}") for i in range(3)]

    response = fetch(
        _action_path(stubs[0].pk),
        method="post",
        data={
            "mode": "all_matching",
            "excluded": [str(stubs[2].pk)],
            "confirmed": "1",
            "expected_count": "2",
        },
        htmx=True,
    )

    assert response.status_code == 200
    assert list(StubModel.objects.filter(is_active=True)) == [stubs[2]]


def test_all_matching_expected_count_mismatch_is_422(mock_site_context: Site) -> None:
    stubs = [make_stub(name=f"row-{i}") for i in range(3)]

    response = fetch(
        _action_path(stubs[0].pk),
        method="post",
        data={"mode": "all_matching", "confirmed": "1", "expected_count": "2"},
        htmx=True,
    )

    assert response.status_code == 422
    assert StubModel.objects.filter(is_active=True).count() == 3


def _bulk_document(mock_site_context: Site) -> lxml.html.HtmlElement:
    for i in range(3):
        make_stub(name=f"row-{i}")
    html = fetch(_panel_path(StubModel.objects.first().pk)).content.decode()
    return lxml.html.fromstring(html)


def test_selection_bar_precedes_the_table(mock_site_context: Site) -> None:
    document = _bulk_document(mock_site_context)

    (bar,) = document.cssselect("[data-total-count]")
    order = list(document.iter())
    assert order.index(bar) < order.index(document.cssselect("table")[0])


def test_selection_bar_carries_the_counts(mock_site_context: Site) -> None:
    document = _bulk_document(mock_site_context)

    (bar,) = document.cssselect("[data-total-count]")
    assert bar.get("data-total-count") == "3"
    assert bar.get("data-page-count") == "3"


def test_selection_bar_is_pending_and_shown_by_alpine(
    mock_site_context: Site,
) -> None:
    document = _bulk_document(mock_site_context)

    (bar,) = document.cssselect("[data-total-count]")
    assert bar.get("data-selection-bar-pending") is not None
    assert bar.get("x-bind:style") == "barStyle"
    assert bar.get("x-show") is None


def test_selection_bar_holds_no_pagination(mock_site_context: Site) -> None:
    document = _bulk_document(mock_site_context)

    (bar,) = document.cssselect("[data-total-count]")
    assert not bar.cssselect("nav")
    assert not bar.cssselect("a[href*='page=']")


def test_selection_bar_checkbox_selects_the_page(mock_site_context: Site) -> None:
    document = _bulk_document(mock_site_context)

    (bar,) = document.cssselect("[data-total-count]")
    (checkbox,) = bar.cssselect("input[type='checkbox']")
    assert checkbox.get("x-on:change") == "toggleAll"
    assert checkbox.get("aria-label")
    assert checkbox.get("data-select-all") is not None


def test_selection_bar_controls_are_hidden_until_alpine_takes_over(
    mock_site_context: Site,
) -> None:
    document = _bulk_document(mock_site_context)

    (bar,) = document.cssselect("[data-total-count]")
    (checkbox,) = bar.cssselect("input[type='checkbox']")
    (count_text,) = bar.cssselect("[x-text='countSentence']")
    count = count_text.getparent()
    (select_all,) = bar.cssselect("[x-text='selectAllLabel']")
    (clear,) = bar.cssselect("button[x-on\\:click='clearSelection']")
    for control in (checkbox, count, select_all, clear):
        assert control.get("x-cloak") is not None


def test_the_live_region_is_one_and_outside_the_bar(
    mock_site_context: Site,
) -> None:
    document = _bulk_document(mock_site_context)

    (status,) = document.cssselect("[data-table-region] [role='status']")
    (bar,) = document.cssselect("[data-total-count]")
    assert bar not in status.iterancestors()


def test_the_bulk_form_holds_the_mode_input_and_excluded_slot(
    mock_site_context: Site,
) -> None:
    document = _bulk_document(mock_site_context)

    (mode_input,) = document.cssselect("input[name='mode'][x-ref='modeInput']")
    (excluded,) = document.cssselect("[x-ref='excluded']")
    assert mode_input.getparent().tag == "form"
    assert "form" in [a.tag for a in excluded.iterancestors()]


def test_the_region_is_the_alpine_root_and_the_form_is_not(
    mock_site_context: Site,
) -> None:
    document = _bulk_document(mock_site_context)

    (region,) = document.cssselect("[data-table-region]")
    assert region.get("x-data") == "tableSelection"
    (mode_input,) = document.cssselect("input[name='mode']")
    assert mode_input.getparent().get("x-data") is None


def test_only_an_error_variant_action_is_destructive() -> None:
    assert not StubBulkAction().destructive
    assert StubDiscardBulkAction().destructive


# -- the confirm-then-act flow, through the resolved URL -------------------


def test_unpermitted_action_is_403(mock_site_context: Site) -> None:
    stub = make_stub(name="row-x")

    response = fetch(
        _action_path(stub.pk, "stub_forbidden_bulk"),
        method="post",
        data={"mode": "keys", "keys": [str(stub.pk)]},
    )

    assert response.status_code == 403


def test_zero_rows_is_rejected_with_422(mock_site_context: Site) -> None:
    stub = make_stub(name="row-x")

    response = fetch(_action_path(stub.pk), method="post", data={"mode": "keys"})

    assert response.status_code == 422
    assert lxml.html.fromstring(response.content.decode()).cssselect(
        "#bulk-confirm-reason"
    )


def test_over_max_rows_is_rejected_with_422(mock_site_context: Site) -> None:
    """max_rows is read from the action, not hard-coded — set to 2 here so
    3 resolved rows is already over the cap."""

    class _LowLimitBulkAction(StubBulkAction):
        max_rows = 2

    stubs = [make_stub(name=f"row-{i}") for i in range(3)]
    request = RequestFactory().post(
        "/stubs/__actions/stub_bulk",
        {"mode": "keys", "keys": [str(stub.pk) for stub in stubs]},
        HTTP_HX_REQUEST="true",
    )
    request.user = make_staff_user()
    panel = StubDataTablePanel(
        PanelContext(
            request=request,
            instance=None,
            base_url="/stubs",
            name="",
            config=SectionConfigBase,
            page_url="/stubs",
        )
    )
    resolved = _ResolvedAction(_LowLimitBulkAction(), panel.ctx)

    response = _handle_action(request, resolved, panel)

    assert isinstance(response, HttpResponse)
    assert response.status_code == 422
    assert _refusal_numbers(response) == ["3", "2"]


def test_confirmed_htmx_post_returns_result_summary(mock_site_context: Site) -> None:
    stubs = [make_stub(name=f"row-{i}") for i in range(3)]
    keys = [str(stub.pk) for stub in stubs]

    confirm_response = fetch(
        _action_path(stubs[0].pk),
        method="post",
        data={"mode": "keys", "keys": keys},
        htmx=True,
    )
    assert "3 stub models" in confirm_response.content.decode()

    execute_response = fetch(
        _action_path(stubs[0].pk),
        method="post",
        data={"mode": "keys", "keys": keys, "confirmed": "1", "expected_count": "3"},
        htmx=True,
    )

    content = execute_response.content.decode()
    assert execute_response.status_code == 200
    assert "<html" not in content.lower()
    assert "3 stub models changed." in content
    assert not StubModel.objects.filter(is_active=True).exists()
    trigger = json.loads(execute_response["HX-Trigger"])
    assert sorted(trigger["itemChanged"]["ids"]) == sorted(keys)


def test_the_result_is_announced_inside_the_open_dialog(
    mock_site_context: Site,
) -> None:
    """The dialog is already open and modal when the result lands, which makes
    the page's own live regions inert, so the headline goes to a live region
    inside the dialog and is also read with the Close button it focuses."""
    stubs = [make_stub(name=f"row-{i}") for i in range(2)]
    keys = [str(stub.pk) for stub in stubs]

    response = fetch(
        _action_path(stubs[0].pk),
        method="post",
        data={"mode": "keys", "keys": keys, "confirmed": "1", "expected_count": "2"},
        htmx=True,
    )

    document = lxml.html.fromstring(response.content.decode())
    (carrier,) = document.cssselect('[hx-swap-oob="innerHTML:#app-modal-status"]')
    assert carrier.text_content().strip() == "2 stub models changed."
    (close,) = document.cssselect("button[type='button'][x-on\\:click='cancel']")
    (headline,) = document.cssselect(f"#{close.get('aria-describedby')}")
    assert headline.text_content().strip() == "2 stub models changed."


def test_a_result_over_many_rows_fires_its_events_without_ids(
    mock_site_context: Site,
) -> None:
    """The header carried every selected key: 250 UUIDs per refresh event,
    enough to overflow a proxy's header buffer after the changes were made."""
    stubs = [make_stub() for _ in range(REFRESH_IDS_LIMIT + 1)]
    keys = [str(stub.pk) for stub in stubs]

    execute_response = fetch(
        _action_path(stubs[0].pk),
        method="post",
        data={
            "mode": "keys",
            "keys": keys,
            "confirmed": "1",
            "expected_count": str(len(keys)),
        },
        htmx=True,
    )

    assert execute_response.status_code == 200
    assert not StubModel.objects.filter(is_active=True).exists()
    assert json.loads(execute_response["HX-Trigger"]) == {"itemChanged": {"ids": []}}


def test_confirmed_plain_post_returns_to_the_table_with_the_result_as_a_flash(
    mock_site_context: Site,
) -> None:
    """A redirect, not a page: a refresh of the result must not submit the
    confirmed form again."""
    stub = make_stub(name="row-x")
    path = _action_path(stub.pk)
    request = RequestFactory().post(
        f"/test-panel/framework/{path}?stub-sort=name",
        {
            "mode": "keys",
            "keys": [str(stub.pk)],
            "confirmed": "1",
            "expected_count": "1",
        },
    )
    request.user = make_staff_user()
    request.session = {}
    request._messages = FallbackStorage(request)

    response = call_view(request, path)

    expected = f"/test-panel/framework/{_panel_path(stub.pk)}?stub-sort=name"
    assert (response.status_code, response["Location"]) == (303, expected)
    assert [str(message) for message in get_messages(request)] == [
        "1 stub model changed."
    ]


def test_result_counts_skipped_objects_without_naming_them(
    mock_site_context: Site,
) -> None:
    class _SkippingBulkAction(StubBulkAction):
        def apply(
            self,
            user: AbstractBaseUser | AnonymousUser,
            obj: Model,
            cleaned_data: dict[str, object],
        ) -> BulkOutcome:
            return BulkOutcome("skipped", "already processed")

    stubs = [make_stub(name=f"row-{i}") for i in range(2)]
    request = RequestFactory().post(
        "/stubs/__actions/stub_bulk",
        {
            "mode": "keys",
            "keys": [str(stub.pk) for stub in stubs],
            "confirmed": "1",
            "expected_count": "2",
        },
        HTTP_HX_REQUEST="true",
    )
    request.user = make_staff_user()
    panel = StubDataTablePanel(
        PanelContext(
            request=request,
            instance=None,
            base_url="/stubs",
            name="",
            config=SectionConfigBase,
            page_url="/stubs",
        )
    )

    response = _handle_action(
        request, _ResolvedAction(_SkippingBulkAction(), panel.ctx), panel
    )

    assert isinstance(response, HttpResponse)
    content = response.content.decode()
    assert "0 stub models changed." in content
    assert "2 were already processed." in content
    assert "row-0" not in content
    assert "row-1" not in content


class _PartlyFailingBulkAction(StubBulkAction):
    """Raises on the row named "boom"."""

    def apply(
        self,
        user: AbstractBaseUser | AnonymousUser,
        obj: Model,
        cleaned_data: dict[str, object],
    ) -> BulkOutcome:
        outcome = super().apply(user, obj, cleaned_data)
        if obj.name == "boom":
            raise ValueError("secret detail")
        return outcome


def _run_partly_failing(action: BulkAction, stubs: list[StubModel]) -> BulkResult:
    request = RequestFactory().post("/stubs")
    request.user = make_staff_user()
    ctx = PanelContext(
        request=request,
        instance=None,
        base_url="/stubs",
        name="",
        config=SectionConfigBase,
        page_url="/stubs",
    )
    queryset = StubModel.objects.filter(pk__in=[stub.pk for stub in stubs]).order_by(
        "pk"
    )
    result = action.execute(ctx, queryset, {})
    assert isinstance(result, BulkResult)
    return result


def test_declared_failure_exception_becomes_failed_entry(
    mock_site_context: Site,
) -> None:
    class _Action(_PartlyFailingBulkAction):
        failure_exceptions = (ValueError,)

    stubs = [make_stub(name="ok"), make_stub(name="boom")]

    result = _run_partly_failing(_Action(), stubs)

    assert result.changed == 1
    assert [(e.row_label, e.status, e.reason) for e in result.entries] == [
        ("boom", "failed", FAILED_REASON)
    ]
    assert "secret detail" not in str(result.to_json())


def test_failure_reason_hook_gives_a_failed_row_its_own_reason(
    mock_site_context: Site,
) -> None:
    """A failed row used to carry the fixed default reason whatever the action
    wanted to say; an action overriding `failure_reason` now supplies it."""
    custom = "could not be changed because it is locked"

    class _Action(_PartlyFailingBulkAction):
        failure_exceptions = (ValueError,)

        def failure_reason(
            self, exc: Exception, cleaned_data: dict[str, object]
        ) -> str:
            return custom

    stubs = [make_stub(name="ok"), make_stub(name="boom")]

    result = _run_partly_failing(_Action(), stubs)

    assert [(e.row_label, e.status, e.reason) for e in result.entries] == [
        ("boom", "failed", custom)
    ]
    assert [
        (c.status, c.reason, c.count) for c in result.counts if c.status == "failed"
    ] == [("failed", custom, 1)]
    assert _Action().result_line(BulkCount("failed", custom, 2)) == f"2 {custom}."
    assert "secret detail" not in str(result.to_json())


def test_result_names_the_rows_that_failed(mock_site_context: Site) -> None:
    class _Action(_PartlyFailingBulkAction):
        failure_exceptions = (ValueError,)

    stubs = [make_stub(name="ok"), make_stub(name="boom")]
    request = RequestFactory().post(
        "/stubs/__actions/stub_bulk",
        {
            "mode": "keys",
            "keys": [str(stub.pk) for stub in stubs],
            "confirmed": "1",
            "expected_count": "2",
        },
        HTTP_HX_REQUEST="true",
    )
    request.user = make_staff_user()
    panel = StubDataTablePanel(
        PanelContext(
            request=request,
            instance=None,
            base_url="/stubs",
            name="",
            config=SectionConfigBase,
            page_url="/stubs",
        )
    )

    response = _handle_action(request, _ResolvedAction(_Action(), panel.ctx), panel)

    assert isinstance(response, HttpResponse)
    content = response.content.decode()
    assert "1 could not be changed." in content
    assert f"boom: {FAILED_REASON}" in content
    assert "ok:" not in content


@pytest.mark.parametrize(
    ("item", "line"),
    [
        (BulkCount("skipped", "already processed", 1), "1 was already processed."),
        (BulkCount("skipped", "already processed", 3), "3 were already processed."),
        (BulkCount("failed", FAILED_REASON, 1), "1 could not be changed."),
        (BulkCount("failed", FAILED_REASON, 2), "2 could not be changed."),
    ],
)
def test_a_result_line_reads_as_a_sentence(item: BulkCount, line: str) -> None:
    assert StubBulkAction().result_line(item) == line


def test_undeclared_exception_propagates(mock_site_context: Site) -> None:
    stubs = [make_stub(name="boom")]

    with pytest.raises(ValueError, match="secret detail"):
        _run_partly_failing(_PartlyFailingBulkAction(), stubs)


@pytest.mark.django_db(transaction=True)
def test_each_apply_runs_in_its_own_transaction(mock_site_context: Site) -> None:
    class _Action(_PartlyFailingBulkAction):
        failure_exceptions = (ValueError,)

    stubs = [make_stub(name="a"), make_stub(name="b"), make_stub(name="boom")]

    _run_partly_failing(_Action(), stubs)

    inactive = set(
        StubModel.objects.filter(is_active=False).values_list("name", flat=True)
    )
    assert inactive == {"a", "b"}


def test_bulk_result_round_trips_through_json() -> None:
    result = BulkResult(
        counts=[BulkCount("changed", "", 2), BulkCount("skipped", "already", 1)],
        entries=[BulkResultEntry("7", "row", "skipped", "already")],
        left_out=3,
    )

    assert BulkResult.from_json(json.loads(json.dumps(result.to_json()))) == result


def _post_background_confirm(
    htmx: bool,
) -> tuple[HttpResponse, StubDataTablePanel, HttpRequest]:
    class _BackgroundAction(StubBulkAction):
        def execute(
            self,
            ctx: PanelContext,
            queryset: QuerySet,
            cleaned_data: dict[str, object],
        ) -> BackgroundRun:
            return BackgroundRun("/runs/1/status")

    stub = make_stub(name="row-x")
    data = {
        "mode": "keys",
        "keys": [str(stub.pk)],
        "confirmed": "1",
        "expected_count": "1",
    }
    headers = {"HTTP_HX_REQUEST": "true"} if htmx else {}
    request = RequestFactory().post(
        "/stubs/__actions/stub_bulk?stub-page=2", data, **headers
    )
    request.user = make_staff_user()
    request.session = {}
    request._messages = FallbackStorage(request)
    panel = StubDataTablePanel(
        PanelContext(
            request=request,
            instance=None,
            base_url="/stubs",
            name="",
            config=SectionConfigBase,
            page_url="/stubs",
        )
    )
    response = _handle_action(
        request, _ResolvedAction(_BackgroundAction(), panel.ctx), panel
    )
    assert isinstance(response, HttpResponse)
    return response, panel, request


def test_background_run_over_htmx_closes_the_modal_and_starts_polling(
    mock_site_context: Site,
) -> None:
    response, panel, _request = _post_background_confirm(htmx=True)

    assert response.status_code == 204
    assert "HX-Redirect" not in response
    assert json.loads(response["HX-Trigger"]) == {
        "closeModal": {},
        "bulkRunStarted": {
            "region": panel.region_id,
            "action": StubBulkAction.action_name,
            "label": StubBulkAction.label,
            "status_url": "/runs/1/status",
        },
    }


def test_background_run_without_javascript_returns_to_the_table_with_a_flash(
    mock_site_context: Site,
) -> None:
    response, _panel, request = _post_background_confirm(htmx=False)

    assert (response.status_code, response["Location"]) == (
        303,
        "/stubs?stub-page=2",
    )
    (message,) = get_messages(request)
    assert str(message).startswith(f"{StubBulkAction.label} ")


@pytest.mark.parametrize("htmx", [True, False])
def test_confirm_form_carries_table_state(mock_site_context: Site, htmx: bool) -> None:
    """The confirm POST must carry the table's query on to the redirect, so
    confirming doesn't reset the page, sort and filters."""
    stub = make_stub(name="row-x")
    path = _action_path(stub.pk)
    query = "?stub-page=1&stub-sort=-name"
    headers = {"HTTP_HX_REQUEST": "true"} if htmx else {}
    request = RequestFactory().post(
        f"/test-panel/framework/{path}{query}",
        {"mode": "keys", "keys": [str(stub.pk)]},
        **headers,
    )
    request.user = make_staff_user()

    response = call_view(request, path)

    document = lxml.html.fromstring(response.content.decode())
    (form,) = [
        form
        for form in document.cssselect("form")
        if form.cssselect("input[name='confirmed']")
    ]
    expected_action = f"/test-panel/framework/{path}{query}"
    assert form.get("action") == expected_action
    assert form.get("hx-post") == expected_action
    if not htmx:
        (cancel,) = document.cssselect("[data-modal-footer] a")
        expected_cancel = f"/test-panel/framework/{_panel_path(stub.pk)}{query}"
        assert cancel.get("href") == expected_cancel


def test_plain_post_renders_the_confirmation_in_the_open_modal_over_the_page(
    mock_site_context: Site,
) -> None:
    stub = make_stub(name="row-x")

    response = fetch(
        _action_path(stub.pk),
        method="post",
        data={"mode": "keys", "keys": [str(stub.pk)]},
    )

    assert response.status_code == 200
    document = lxml.html.fromstring(response.content.decode())
    (modal,) = document.cssselect("dialog#app-modal")
    assert modal.get("open") is not None
    (body,) = modal.cssselect("#app-modal-body")
    assert body.cssselect("header #app-modal-title")
    (close,) = body.cssselect("header a[href]")
    assert close.get("aria-label")
    assert (
        close.get("href").rstrip("?") == f"/test-panel/framework/{_panel_path(stub.pk)}"
    )
    # The page the action came from renders behind the modal.
    main = document.cssselect("#main-content")[0]
    assert main.cssselect("[data-table-region]")
    assert not main.cssselect("[data-modal-scroll]")


def test_plain_post_error_is_full_page_422(mock_site_context: Site) -> None:
    stub = make_stub(name="row-x")

    response = fetch(_action_path(stub.pk), method="post", data={"mode": "keys"})

    content = response.content.decode()
    assert response.status_code == 422
    assert lxml.html.fromstring(content).cssselect("#bulk-confirm-reason")
    assert "<html" in content.lower()


def test_ticked_rows_that_no_longer_resolve_are_a_404_dialog_for_htmx(
    mock_site_context: Site,
) -> None:
    """Keys were ticked, so this is not an empty selection: the rows left the
    user's scope after the page loaded, which the unavailable dialog says."""
    stub = make_stub(name="row-x")
    gone = make_stub(name="row-gone")
    gone_pk = gone.pk
    gone.delete()

    response = fetch(
        _action_path(stub.pk),
        method="post",
        data={"mode": "keys", "keys": [str(gone_pk)]},
        htmx=True,
    )

    assert response.status_code == 404
    assert lxml.html.fromstring(response.content.decode()).cssselect(
        "[data-testid='action-unavailable']"
    )


def test_ticked_rows_that_no_longer_resolve_are_a_plain_404(
    mock_site_context: Site,
) -> None:
    stub = make_stub(name="row-x")
    gone = make_stub(name="row-gone")
    gone_pk = gone.pk
    gone.delete()

    with pytest.raises(Http404):
        fetch(
            _action_path(stub.pk),
            method="post",
            data={"mode": "keys", "keys": [str(gone_pk)]},
        )


def test_htmx_post_renders_modal_confirmation(mock_site_context: Site) -> None:
    stub = make_stub(name="row-x")

    response = fetch(
        _action_path(stub.pk),
        method="post",
        data={"mode": "keys", "keys": [str(stub.pk)]},
        htmx=True,
    )

    content = response.content.decode()
    assert response.status_code == 200
    assert "<html" not in content.lower()
    assert _title(lxml.html.fromstring(content)) == "Mark processed 1 stub model?"


# -- classification, skip counts and the guarded confirm --------------------


def _classified_post(
    stubs: list[StubModel], **extra: object
) -> tuple[str, dict[str, object]]:
    path = _action_path(stubs[0].pk, "stub_classifying_bulk")
    data: dict[str, object] = {
        "mode": "keys",
        "keys": [str(stub.pk) for stub in stubs],
        **extra,
    }
    return path, data


def test_confirmation_shows_changed_and_skipped_counts(
    mock_site_context: Site,
) -> None:
    stubs = [make_stub(name=f"row-{i}", is_active=i >= 2) for i in range(5)]
    path, data = _classified_post(stubs)

    response = fetch(path, method="post", data=data, htmx=True)

    document = lxml.html.fromstring(response.content.decode())
    assert response.status_code == 200
    (body,) = document.cssselect("[data-modal-scroll]")
    (skip,) = body.cssselect("li")
    assert skip.text_content().split()[0] == "2"
    assert "already processed" in skip.text_content()


def test_the_confirmation_title_counts_the_rows_that_will_change(
    mock_site_context: Site,
) -> None:
    stubs = [make_stub(name=f"row-{i}", is_active=i >= 2) for i in range(5)]
    path, data = _classified_post(stubs)

    response = fetch(path, method="post", data=data, htmx=True)

    (title,) = lxml.html.fromstring(response.content.decode()).cssselect("h2")
    assert "3" in title.text_content().split()


def test_confirmation_uses_singular_verb_for_one_skip(mock_site_context: Site) -> None:
    stubs = [make_stub(name="row-a", is_active=False), make_stub(name="row-b")]
    path, data = _classified_post(stubs)

    response = fetch(path, method="post", data=data, htmx=True)

    document = lxml.html.fromstring(response.content.decode())
    (skip,) = document.cssselect("[data-modal-scroll] li")
    assert skip.text_content().split()[:2] == ["1", "is"]
    assert "already processed" in skip.text_content()


def test_confirm_is_disabled_when_nothing_would_change(
    mock_site_context: Site,
) -> None:
    stubs = [make_stub(name=f"row-{i}", is_active=False) for i in range(2)]
    path, data = _classified_post(stubs)

    response = fetch(path, method="post", data=data, htmx=True)

    document = lxml.html.fromstring(response.content.decode())
    (submit,) = document.cssselect("form button[type='submit']")
    assert submit.get("disabled") is not None
    # One warning callout says nothing will change and lists why; the dialog
    # has no "Mark 0 processed" sentence or title beside it.
    (reason,) = document.cssselect("#bulk-confirm-reason")
    assert reason.get("data-tone") == "warning"
    assert submit.get("aria-describedby") == "bulk-confirm-reason"
    (skip,) = reason.cssselect("[data-skip-reasons] li")
    assert skip.text_content().split()[0] == "2"
    assert "already processed" in skip.text_content()
    assert document.cssselect("ul") == reason.cssselect("ul")
    assert "0" not in document.text_content().split()


def test_confirm_is_enabled_when_something_would_change(
    mock_site_context: Site,
) -> None:
    stubs = [make_stub(name="row-a"), make_stub(name="row-b", is_active=False)]
    path, data = _classified_post(stubs)

    response = fetch(path, method="post", data=data, htmx=True)

    document = lxml.html.fromstring(response.content.decode())
    (submit,) = document.cssselect("form button[type='submit']")
    assert submit.get("disabled") is None


def test_confirmation_carries_expected_count_to_the_confirm_form(
    mock_site_context: Site,
) -> None:
    stubs = [make_stub(name=f"row-{i}") for i in range(3)]

    response = fetch(
        _action_path(stubs[0].pk),
        method="post",
        data={"mode": "keys", "keys": [str(stub.pk) for stub in stubs]},
        htmx=True,
    )

    document = lxml.html.fromstring(response.content.decode())
    (field,) = document.cssselect("input[name='expected_count']")
    assert field.get("value") == "3"


def test_confirmed_post_without_expected_count_is_422(mock_site_context: Site) -> None:
    stub = make_stub(name="row-x")

    response = fetch(
        _action_path(stub.pk),
        method="post",
        data={"mode": "keys", "keys": [str(stub.pk)], "confirmed": "1"},
        htmx=True,
    )

    assert response.status_code == 422
    assert StubModel.objects.filter(is_active=True).exists()


def test_confirmed_post_with_non_integer_expected_count_is_422(
    mock_site_context: Site,
) -> None:
    stub = make_stub(name="row-x")

    response = fetch(
        _action_path(stub.pk),
        method="post",
        data={
            "mode": "keys",
            "keys": [str(stub.pk)],
            "confirmed": "1",
            "expected_count": "many",
        },
        htmx=True,
    )

    assert response.status_code == 422
    assert StubModel.objects.filter(is_active=True).exists()


def test_expected_count_mismatch_is_422_and_changes_nothing(
    mock_site_context: Site,
) -> None:
    stubs = [make_stub(name=f"row-{i}") for i in range(3)]
    path, data = _classified_post(stubs, confirmed="1", expected_count="2")

    response = fetch(path, method="post", data=data, htmx=True)

    content = response.content.decode()
    assert response.status_code == 422
    document = lxml.html.fromstring(content)
    assert _title(document) == "Mark 3 processed?"
    (notice,) = document.cssselect("[data-modal-scroll] [data-tone='warning']")
    assert notice.text_content().strip()
    (field,) = document.cssselect("input[name='expected_count']")
    assert field.get("value") == "3"
    assert StubModel.objects.filter(is_active=True).count() == 3


def test_confirmed_post_with_matching_expected_count_runs(
    mock_site_context: Site,
) -> None:
    stubs = [make_stub(name=f"row-{i}") for i in range(3)]
    path, data = _classified_post(stubs, confirmed="1", expected_count="3")

    response = fetch(path, method="post", data=data, htmx=True)

    assert response.status_code == 200
    assert "3 stub models changed." in response.content.decode()
    assert not StubModel.objects.filter(is_active=True).exists()


def test_confirmed_post_that_would_change_nothing_is_422(
    mock_site_context: Site,
) -> None:
    stubs = [make_stub(name=f"row-{i}", is_active=False) for i in range(2)]
    path, data = _classified_post(stubs, confirmed="1", expected_count="2")

    response = fetch(path, method="post", data=data, htmx=True)

    assert response.status_code == 422
    document = lxml.html.fromstring(response.content.decode())
    assert document.cssselect("#bulk-confirm-reason")
    assert not document.cssselect("#bulk-result-headline")


def test_plain_post_confirmation_shows_skip_counts(mock_site_context: Site) -> None:
    stubs = [make_stub(name="row-a"), make_stub(name="row-b", is_active=False)]
    path, data = _classified_post(stubs)

    response = fetch(path, method="post", data=data)

    content = response.content.decode()
    assert "<html" in content.lower()
    (skip,) = lxml.html.fromstring(content).cssselect("[data-modal-scroll] li")
    assert skip.text_content().split()[:2] == ["1", "is"]
    assert "already processed" in skip.text_content()


# -- rendering ---------------------------------------------------------


def test_only_permitted_bulk_actions_render_in_the_bar(mock_site_context: Site) -> None:
    stub = make_stub(name="row-x")

    html = fetch(_panel_path(stub.pk)).content.decode()

    assert 'name="keys"' in html
    assert "Mark processed" in html
    assert "Forbidden bulk action" not in html


def test_selection_ui_hidden_without_permitted_actions(mock_site_context: Site) -> None:
    stub = make_stub(name="row-x")

    html = fetch(f"stubs/{stub.pk}/__tabs/pair").content.decode()

    document = lxml.html.fromstring(html)
    (table_b,) = document.cssselect("#b-table")
    assert table_b.cssselect('input[name="keys"]') == []
    assert table_b.cssselect('[aria-live="polite"]') == []


# -- recorded runs and their status route ---------------------------------


class ResolverError(Exception):
    """Raised by a stand-in resolver to prove the exception propagates."""


def returns_non_site(request: HttpRequest) -> RequestSite:
    return RequestSite(request)


def raises_resolver_error(request: HttpRequest) -> Site:
    raise ResolverError


RECORDED_PATH = f"{StubRecordedBulkAction.__module__}.StubRecordedBulkAction"


def _recorded_run(
    site: Site, requester: object, *stubs: StubModel, **fields: object
) -> BulkActionRun:
    fields.setdefault("action_path", RECORDED_PATH)
    fields.setdefault("table_key", "stubs")
    fields.setdefault("action_name", "stub_recorded")
    return cast(
        BulkActionRun,
        BulkActionRun.objects.create(
            site=site,
            requested_by=requester,
            keys=[str(stub.pk) for stub in stubs],
            **fields,
        ),
    )


def _poll(run: BulkActionRun, user: object | None = None):
    path = f"stubs/__runs/{run.pk}"
    request = make_request(path, htmx=True)
    request.user = run.requested_by if user is None else user
    return call_view(request, path)


def _text(response: HttpResponse) -> str:
    return " ".join(
        lxml.html.fromstring(response.content.decode()).text_content().split()
    )


def _confirm_recorded(
    stubs: tuple[StubModel, ...], *, confirmed: bool = True
) -> HttpResponse:
    path = "stubs/__actions/stub_recorded"
    data = {"mode": "keys", "keys": [str(stub.pk) for stub in stubs]}
    if confirmed:
        data |= {"confirmed": "1", "expected_count": str(len(stubs))}
    response = call_view(make_request(path, method="post", data=data, htmx=True), path)
    assert isinstance(response, HttpResponse)
    return response


@pytest.fixture
def two_stubs(mock_site_context: Site) -> tuple[StubModel, StubModel]:
    return make_stub(name="row-a"), make_stub(name="row-b")


@pytest.fixture(autouse=True)
def _clear_shown_log():
    StubRecordedBulkAction.shown.clear()
    yield
    StubRecordedBulkAction.shown.clear()


def test_confirming_a_recorded_action_above_the_threshold_queues_a_run_and_polls_it(
    two_stubs: tuple[StubModel, StubModel], settings
) -> None:
    settings.BULK_BACKGROUND_THRESHOLD = 1

    response = _confirm_recorded(two_stubs)

    run = BulkActionRun.objects.get()
    # The test task backend runs the queued task at once, so the run is
    # already done by the time the request answers.
    assert (response.status_code, run.status, run.scope) == (
        204,
        RunStatus.DONE,
        None,
    )
    assert run.action_path == RECORDED_PATH
    assert sorted(run.keys) == sorted(str(stub.pk) for stub in two_stubs)
    assert json.loads(response["HX-Trigger"])["bulkRunStarted"]["status_url"] == (
        f"/test-panel/framework/stubs/__runs/{run.pk}"
    )
    assert "2 stub models changed." in _text(_poll(run))


def test_a_recorded_run_records_the_sections_scope(
    two_stubs: tuple[StubModel, StubModel], settings
) -> None:
    settings.BULK_BACKGROUND_THRESHOLD = 1
    scope = make_stub(name="the-scope")
    RecordingCapabilityConfig.reset(scope=scope)

    _confirm_recorded(two_stubs)

    assert BulkActionRun.objects.get().scope == scope


def test_a_confirmed_bulk_action_records_its_run_under_the_requests_site(
    two_stubs: tuple[StubModel, StubModel], mock_site_context: Site
) -> None:
    _confirm_recorded(two_stubs)

    assert BulkActionRun.objects.get().site == mock_site_context


@pytest.mark.parametrize("confirmed", [False, True], ids=["preview", "confirm"])
def test_a_resolver_returning_no_site_answers_422_and_records_no_run(
    two_stubs: tuple[StubModel, StubModel],
    settings: SettingsWrapper,
    confirmed: bool,
) -> None:
    settings.PANEL_FRAMEWORK_SITE_RESOLVER = f"{__name__}.returns_non_site"

    response = _confirm_recorded(two_stubs, confirmed=confirmed)

    assert response.status_code == 422
    assert NO_SITE_ERROR in _text(response)
    assert not BulkActionRun.objects.exists()


@override_settings(SITE_ID=None, ALLOWED_HOSTS=["*"])
def test_an_unknown_host_under_the_default_resolver_answers_422_and_records_no_run(
    settings: SettingsWrapper,
) -> None:
    del settings.PANEL_FRAMEWORK_SITE_RESOLVER
    # A host may refuse to render anything for a host it has no site for, in
    # its context processors. Without them the framework's own answer
    # is what renders.
    templates = copy.deepcopy(settings.TEMPLATES)
    for engine in templates:
        processors = engine.get("OPTIONS", {}).get("context_processors", [])
        engine["OPTIONS"]["context_processors"] = [
            path for path in processors if path.startswith("django.")
        ]
    settings.TEMPLATES = templates
    stub = make_stub()
    path = "stubs/__actions/stub_recorded"
    data = {
        "mode": "keys",
        "keys": [str(stub.pk)],
        "confirmed": "1",
        "expected_count": "1",
    }
    request = RequestFactory().post(
        f"/test-panel/framework/{path}",
        data,
        HTTP_HX_REQUEST="true",
        HTTP_HOST="unknown.test",
    )
    request.user = make_staff_user(make_site("Other", "other.test"))

    response = call_view(request, path)

    assert isinstance(response, HttpResponse)
    assert response.status_code == 422
    assert not BulkActionRun.objects.exists()


def _execute_recorded(request: HttpRequest) -> None:
    ctx = PanelContext(
        request=request,
        instance=None,
        base_url="/test-panel/framework/stubs",
        name="",
        config=SectionConfigBase,
    )
    StubRecordedBulkAction().execute(ctx, StubModel.objects.all(), {})


def test_executing_a_recorded_action_with_no_site_is_denied(
    two_stubs: tuple[StubModel, StubModel],
    mock_site_context: Site,
    settings: SettingsWrapper,
) -> None:
    settings.PANEL_FRAMEWORK_SITE_RESOLVER = f"{__name__}.returns_non_site"
    request = RequestFactory().post("/")
    request.user = make_staff_user(mock_site_context)

    with pytest.raises(PermissionDenied):
        _execute_recorded(request)

    assert not BulkActionRun.objects.exists()


def test_executing_a_recorded_action_for_an_anonymous_user_is_denied(
    two_stubs: tuple[StubModel, StubModel],
) -> None:
    request = RequestFactory().post("/")
    request.user = AnonymousUser()

    with pytest.raises(PermissionDenied):
        _execute_recorded(request)

    assert not BulkActionRun.objects.exists()


def test_a_resolver_that_raises_propagates_and_records_no_run(
    two_stubs: tuple[StubModel, StubModel], settings: SettingsWrapper
) -> None:
    settings.PANEL_FRAMEWORK_SITE_RESOLVER = f"{__name__}.raises_resolver_error"

    with pytest.raises(ResolverError):
        _confirm_recorded(two_stubs)

    assert not BulkActionRun.objects.exists()


def test_confirming_a_recorded_action_below_the_threshold_runs_it_inline(
    two_stubs: tuple[StubModel, StubModel],
    mock_site_context: Site,
) -> None:
    response = _confirm_recorded(two_stubs)

    run = BulkActionRun.objects.get()
    assert (response.status_code, run.status) == (200, RunStatus.DONE)
    assert "2 stub models changed." in _text(response)
    assert not StubModel.objects.filter(is_active=True).exists()


@pytest.mark.parametrize("status", [RunStatus.QUEUED, RunStatus.RUNNING])
def test_an_unfinished_run_answers_204(
    two_stubs: tuple[StubModel, StubModel], status: str, mock_site_context: Site
) -> None:
    run = _recorded_run(mock_site_context, make_staff_user(), *two_stubs, status=status)

    response = _poll(run)

    assert (response.status_code, response.content) == (204, b"")
    assert StubRecordedBulkAction.shown == []


def test_a_finished_run_answers_the_result_modal_and_refreshes_the_table(
    two_stubs: tuple[StubModel, StubModel], mock_site_context: Site
) -> None:
    run = _recorded_run(mock_site_context, make_staff_user(), *two_stubs)
    run_bulk_action(str(run.pk), mock_site_context.pk)

    response = _poll(run)

    assert response.status_code == 200
    assert "2 stub models changed." in _text(response)
    assert json.loads(response["HX-Trigger"]) == {"itemChanged": {"ids": []}}
    assert StubRecordedBulkAction.shown == [run.pk]


def test_a_failed_run_answers_a_modal_saying_where_it_stopped(
    two_stubs: tuple[StubModel, StubModel],
    mock_site_context: Site,
) -> None:
    run = _recorded_run(
        mock_site_context,
        make_staff_user(),
        *two_stubs,
        status=RunStatus.FAILED,
        processed_count=1,
        error_message="Unexpected error.",
    )

    response = _poll(run)

    text = _text(response)
    assert "Stopped after 1 of 2 stub models." in text
    assert "Unexpected error." in text
    assert json.loads(response["HX-Trigger"]) == {"itemChanged": {"ids": []}}


def test_a_finished_run_of_a_removed_action_answers_its_summary(
    two_stubs: tuple[StubModel, StubModel],
    mock_site_context: Site,
) -> None:
    """The poll used to look the action up unguarded and 500 once it was
    renamed or removed."""
    run = _recorded_run(
        mock_site_context,
        make_staff_user(),
        *two_stubs,
        action_path="nowhere.RenamedAway",
        action_name="renamed_away",
        status=RunStatus.DONE,
        result=BulkResult(
            counts=[BulkCount("changed", "", 2)], entries=[], left_out=0
        ).to_json(),
    )

    response = _poll(run)

    assert response.status_code == 200
    assert "Renamed away finished: 2 rows changed." in _text(response)


def test_a_run_is_a_404_for_another_user(
    two_stubs: tuple[StubModel, StubModel],
    mock_site_context: Site,
) -> None:
    run = _recorded_run(
        mock_site_context, make_staff_user(), *two_stubs, status=RunStatus.DONE
    )

    response = _poll(run, user=make_staff_user())

    assert response.status_code == 404


def test_a_run_is_a_404_for_an_anonymous_visitor(
    two_stubs: tuple[StubModel, StubModel],
    mock_site_context: Site,
) -> None:
    run = _recorded_run(
        mock_site_context, make_staff_user(), *two_stubs, status=RunStatus.DONE
    )

    response = _poll(run, user=AnonymousUser())

    assert response.status_code == 404


def test_a_run_of_another_scope_is_a_404(
    two_stubs: tuple[StubModel, StubModel],
    mock_site_context: Site,
) -> None:
    run = _recorded_run(
        mock_site_context,
        make_staff_user(),
        *two_stubs,
        status=RunStatus.DONE,
        scope=make_stub(),
    )

    response = _poll(run)

    assert response.status_code == 404


def test_a_run_of_another_table_is_a_404(
    two_stubs: tuple[StubModel, StubModel],
    mock_site_context: Site,
) -> None:
    run = _recorded_run(
        mock_site_context,
        make_staff_user(),
        *two_stubs,
        status=RunStatus.DONE,
        table_key="elsewhere",
    )

    response = _poll(run)

    assert response.status_code == 404


def test_a_malformed_run_id_is_a_404_with_the_unavailable_fragment(
    mock_site_context: Site,
) -> None:
    path = "stubs/__runs/not-a-uuid"

    response = call_view(make_request(path, htmx=True), path)

    assert response.status_code == 404
    assert lxml.html.fromstring(response.content.decode()).cssselect(
        "[data-testid='action-unavailable']"
    )


def test_a_runs_segment_that_is_not_last_is_a_404(mock_site_context: Site) -> None:
    path = f"stubs/__runs/{uuid.uuid4()}/__actions/stub_bulk"

    with pytest.raises(Http404):
        call_view(make_request(path), path)


def _render_confirmation(**extra: object) -> lxml.html.HtmlElement:
    request = RequestFactory().post("/bulk")
    context: dict[str, object] = {
        "title": "Process 2?",
        "action": StubBulkAction(),
        "action_url": "/bulk",
        "selection": Selection(mode="keys", keys=["a"]),
        "count": 2,
        "noun": "rows",
        "error": "",
        "notice": "",
        "wording": None,
        "expected_count": 2,
        "confirm_disabled": False,
        "confirm_disabled_reason": "",
        "form": None,
    }
    context.update(extra)
    return lxml.html.fromstring(
        render_to_string(
            "panel_framework/partials/bulk_confirmation.html", context, request=request
        )
    )


def test_a_disabled_confirm_is_named_by_the_element_holding_its_reason(
    mock_site_context: Site,
) -> None:
    document = _render_confirmation(
        confirm_disabled=True,
        error="Choose a destination first.",
        confirm_disabled_reason="Choose a destination first.",
    )

    (submit,) = document.cssselect("form button[type='submit']")
    assert submit.get("disabled") is not None
    reason = document.get_element_by_id(submit.get("aria-describedby"))
    assert "Choose a destination first." in reason.text_content()
    assert document.cssselect("[data-modal-scroll] #bulk-confirm-reason")
    assert not document.cssselect("footer #bulk-confirm-reason")
    assert document.text_content().count("Choose a destination first.") == 1


def test_a_notice_is_not_an_alert(mock_site_context: Site) -> None:
    document = _render_confirmation(notice="The selection changed.")

    (notice,) = [
        el for el in document.iter() if "The selection changed." in (el.text or "")
    ]
    assert notice.getparent().get("role") is None
    assert notice.get("role") is None


class _PermittedStubAction(PermittedBulkAction[AbstractBaseUser]):
    """Changes the active stub rows a scope names, skips inactive ones."""

    label = "Retire"
    action_name = "retire"
    table_key = "permitted_stubs"
    capability = "retire"
    unchanged_reason = "already retired"
    noun_model = StubModel
    scope_seen: object = None

    def scope_for_request(self, request: HttpRequest) -> Model | None:
        return StubModel(name="scope")

    def permitted(
        self,
        user: AbstractBaseUser | AnonymousUser,
        scope: Model | None,
        queryset: QuerySet,
        cleaned_data: dict[str, object],
    ) -> QuerySet:
        type(self).scope_seen = scope
        return queryset.exclude(name__startswith="locked")

    def skip_reason(self, obj: Model, cleaned_data: dict[str, object]) -> str | None:
        return None if cast(StubModel, obj).is_active else self.unchanged_reason

    def perform(
        self, obj: Model, cleaned_data: dict[str, object], actor: AbstractBaseUser
    ) -> bool:
        return cast(StubModel, obj).is_active

    def sentence(self, count: int, cleaned_data: dict[str, object]) -> str:
        return f"Retire {count} rows."

    def consequences(
        self,
        queryset: QuerySet,
        classified: dict[str, BulkOutcome] | None,
        cleaned_data: dict[str, object],
    ) -> list[str]:
        return ["They stay retired."]


def _post_request() -> HttpRequest:
    request = RequestFactory().post("/stubs")
    request.user = AnonymousUser()
    return request


@pytest.fixture
def restore_registry() -> object:
    saved = dict(BULK_ACTIONS)
    yield
    BULK_ACTIONS.clear()
    BULK_ACTIONS.update(saved)


def _permitted_classification(
    mock_site_context: Site,
) -> tuple[_PermittedStubAction, dict[str, BulkOutcome], dict[str, StubModel]]:
    rows = {
        "open": make_stub(name="open"),
        "retired": make_stub(name="retired", is_active=False),
        "locked": make_stub(name="locked-row"),
    }
    action = _PermittedStubAction()
    classified = action.classify_all(
        _post_request(),
        StubModel.objects.filter(pk__in=[row.pk for row in rows.values()]),
        {},
    )
    assert classified is not None
    return action, classified, rows


def test_a_permitted_action_classifies_changed_and_skipped_rows(
    mock_site_context: Site,
) -> None:
    action, classified, rows = _permitted_classification(mock_site_context)

    assert classified[str(rows["open"].pk)] == BulkOutcome("changed")
    assert classified[str(rows["retired"].pk)] == BulkOutcome(
        "skipped", "already retired"
    )
    assert classified[str(rows["locked"].pk)] == BulkOutcome(
        "skipped", action.not_permitted_reason()
    )
    assert action.changed_count(classified) == 1
    assert action.changed_keys(classified) == [str(rows["open"].pk)]


def test_the_scope_for_the_request_reaches_permitted(mock_site_context: Site) -> None:
    _PermittedStubAction.scope_seen = None

    _permitted_classification(mock_site_context)

    scope = _PermittedStubAction.scope_seen
    assert isinstance(scope, StubModel)
    assert scope.name == "scope"


def test_scope_for_request_has_no_default() -> None:
    class Unscoped(PermittedBulkAction[AbstractBaseUser]):
        noun_model = StubModel

    with pytest.raises(NotImplementedError):
        Unscoped().scope_for_request(RequestFactory().post("/stubs"))


def test_apply_reports_changed_and_the_unchanged_reason(
    mock_site_context: Site,
) -> None:
    action, _classified, rows = _permitted_classification(mock_site_context)
    user = AnonymousUser()

    assert action.apply(user, rows["open"], {}) == BulkOutcome("changed")
    assert action.apply(user, rows["retired"], {}) == BulkOutcome(
        "skipped", "already retired"
    )
    assert action.apply(user, rows["locked"], {}) == BulkOutcome(
        "skipped", action.not_permitted_reason()
    )


def test_the_sentence_title_and_consequences_word_the_confirmation(
    mock_site_context: Site,
) -> None:
    action, classified, _rows = _permitted_classification(mock_site_context)
    request = _post_request()

    wording = action.confirmation_wording(
        request, StubModel.objects.all(), classified, {}
    )

    assert wording.sentence == "Retire 1 rows."
    assert action.confirmation_title(1, {}) == "Retire 1 rows?"
    assert wording.consequences == ["They stay retired."]
    assert wording.skip_lines == [
        "1 is already retired and will be skipped.",
        "1 is not yours to change and will be skipped.",
    ]
    assert action.result_line(
        BulkCount(status="skipped", reason=action.not_permitted_reason(), count=1)
    ) == ("1 was not yours to change.")


def test_a_skip_reason_is_worded_in_both_tenses() -> None:
    action = _PermittedStubAction()
    item = BulkCount(status="skipped", reason="already retired", count=2)

    assert action.confirmation_skip_line(item) == (
        "2 are already retired and will be skipped."
    )
    assert action.result_line(item) == "2 were already retired."


def test_overridden_skip_wording_replaces_both_tenses() -> None:
    class Reworded(_PermittedStubAction):
        def confirmation_skip_line(self, item: BulkCount) -> str:
            return f"{item.count} rows need no change."

        def result_line(self, item: BulkCount) -> str:
            return f"{item.count} rows needed no change."

    item = BulkCount(status="skipped", reason="already retired", count=3)

    assert Reworded().confirmation_skip_line(item) == "3 rows need no change."
    assert Reworded().result_line(item) == "3 rows needed no change."


@pytest.mark.parametrize(
    ("skip_lines", "consequences", "items", "paragraphs"),
    [
        (["Skipped."], ["First.", "Second."], ["Skipped.", "First.", "Second."], []),
        ([], ["First.", "Second."], ["First.", "Second."], []),
        (["Skipped."], [], ["Skipped."], []),
        ([], ["Only."], [], ["Only."]),
    ],
)
def test_a_confirmation_lists_its_skip_lines_and_consequences_together(
    skip_lines: list[str],
    consequences: list[str],
    items: list[str],
    paragraphs: list[str],
) -> None:
    html = render_to_string(
        "panel_framework/partials/bulk_confirmation_message.html",
        {
            "wording": ConfirmationWording(
                sentence="Retire 1 rows.",
                skip_lines=skip_lines,
                consequences=consequences,
            )
        },
    )

    body = lxml.html.fragment_fromstring(html, create_parent="div")
    assert [li.text_content() for li in body.cssselect("li")] == items
    assert len(body.cssselect("ul")) == (1 if items else 0)
    assert [p.text_content() for p in body.cssselect("p")] == paragraphs


def test_bulk_actions_for_table_lists_one_tables_actions_in_registration_order(
    restore_registry: object,
) -> None:
    class First(_PermittedStubAction):
        action_name = "first"

    class Second(_PermittedStubAction):
        action_name = "second"

    class Elsewhere(_PermittedStubAction):
        table_key = "elsewhere"
        action_name = "elsewhere"

    for cls in (Second, Elsewhere, First):
        register_bulk_action(cls)

    assert [type(a) for a in bulk_actions_for_table("permitted_stubs")] == [
        Second,
        First,
    ]
    assert bulk_actions_for_table("no_such_table") == []


def test_registering_a_table_and_name_twice_overwrites(
    restore_registry: object,
) -> None:
    class Replacement(_PermittedStubAction):
        pass

    register_bulk_action(_PermittedStubAction)
    register_bulk_action(Replacement)

    assert [type(a) for a in bulk_actions_for_table("permitted_stubs")] == [Replacement]


def test_a_bulk_confirmation_form_holds_a_request_error_holder_with_the_run_message(
    mock_site_context: Site,
) -> None:
    """A failed confirm request used to show nothing: the form had no error holder.

    The holder sits in the dialog body, not the footer, so a shown message
    cannot push the buttons out of their row."""
    stub = make_stub(name="row-0")

    response = fetch(
        _action_path(stub.pk),
        method="post",
        data={"keys": [str(stub.pk)]},
        htmx=True,
    )

    document = lxml.html.fromstring(response.content.decode())
    (holder,) = document.cssselect("[data-request-error]")
    # Outside the footer's button row, so a shown message never reflows the buttons.
    assert not document.cssselect("footer [data-request-error]")
    assert not document.cssselect("form [data-request-error]")
    assert holder.get("hidden") is not None
    assert holder.get("tabindex") == "-1"
    # The error callout, so a shown failure looks like every other error.
    assert holder.get("role") == "alert"
    assert holder.cssselect("[data-request-error-text]")
    assert holder.get("data-request-error-message")


def test_a_bulk_picker_form_holds_its_own_request_error_holder(
    mock_site_context: Site,
) -> None:
    """A failed picker refresh ran nothing, so it must not show the run's
    message: the picker form carries a holder and a message of its own."""
    make_stub(name="row-0")
    request = RequestFactory().post(
        "/stubs/__actions/stub_picker",
        {"mode": "all_matching"},
        HTTP_HX_REQUEST="true",
    )
    request.user = make_staff_user()
    panel = _stub_panel(request)

    response = _handle_action(
        request, _ResolvedAction(_PickerBulkAction(), panel.ctx), panel
    )

    assert isinstance(response, HttpResponse)
    document = lxml.html.fromstring(response.content.decode())
    (picker_holder,) = document.cssselect("form[hx-vals] [data-request-error]")
    assert picker_holder.get("hidden") is not None
    assert picker_holder.get("role") == "alert"
    assert picker_holder.get("data-request-error-message")
    run_holders = [
        holder
        for holder in document.cssselect("[data-request-error]")
        if holder is not picker_holder
    ]
    assert len(run_holders) == 1
    assert not list(run_holders[0].iterancestors("form"))
    assert run_holders[0].get("data-request-error-message") != picker_holder.get(
        "data-request-error-message"
    )


def test_a_disabled_confirm_reason_comes_directly_before_the_picker(
    mock_site_context: Site,
) -> None:
    class _Picker(forms.Form):
        cohort = forms.ChoiceField(choices=[("", "---"), ("1", "One")])

    document = _render_confirmation(
        confirm_disabled=True,
        confirm_disabled_reason="Choose a cohort first.",
        form=_Picker(),
    )

    (picker,) = document.cssselect("[data-modal-scroll] form#bulk-picker")
    assert picker.getprevious().get("id") == "bulk-confirm-reason"


# -- a picker with nothing chosen, and a body that does not repeat its title --


def _post_picker_with_status(**data: str) -> tuple[lxml.html.HtmlElement, int]:
    request = RequestFactory().post(
        "/stubs/__actions/stub_picker",
        {"mode": "all_matching", **data},
        HTTP_HX_REQUEST="true",
    )
    request.user = make_staff_user()
    panel = _stub_panel(request)
    response = _handle_action(
        request, _ResolvedAction(_PickerBulkAction(), panel.ctx), panel
    )
    assert isinstance(response, HttpResponse)
    return lxml.html.fromstring(response.content.decode()), response.status_code


def _confirm_button(document: lxml.html.HtmlElement) -> lxml.html.HtmlElement:
    (submit,) = document.cssselect("footer form button[type='submit']")
    return submit


def test_a_pickers_first_confirmation_shows_no_prompt_and_an_enabled_confirm(
    mock_site_context: Site,
) -> None:
    make_stub(name="row-0")

    document, status = _post_picker_with_status()

    assert status == 200
    assert document.cssselect("#bulk-confirm-reason") == []
    assert document.cssselect("[data-modal-scroll] [data-tone='warning']") == []
    assert document.cssselect("[role='alert']:not([data-request-error])") == []
    submit = _confirm_button(document)
    assert submit.get("disabled") is None
    assert submit.get("aria-describedby") is None
    (title,) = document.cssselect("h2")
    assert title.text_content().strip() == "Move to target?"
    assert "1 stub model" in document.text_content()


def test_confirming_a_picker_with_nothing_chosen_answers_with_the_fields_own_error(
    mock_site_context: Site,
) -> None:
    make_stub(name="row-0")

    document, status = _post_picker_with_status(
        confirmed="1", expected_count="1", target=""
    )

    assert status == 422
    (error,) = document.cssselect("[role='alert']:not([data-request-error])")
    assert error.get("id") == "id_target_error"
    assert error.text_content().strip()
    (picker,) = document.cssselect("form[hx-vals]")
    assert error.getparent() is picker
    assert document.cssselect("#bulk-confirm-reason") == []
    assert document.cssselect("[data-modal-scroll] [data-tone='warning']") == []
    assert _confirm_button(document).get("disabled") is None


def test_a_picker_with_a_choice_previews_it_under_the_actions_own_title(
    mock_site_context: Site,
) -> None:
    make_stub(name="row-0")

    document, status = _post_picker_with_status(refresh="1", target="Cohort B")

    assert status == 200
    (title,) = document.cssselect("h2")
    assert title.text_content().strip() == "Move to Cohort B?"
    assert _confirm_button(document).get("disabled") is None


class _ShortTargetForm(forms.Form):
    target = forms.CharField()
    labels = forms.MultipleChoiceField(choices=[("a", "A"), ("b", "B")], required=False)

    def clean_target(self) -> str:
        target: str = self.cleaned_data["target"]
        if len(target) > 5:
            raise forms.ValidationError("A target can be at most 5 characters.")
        return target


class _ShortTargetBulkAction(_PickerBulkAction):
    """A picker whose clean refuses a value that is not empty."""

    action_name = "stub_short_picker"
    form_class = _ShortTargetForm


def _post_short_picker(**data: object) -> tuple[lxml.html.HtmlElement, int]:
    request = RequestFactory().post(
        "/stubs/__actions/stub_short_picker",
        {"mode": "all_matching", **data},
        HTTP_HX_REQUEST="true",
    )
    request.user = make_staff_user()
    panel = _stub_panel(request)
    response = _handle_action(
        request, _ResolvedAction(_ShortTargetBulkAction(), panel.ctx), panel
    )
    assert isinstance(response, HttpResponse)
    return lxml.html.fromstring(response.content.decode()), response.status_code


def test_a_refresh_with_an_invalid_picker_value_keeps_the_value_and_shows_its_error(
    mock_site_context: Site,
) -> None:
    """The refresh used to swap in an empty picker, so the typed text vanished
    and no error showed."""
    make_stub(name="row-0")

    document, status = _post_short_picker(refresh="1", target="too long a target")

    assert status == 422
    (field,) = document.cssselect("form[hx-vals] input[name='target']")
    assert field.get("value") == "too long a target"
    (error,) = document.cssselect("[role='alert']:not([data-request-error])")
    assert error.text_content().strip() == "A target can be at most 5 characters."


def test_a_refresh_with_an_empty_picker_shows_no_error(
    mock_site_context: Site,
) -> None:
    make_stub(name="row-0")

    document, status = _post_short_picker(refresh="1", target="")

    assert status == 200
    assert document.cssselect("[role='alert']:not([data-request-error])") == []
    (field,) = document.cssselect("form[hx-vals] input[name='target']")
    assert field.get("value") is None


class _TwoFieldForm(forms.Form):
    target = forms.CharField()
    days = forms.IntegerField(max_value=10)


class _TwoFieldBulkAction(_PickerBulkAction):
    """A picker that needs two values before it can preview anything."""

    action_name = "stub_two_field_picker"
    form_class = _TwoFieldForm


@pytest.mark.parametrize(
    ("days", "expected_status", "fields_with_an_error"),
    [("", 200, []), ("99", 422, ["id_days_error"])],
    ids=["still_empty", "filled_in_wrongly"],
)
def test_a_refresh_shows_errors_only_on_fields_that_hold_a_value(
    mock_site_context: Site,
    days: str,
    expected_status: int,
    fields_with_an_error: list[str],
) -> None:
    make_stub(name="row-0")
    request = RequestFactory().post(
        "/stubs/__actions/stub_two_field_picker",
        {"mode": "all_matching", "refresh": "1", "target": "Cohort B", "days": days},
        HTTP_HX_REQUEST="true",
    )
    request.user = make_staff_user()
    panel = _stub_panel(request)

    response = _handle_action(
        request, _ResolvedAction(_TwoFieldBulkAction(), panel.ctx), panel
    )

    assert isinstance(response, HttpResponse)
    assert response.status_code == expected_status
    document = lxml.html.fromstring(response.content.decode())
    errors = document.cssselect("[role='alert']:not([data-request-error])")
    assert [error.get("id") for error in errors] == fields_with_an_error
    (target,) = document.cssselect("form[hx-vals] input[name='target']")
    assert target.get("value") == "Cohort B"


def _render_plain_short_picker(**data: object) -> lxml.html.HtmlElement:
    """The confirmation a JavaScript-off POST renders into the page."""
    request = RequestFactory().post(
        "/stubs/__actions/stub_short_picker", {"mode": "all_matching", **data}
    )
    request.user = make_staff_user()
    panel = _stub_panel(request)
    action = _ShortTargetBulkAction()
    confirmation = _handle_action(request, _ResolvedAction(action, panel.ctx), panel)
    assert isinstance(confirmation, _BulkConfirmation)
    return lxml.html.fromstring(
        render_to_string(
            action.confirm_template_name,
            {**confirmation.context(), "page_url": "/stubs"},
            request=request,
        )
    )


def test_a_plain_confirm_form_carries_an_invalid_pickers_values_escaped(
    mock_site_context: Site,
) -> None:
    """The confirm form used to drop every picker value when the picker had an
    error, so confirming answered "This field is required."."""
    make_stub(name="row-0")

    document = _render_plain_short_picker(
        refresh="1", target='<b>"long"</b>', labels=["a", "b"]
    )

    hidden = document.cssselect("footer form input[type='hidden']")
    carried = [(i.get("name"), i.get("value")) for i in hidden]
    assert ("target", '<b>"long"</b>') in carried
    assert [v for n, v in carried if n == "labels"] == ["a", "b"]


def test_an_htmx_confirm_posts_the_live_picker_fields_instead_of_copies(
    mock_site_context: Site,
) -> None:
    """The confirm used to post hidden copies of the picker as of its last
    refresh, so text typed after that refresh was never sent."""
    make_stub(name="row-0")

    document, _status = _post_short_picker(refresh="1", target="ok", labels=["a", "b"])

    (picker,) = document.cssselect("form[hx-vals]")
    (confirm,) = document.cssselect("footer form")
    assert picker.get("id")
    assert confirm.get("hx-include") == f"#{picker.get('id')}"
    # The browser must not stop the post over an included field: the server
    # answers with the field's own error, as for the picker's refresh.
    assert confirm.get("novalidate") is not None
    # appModal drops a refresh that answers once this has been sent; an
    # htmx abort would log an error instead.
    assert confirm.get("data-bulk-confirm") is not None
    assert confirm.get("hx-sync") is None
    carried = {i.get("name") for i in confirm.cssselect("input")}
    assert "target" not in carried
    assert "labels" not in carried


def test_the_picker_form_is_marked_for_the_dialog_to_keep_what_is_typed(
    mock_site_context: Site,
) -> None:
    make_stub(name="row-0")

    document, _status = _post_short_picker(refresh="1", target="ok")

    (picker,) = document.cssselect("form[hx-vals]")
    assert picker.get("data-bulk-picker") is not None


def test_confirming_an_invalid_picker_value_answers_422_with_the_real_error_and_runs_nothing(
    mock_site_context: Site,
) -> None:
    make_stub(name="row-0")

    document, status = _post_short_picker(
        confirmed="1", expected_count="1", target="too long a target"
    )

    assert status == 422
    (error,) = document.cssselect("[role='alert']:not([data-request-error])")
    assert error.text_content().strip() == "A target can be at most 5 characters."
    (field,) = document.cssselect("form[hx-vals] input[name='target']")
    assert field.get("value") == "too long a target"
    assert BulkActionRun.objects.count() == 0


def test_a_valid_picker_refresh_still_previews_and_carries_its_value(
    mock_site_context: Site,
) -> None:
    make_stub(name="row-0")

    document, status = _post_short_picker(refresh="1", target="ok")

    assert status == 200
    (field,) = document.cssselect("form[hx-vals] input[name='target']")
    assert field.get("value") == "ok"
    plain = _render_plain_short_picker(refresh="1", target="ok")
    carried = {
        i.get("name"): i.get("value")
        for i in plain.cssselect("footer form input[type='hidden']")
    }
    assert carried["target"] == "ok"


def _confirmation(
    action: BulkAction,
    *,
    wording: ConfirmationWording | None = None,
    changed_count: int | None = None,
    confirm_disabled: bool = False,
    disabled_reason: str = "",
    error: str = "",
    status: int = 200,
    notice: str = "",
    form: forms.Form | None = None,
) -> _BulkConfirmation:
    return _BulkConfirmation(
        count=2,
        noun="rows",
        noun_singular="row",
        action=action,
        action_url="/bulk",
        selection=Selection(mode="keys", keys=["a", "b"]),
        error=error,
        status=status,
        wording=wording,
        expected_count=2,
        confirm_disabled=confirm_disabled,
        changed_count=changed_count,
        disabled_reason=disabled_reason,
        notice=notice,
        form=form,
    )


def _render_confirmation_of(confirmation: _BulkConfirmation) -> lxml.html.HtmlElement:
    return lxml.html.fromstring(
        render_to_string(
            "panel_framework/partials/bulk_confirmation.html",
            confirmation.context(),
            request=RequestFactory().post("/bulk"),
        )
    )


def test_the_body_leaves_out_a_sentence_the_title_was_worded_from() -> None:
    confirmation = _confirmation(
        _PermittedStubAction(),
        wording=ConfirmationWording(
            sentence="Retire 2 rows.",
            skip_lines=["1 is already retired and will be skipped."],
            consequences=["They stay retired."],
        ),
        changed_count=2,
    )

    context = confirmation.context()
    document = _render_confirmation_of(confirmation)

    assert context["title"] == "Retire 2 rows?"
    assert context["show_sentence"] is False
    (body,) = document.cssselect("[data-modal-scroll]")
    assert "Retire 2 rows" not in body.text_content()
    assert [li.text_content().strip() for li in body.cssselect("li")] == [
        "1 is already retired and will be skipped.",
        "They stay retired.",
    ]


def test_the_body_shows_the_sentence_under_a_title_the_action_words_itself() -> None:
    confirmation = _confirmation(
        StubClassifyingBulkAction(),
        wording=ConfirmationWording(sentence="They leave the queue."),
    )

    context = confirmation.context()
    document = _render_confirmation_of(confirmation)

    assert context["title"] == "Mark 2 processed?"
    assert context["show_sentence"] is True
    (body,) = document.cssselect("[data-modal-scroll]")
    assert "They leave the queue." in body.text_content()


# -- the title and nouns of a confirmation -------------------------------------


class _PeopleDataTable(StubDataTable):
    """Calls its rows something other than the model's names."""

    noun = "people"
    noun_singular = "person"


class _UntitledBulkAction(StubClassifyingBulkAction):
    """Classifies its rows and words no title or sentence of its own."""

    confirmation_title = BulkAction.confirmation_title


class _BackgroundBulkAction(StubBulkAction):
    def runs_in_background(self, count: int) -> bool:
        return True


class _PeoplePickerBulkAction(StubBulkAction):
    form_class = _PickerForm


def _post_to_people_table(
    action: BulkAction, stubs: list[StubModel]
) -> lxml.html.HtmlElement:
    class _PeoplePanel(StubDataTablePanel):
        data_table = _PeopleDataTable

    request = RequestFactory().post(
        "/stubs",
        {"mode": "keys", "keys": [str(stub.pk) for stub in stubs]},
        HTTP_HX_REQUEST="true",
    )
    request.user = make_staff_user()
    panel = _PeoplePanel(_stub_panel(request).ctx)
    response = _handle_action(request, _ResolvedAction(action, panel.ctx), panel)
    assert isinstance(response, HttpResponse)
    return lxml.html.fromstring(response.content.decode())


def _title(document: lxml.html.HtmlElement) -> str:
    (title,) = document.cssselect("h2")
    return title.text_content().strip()


def _paragraphs(document: lxml.html.HtmlElement) -> list[str | None]:
    return [p.get("id") for p in document.cssselect("[data-modal-scroll] > p")]


@pytest.mark.parametrize(
    ("active", "title"),
    [
        ([True, False], "Mark processed (classified) 1 person?"),
        ([True, True, False], "Mark processed (classified) 2 people?"),
    ],
)
def test_an_untitled_action_asks_about_the_rows_it_will_change(
    mock_site_context: Site, active: list[bool], title: str
) -> None:
    stubs = [
        make_stub(name=f"row-{i}", is_active=value) for i, value in enumerate(active)
    ]

    document = _post_to_people_table(_UntitledBulkAction(), stubs)

    assert _title(document) == title
    # The title says it all, so the body adds only the run's status line.
    assert _paragraphs(document) == ["bulk-run-status"]


@pytest.mark.parametrize(
    ("rows", "counted"), [(1, "1 selected person"), (2, "2 selected people")]
)
def test_nothing_to_change_names_the_tables_rows(
    mock_site_context: Site, rows: int, counted: str
) -> None:
    stubs = [make_stub(name=f"row-{i}", is_active=False) for i in range(rows)]

    document = _post_to_people_table(_UntitledBulkAction(), stubs)

    assert _title(document) == "Mark processed (classified)?"
    (reason,) = document.cssselect("#bulk-confirm-reason")
    assert counted in " ".join(reason.text_content().split())


@pytest.mark.parametrize(
    ("action", "title"),
    [
        (_UntitledBulkAction(), "Mark processed (classified)?"),
        (StubClassifyingBulkAction(), "Mark 0 processed?"),
    ],
)
def test_an_error_keeps_only_a_title_the_action_words(
    mock_site_context: Site, action: BulkAction, title: str
) -> None:
    document = _post_to_people_table(action, [])

    assert _title(document) == title


def test_a_background_confirmation_counts_in_its_title_alone(
    mock_site_context: Site,
) -> None:
    stubs = [make_stub(name=f"row-{i}") for i in range(2)]

    document = _post_to_people_table(_BackgroundBulkAction(), stubs)

    assert _title(document) == "Mark processed 2 people?"
    (consequence,) = document.cssselect("[data-modal-scroll] > p")
    assert "2" not in consequence.text_content()


def test_an_unfinished_picker_counts_the_selection_in_the_tables_nouns(
    mock_site_context: Site,
) -> None:
    stubs = [make_stub(name="row-a")]

    document = _post_to_people_table(_PeoplePickerBulkAction(), stubs)

    (body,) = document.cssselect("[data-modal-scroll]")
    assert "1 person selected." in body.text_content()


# -- nothing to change -------------------------------------------------------


def test_with_nothing_to_change_the_title_is_the_actions_label(
    mock_site_context: Site,
) -> None:
    stubs = [make_stub(name=f"row-{i}", is_active=False) for i in range(2)]
    path, data = _classified_post(stubs)

    response = fetch(path, method="post", data=data, htmx=True)

    document = lxml.html.fromstring(response.content.decode())
    (title,) = document.cssselect("h2")
    assert title.text_content().strip() == "Mark processed (classified)?"
    (reason,) = document.cssselect("#bulk-confirm-reason")
    assert "2 selected stub models" in " ".join(reason.text_content().split())
    # The warning stands in for the confirmation text: the run's status line is
    # the body's only paragraph.
    paragraphs = document.cssselect("[data-modal-scroll] > p")
    assert [p.get("id") for p in paragraphs] == ["bulk-run-status"]
    assert reason.get("role") != "alert"


def test_confirming_when_nothing_would_change_is_refused(
    mock_site_context: Site,
) -> None:
    stubs = [make_stub(name=f"row-{i}", is_active=False) for i in range(2)]
    path, data = _classified_post(stubs, confirmed="1", expected_count="2")

    response = fetch(path, method="post", data=data, htmx=True)

    assert response.status_code == 422
    document = lxml.html.fromstring(response.content.decode())
    assert len(document.cssselect("#bulk-confirm-reason [data-skip-reasons] li")) == 1


def test_nothing_to_change_is_a_warning_and_a_refused_request_an_error() -> None:
    wording = ConfirmationWording(
        sentence="Retire 0 rows.",
        skip_lines=["2 are already retired and will be skipped."],
    )
    nothing = _confirmation(
        _PermittedStubAction(),
        wording=wording,
        confirm_disabled=True,
        changed_count=0,
        disabled_reason="Nothing to change: all 2 selected rows will be skipped.",
    )
    refused = _confirmation(
        _PermittedStubAction(),
        wording=wording,
        changed_count=0,
        error="The request was not valid",
        status=422,
    )

    assert nothing.context()["nothing_to_change"] is True
    assert nothing.context()["title"] == "Retire?"
    assert refused.context()["nothing_to_change"] is False
    assert refused.context()["confirm_disabled"] is True

    (warning,) = _render_confirmation_of(nothing).cssselect("#bulk-confirm-reason")
    assert warning.get("data-tone") == "warning"
    assert warning.get("role") != "alert"
    assert len(warning.cssselect("[data-skip-reasons] li")) == 1

    (error,) = _render_confirmation_of(refused).cssselect("#bulk-confirm-reason")
    assert error.get("data-tone") == "error"
    assert error.get("role") == "alert"
    assert "The request was not valid" in error.text_content()
    assert error.cssselect("[data-skip-reasons]") == []


# -- one message, above the picker --------------------------------------------

_ERROR_TEXT = "The request was not valid."
_REASON_TEXT = "Nothing to change: all 2 selected rows will be skipped."
_NOTICE_TEXT = "The selection changed."


def _message_confirmation(
    *, error: str = "", disabled_reason: str = "", notice: str = ""
) -> lxml.html.HtmlElement:
    return _render_confirmation_of(
        _confirmation(
            StubBulkAction(),
            error=error,
            disabled_reason=disabled_reason,
            changed_count=0 if disabled_reason else None,
            confirm_disabled=bool(disabled_reason),
            notice=notice,
            form=_PickerForm(),
        )
    )


_MESSAGE_PAIRS = [
    pytest.param(
        {"error": _ERROR_TEXT, "disabled_reason": _REASON_TEXT},
        _ERROR_TEXT,
        _REASON_TEXT,
        id="error-and-reason",
    ),
    pytest.param(
        {"error": _ERROR_TEXT, "notice": _NOTICE_TEXT},
        _ERROR_TEXT,
        _NOTICE_TEXT,
        id="error-and-notice",
    ),
    pytest.param(
        {"disabled_reason": _REASON_TEXT, "notice": _NOTICE_TEXT},
        _REASON_TEXT,
        _NOTICE_TEXT,
        id="reason-and-notice",
    ),
]


@pytest.mark.parametrize(("messages", "shown", "dropped"), _MESSAGE_PAIRS)
def test_two_messages_in_a_bulk_dialog_render_the_more_severe_alone(
    mock_site_context: Site, messages: dict[str, str], shown: str, dropped: str
) -> None:
    document = _message_confirmation(**messages)

    (callout,) = document.xpath(
        "//*[@data-modal-scroll]//*[@data-panel-callout-form]"
        "[not(ancestor-or-self::*[@hidden])]"
    )
    assert shown in callout.text_content()
    assert dropped not in document.text_content()


@pytest.mark.parametrize(
    "messages",
    [
        pytest.param({"error": _ERROR_TEXT}, id="error"),
        pytest.param({"disabled_reason": _REASON_TEXT}, id="reason"),
        pytest.param({"notice": _NOTICE_TEXT}, id="notice"),
    ],
)
def test_a_bulk_dialogs_message_comes_before_the_picker(
    mock_site_context: Site, messages: dict[str, str]
) -> None:
    document = _message_confirmation(**messages)

    (picker,) = document.cssselect("#bulk-picker")
    assert picker.getprevious().get("id") == "bulk-confirm-reason"


def test_the_confirms_request_error_holder_comes_first_in_a_bulk_dialog(
    mock_site_context: Site,
) -> None:
    document = _message_confirmation(notice=_NOTICE_TEXT)

    (body,) = document.cssselect("[data-modal-scroll]")
    assert body[0].get("data-request-error") is not None
    assert body[0].get("hidden") is not None


@pytest.mark.parametrize(
    "messages",
    [
        pytest.param({"error": _ERROR_TEXT}, id="error"),
        pytest.param({"disabled_reason": _REASON_TEXT}, id="reason"),
        pytest.param(
            {"error": _ERROR_TEXT, "disabled_reason": _REASON_TEXT},
            id="error-and-reason",
        ),
        pytest.param(
            {"error": _ERROR_TEXT, "notice": _NOTICE_TEXT}, id="error-and-notice"
        ),
        pytest.param(
            {"disabled_reason": _REASON_TEXT, "notice": _NOTICE_TEXT},
            id="reason-and-notice",
        ),
    ],
)
def test_a_disabled_bulk_confirm_names_the_message_shown(
    mock_site_context: Site, messages: dict[str, str]
) -> None:
    document = _message_confirmation(**messages)

    submit = _confirm_button(document)
    assert submit.get("disabled") is not None
    assert submit.get("aria-describedby") == "bulk-confirm-reason"
    assert len(document.cssselect("#bulk-confirm-reason")) == 1


def test_a_bulk_confirm_disabled_with_only_a_notice_names_it(
    mock_site_context: Site,
) -> None:
    """A selection that has become empty leaves nothing to confirm and no
    reason of its own."""
    document = _render_confirmation_of(
        _confirmation(StubBulkAction(), confirm_disabled=True, notice=_NOTICE_TEXT)
    )

    submit = _confirm_button(document)
    assert submit.get("disabled") is not None
    assert submit.get("aria-describedby") == "bulk-confirm-reason"
    (notice,) = document.cssselect("#bulk-confirm-reason")
    assert notice.get("data-tone") == "warning"
    assert _NOTICE_TEXT in notice.text_content()


def test_an_enabled_bulk_confirm_names_no_message(mock_site_context: Site) -> None:
    document = _message_confirmation(notice=_NOTICE_TEXT)

    submit = _confirm_button(document)
    assert submit.get("disabled") is None
    assert submit.get("aria-describedby") is None
