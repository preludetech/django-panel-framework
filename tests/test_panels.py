"""Tests for panels: binding, visibility, children and region ids, the section
kinds the view dispatches, instance details rows, tab dispatch and the menu built from the config."""

from __future__ import annotations

import datetime
import json
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Literal, cast
from urllib.parse import parse_qs, urlencode, urlsplit

import lxml.html
import pytest
import pytest_django

from django.contrib.sites.models import Site
from django.core.exceptions import ImproperlyConfigured
from django.db.models import Model, QuerySet
from django.http import Http404, HttpRequest, HttpResponse, StreamingHttpResponse
from django.template.loader import render_to_string
from django.test import Client, RequestFactory
from django.urls import reverse

from panel_framework.action_placement import render_header_actions
from panel_framework.actions import (
    DeleteAction,
    PanelAction,
    PostOnClickAction,
    ReorderRowAction,
)
from panel_framework.bulk_actions import (
    BulkAction,
)
from panel_framework.context import PanelContext
from panel_framework.filters import BooleanFilter, TableFilter
from panel_framework.panels import (
    PROMOTED_BULK_ACTION_COUNT,
    BulkActionEntry,
    DataTablePanel,
    EditableListSummary,
    InstanceDetailsPanel,
    Panel,
    PanelStack,
    TabCount,
    TabSet,
    editable_list_cap_line,
    neighbour_index,
    promote_bulk_actions,
    region_id_for,
)
from panel_framework.row_keys import row_key_of
from panel_framework.tables import Column, DataTable, ExportColumn, group_digest
from panel_framework.views import (
    BaseViewConfig,
    HeaderStat,
    InstanceView,
    ListViewConfig,
    NavGroup,
    ObjectViewConfig,
    SectionConfigBase,
    StatusBadge,
    build_menu_items,
    sections_by_url_name,
)
from tests.helpers import (
    make_staff_user,
    make_stub,
    make_stub_child,
    make_stub_entry,
    make_stub_sortable,
)
from tests.stub_models import StubChild, StubModel, StubSortable
from tests.stub_panels import (
    MENU_PARENT_CONFIG,
    ROW_ACTIONS_CONFIG,
    RecordingCapabilityConfig,
    StubArchiveBulkAction,
    StubATablePanel,
    StubBaseConfig,
    StubBTablePanel,
    StubBulkAction,
    StubChildRowsDataTable,
    StubChildRowsTablePanel,
    StubClassifyingBulkAction,
    StubDataTablePanel,
    StubDetailsPanel,
    StubDiscardBulkAction,
    StubEditableListPanel,
    StubExportBulkAction,
    StubForbiddenBulkAction,
    StubHiddenPanel,
    StubOnOpenTablePanel,
    StubPairStack,
    StubPurgeBulkAction,
    StubRecordedBulkAction,
    StubReorderAction,
    StubReorderEditableListPanel,
    StubRowActionsDataTable,
    StubRowActionsTablePanel,
    StubRowBulkTablePanel,
    StubRowEditAction,
    StubRowOfferedTablePanel,
    StubSequenceDataTable,
    StubSequenceTablePanel,
    StubTabSet,
    StubUnknownMenuParentConfig,
)
from tests.view_helpers import bind_table_panel, call_view, fetch, make_request

pytestmark = pytest.mark.django_db


class _Stack(PanelStack):
    children = {"shown": StubDataTablePanel, "hidden": StubHiddenPanel}


class _AllHiddenTabs(TabSet):
    children = {"one": StubHiddenPanel, "two": StubHiddenPanel}


class _Tabs(TabSet):
    children = {"details": StubATablePanel, "details2": StubBTablePanel}


class _ModelPanel(Panel):
    model = StubModel


class _NarrowedTablePanel(StubDataTablePanel):
    def get_queryset(self, request: HttpRequest) -> QuerySet:
        return super().get_queryset(request).filter(name__startswith="keep")


class _GatedPanel(Panel):
    title = "Gated"
    capability = "panel_framework.view_stubmodel"


class _GatedTabs(TabSet):
    children = {"open": StubDataTablePanel, "gated": _GatedPanel}


def _ctx(path: str = "/base", instance: StubModel | None = None) -> PanelContext:
    return PanelContext(
        request=RequestFactory().get(path),
        instance=instance,
        base_url="/base",
        name="",
        config=SectionConfigBase,
    )


def test_a_hidden_child_is_left_out_of_get_children() -> None:
    stack = _Stack(_ctx())

    assert [child.ctx.name for child in stack.get_children()] == ["shown"]


def test_a_hidden_childs_name_is_a_404() -> None:
    stack = _Stack(_ctx())

    with pytest.raises(Http404):
        stack.child("hidden")


def test_a_container_whose_children_are_all_hidden_is_hidden() -> None:
    assert _AllHiddenTabs(_ctx()).is_shown() is False


def test_a_container_with_a_shown_child_is_shown() -> None:
    assert _Stack(_ctx()).is_shown() is True


def test_children_get_their_own_url_and_name() -> None:
    (child,) = _Stack(_ctx()).get_children()

    assert child.ctx.base_url == "/base/__panels/shown"
    assert child.ctx.name == "shown"


def test_two_children_get_different_region_ids() -> None:
    first, second = _Tabs(_ctx()).get_children()

    assert first.region_id != second.region_id


def test_region_id_for_names_the_region_of_the_panel_at_that_url() -> None:
    stack = _Stack(_ctx())

    assert region_id_for(stack.ctx.base_url) == stack.region_id
    assert region_id_for("/accounts/profile/__panels/password") == (
        "panel-accounts-profile-__panels-password"
    )


def test_tab_set_reads_its_active_child_from_the_request_path() -> None:
    tabs = _Tabs(_ctx("/base/__tabs/details2"))

    assert tabs.get_active_child().ctx.name == "details2"


def test_a_tab_does_not_claim_a_longer_tab_name_that_starts_with_it() -> None:
    tabs = _Tabs(_ctx("/base/__tabs/details2/__panels/x"))

    assert tabs.get_active_child().ctx.name == "details2"


def test_tab_set_falls_back_to_its_first_shown_child() -> None:
    tabs = _Tabs(_ctx("/base"))

    assert tabs.get_active_child().ctx.name == "details"


def test_a_panel_declaring_a_model_refuses_to_bind_without_an_instance() -> None:
    with pytest.raises(ImproperlyConfigured):
        _ModelPanel(_ctx())


def test_a_panel_without_a_model_binds_without_an_instance() -> None:
    assert StubDetailsPanel(_ctx()).instance is None


@pytest.mark.django_db
def test_a_get_queryset_override_narrows_the_rows(mock_site_context: Site) -> None:
    make_stub(name="keep-me")
    make_stub(name="drop-me")

    context = _NarrowedTablePanel(_ctx()).get_context_data()

    assert [row["object"].name for row in context["rows"]] == ["keep-me"]


@pytest.mark.django_db
def test_a_panel_whose_capability_is_denied_is_left_out_of_its_container(
    mock_site_context: Site,
) -> None:
    instance = make_stub()
    RecordingCapabilityConfig.reset(answer=False)
    ctx = PanelContext(
        request=RequestFactory().get("/base"),
        instance=instance,
        base_url="/base",
        name="",
        config=RecordingCapabilityConfig,
    )

    assert [child.ctx.name for child in _GatedTabs(ctx).get_children()] == ["open"]


@pytest.mark.django_db
def test_a_panel_whose_capability_is_denied_404s_at_its_own_url(
    mock_site_context: Site,
) -> None:
    instance = make_stub()
    RecordingCapabilityConfig.reset(answer=False)
    ctx = PanelContext(
        request=RequestFactory().get("/base"),
        instance=instance,
        base_url="/base",
        name="",
        config=RecordingCapabilityConfig,
    )

    with pytest.raises(Http404):
        _GatedTabs(ctx).child("gated")


@pytest.mark.django_db
def test_a_panel_whose_capability_is_granted_renders_and_is_asked_about_the_instance(
    mock_site_context: Site,
) -> None:
    instance = make_stub()
    RecordingCapabilityConfig.reset(answer=True)
    ctx = PanelContext(
        request=RequestFactory().get("/base"),
        instance=instance,
        base_url="/base",
        name="",
        config=RecordingCapabilityConfig,
    )

    gated = _GatedTabs(ctx).child("gated")

    assert gated.ctx.name == "gated"
    assert RecordingCapabilityConfig.asked == [(_GatedPanel.capability, instance)]


def test_page_url_advances_through_tabs_not_stacks() -> None:
    tabs = StubTabSet(_ctx(instance=make_stub()))

    pair = next(child for child in tabs.get_children() if child.ctx.name == "pair")
    assert isinstance(pair, StubPairStack)
    # A tab's page_url is its own base_url: the address bar advances here.
    assert pair.ctx.page_url == pair.ctx.base_url

    a_child = next(child for child in pair.get_children() if child.ctx.name == "a")
    # A stack child shares its parent's page_url rather than getting its own.
    assert a_child.ctx.page_url == pair.ctx.page_url
    assert a_child.ctx.page_url != a_child.ctx.base_url


# Section kinds and panel-level behaviour, dispatched through the view.


class _DeletablePanel(Panel):
    title = "Deletable"

    def get_actions(self) -> list[PanelAction]:
        return [DeleteAction(success_url="/deleted")]


class _PanelsWithAHiddenOne(PanelStack):
    children = {
        "deletable": _DeletablePanel,
        "hidden": StubHiddenPanel,
    }


class _ObjectInstanceView(InstanceView):
    panel = _PanelsWithAHiddenOne


class _BadgedInstanceView(InstanceView):
    panel = _PanelsWithAHiddenOne

    def get_status_badge(self) -> StatusBadge | None:
        return StatusBadge("success", "Live now")

    def get_stats(self) -> list[HeaderStat]:
        return [HeaderStat("Seats", "12"), HeaderStat("Waiting", "3")]


class _FirstStubConfig(RecordingCapabilityConfig, ObjectViewConfig):
    """Shows whichever stub sorts first by name."""

    url_name = "first-stub"
    menu_label = "First stub"
    instance_view = _ObjectInstanceView

    @classmethod
    def get_object(cls, request: HttpRequest) -> Model:
        first: Model = StubModel.objects.order_by("name")[0]
        return first

    @classmethod
    def authorise_instance(cls, request: HttpRequest, instance: Model) -> None:
        if instance.name.startswith("secret"):
            raise Http404


class _BadgedStubConfig(RecordingCapabilityConfig, ObjectViewConfig):
    url_name = "badged-stub"
    menu_label = "Badged stub"
    instance_view = _BadgedInstanceView

    @classmethod
    def get_object(cls, request: HttpRequest) -> Model:
        first: Model = StubModel.objects.order_by("name")[0]
        return first

    @classmethod
    def authorise_instance(cls, request: HttpRequest, instance: Model) -> None:
        return None


class _TenantBaseConfig(BaseViewConfig):
    url_name = "tenant-base"
    menu_label = "Tenant base"
    panel = StubDataTablePanel
    required_request_attrs = ("tenant",)


class _TenantRequest(HttpRequest):
    tenant: str


class _TenantObjectConfig(ObjectViewConfig):
    """Finds its object through a required request attribute."""

    url_name = "tenant-object"
    menu_label = "Tenant object"
    instance_view = _ObjectInstanceView
    required_request_attrs = ("tenant",)

    @classmethod
    def get_object(cls, request: HttpRequest) -> Model:
        found: Model = StubModel.objects.get(name=cast(_TenantRequest, request).tenant)
        return found


DELETE_URL = "/test-panel/framework/first-stub/__panels/deletable/__actions/delete"
SECTIONS_CONFIG = [
    NavGroup(
        "Configs",
        [
            _FirstStubConfig,
            _BadgedStubConfig,
            StubBaseConfig,
            _TenantBaseConfig,
            _TenantObjectConfig,
        ],
    )
]


def _view(
    path_string: str, **request_kwargs: object
) -> HttpResponse | StreamingHttpResponse:
    return call_view(
        make_request(path_string, **request_kwargs), path_string, SECTIONS_CONFIG
    )


def _headings(html: str, tag: str) -> list[str]:
    """The text of every `tag` heading in `html`."""
    document = lxml.html.fromstring(html)
    return [heading.text_content().strip() for heading in document.cssselect(tag)]


def test_an_object_view_renders_its_object_at_the_section_url(
    mock_site_context: Site,
) -> None:
    make_stub(name="alpha")

    html = _view("first-stub").content.decode()

    (title,) = lxml.html.fromstring(html).cssselect("h1#instance-title")
    assert title.text_content() == "alpha"
    assert "Deletable" in _headings(html, "h2")


def test_an_instance_view_renders_its_badge_and_stats_in_the_header(
    mock_site_context: Site,
) -> None:
    make_stub(name="alpha")

    html = _view("badged-stub").content.decode()

    assert "Live now" in html
    assert "Seats" in html
    assert "Waiting" in html


def test_an_instance_view_without_a_badge_or_stats_renders_neither(
    mock_site_context: Site,
) -> None:
    make_stub(name="alpha")

    html = _view("first-stub").content.decode()

    assert "Live now" not in html
    assert "<dl" not in html


def test_an_object_view_runs_check_access_on_its_object(
    mock_site_context: Site,
) -> None:
    make_stub(name="secret-alpha")

    with pytest.raises(Http404):
        _view("first-stub")


def test_a_base_view_renders_an_instance_free_table_panel(
    mock_site_context: Site,
) -> None:
    make_stub(name="row-in-base-view")

    html = fetch("stub-base").content.decode()

    assert "row-in-base-view" in html
    assert "Stub" in _headings(html, "h2")
    assert not lxml.html.fromstring(html).cssselect("#instance-title")


def test_a_list_view_renders_exactly_one_h1_with_the_section_heading(
    mock_site_context: Site,
) -> None:
    make_stub(name="row-in-list-view")

    html = fetch("stubs").content.decode()

    assert _headings(html, "h1") == ["Stubs"]


def test_a_base_view_renders_exactly_one_h1_with_the_section_heading(
    mock_site_context: Site,
) -> None:
    html = fetch("stub-base").content.decode()

    assert _headings(html, "h1") == ["Stub base"]


def test_a_base_view_missing_a_required_request_attribute_404s(
    mock_site_context: Site,
) -> None:
    with pytest.raises(Http404):
        _view("tenant-base")


def test_a_duplicate_url_name_is_improperly_configured() -> None:
    config = [
        NavGroup("One", [StubBaseConfig]),
        NavGroup("Two", [StubBaseConfig]),
    ]

    with pytest.raises(ImproperlyConfigured):
        sections_by_url_name(config)


def test_a_hidden_panel_is_not_rendered(mock_site_context: Site) -> None:
    make_stub(name="alpha")

    html = _view("first-stub").content.decode()

    assert "Hidden" not in _headings(html, "h2")


def test_a_hidden_panels_url_404s(mock_site_context: Site) -> None:
    make_stub(name="alpha")

    with pytest.raises(Http404):
        _view("first-stub/__panels/hidden")


def _as_a_user_permitted_to_delete(
    path_string: str, **request_kwargs: object
) -> HttpResponse | StreamingHttpResponse:
    """The recording stub config answers has_capability True, standing in for
    a role grant _FirstStubConfig would otherwise ask about."""
    RecordingCapabilityConfig.reset(answer=True)
    request = make_request(path_string, **request_kwargs)
    return call_view(request, path_string, SECTIONS_CONFIG)


def test_a_delete_action_from_a_panel_renders_its_trigger(
    mock_site_context: Site,
) -> None:
    make_stub(name="alpha")

    html = _as_a_user_permitted_to_delete("first-stub").content.decode()

    assert f'hx-get="{DELETE_URL}?next=' in html


def test_a_delete_actions_trigger_url_returns_its_confirmation_fragment(
    mock_site_context: Site,
) -> None:
    make_stub(name="alpha")
    path_string = DELETE_URL.removeprefix("/test-panel/framework/")

    html = _as_a_user_permitted_to_delete(path_string).content.decode()

    assert f'hx-post="{DELETE_URL}"' in html


def test_a_delete_action_from_a_panel_deletes_on_submit(
    mock_site_context: Site,
) -> None:
    stub = make_stub(name="alpha")
    path_string = DELETE_URL.removeprefix("/test-panel/framework/")

    response = _as_a_user_permitted_to_delete(path_string, method="delete")

    assert response.status_code == 204
    assert json.loads(response["HX-Location"]) == {
        "path": "/deleted",
        "target": "#main-content",
        "swap": "outerHTML",
    }
    assert "HX-Redirect" not in response
    assert not StubModel.objects.filter(pk=stub.pk).exists()


def test_an_object_view_missing_a_required_request_attribute_404s_before_get_object(
    mock_site_context: Site,
) -> None:
    with pytest.raises(Http404):
        _view("tenant-object")


# InstanceDetailsPanel rows: labels, values and the edit action.


class StubInstanceDetails(InstanceDetailsPanel):
    model = StubModel
    fields = ["name", "kind", "is_active", "sat_score"]


class StubChildDetails(InstanceDetailsPanel):
    model = StubChild
    fields = ["parent__name"]


def _bind_details(
    panel_class: type[InstanceDetailsPanel], instance: Model
) -> InstanceDetailsPanel:
    return panel_class(
        PanelContext(
            request=RequestFactory().get("/"),
            instance=instance,
            base_url="/x",
            name="details",
            config=SectionConfigBase,
        )
    )


@pytest.mark.django_db
def test_rows_carry_label_value_and_kind(mock_site_context: Site) -> None:
    stub = make_stub(name="Detailed", kind="b", is_active=True)

    rows = _bind_details(StubInstanceDetails, stub).get_rows()

    assert rows == [
        {"label": "name", "value": "Detailed", "kind": "text"},
        {"label": "kind", "value": "Beta", "kind": "text"},
        {"label": "is active", "value": True, "kind": "boolean"},
        {"label": "SAT score", "value": "-", "kind": "text"},
    ]


@pytest.mark.django_db
def test_a_dunder_path_resolves_through_the_relation(mock_site_context: Site) -> None:
    child = make_stub_child(make_stub(name="Parent Stub"))

    (row,) = _bind_details(StubChildDetails, child).get_rows()

    assert row["value"] == "Parent Stub"


@pytest.mark.django_db
def test_the_template_capitalises_the_label_once(mock_site_context: Site) -> None:
    stub = make_stub(name="Detailed")
    panel = _bind_details(StubInstanceDetails, stub)

    html = render_to_string(panel.template_name, panel.get_context_data())

    assert "Is active" in html
    assert "SAT score" in html
    assert "Sat Score" not in html


@pytest.mark.django_db
def test_no_edit_action_when_the_panel_is_not_editable(mock_site_context: Site) -> None:
    stub = make_stub(name="Detailed")

    assert _bind_details(StubInstanceDetails, stub).get_actions() == []


@pytest.mark.django_db
def test_the_template_renders_one_dl_with_a_dt_dd_pair_per_field_and_no_table(
    mock_site_context: Site,
) -> None:
    stub = make_stub(name="Detailed", kind="b", is_active=True)
    panel = _bind_details(StubInstanceDetails, stub)

    html = render_to_string(panel.template_name, panel.get_context_data())

    row_count = len(panel.get_rows())
    document = lxml.html.fromstring(html)
    (dl,) = document.xpath("descendant-or-self::dl")
    assert len(dl.cssselect("dt")) == row_count
    assert len(dl.cssselect("dd")) == row_count
    assert "<table" not in html


@pytest.mark.django_db
def test_a_boolean_field_renders_the_boolean_icon_named_yes(
    mock_site_context: Site,
) -> None:
    stub = make_stub(name="Detailed", is_active=True)
    panel = _bind_details(StubInstanceDetails, stub)

    html = render_to_string(panel.template_name, panel.get_context_data())

    assert 'data-icon="boolean_true"' in html
    assert 'aria-label="Yes"' in html


_SITTING_START = datetime.datetime(2026, 11, 3, 7, 37, tzinfo=datetime.UTC)


class _DatetimeRowDetails(InstanceDetailsPanel):
    model = StubModel
    row_kind: Literal["date", "datetime"] = "datetime"

    def get_rows(self) -> list[dict[str, object]]:
        return [self.detail_row("Started", _SITTING_START, self.row_kind)]


class _DateRowDetails(_DatetimeRowDetails):
    row_kind = "date"


@pytest.mark.django_db
def test_a_datetime_row_renders_the_time_of_day(mock_site_context: Site) -> None:
    panel = _bind_details(_DatetimeRowDetails, make_stub(name="Detailed"))

    html = render_to_string(panel.template_name, panel.get_context_data())

    assert "3 Nov 2026" in html
    assert "07:37" in html


@pytest.mark.django_db
def test_a_date_row_for_the_same_value_omits_the_time_of_day(
    mock_site_context: Site,
) -> None:
    panel = _bind_details(_DateRowDetails, make_stub(name="Detailed"))

    html = render_to_string(panel.template_name, panel.get_context_data())

    assert "3 Nov 2026" in html
    assert "07:37" not in html


# Tab dispatch: every tab has a URL that renders the full page, and a tab
# click swaps only that tab's content.


def _tab_links(html: str) -> dict[str, lxml.html.HtmlElement]:
    document = lxml.html.fromstring(html)
    return {
        link.text_content().strip(): link
        for link in document.cssselect("nav[aria-label='Stub sections'] a")
    }


def _tab_region_id(stub_pk: object) -> str:
    html = fetch(f"stubs/{stub_pk}").content.decode()
    (region,) = lxml.html.fromstring(html).cssselect("[data-tab-set]")
    return str(region.get("id"))


def test_the_instance_url_shows_the_first_tab_as_current(
    mock_site_context: Site,
) -> None:
    stub = make_stub(name="Tabbed Stub")

    links = _tab_links(fetch(f"stubs/{stub.pk}").content.decode())

    assert links["Stub"].get("aria-current") == "page"
    assert links["Details"].get("aria-current") is None


def test_a_hidden_tab_has_no_link(mock_site_context: Site) -> None:
    stub = make_stub(name="Tabbed Stub")

    links = _tab_links(fetch(f"stubs/{stub.pk}").content.decode())

    assert set(links) == {
        "Stub",
        "Details",
        "Pair",
        "Children",
        "Cards",
        "Sort only",
        "Tile table",
        "Detail",
        "Child rows",
        "Compact",
        "Narrow groups",
        "Narrow select",
        "Rows on open",
        "Leading column rows on open",
        "Stored rows on open",
        "Many groups",
        "Upload",
        "Pick",
        "Count",
        "Bulk picker",
        "People",
        "Entries",
        "Ordered entries",
        "Editor",
        "Editor two",
        "Editor no pane",
        "Editor main only",
        "Widgets",
        "Group first",
    }


def test_a_plain_get_of_a_tab_url_renders_the_full_page_with_that_tab_current(
    mock_site_context: Site,
) -> None:
    stub = make_stub(name="Tabbed Stub")

    response = fetch(f"stubs/{stub.pk}/__tabs/details")

    html = response.content.decode()
    document = lxml.html.fromstring(html)
    assert document.cssselect("#sidebar-nav")
    assert _tab_links(html)["Details"].get("aria-current") == "page"
    (details,) = document.cssselect("p[data-stub-details]")
    assert details.text_content() == "Tabbed Stub"


def test_tab_links_push_their_own_url_into_the_tab_region(
    mock_site_context: Site,
) -> None:
    stub = make_stub(name="Tabbed Stub")
    region_id = _tab_region_id(stub.pk)

    link = _tab_links(fetch(f"stubs/{stub.pk}").content.decode())["Details"]

    url = f"/test-panel/framework/stubs/{stub.pk}/__tabs/details"
    assert link.get("href") == url
    assert link.get("hx-get") == url
    assert link.get("hx-target") == f"#{region_id}"
    assert link.get("hx-push-url") == "true"


def test_a_tab_click_returns_that_tab_and_an_announcement(
    mock_site_context: Site,
) -> None:
    stub = make_stub(name="Tabbed Stub")

    response = fetch(
        f"stubs/{stub.pk}/__tabs/details",
        htmx=True,
        hx_target=_tab_region_id(stub.pk),
    )

    document = lxml.html.fromstring(response.content.decode())
    (details,) = document.cssselect("p[data-stub-details]")
    assert details.text_content() == "Tabbed Stub"
    (announcement,) = document.cssselect("[hx-swap-oob='innerHTML:#scope-announcer']")
    assert announcement.text_content().strip() == "Showing Details"
    assert not document.cssselect("#sidebar-nav")
    assert not document.cssselect("nav")


def test_a_history_restore_of_a_tab_url_returns_the_full_page(
    mock_site_context: Site,
) -> None:
    stub = make_stub(name="Tabbed Stub")

    response = fetch(f"stubs/{stub.pk}/__tabs/details", htmx=True, restore=True)

    html = response.content.decode()
    assert 'id="sidebar-nav"' in html
    assert _tab_links(html)["Details"].get("aria-current") == "page"


def test_a_panel_inside_a_tab_renders_that_panel(mock_site_context: Site) -> None:
    stub = make_stub(name="row-in-tab")

    response = fetch(f"stubs/{stub.pk}/__tabs/default")

    assert "row-in-tab" in response.content.decode()


@pytest.mark.parametrize(
    "suffix",
    ["__tabs/hidden", "__tabs/no-such-tab", "__tabs", "__panels/default"],
    ids=["hidden tab", "unknown tab", "missing tab name", "wrong child segment"],
)
def test_unreachable_tab_paths_404(mock_site_context: Site, suffix: str) -> None:
    stub = make_stub(name="Tabbed Stub")

    with pytest.raises(Http404):
        fetch(f"stubs/{stub.pk}/{suffix}")


# Tests for build_menu_items: groups, active highlighting, icons and counts.


class CohortsConfig(ListViewConfig):
    url_name = "cohorts"
    menu_label = "Cohorts"
    icon = "cohort"

    @classmethod
    def get_menu_count(cls, request: HttpRequest) -> int | None:
        return 7


class LearnersConfig(ListViewConfig):
    url_name = "learners"
    menu_label = "Learners"


class DashboardConfig(BaseViewConfig):
    url_name = "dashboard"
    menu_label = "Dashboard"
    panel = StubDataTablePanel


MENU_CONFIG = [
    NavGroup("Teaching", [DashboardConfig, CohortsConfig]),
    NavGroup("People", [LearnersConfig]),
    NavGroup("Empty", []),
]

MENU_URL_NAME = "panel_framework_test:interface"


def _items(
    active_section: str = "", **kwargs: Model | dict[str, str] | None
) -> list[dict[str, object]]:
    groups = build_menu_items(
        MENU_CONFIG, MENU_URL_NAME, RequestFactory().get("/"), active_section, **kwargs
    )
    return [item for group in groups for item in group["items"]]


def _by_label(
    active_section: str = "", **kwargs: Model | dict[str, str] | None
) -> dict[str, dict[str, object]]:
    return {item["label"]: item for item in _items(active_section, **kwargs)}


def test_one_group_per_nav_group_with_sections() -> None:
    groups = build_menu_items(MENU_CONFIG, MENU_URL_NAME, RequestFactory().get("/"))

    assert [group["heading"] for group in groups] == ["Teaching", "People"]


def test_items_keep_their_group_order() -> None:
    assert [item["label"] for item in _items()] == ["Dashboard", "Cohorts", "Learners"]


def test_only_the_matching_section_is_active() -> None:
    items = _by_label("learners")

    assert items["Learners"]["active"] is True
    assert items["Cohorts"]["active"] is False
    assert items["Dashboard"]["active"] is False


def test_no_active_section_marks_nothing_active() -> None:
    assert all(item["active"] is False for item in _items())


def test_an_unknown_section_marks_nothing_active() -> None:
    assert all(item["active"] is False for item in _items("nonexistent"))


def test_an_item_carries_its_icon_and_count() -> None:
    items = _by_label()

    assert items["Cohorts"]["icon"] == "cohort"
    assert items["Cohorts"]["count"] == 7
    assert items["Learners"]["count"] is None


def test_extra_url_kwargs_merge_into_section_url() -> None:
    groups = build_menu_items(
        MENU_CONFIG,
        "panel_framework_test:scoped_interface",
        RequestFactory().get("/"),
        "cohorts",
        extra_url_kwargs={"extra": "acme"},
    )

    cohorts = next(i for g in groups for i in g["items"] if i["label"] == "Cohorts")
    assert cohorts["url"] == "/test-panel/scoped/acme/cohorts"


def test_the_active_section_is_the_current_page_on_its_own_list() -> None:
    items = _by_label("cohorts")

    assert items["Cohorts"]["aria_current"] == "page"
    assert items["Learners"]["aria_current"] == ""
    assert items["Dashboard"]["aria_current"] == ""


@pytest.mark.django_db
def test_on_an_instance_page_its_section_stays_current_but_not_as_the_page(
    mock_site_context: None,
) -> None:
    items = _by_label("cohorts", current_instance=make_stub(name="Ada"))

    assert items["Cohorts"]["aria_current"] == "true"
    assert items["Learners"]["aria_current"] == ""


@pytest.mark.django_db
def test_an_instance_page_adds_nothing_about_the_instance_to_the_menu(
    mock_site_context: None,
) -> None:
    groups = build_menu_items(
        MENU_CONFIG,
        MENU_URL_NAME,
        RequestFactory().get("/"),
        "cohorts",
        current_instance=make_stub(name="Ada"),
    )

    assert "Ada" not in str(groups)


def _parent_menu(
    active_section: str, current_instance: Model | None = None
) -> dict[str, tuple[object, object]]:
    groups = build_menu_items(
        MENU_PARENT_CONFIG,
        MENU_URL_NAME,
        RequestFactory().get("/"),
        active_section,
        current_instance=current_instance,
    )
    return {
        item["url_name"]: (item["active"], item["aria_current"])
        for group in groups
        for item in group["items"]
    }


@pytest.mark.django_db
def test_a_menu_parent_stays_current_on_its_childs_instance_page(
    mock_site_context: None,
) -> None:
    items = _parent_menu("menu-child", current_instance=make_stub(name="Ada"))

    assert items == {"menu-parent": (True, "true")}


def test_a_menu_parent_is_not_the_page_on_its_childs_other_pages() -> None:
    assert _parent_menu("menu-child") == {"menu-parent": (True, "true")}


def test_a_section_outside_the_menu_without_a_parent_marks_nothing() -> None:
    assert _parent_menu("menu-orphan") == {"menu-parent": (False, "")}


def test_an_unknown_menu_parent_is_a_configuration_error() -> None:
    config = [NavGroup("Parents", [StubUnknownMenuParentConfig])]

    with pytest.raises(ImproperlyConfigured, match="nowhere"):
        sections_by_url_name(config)


def _entry(action: StubBulkAction) -> BulkActionEntry:
    return {
        "action": action,
        "url": f"/{action.action_name}",
        "separator_before": False,
    }


def _labels(entries: list[BulkActionEntry]) -> list[str]:
    return [entry["action"].label for entry in entries]


def _five_non_destructive() -> list[BulkActionEntry]:
    return [
        _entry(StubBulkAction()),
        _entry(StubArchiveBulkAction()),
        _entry(StubExportBulkAction()),
        _entry(StubRecordedBulkAction()),
        _entry(StubClassifyingBulkAction()),
    ]


def test_promote_bulk_actions_splits_after_the_promoted_count() -> None:
    promoted, overflow = promote_bulk_actions(_five_non_destructive())

    assert len(promoted) == PROMOTED_BULK_ACTION_COUNT
    assert _labels(overflow) == ["Mark processed (classified)"]


def test_promote_bulk_actions_keeps_registration_order_within_each_list() -> None:
    entries = [
        _entry(StubDiscardBulkAction()),
        *_five_non_destructive(),
        _entry(StubPurgeBulkAction()),
    ]

    promoted, overflow = promote_bulk_actions(entries)

    assert _labels(promoted) == ["Mark processed", "Archive", "Export", "Deactivate"]
    assert _labels(overflow) == ["Mark processed (classified)", "Discard", "Purge"]


def test_promote_bulk_actions_never_promotes_a_destructive_action() -> None:
    promoted, overflow = promote_bulk_actions(
        [_entry(StubDiscardBulkAction()), _entry(StubBulkAction())]
    )

    assert _labels(promoted) == ["Mark processed"]
    assert _labels(overflow) == ["Discard"]


def test_promote_bulk_actions_separates_destructive_actions_below_others() -> None:
    _, overflow = promote_bulk_actions(
        [
            *_five_non_destructive(),
            _entry(StubDiscardBulkAction()),
            _entry(StubPurgeBulkAction()),
        ]
    )

    assert [e["separator_before"] for e in overflow] == [False, True, False]


def test_promote_bulk_actions_draws_no_separator_above_destructive_only_overflow() -> (
    None
):
    _, overflow = promote_bulk_actions(
        [*_five_non_destructive()[:4], _entry(StubDiscardBulkAction())]
    )

    assert [e["separator_before"] for e in overflow] == [False]


def test_promote_bulk_actions_leaves_the_input_list_unchanged() -> None:
    entries = [*_five_non_destructive(), _entry(StubDiscardBulkAction())]

    promote_bulk_actions(entries)

    assert [e["separator_before"] for e in entries] == [False] * 6


class StubBadgeDateDetails(InstanceDetailsPanel):
    model = StubModel
    fields = ["created_at"]

    def get_rows(self) -> list[dict[str, object]]:
        return [
            *super().get_rows(),
            self.detail_row("Status", StatusBadge("success", "Active"), "badge"),
        ]


@pytest.mark.django_db
def test_a_badge_row_and_a_date_row_render_through_their_components(
    mock_site_context: Site,
) -> None:
    stub = make_stub(name="Detailed")
    stub.created_at = datetime.datetime(2026, 11, 3, 9, 0, tzinfo=datetime.UTC)
    panel = _bind_details(StubBadgeDateDetails, stub)

    html = render_to_string(panel.template_name, panel.get_context_data())

    document = lxml.html.fromstring(f"<div>{html}</div>")
    (badge,) = document.cssselect("dd [data-tone]")
    assert badge.text_content().strip() == "Active"
    assert badge.get("data-tone") == "success"
    (time,) = document.cssselect("dd time")
    assert time.get("datetime") == "2026-11-03"


def _sequence_table(**attributes: object) -> type[DataTable]:
    return type("_SequenceTable", (StubSequenceDataTable,), attributes)


def _a_filter() -> list[TableFilter]:
    return [BooleanFilter("active", "Active only", lookup="is_active")]


def _a_sortable_column() -> list[Column]:
    return [
        Column(
            header="Name",
            template_name="cotton/data-table-cells/text.html",
            attr="name",
            sortable=True,
        )
    ]


def _an_export_column() -> list[ExportColumn]:
    return [ExportColumn("Name", "name")]


@pytest.mark.parametrize(
    ("attributes", "offence"),
    [
        ({"search_fields": ["name"]}, "search_fields"),
        ({"get_columns": staticmethod(_a_sortable_column)}, "sortable"),
        ({"get_export_columns": staticmethod(_an_export_column)}, "export"),
        ({"noun": ""}, "noun"),
    ],
)
def test_a_sequence_table_using_a_query_only_feature_fails_when_defined(
    attributes: dict[str, object], offence: str
) -> None:
    table = _sequence_table(**attributes)

    with pytest.raises(ImproperlyConfigured, match=offence):

        class _Panel(StubSequenceTablePanel):
            data_table = table


def test_a_sequence_table_may_declare_filters() -> None:
    class _Panel(StubSequenceTablePanel):
        data_table = _sequence_table(get_filters=staticmethod(_a_filter))


def test_a_queryset_table_may_use_the_query_only_features() -> None:
    class _Panel(DataTablePanel):
        data_table = _sequence_table(search_fields=["name"])
        table_key = "queryset"


def _bound(panel_class: type[DataTablePanel]) -> DataTablePanel:
    return panel_class(
        PanelContext(
            request=RequestFactory().get("/p"),
            instance=None,
            base_url="/p",
            name="",
            config=SectionConfigBase,
            page_url="/p",
        )
    )


def test_a_sequence_table_with_bulk_actions_fails_loudly() -> None:
    class _Panel(StubSequenceTablePanel):
        def get_bulk_actions(self) -> list[BulkAction]:
            return [StubBulkAction()]

    with pytest.raises(ImproperlyConfigured, match="bulk actions"):
        _bound(_Panel).get_context_data()


def test_child_rows_with_a_bulk_action_this_user_may_not_run_fail_loudly() -> None:
    class _Panel(StubChildRowsTablePanel):
        def get_bulk_actions(self) -> list[BulkAction]:
            return [StubForbiddenBulkAction()]

    with pytest.raises(ImproperlyConfigured, match="bulk actions"):
        _bound(_Panel).get_context_data()


def test_child_rows_with_bulk_actions_fail_loudly() -> None:
    class _Panel(StubChildRowsTablePanel):
        def get_bulk_actions(self) -> list[BulkAction]:
            return [StubBulkAction()]

    panel = _Panel(
        PanelContext(
            request=RequestFactory().get("/p"),
            instance=None,
            base_url="/p",
            name="",
            config=SectionConfigBase,
            page_url="/p",
        )
    )

    with pytest.raises(ImproperlyConfigured, match="bulk actions"):
        panel.get_context_data()


class _CountingEntriesPanel(StubEditableListPanel):
    calls = 0

    def get_entries(self) -> QuerySet[Model]:
        type(self).calls += 1
        return super().get_entries()


def _entries_html(parent: StubModel) -> lxml.html.HtmlElement:
    response = fetch(f"stubs/{parent.pk}/__tabs/entries", htmx=True)
    return lxml.html.fromstring(f"<div>{response.content.decode()}</div>")


def _add_triggers(root: lxml.html.HtmlElement, within: str) -> list[object]:
    found: list[object] = root.xpath(
        f"{within}//*[contains(@hx-get, '/__actions/add_entry')]"
    )
    return found


def test_an_editable_list_renders_entries_in_get_entries_order_with_detail(
    mock_site_context: Site,
) -> None:
    parent = make_stub()
    make_stub_entry(parent, "Beta", "second")
    make_stub_entry(parent, "Alpha", "first")

    root = _entries_html(parent)

    assert [
        " ".join(li.xpath("./div[1]/*[not(@data-item-footer)]//text()")).strip()
        for li in root.xpath("//section[@data-panel='entries']//ul/li")
    ] == ["Alpha first", "Beta second"]


def test_an_editable_list_shows_only_its_own_parents_entries(
    mock_site_context: Site,
) -> None:
    parent = make_stub()
    make_stub_entry(parent, "Mine")
    make_stub_entry(make_stub(), "Theirs")

    root = _entries_html(parent)

    assert len(root.xpath("//section[@data-panel='entries']//ul/li")) == 1


def test_an_empty_editable_list_shows_the_message_and_the_add_trigger_in_the_header(
    mock_site_context: Site,
) -> None:
    root = _entries_html(make_stub())

    assert "No entries yet." in root.text_content()
    assert len(_add_triggers(root, "//header")) == 1
    assert len(_add_triggers(root, "//*")) == 1


def test_an_editable_list_with_entries_has_the_add_trigger_in_the_header(
    mock_site_context: Site,
) -> None:
    parent = make_stub()
    make_stub_entry(parent, "Alpha")

    root = _entries_html(parent)

    assert len(_add_triggers(root, "//header")) == 1
    assert len(_add_triggers(root, "//*")) == 1


def test_an_editable_list_shows_no_add_trigger_when_the_add_is_denied(
    mock_site_context: Site,
) -> None:
    parent = make_stub()
    make_stub_entry(parent, "Alpha")
    RecordingCapabilityConfig.reset(answer=False)

    root = _entries_html(parent)

    assert _add_triggers(root, "//*") == []


def test_an_editable_list_without_a_parent_raises() -> None:
    with pytest.raises(ImproperlyConfigured):
        StubEditableListPanel(_ctx())


def test_an_editable_list_reads_its_entries_once_per_render(
    mock_site_context: Site,
) -> None:
    parent = make_stub()
    make_stub_entry(parent, "Alpha")
    _CountingEntriesPanel.calls = 0
    panel = _CountingEntriesPanel(_ctx(instance=parent))

    render_to_string(panel.template_name, panel.get_context_data())

    assert _CountingEntriesPanel.calls == 1


def test_an_editable_list_renders_five_entries_within_a_query_ceiling(
    mock_site_context: Site, django_assert_max_num_queries
) -> None:
    parent = make_stub()
    for n in range(5):
        make_stub_entry(parent, f"Entry {n}")

    with django_assert_max_num_queries(12):
        _entries_html(parent)


def test_an_editable_list_escapes_a_title_in_text_and_attributes(
    mock_site_context: Site,
) -> None:
    parent = make_stub()
    make_stub_entry(parent, 'x" onfocus="alert(1)', "<b>bold</b>")

    root = _entries_html(parent)

    assert root.xpath("//section[@data-panel='entries']//ul//b") == []
    assert root.xpath("//*[@onfocus]") == []
    assert (
        "<b>bold</b>"
        in root.xpath("//section[@data-panel='entries']//ul/li")[0].text_content()
    )


@pytest.mark.parametrize(
    ("detail", "name"),
    [("", "Edit Alpha"), ("first note", "Edit Alpha, first note")],
)
def test_an_edit_trigger_is_named_for_its_entry(
    mock_site_context: Site, detail: str, name: str
) -> None:
    parent = make_stub()
    make_stub_entry(parent, "Alpha", detail)

    root = _entries_html(parent)

    assert root.xpath(
        "//*[contains(@hx-get, '/__actions/edit_entry')]/@aria-label"
    ) == [name]


@pytest.mark.parametrize(
    ("detail", "name"),
    [("", "Remove Alpha"), ("first note", "Remove Alpha, first note")],
)
def test_a_remove_trigger_is_named_for_its_entry(
    mock_site_context: Site, detail: str, name: str
) -> None:
    parent = make_stub()
    make_stub_entry(parent, "Alpha", detail)

    root = _entries_html(parent)

    assert root.xpath(
        "//*[contains(@hx-get, '/__actions/remove_entry')]/@aria-label"
    ) == [name]


def test_a_remove_trigger_url_names_its_entry(mock_site_context: Site) -> None:
    parent = make_stub()
    entry = make_stub_entry(parent, "Alpha")

    root = _entries_html(parent)

    (url,) = root.xpath("//*[contains(@hx-get, '/__actions/remove_entry')]/@hx-get")
    assert url.endswith(f"/__actions/remove_entry?entry={entry.pk}")


def test_an_editable_list_shows_no_remove_trigger_when_the_remove_is_denied(
    mock_site_context: Site,
) -> None:
    parent = make_stub()
    make_stub_entry(parent, "Alpha")
    RecordingCapabilityConfig.reset(answer=False)

    root = _entries_html(parent)

    assert root.xpath("//*[contains(@hx-get, '/__actions/remove_entry')]") == []


def test_an_edit_trigger_url_names_its_entry(mock_site_context: Site) -> None:
    parent = make_stub()
    entry = make_stub_entry(parent, "Alpha")

    root = _entries_html(parent)

    (url,) = root.xpath("//*[contains(@hx-get, '/__actions/edit_entry')]/@hx-get")
    assert url.endswith(f"/__actions/edit_entry?entry={entry.pk}")


def test_an_edit_trigger_keeps_a_quote_bearing_title_in_one_aria_label(
    mock_site_context: Site,
) -> None:
    parent = make_stub()
    make_stub_entry(parent, 'x" onfocus="alert(1)')

    root = _entries_html(parent)

    assert root.xpath("//*[@onfocus]") == []
    assert root.xpath(
        "//*[contains(@hx-get, '/__actions/edit_entry')]/@aria-label"
    ) == ['Edit x" onfocus="alert(1)']


def test_an_editable_list_shows_no_edit_trigger_when_the_edit_is_denied(
    mock_site_context: Site,
) -> None:
    parent = make_stub()
    make_stub_entry(parent, "Alpha")
    RecordingCapabilityConfig.reset(answer=False)

    root = _entries_html(parent)

    assert root.xpath("//*[contains(@hx-get, '/__actions/edit_entry')]") == []


def _capped_entries_html(parent: StubModel, count: int) -> lxml.html.HtmlElement:
    for n in range(count):
        make_stub_entry(parent, f"Entry {n}")
    response = fetch(f"stubs/{parent.pk}/__tabs/entries_capped", htmx=True)
    return lxml.html.fromstring(f"<div>{response.content.decode()}</div>")


def _cap_lines(root: lxml.html.HtmlElement) -> list[str]:
    return [
        " ".join(line.text_content().split())
        for line in root.xpath("//footer//*[@data-editable-list-cap]")
    ]


def test_a_full_editable_list_shows_the_cap_line_in_place_of_the_add_trigger(
    mock_site_context: Site,
) -> None:
    root = _capped_entries_html(make_stub(), 2)

    assert _cap_lines(root) == [editable_list_cap_line(2)]
    assert _add_triggers(root, "//*") == []


def test_an_editable_list_below_its_cap_shows_the_add_trigger_and_no_cap_line(
    mock_site_context: Site,
) -> None:
    root = _capped_entries_html(make_stub(), 1)

    assert _cap_lines(root) == []
    assert len(_add_triggers(root, "//header")) == 1


def test_a_full_editable_list_shows_neither_when_the_add_is_denied(
    mock_site_context: Site,
) -> None:
    parent = make_stub()
    RecordingCapabilityConfig.reset(answer=False)

    root = _capped_entries_html(parent, 2)

    assert _cap_lines(root) == []
    assert _add_triggers(root, "//*") == []


def test_a_full_editable_list_still_renders_edit_and_remove_triggers(
    mock_site_context: Site,
) -> None:
    root = _capped_entries_html(make_stub(), 2)

    assert len(root.xpath("//*[contains(@hx-get, '/__actions/edit_entry')]")) == 2
    assert len(root.xpath("//*[contains(@hx-get, '/__actions/remove_entry')]")) == 2


LIST_LAYOUT_TABS = ["entries", "entries_table"]


def _layout_entries_html(parent: StubModel, tab: str) -> lxml.html.HtmlElement:
    response = fetch(f"stubs/{parent.pk}/__tabs/{tab}", htmx=True)
    return lxml.html.fromstring(f"<div>{response.content.decode()}</div>")


def _entry_names(root: lxml.html.HtmlElement, verb: str) -> list[str]:
    # The table layout draws each entry as a table row and as a card, so a name repeats.
    names: list[str] = root.xpath(
        f"//*[contains(@hx-get, '/__actions/{verb}_entry')]/@aria-label"
    )
    return list(dict.fromkeys(names))


@pytest.mark.parametrize("tab", LIST_LAYOUT_TABS)
def test_either_layout_orders_entries_by_get_entries(
    mock_site_context: Site, tab: str
) -> None:
    parent = make_stub()
    make_stub_entry(parent, "Beta", "second")
    make_stub_entry(parent, "Alpha", "first")

    root = _layout_entries_html(parent, tab)

    assert _entry_names(root, "edit") == [
        "Edit Alpha, first",
        "Edit Beta, second",
    ]


@pytest.mark.parametrize("tab", LIST_LAYOUT_TABS)
def test_either_layout_shows_an_entrys_title_and_detail(
    mock_site_context: Site, tab: str
) -> None:
    parent = make_stub()
    make_stub_entry(parent, "Alpha", "first note")

    root = _layout_entries_html(parent, tab)

    assert "Alpha" in root.text_content()
    assert "first note" in root.text_content()


@pytest.mark.parametrize("tab", LIST_LAYOUT_TABS)
def test_either_layout_names_an_entry_without_detail_by_its_title(
    mock_site_context: Site, tab: str
) -> None:
    parent = make_stub()
    make_stub_entry(parent, "Alpha")

    root = _layout_entries_html(parent, tab)

    assert _entry_names(root, "remove") == ["Remove Alpha"]


@pytest.mark.parametrize("tab", LIST_LAYOUT_TABS)
def test_either_layout_shows_the_empty_message_and_one_add_trigger(
    mock_site_context: Site, tab: str
) -> None:
    root = _layout_entries_html(make_stub(), tab)

    assert "No entries yet." in root.text_content()
    assert len(_add_triggers(root, "//*")) == 1


@pytest.mark.parametrize(
    ("tab", "count"), [("entries_capped", 2), ("entries_table", 2)]
)
def test_either_layout_shows_the_cap_line_when_full(
    mock_site_context: Site, tab: str, count: int
) -> None:
    parent = make_stub()
    for n in range(count):
        make_stub_entry(parent, f"Entry {n}")

    root = _layout_entries_html(parent, tab)

    assert _cap_lines(root) == [editable_list_cap_line(2)]


@pytest.mark.parametrize(("allowed", "handles"), [(True, 2), (False, 0)])
def test_only_a_user_who_may_change_the_parent_gets_a_reorderable_list(
    mock_site_context: Site, allowed: bool, handles: int
) -> None:
    parent = make_stub()
    make_stub_entry(parent, "Alpha")
    make_stub_entry(parent, "Beta")
    RecordingCapabilityConfig.reset(answer=allowed)

    root = _layout_entries_html(parent, "entries_reorder")

    assert len(root.xpath("//*[@data-sortable-handle]")) == handles
    assert len(root.xpath("//*[@data-sortable-item]")) == handles


def test_a_table_layout_list_cannot_be_reordered(mock_site_context: Site) -> None:
    class _Panel(StubReorderEditableListPanel):
        layout = "table"

    with pytest.raises(ImproperlyConfigured, match="reorder_action_class"):
        _Panel(
            PanelContext(
                request=RequestFactory().get("/p"),
                instance=make_stub(),
                base_url="/p",
                name="entries",
                config=RecordingCapabilityConfig,
            )
        )


def test_the_table_layout_is_a_table_named_by_the_panels_title(
    mock_site_context: Site,
) -> None:
    parent = make_stub()
    make_stub_entry(parent, "Alpha")

    root = _layout_entries_html(parent, "entries_table")

    (caption,) = root.xpath("//table/caption")
    assert caption.text_content().strip() == "Entries"
    assert root.xpath("//div[@role='region']/@aria-label") == ["Entries", "Entries"]


def test_the_table_layout_has_a_column_header_cell_per_column(
    mock_site_context: Site,
) -> None:
    parent = make_stub()
    make_stub_entry(parent, "Alpha")

    root = _layout_entries_html(parent, "entries_table")

    assert root.xpath("//table/thead//th/@scope") == ["col", "col"]
    assert " ".join(root.xpath("//table/thead//th[1]")[0].text_content().split()) == (
        "Stub entry"
    )


def test_the_table_layout_has_an_edit_and_a_remove_button_per_entry(
    mock_site_context: Site,
) -> None:
    parent = make_stub()
    make_stub_entry(parent, "Alpha")
    make_stub_entry(parent, "Beta")

    root = _layout_entries_html(parent, "entries_table")

    assert (
        len(root.xpath("//table//*[contains(@hx-get, '/__actions/edit_entry')]")) == 2
    )
    assert (
        len(root.xpath("//table//*[contains(@hx-get, '/__actions/remove_entry')]")) == 2
    )


def test_the_table_layouts_cards_keep_edit_and_remove_outside_the_label_grid(
    mock_site_context: Site,
) -> None:
    """Each card's buttons sit together outside the label/value grid.

    They used to be slotted into the card's two-column definition list, whose
    rows are dissolved into grid cells, so every button became its own cell.
    """
    parent = make_stub()
    make_stub_entry(parent, "Alpha", "first")

    root = _layout_entries_html(parent, "entries_table")

    (card,) = root.xpath("//ul[@data-row-cards]/li")
    assert not card.xpath(".//dl//*[contains(@hx-get, '/__actions/')]")
    (edit,) = card.xpath(".//*[contains(@hx-get, '/__actions/edit_entry')]")
    (remove,) = card.xpath(".//*[contains(@hx-get, '/__actions/remove_entry')]")
    assert edit.getparent() is remove.getparent()


def test_the_table_layout_states_the_entry_count(mock_site_context: Site) -> None:
    parent = make_stub()
    for title in ("Alpha", "Beta"):
        make_stub_entry(parent, title)

    root = _layout_entries_html(parent, "entries_table")

    assert [p.text_content() for p in root.xpath("//*[@data-entry-count]")] == [
        "2 stub entries"
    ]


def _remove_trigger_focus_hooks(root: lxml.html.HtmlElement) -> list[str]:
    hooks: list[str] = root.xpath(
        "//*[@data-editable-list-action='remove_entry']/@data-focus-after-remove"
    )
    return hooks


def test_a_remove_trigger_names_the_next_entry_to_focus(
    mock_site_context: Site,
) -> None:
    parent = make_stub()
    first = make_stub_entry(parent, "A")
    middle = make_stub_entry(parent, "B")
    last = make_stub_entry(parent, "C")

    root = _entries_html(parent)

    assert _remove_trigger_focus_hooks(root) == [
        str(middle.pk),
        str(last.pk),
        str(middle.pk),
    ]
    assert first.pk != last.pk


def test_the_last_entrys_remove_trigger_names_the_previous_entry(
    mock_site_context: Site,
) -> None:
    parent = make_stub()
    first = make_stub_entry(parent, "A")
    make_stub_entry(parent, "B")

    root = _entries_html(parent)

    assert _remove_trigger_focus_hooks(root)[-1] == str(first.pk)


def test_an_only_entrys_remove_trigger_names_no_entry_to_focus(
    mock_site_context: Site,
) -> None:
    parent = make_stub()
    make_stub_entry(parent, "A")

    root = _entries_html(parent)

    assert _remove_trigger_focus_hooks(root) == [""]


def test_the_add_trigger_carries_its_action_hook(mock_site_context: Site) -> None:
    root = _entries_html(make_stub())

    assert root.xpath(
        "//*[contains(@hx-get, '/__actions/add_entry')]/@data-editable-list-action"
    ) == ["add_entry"]


@pytest.mark.parametrize("verb", ["edit", "remove"])
def test_an_entry_trigger_carries_its_action_pk_and_title_hooks(
    mock_site_context: Site, verb: str
) -> None:
    parent = make_stub()
    entry = make_stub_entry(parent, "Alpha", "first note")

    root = _entries_html(parent)

    (trigger,) = root.xpath(f"//*[contains(@hx-get, '/__actions/{verb}_entry')]")
    assert trigger.get("data-editable-list-action") == f"{verb}_entry"
    assert trigger.get("data-entry-pk") == str(entry.pk)
    assert trigger.get("data-entry-title") == "Alpha"


@pytest.mark.parametrize(("tab", "drawn"), [("entries", 1), ("entries_table", 2)])
def test_each_drawing_of_an_entry_carries_its_pk_and_title(
    mock_site_context: Site, tab: str, drawn: int
) -> None:
    """The script reads a changed entry's title from the entry itself, since
    a person who may add but not change has no Edit trigger to read it from.
    The table layout draws each entry as a row and as a card."""
    parent = make_stub()
    entry = make_stub_entry(parent, "Alpha", "first note")

    root = _layout_entries_html(parent, tab)

    drawings = root.xpath("//*[@data-editable-list-entry]")
    assert len(drawings) == drawn
    for drawing in drawings:
        assert drawing.get("data-entry-pk") == str(entry.pk)
        assert drawing.get("data-entry-title") == "Alpha"


@pytest.mark.parametrize("tab", ["entries", "entries_table"])
def test_a_list_row_or_card_puts_its_buttons_in_an_item_footer(
    mock_site_context: Site, tab: str
) -> None:
    """In a list row and a phone card the Edit and Remove buttons sit together
    in the entry's footer, under the detail; the detail is never a grid cell
    beside them."""
    parent = make_stub()
    make_stub_entry(parent, "Alpha", "first note")

    root = _layout_entries_html(parent, tab)

    (entry,) = root.xpath("//li[@data-editable-list-entry]")
    (footer,) = entry.cssselect("[data-item-footer]")
    assert [
        trigger.get("data-editable-list-action")
        for trigger in footer.xpath(".//*[@data-editable-list-action]")
    ] == ["edit_entry", "remove_entry"]
    (detail,) = entry.xpath(".//p[normalize-space()='first note']")
    assert not detail.xpath("ancestor::dl")
    assert not footer.xpath("ancestor::dl")
    in_order = list(entry.iter())
    assert in_order.index(detail) < in_order.index(footer)


@pytest.mark.parametrize(("tab", "drawn"), [("entries", 1), ("entries_table", 2)])
def test_an_entrys_body_is_escaped_text_under_its_detail(
    mock_site_context: Site, monkeypatch: pytest.MonkeyPatch, tab: str, drawn: int
) -> None:
    parent = make_stub()
    make_stub_entry(parent, "Alpha")
    body = "<b>Plan</b>\nProcess"
    monkeypatch.setattr(
        StubEditableListPanel,
        "get_summary",
        lambda panel, entry: EditableListSummary(
            title=entry.title, detail="first note", body=body
        ),
    )

    root = _layout_entries_html(parent, tab)

    # A phone card draws the title in a paragraph of its own.
    paragraphs = root.xpath("//*[@data-editable-list-entry]//p[. != 'Alpha']")
    assert [p.text_content() for p in paragraphs] == ["first note", body] * drawn
    assert not root.xpath("//b")


@pytest.mark.parametrize(("tab", "drawn"), [("entries", 1), ("entries_table", 2)])
def test_a_list_with_some_pictures_draws_a_placeholder_for_the_rest(
    mock_site_context: Site, monkeypatch: pytest.MonkeyPatch, tab: str, drawn: int
) -> None:
    parent = make_stub()
    make_stub_entry(parent, "Alpha")
    make_stub_entry(parent, "Beta")
    monkeypatch.setattr(
        StubEditableListPanel,
        "get_summary",
        lambda panel, entry: EditableListSummary(
            title=entry.title,
            image_url="/alpha.png" if entry.title == "Alpha" else "",
        ),
    )

    root = _layout_entries_html(parent, tab)

    pictured = root.xpath("//*[@data-entry-title='Alpha'][@data-editable-list-entry]")
    bare = root.xpath("//*[@data-entry-title='Beta'][@data-editable-list-entry]")
    assert [entry.xpath(".//img/@src") for entry in pictured] == [
        ["/alpha.png"]
    ] * drawn
    assert [len(entry.xpath(".//*[@aria-hidden='true']//svg")) for entry in bare] == [
        1
    ] * drawn
    assert not root.xpath("//*[@data-entry-title='Beta']//img")


@pytest.mark.parametrize("tab", ["entries", "entries_table"])
def test_a_list_with_no_pictures_draws_no_picture_or_placeholder(
    mock_site_context: Site, tab: str
) -> None:
    parent = make_stub()
    make_stub_entry(parent, "Alpha")

    root = _layout_entries_html(parent, tab)

    entries = "//*[@data-editable-list-entry]"
    assert root.xpath(entries)
    assert not root.xpath(f"{entries}//img")
    assert not root.xpath(f"{entries}//*[@aria-hidden='true']")


def test_a_quote_in_a_title_stays_one_escaped_entry_title_value(
    mock_site_context: Site,
) -> None:
    parent = make_stub()
    make_stub_entry(parent, 'x" onfocus="alert(1)')

    root = _entries_html(parent)

    assert root.xpath(
        "//*[@data-editable-list-action='edit_entry']/@data-entry-title"
    ) == ['x" onfocus="alert(1)']
    assert root.xpath("//*[@data-editable-list-entry]/@data-entry-title") == [
        'x" onfocus="alert(1)'
    ]
    assert not root.xpath("//*[@onfocus]")


@pytest.mark.parametrize(
    ("index", "length", "expected"),
    [(0, 3, 1), (1, 3, 2), (2, 3, 1), (0, 1, None)],
)
def test_neighbour_index_is_the_next_entry_else_the_previous_else_none(
    index: int, length: int, expected: int | None
) -> None:
    assert neighbour_index(index, length) == expected


class _LabelledCountsPanel(Panel):
    title = "Items"

    def get_tab_counts(self) -> list[TabCount]:
        return [TabCount(2, "open"), TabCount(3, "closed")]


class _PlainCountPanel(Panel):
    title = "Plain"

    def get_tab_count(self) -> int | None:
        return 0


class _NoCountPanel(Panel):
    title = "Bare"


class _CountedTabs(TabSet):
    title = "Counted"
    children = {
        "items": _LabelledCountsPanel,
        "plain": _PlainCountPanel,
        "bare": _NoCountPanel,
    }


def _tab_nav_links() -> dict[str, lxml.html.HtmlElement]:
    tabs = _CountedTabs(_ctx())
    html = render_to_string(
        "panel_framework/panels/_tab_nav.html",
        {
            "tabs": tabs.tabs,
            "title": tabs.title,
            "region_id": "region",
            "in_band": False,
        },
    )
    document = lxml.html.fromstring(html)
    return {
        link.get("href").rsplit("/", 1)[-1]: link
        for link in document.cssselect("nav a")
    }


def test_a_panel_with_only_get_tab_count_gets_one_unlabelled_count() -> None:
    assert _PlainCountPanel(_ctx()).get_tab_counts() == (TabCount(0),)


def test_a_panel_with_no_count_gets_no_counts() -> None:
    assert _NoCountPanel(_ctx()).get_tab_counts() is None


def test_a_tab_with_two_labelled_counts_shows_both_and_one_separator() -> None:
    link = _tab_nav_links()["items"]

    spans = link.cssselect("span")
    assert [span.text_content().strip() for span in spans] == [
        "2 open",
        "\u00b7",
        "3 closed",
    ]
    assert [span.get("aria-hidden") for span in spans] == [None, "true", None]


def test_the_accessible_text_of_a_tab_holds_every_count_and_label() -> None:
    link = _tab_nav_links()["items"]

    visible = " ".join(
        [link.text.strip()]
        + [
            span.text_content().strip()
            for span in link.cssselect("span:not([aria-hidden])")
        ]
    )
    assert visible == "Items 2 open 3 closed"


def test_a_zero_count_still_renders() -> None:
    (span,) = _tab_nav_links()["plain"].cssselect("span")

    assert span.text_content() == "0"


def test_a_single_unlabelled_count_renders_as_one_span_with_the_number() -> None:
    (span,) = _tab_nav_links()["plain"].cssselect("span")

    assert span.text_content() == "0"
    assert span.get("aria-hidden") is None


def test_a_tab_with_no_count_renders_no_span() -> None:
    assert _tab_nav_links()["bare"].cssselect("span") == []


def _row_actions_page(
    panel_class: type[DataTablePanel] = StubRowActionsTablePanel,
) -> lxml.html.HtmlElement:
    request = make_request("rows")
    panel = panel_class(
        PanelContext(
            request=request,
            instance=None,
            base_url=reverse(
                "panel_framework_test:row-actions", kwargs={"path_string": "rows"}
            ),
            name="",
            config=RecordingCapabilityConfig,
        )
    )
    html = render_to_string(
        panel.template_name, panel.get_context_data(), request=request
    )
    return lxml.html.fromstring(html)


def _table_with(*names: str) -> type[DataTablePanel]:
    """The stub row-actions panel, its table naming only `names`."""

    class Table(StubRowActionsDataTable):
        row_actions = names

    class NarrowedPanel(StubRowActionsTablePanel):
        data_table = Table

    return NarrowedPanel


def _buttons(cell: lxml.html.HtmlElement) -> list[lxml.html.HtmlElement]:
    """The controls of a row's actions cell that sit outside its menu."""
    return cell.xpath(
        ".//*[self::a or self::button][not(ancestor::*[@data-action-menu])]"
    )


def _menu_entries(cell: lxml.html.HtmlElement) -> list[str]:
    """The names of the menu's items in order, "---" for its divider."""
    entries = _script_on(cell, './/*[@role="menuitem" or @role="separator"]')
    return _names(entries)


def _names(entries: list[lxml.html.HtmlElement]) -> list[str]:
    return [
        "---" if entry.get("role") == "separator" else entry.get("aria-label")
        for entry in entries
    ]


def _script_on(
    element: lxml.html.HtmlElement, path: str
) -> list[lxml.html.HtmlElement]:
    """The elements at `path` in the copy a browser with JavaScript shows."""
    return element.xpath(f"{path}[not(ancestor::noscript)]")


def _row_param(url: str) -> list[str]:
    return parse_qs(urlsplit(url).query)["row"]


def test_a_row_draws_two_buttons_then_its_menu_with_destructive_items_last(
    mock_site_context: Site,
) -> None:
    age = make_stub_sortable("Age", 1)

    page = _row_actions_page()

    [cell] = page.xpath("//tbody/tr/td[@data-row-actions]")
    assert [button.get("aria-label") for button in _buttons(cell)] == [
        "Edit: Age",
        "Pin: Age",
    ]
    assert _menu_entries(cell) == [
        "Send to end: Age",
        "History: Age",
        "Restricted: Age",
        "---",
        "Delete: Age",
    ]
    [menu] = cell.xpath(".//*[@data-action-menu]")
    assert menu.get("data-action-menu") == f"rowactions-table:{row_key_of(age)}"
    [trigger] = menu.xpath('.//button[@aria-haspopup="menu"]')
    assert trigger.get("aria-label") == "More actions for Age"
    [details] = menu.xpath("./noscript/details")
    [summary] = details.xpath("./summary")
    assert summary.get("aria-label") == "More actions for Age"
    [fallback] = details.xpath('.//*[@role="menu"]')
    entries = fallback.xpath('.//*[@role="menuitem" or @role="separator"]')
    assert _names(entries) == _menu_entries(cell)
    assert len(page.xpath("//thead/tr/th")) == 2
    [pin] = cell.xpath('.//*[@aria-label="Pin: Age"]')
    [send_to_end] = _script_on(cell, './/*[@aria-label="Send to end: Age"]')
    assert urlsplit(pin.get("hx-post")).path.endswith("/__actions/pin_row")
    assert urlsplit(send_to_end.get("hx-post")).path.endswith(
        "/__actions/send_row_to_end"
    )
    request_attributes = ("hx-target", "hx-swap", "hx-disabled-elt")
    on_the_button = [pin.get(name) for name in request_attributes]
    assert on_the_button == [send_to_end.get(name) for name in request_attributes]
    assert None not in on_the_button
    assert pin.get("data-post-on-click") is not None
    assert send_to_end.get("data-post-on-click") is not None


def test_every_row_control_names_its_row(mock_site_context: Site) -> None:
    label = "O'Brien <b>"
    row = make_stub_sortable(label, 1)

    [cell] = _row_actions_page().xpath("//tbody/tr/td[@data-row-actions]")

    controls = _script_on(cell, ".//*[@hx-get or @hx-post]")
    urls = [control.get("hx-get") or control.get("hx-post") for control in controls]
    assert [_row_param(url) for url in urls] == [[str(row.pk)]] * 6
    assert [control.get("aria-label") for control in controls] == [
        f"Edit: {label}",
        f"Pin: {label}",
        f"Send to end: {label}",
        f"History: {label}",
        f"Restricted: {label}",
        f"Delete: {label}",
    ]


def test_a_post_item_submits_a_form_of_its_own_outside_the_bulk_form(
    mock_site_context: Site,
) -> None:
    make_stub_sortable("Age", 1)

    page = _row_actions_page(StubRowBulkTablePanel)

    items = page.xpath("//tbody//*[@data-action-menu]//button[@formaction]")
    assert {item.get("type") for item in items} == {"submit"}
    [form_id] = {item.get("form") for item in items}
    [form] = page.xpath("//form[@id=$form_id]", form_id=form_id)
    assert form.get("method") == "post"
    assert form.xpath("./input[@name='csrfmiddlewaretoken']")
    assert form.xpath("ancestor::form") == []


@pytest.mark.parametrize(
    "panel_class", [StubRowBulkTablePanel, _table_with("edit_row", "pin_row")]
)
def test_a_post_button_on_a_row_submits_a_form_outside_the_bulk_form(
    mock_site_context: Site,
    panel_class: type[DataTablePanel],
) -> None:
    """A row button that posts was a `type="button"` with only htmx attributes,
    so pressing it did nothing with JavaScript off."""
    make_stub_sortable("Age", 1)

    page = _row_actions_page(panel_class)

    # The table row's and the card's.
    buttons = page.xpath("//button[@aria-label='Pin: Age']")
    assert len(buttons) == 2
    assert {button.get("type") for button in buttons} == {"submit"}
    assert all(button.get("formaction") for button in buttons)
    [form_id] = {button.get("form") for button in buttons}
    [form] = page.xpath("//form[@id=$form_id]", form_id=form_id)
    assert form.get("method") == "post"
    assert form.xpath("./input[@name='csrfmiddlewaretoken']")
    assert form.xpath("ancestor::form") == []


def test_a_plain_post_from_a_row_button_returns_to_the_page_it_was_on(
    client: Client, mock_site_context: Site
) -> None:
    row = make_stub_sortable("Age", 1)
    client.force_login(make_staff_user())
    url = reverse("panel_framework_test:row-actions", kwargs={"path_string": "rows"})
    page = lxml.html.fromstring(client.get(f"{url}?rowactions-page=1").content)
    [button, _card] = page.xpath("//button[@aria-label='Pin: Age']")

    response = client.post(button.get("formaction"))

    assert response.status_code == 303
    assert response["Location"] == f"{url}?rowactions-page=1"
    row.refresh_from_db()
    assert row.is_pinned


@pytest.fixture
def row_post(client: Client, mock_site_context: Site) -> tuple[StubSortable, str]:
    """A row, and the `formaction` of its "Send to end" item on a page that
    has a query string. `client` is signed in as staff."""
    row = make_stub_sortable("Age", 1)
    make_stub_sortable("Name", 2)
    client.force_login(make_staff_user())
    url = reverse("panel_framework_test:row-actions", kwargs={"path_string": "rows"})
    page = lxml.html.fromstring(client.get(f"{url}?rowactions-page=1").content)
    [item, _copy] = page.xpath(
        "//tbody//button[@aria-label='Send to end: Age'][@formaction]"
    )
    return row, item.get("formaction")


def test_a_plain_post_to_a_post_item_returns_to_the_page_it_was_on(
    client: Client, row_post: tuple[StubSortable, str]
) -> None:
    row, formaction = row_post

    response = client.post(formaction)

    url = reverse("panel_framework_test:row-actions", kwargs={"path_string": "rows"})
    assert response.status_code == 303
    assert response["Location"] == f"{url}?rowactions-page=1"
    row.refresh_from_db()
    assert row.position == 3


def test_a_plain_post_with_an_off_site_return_url_stays_on_the_panels_page(
    client: Client, row_post: tuple[StubSortable, str]
) -> None:
    row, formaction = row_post
    parts = urlsplit(formaction)
    query = urlencode({"row": row.pk, "next": "https://elsewhere.example/"})

    response = client.post(f"{parts.path}?{query}")

    assert response.status_code == 303
    assert response["Location"] == reverse(
        "panel_framework_test:row-actions", kwargs={"path_string": "rows"}
    )


def test_a_menu_of_only_destructive_items_has_no_divider(
    mock_site_context: Site,
) -> None:
    make_stub_sortable("Age", 1)

    page = _row_actions_page(_table_with("edit_row", "delete_row"))

    [cell] = page.xpath("//tbody/tr/td[@data-row-actions]")
    assert _menu_entries(cell) == ["Delete: Age"]


def test_a_row_with_nothing_for_a_menu_draws_none(mock_site_context: Site) -> None:
    make_stub_sortable("Age", 1)

    page = _row_actions_page(_table_with("edit_row", "pin_row"))

    [cell] = page.xpath("//tbody/tr/td[@data-row-actions]")
    assert len(_buttons(cell)) == 2
    assert cell.xpath(".//*[@data-action-menu]") == []


def test_an_action_the_request_may_not_run_is_on_no_row(
    mock_site_context: Site,
) -> None:
    make_stub_sortable("Age", 1)
    make_stub_sortable("Name", 2)
    RecordingCapabilityConfig.reset(answer=False)

    page = _row_actions_page(_table_with("restricted_row", "edit_row"))

    cells = page.xpath("//tbody/tr/td[@data-row-actions]")
    assert [
        [control.get("aria-label") for control in cell.xpath(".//*[@aria-label]")]
        for cell in cells
    ] == [["Edit: Age"], ["Edit: Name"]]


class _ActionWithoutRowParam(PanelAction):
    action_name = "no_row"
    capability = "panel_framework.delete_stubsortable"


class _RowReorderAction(ReorderRowAction):
    action_name = "move_row"
    row_param = "row"


@pytest.mark.parametrize("name", ["missing", "no_row", "move_row"])
def test_a_row_action_a_row_cannot_draw_is_improperly_configured(
    mock_site_context: Site, name: str
) -> None:
    class BadPanel(_table_with(name)):
        def get_actions(self) -> list[PanelAction]:
            return [_ActionWithoutRowParam(), _RowReorderAction(), StubRowEditAction()]

    RecordingCapabilityConfig.reset(answer=False)

    with pytest.raises(ImproperlyConfigured, match=f"Table.*'{name}'.*BadPanel"):
        _row_actions_page(BadPanel)


def test_the_empty_state_spans_the_actions_column(mock_site_context: Site) -> None:
    page = _row_actions_page()

    [cell] = page.xpath("//tbody/tr/td")
    assert cell.get("colspan") == "2"


@pytest.fixture
def twenty_rows(mock_site_context: Site) -> None:
    for number in range(20):
        make_stub_sortable(f"Row {number}", number)


@pytest.mark.usefixtures("twenty_rows")
def test_row_actions_cost_no_query_per_row(
    django_assert_max_num_queries: pytest_django.DjangoAssertNumQueries,
) -> None:
    with django_assert_max_num_queries(6):
        _row_actions_page()


@dataclass(frozen=True)
class _ComputedRow:
    pk: int
    name: str


class _OpenRowAction(PostOnClickAction):
    """Acts on a row of any kind, and names it by its pk or its name."""

    label = "Open"
    action_name = "open_row"
    row_param = "item"

    def get_row_value(self, row: object) -> str:
        return str(getattr(row, "pk", None) or getattr(row, "name", ""))


class _StubOnlyAction(PostOnClickAction):
    """Acts on `StubModel` rows only, and says yes to whatever row it is asked about."""

    label = "Touch"
    action_name = "touch_row"
    row_param = "item"
    row_model = StubModel

    def is_offered_for_row(self, ctx: PanelContext, row: object) -> bool:
        return True


def _actions_cells(page: lxml.html.HtmlElement) -> list[list[str]]:
    """The names of each table row's controls, row by row."""
    return [
        [control.get("aria-label") for control in cell.xpath(".//*[@aria-label]")]
        for cell in page.xpath("//tbody/tr/td[@data-row-actions]")
    ]


def test_an_action_bound_to_a_model_is_on_that_models_rows_only(
    mock_site_context: Site,
) -> None:
    stub = make_stub()
    rows = [stub, make_stub_entry(stub, "Entry"), _ComputedRow(pk=1, name="c")]

    class Table(DataTable):
        noun = "records"
        noun_singular = "record"
        row_actions = ("touch_row", "open_row")

        @staticmethod
        def get_columns() -> list[Column]:
            return [
                Column(
                    header="Key",
                    template_name="cotton/data-table-cells/text.html",
                    attr="pk",
                )
            ]

        @staticmethod
        def get_row_label(row: object) -> str:
            return type(row).__name__

    class MixedPanel(DataTablePanel):
        data_table = Table
        table_key = "mixedactions"

        def get_row_sequence(self, request: HttpRequest) -> Sequence[object]:
            return rows

        def get_actions(self) -> list[PanelAction]:
            return [_StubOnlyAction(), _OpenRowAction()]

    page = _row_actions_page(MixedPanel)

    assert _actions_cells(page) == [
        ["Touch: StubModel", "Open: StubModel"],
        ["Open: StubEntry"],
        ["Open: _ComputedRow"],
    ]


def test_an_action_is_left_off_a_row_it_is_not_offered_for(
    mock_site_context: Site,
) -> None:
    make_stub_sortable("Age", 1, is_pinned=True)
    make_stub_sortable("Name", 2)

    page = _row_actions_page(StubRowOfferedTablePanel)

    assert _actions_cells(page) == [[], ["Pin: Name"]]
    cards = page.xpath("//ul/li")
    assert [len(card.xpath(".//*[@data-item-footer]")) for card in cards] == [0, 1]


def test_a_submit_for_a_row_that_does_not_offer_the_action_is_refused_by_it(
    mock_site_context: Site,
) -> None:
    pinned = make_stub_sortable("Age", 1, is_pinned=True)
    request = make_request(
        f"offered/__actions/pin_row?row={pinned.pk}", method="post", htmx=True
    )

    response = call_view(
        request,
        "offered/__actions/pin_row",
        config=ROW_ACTIONS_CONFIG,
        url_name="panel_framework_test:row-actions",
    )

    assert response.status_code == 422
    assert b"This row is already pinned." in response.content


class _RightAlignedPositionTable(StubRowActionsDataTable):
    @staticmethod
    def get_columns() -> list[Column]:
        return [
            *StubRowActionsDataTable.get_columns(),
            Column(
                header="Position",
                template_name="cotton/data-table-cells/text.html",
                attr="position",
                sortable=True,
                align="right",
            ),
        ]


class _RightAlignedPositionPanel(StubRowActionsTablePanel):
    data_table = _RightAlignedPositionTable


def test_a_right_aligned_column_marks_its_header_and_cells_and_no_card(
    mock_site_context: Site,
) -> None:
    make_stub_sortable("Age", 1)

    page = _row_actions_page(_RightAlignedPositionPanel)

    [header] = page.xpath("//thead/tr/th[.//a[contains(@href, 'sort=position')]]")
    [cell] = page.xpath("//tbody/tr/td[normalize-space()='1']")
    assert page.xpath("//*[@data-align='right']") == [header, cell]
    assert page.xpath("//*[@data-align]") == [header, cell]


class _RightAlignedChildRowsTable(StubChildRowsDataTable):
    @staticmethod
    def get_columns() -> list[Column]:
        primary, *others = StubChildRowsDataTable.get_columns()
        return [replace(primary, align="right"), *others]


class _RightAlignedChildRowsPanel(StubChildRowsTablePanel):
    data_table = _RightAlignedChildRowsTable


def test_a_right_aligned_primary_column_marks_the_cell_that_indents_a_child_row(
    mock_site_context: Site,
) -> None:
    page = _row_actions_page(_RightAlignedChildRowsPanel)

    [leaf] = page.xpath("//tbody/tr/td[normalize-space()='leaf-one']")
    assert leaf.get("data-align") == "right"


def _child_rows_with_actions(
    panel_class: type[DataTablePanel],
) -> type[DataTablePanel]:
    """`panel_class` with an action on each of its rows."""

    class Table(panel_class.data_table):
        row_actions = ("open_row",)

    class ActingPanel(panel_class):
        data_table = Table

        def get_actions(self) -> list[PanelAction]:
            return [_OpenRowAction()]

    return ActingPanel


def test_child_rows_of_a_sequence_table_draw_actions_and_a_note_does_not(
    mock_site_context: Site,
) -> None:
    page = _row_actions_page(_child_rows_with_actions(StubChildRowsTablePanel))

    expected = [
        ["Open: group"],
        ["Open: inner-group"],
        ["Open: leaf-one"],
        ["Open: leaf-two"],
        ["Open: middle-leaf"],
        ["Open: top-leaf"],
    ]
    assert _actions_cells(page) == expected
    cards = page.xpath("//ul/li")
    assert [
        [
            control.get("aria-label")
            for control in card.xpath(".//*[@data-item-footer]//button")
        ]
        for card in cards
    ] == [*expected[:5], [], expected[5]]


@pytest.mark.parametrize(
    ("group", "names"),
    [("alpha", [["Open: alpha-one"], ["Open: alpha-two"]]), ("empty", [])],
)
def test_rows_fetched_with_a_group_draw_actions_and_a_note_does_not(
    mock_site_context: Site, group: str, names: list[list[str]]
) -> None:
    panel = bind_table_panel(_child_rows_with_actions(StubOnOpenTablePanel))

    context = panel.get_group_context(group_digest(group))

    html = render_to_string(
        "panel_framework/child_rows_response.html", context, request=panel.request
    )
    [table, cards] = lxml.html.fragments_fromstring(html)
    assert [
        [control.get("aria-label") for control in row.xpath(".//button[@hx-post]")]
        for row in table.xpath(".//td[@data-row-actions]")
    ] == names
    assert [
        [control.get("aria-label") for control in footer.xpath(".//button")]
        for footer in cards.xpath(".//*[@data-item-footer]")
    ] == names


class _OwnTriggerAction(_OpenRowAction):
    label = "Own"
    action_name = "own_row"
    trigger_template_name = "panel_framework/test_own_trigger.html"


class _OwnTriggerMenuAction(_OwnTriggerAction):
    label = "Tucked"
    action_name = "tucked_row"
    show = "menu"
    menu_item_template_name = "panel_framework/test_own_menu_item.html"


class _OwnTriggerNoItemAction(_OwnTriggerAction):
    action_name = "bare_row"
    show = "menu"


def _own_trigger_panel(*actions: type[PanelAction]) -> type[DataTablePanel]:
    class Table(StubRowActionsDataTable):
        row_actions = tuple(action.action_name for action in actions)

    class OwnPanel(StubRowActionsTablePanel):
        data_table = Table

        def get_actions(self) -> list[PanelAction]:
            return [action() for action in actions]

    return OwnPanel


def test_an_action_with_its_own_templates_is_drawn_with_the_rows_url_and_name(
    mock_site_context: Site,
) -> None:
    row = make_stub_sortable("Age", 1)

    page = _row_actions_page(
        _own_trigger_panel(_OwnTriggerAction, _OwnTriggerMenuAction)
    )

    [cell] = page.xpath("//tbody/tr/td[@data-row-actions]")
    [button] = cell.xpath(".//*[@data-own-trigger]")
    [item] = _script_on(cell, ".//*[@data-own-menu-item]")
    assert [button.get("aria-label"), item.get("aria-label")] == [
        "Own: Age",
        "Tucked: Age",
    ]
    urls = [button.get("data-url"), item.get("data-url")]
    assert [parse_qs(urlsplit(url).query)["item"] for url in urls] == [
        [str(row.pk)]
    ] * 2


def test_an_own_trigger_action_in_a_menu_needs_its_own_menu_item(
    mock_site_context: Site,
) -> None:
    make_stub_sortable("Age", 1)

    with pytest.raises(ImproperlyConfigured, match="_OwnTriggerNoItemAction"):
        _row_actions_page(_own_trigger_panel(_OwnTriggerNoItemAction))


def test_a_header_action_with_its_own_templates_draws_its_button_and_its_item(
    mock_site_context: Site,
) -> None:
    ctx = _ctx()

    html = render_header_actions(
        [_OwnTriggerAction(), _OwnTriggerMenuAction()], ctx, "page-header"
    )

    header = lxml.html.fromstring(f"<div>{html}</div>")
    [button] = header.xpath(".//*[@data-own-trigger]")
    [item] = _script_on(header, ".//*[@data-own-menu-item]")
    assert [button.get("data-url"), item.get("data-url")] == [
        "/base/__actions/own_row",
        "/base/__actions/tucked_row",
    ]


class _EveryCellTable(StubRowActionsDataTable):
    """Row actions beside bulk selection, a row detail, a row template and
    reordering, so every kind of extra cell is in the table at once."""

    row_actions = ("edit_row",)
    reorder_action = "reorder_sortable"
    row_detail_template_name = "panel_framework/test_row_detail.html"

    @staticmethod
    def has_row_detail(row: object) -> bool:
        return True

    @staticmethod
    def get_row_template_name(row: object) -> str | None:
        if cast(Model, row).is_pinned:
            return "panel_framework/test_row_template.html"
        return None


class _EveryCellPanel(StubRowActionsTablePanel):
    data_table = _EveryCellTable

    def get_actions(self) -> list[PanelAction]:
        return [StubRowEditAction(), StubReorderAction()]

    def get_bulk_actions(self) -> list[BulkAction]:
        return [StubBulkAction()]


def _width(row: lxml.html.HtmlElement) -> int:
    return sum(int(cell.get("colspan", "1")) for cell in row.xpath("./td|./th"))


def test_the_detail_and_template_rows_span_every_column(
    mock_site_context: Site,
) -> None:
    make_stub_sortable("Age", 1)
    make_stub_sortable("Note", 2, is_pinned=True)

    page = _row_actions_page(_EveryCellPanel)

    [header] = page.xpath("//thead/tr")
    assert _width(header) == 5
    [record, detail, note] = page.xpath("//tbody/tr")
    assert [_width(record), _width(detail), _width(note)] == [5, 5, 5]
    assert note.xpath(".//*[@data-row-actions]") == []


def test_the_empty_state_spans_every_column(mock_site_context: Site) -> None:
    page = _row_actions_page(_EveryCellPanel)

    [row] = page.xpath("//tbody/tr")
    assert _width(row) == 5
