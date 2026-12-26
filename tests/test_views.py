"""Tests for the panel framework view: the response branches (full page,
navigation bundle, region fragments), the document title, list refresh wiring, access
checks and breadcrumbs."""

from __future__ import annotations

from types import SimpleNamespace
from typing import cast
from urllib.parse import parse_qs, urlsplit

import lxml.html
import pytest

from django.contrib.sites.models import Site
from django.core.exceptions import ImproperlyConfigured
from django.db.models import Model
from django.http import Http404, HttpRequest, HttpResponse, StreamingHttpResponse
from django.template.loader import render_to_string
from django.test import Client, RequestFactory
from django.urls import reverse

from panel_framework.actions import PanelAction, changed_response
from panel_framework.context import PanelContext
from panel_framework.filters import TableFilter
from panel_framework.models import BulkActionRun, RunStatus
from panel_framework.tables import Column
from panel_framework.templatetags.panel_tags import render_action
from panel_framework.views import (
    BaseViewConfig,
    InstanceView,
    ListViewConfig,
    NavGroup,
    ObjectViewConfig,
    _resolve_path,
    build_breadcrumbs,
    build_menu_items,
    first_visible_section,
    menu_count_fragment,
    panel_framework_view,
    sections_by_url_name,
)
from tests.helpers import make_site, make_staff_user, make_stub, make_stub_sortable
from tests.stub_models import StubModel
from tests.stub_panels import (
    MENULESS_CONFIG,
    STUB_CONFIG,
    RecordingCapabilityConfig,
    StubBaseConfig,
    StubDataTable,
    StubDataTablePanel,
    StubDetailsPanel,
    StubInstanceView,
    StubListConfig,
    StubMenulessConfig,
    StubRetitleAction,
    StubWaitingAction,
)
from tests.view_helpers import call_view, fetch, make_request

pytestmark = pytest.mark.django_db


# Response branches: full page, navigation bundle, tab and region fragments.


LIST_REGION_ID = "stubs-table"
VARY_HEADERS = ("HX-Request", "HX-Target", "HX-History-Restore-Request")
INTERFACE_URL_NAME = "panel_framework_test:interface"


class TestFullPage:
    def test_non_htmx_returns_full_page(self, mock_site_context: Site) -> None:
        response = fetch("stubs")

        assert response.status_code == 200
        content = response.content.decode()
        assert 'id="sidebar-nav"' in content
        assert 'id="breadcrumbs"' in content
        assert 'aria-current="page"' in content
        assert "Stubs" in content

    def test_a_history_restore_of_an_instance_url_returns_the_full_page(
        self, mock_site_context: Site
    ) -> None:
        stub = make_stub(name="Restored Stub")

        response = fetch(f"stubs/{stub.pk}", htmx=True, restore=True)

        content = response.content.decode()
        assert 'id="sidebar-nav"' in content
        assert "Restored Stub" in content

    @pytest.mark.parametrize("path_string", ["stubs/999999", "no-such-section"])
    def test_a_history_restore_of_a_missing_page_gets_a_not_found_page_in_the_shell(
        self, path_string: str, mock_site_context: Site
    ) -> None:
        # What htmx sends with historyRestoreAsHxRequest off, as the shell sets it.
        response = fetch(path_string, restore=True)

        # htmx swaps nothing into the page for an error status.
        assert response.status_code == 200
        document = lxml.html.fromstring(response.content.decode())
        assert document.cssselect("#sidebar-nav a")
        assert document.cssselect("#main-content [data-testid='page-not-found']")
        (heading,) = document.cssselect("#main-content h1")
        assert heading.text_content().strip() == "Page not found"
        assert (
            document.cssselect("title")[0]
            .text_content()
            .strip()
            .startswith("Page not found")
        )

    def test_a_plain_request_for_a_missing_page_still_raises_http404(
        self, mock_site_context: Site
    ) -> None:
        with pytest.raises(Http404):
            fetch("stubs/999999")

    def test_the_modal_host_appears_exactly_once_on_the_full_page(
        self, mock_site_context: Site
    ) -> None:
        content = fetch("stubs").content.decode()

        assert content.count('id="app-modal"') == 1

    def test_the_modal_host_holds_a_polite_live_region(
        self, mock_site_context: Site
    ) -> None:
        document = lxml.html.fromstring(fetch("stubs").content.decode())

        (status,) = document.cssselect("#app-modal #app-modal-status")
        assert status.get("role") == "status"
        assert status.get("aria-live") == "polite"


class TestBackLinkPlacement:
    def test_an_instance_pages_back_link_sits_inside_the_padded_header_band(
        self, mock_site_context: Site
    ) -> None:
        """The back link used to render in the shell above #main-content, outside the
        header band's horizontal padding, so it sat left of the heading and the card."""
        stub = make_stub(name="Band Stub")

        document = lxml.html.fromstring(fetch(f"stubs/{stub.pk}").content.decode())

        (link,) = document.cssselect(
            "#main-content [data-testid='page-header'] #breadcrumbs "
            "a[hx-target='#main-content']"
        )
        assert link.get("href").endswith("/stubs")
        assert not document.cssselect("#interface-main > #breadcrumbs")
        assert len(document.cssselect("#breadcrumbs")) == 1

    def test_a_list_page_keeps_an_empty_breadcrumbs_target_inside_the_band(
        self, mock_site_context: Site
    ) -> None:
        document = lxml.html.fromstring(fetch("stubs").content.decode())

        (target,) = document.cssselect(
            "#main-content [data-testid='page-header'] #breadcrumbs"
        )
        assert target.text_content().strip() == ""
        assert not target.cssselect("a")

    def test_an_htmx_navigation_to_an_instance_page_carries_the_back_link_in_the_main_content(
        self, mock_site_context: Site
    ) -> None:
        stub = make_stub(name="Nav Stub")

        response = fetch(f"stubs/{stub.pk}", htmx=True, hx_target="main-content")

        document = lxml.html.fromstring(f"<div>{response.content.decode()}</div>")
        assert len(document.cssselect("#breadcrumbs")) == 1
        assert document.cssselect("#main-content #breadcrumbs a")


class TestNavigationResponse:
    def test_htmx_navigation_returns_oob_fragments(
        self, mock_site_context: Site
    ) -> None:
        response = fetch("stubs", htmx=True, hx_target="main-content")

        assert response.status_code == 200
        content = response.content.decode()
        assert 'id="main-content"' in content
        assert 'id="sidebar-nav"' in content
        assert 'hx-swap-oob="true"' in content
        assert 'id="breadcrumbs"' in content
        assert "Stubs" in content

    def test_an_unknown_target_gets_the_navigation_response_not_a_fragment(
        self, mock_site_context: Site
    ) -> None:
        response = fetch("stubs", htmx=True, hx_target="some-other-target")

        content = response.content.decode()
        assert 'id="main-content"' in content
        assert 'id="sidebar-nav"' in content

    def test_an_htmx_request_with_no_target_gets_the_navigation_response(
        self, mock_site_context: Site
    ) -> None:
        response = fetch("stubs", htmx=True)

        assert 'id="main-content"' in response.content.decode()

    def test_htmx_navigation_includes_heading(self, mock_site_context: Site) -> None:
        content = fetch("stubs", htmx=True, hx_target="main-content").content.decode()

        assert 'id="page-title"' in content
        assert "Stubs" in content

    def test_htmx_navigation_includes_announcer_when_set(
        self, mock_site_context: Site
    ) -> None:
        request = make_request("stubs", htmx=True, hx_target="main-content")
        request.panel_announcement = "Now viewing Acme"

        content = call_view(request, "stubs").content.decode()

        assert 'hx-swap-oob="innerHTML:#scope-announcer"' in content
        assert "Now viewing Acme" in content

    def test_announcer_fragment_never_carries_the_live_regions_own_id(
        self, mock_site_context: Site
    ) -> None:
        """The fragment must update the live region's contents, never replace
        the region itself: a torn-down-and-rebuilt live region goes
        unannounced by some screen readers."""
        request = make_request("stubs", htmx=True, hx_target="main-content")
        request.panel_announcement = "Now viewing Acme"

        content = call_view(request, "stubs").content.decode()

        assert 'id="scope-announcer"' not in content

    def test_htmx_navigation_omits_announcer_when_unset(
        self, mock_site_context: Site
    ) -> None:
        content = fetch("stubs", htmx=True, hx_target="main-content").content.decode()

        assert "scope-announcer" not in content

    def test_htmx_navigation_includes_every_extra_oob_fragment(
        self, mock_site_context: Site
    ) -> None:
        request = make_request("stubs", htmx=True, hx_target="main-content")
        request.panel_extra_oob = [
            "panel_framework/test_extra_oob_fragment.html",
            "panel_framework/test_second_extra_oob_fragment.html",
        ]

        content = call_view(request, "stubs").content.decode()

        assert 'id="test-extra-oob-fragment" hx-swap-oob="true"' in content
        assert "extra fragment content" in content
        assert 'id="test-second-extra-oob-fragment" hx-swap-oob="true"' in content

    def test_htmx_navigation_omits_extra_oob_fragments_when_unset(
        self, mock_site_context: Site
    ) -> None:
        content = fetch("stubs", htmx=True, hx_target="main-content").content.decode()

        assert 'id="test-extra-oob-fragment"' not in content

    def test_a_navigation_response_carries_no_modal_host(
        self, mock_site_context: Site
    ) -> None:
        """The modal host sits outside #main-content, so a navigation swap of
        #main-content never carries a second one onto the page."""
        content = fetch("stubs", htmx=True, hx_target="main-content").content.decode()

        assert 'id="app-modal"' not in content

    def test_htmx_navigation_threads_extra_url_kwargs_into_reversed_urls(
        self, mock_site_context: Site
    ) -> None:
        request = make_request("stubs", htmx=True, hx_target="main-content")
        request.panel_url_kwargs = {"extra": "acme"}

        response = call_view(
            request, "stubs", url_name="panel_framework_test:scoped_interface"
        )

        assert "/test-panel/scoped/acme/stubs" in response.content.decode()


class TestRegionResponse:
    def test_a_request_targeting_the_list_region_returns_only_the_table(
        self, mock_site_context: Site
    ) -> None:
        make_stub(name="row-1")

        content = fetch("stubs", htmx=True, hx_target=LIST_REGION_ID).content.decode()

        assert f'id="{LIST_REGION_ID}"' in content
        assert "row-1" in content
        assert "<section" not in content
        assert "Create Item" not in content
        assert 'id="sidebar-nav"' not in content


class TestVary:
    @pytest.mark.parametrize(
        "request_kwargs",
        [
            {},
            {"htmx": True, "hx_target": LIST_REGION_ID},
            {"htmx": True, "hx_target": "main-content"},
        ],
        ids=["plain", "region fragment", "navigation"],
    )
    def test_every_branch_of_one_url_varies_on_the_htmx_headers(
        self, mock_site_context: Site, request_kwargs: dict[str, object]
    ) -> None:
        response = fetch("stubs", **request_kwargs)

        for header in VARY_HEADERS:
            assert header in response["Vary"]

    def test_an_action_422_varies_on_the_htmx_headers(
        self, mock_site_context: Site
    ) -> None:
        make_stub(name="Taken")
        response = fetch(
            "stubs/__actions/create_item", method="post", data={"name": "Taken"}
        )

        assert response.status_code == 422
        for header in VARY_HEADERS:
            assert header in response["Vary"]


# The HTMX navigation bundle carries a browser-tab <title>.
#
# Navigation never reloads the page, so without a <title> in the fragment the tab
# would keep whatever the last full page load put there. htmx lifts a root-level
# <title> out of a partial response and applies it to document.title.


def _navigation_request() -> HttpRequest:
    """A GET that looks like an in-interface HTMX navigation."""
    return make_request("stubs", htmx=True, hx_target="main-content")


def _navigate(request: HttpRequest) -> str:
    """Run a navigation and return the rendered OOB bundle."""
    return call_view(request, "stubs").content.decode()


def _title_text(html: str) -> str:
    """The text inside the response's <title> element, whitespace stripped."""
    return lxml.html.fromstring(html).findtext(".//title").strip()


@pytest.mark.django_db
def test_navigation_bundle_names_the_page_and_the_site(
    mock_site_context: Site,
) -> None:
    """A host that never sets panel_scope_name gets no empty segment or stray dash."""
    content = _navigate(_navigation_request())

    assert _title_text(content) == f"Stubs — {mock_site_context.name}"


def _title_for_context(**context: object) -> str:
    """The navigation response's <title> text for a context built by hand."""
    html = render_to_string(
        "panel_framework/navigation_response.html",
        {"main_template_name": "panel_framework/partials/page_title.html", **context},
    )
    return _title_text(html)


def test_a_navigation_title_with_no_site_name_has_no_suffix_or_trailing_separator() -> (
    None
):
    assert _title_for_context(heading="Stubs") == "Stubs"


def test_a_navigation_title_with_a_site_name_ends_in_the_site_name() -> None:
    assert _title_for_context(heading="Stubs", site_name="Acme") == "Stubs — Acme"


@pytest.mark.django_db
def test_navigation_title_names_the_scope_the_request_carries(
    mock_site_context: Site,
) -> None:
    """panel_framework passes the fragment no context of its own, so the
    scope segment is sourced from the request, as the announcer's message and
    the extra OOB fragments already are."""
    request = _navigation_request()
    request.panel_scope_name = "Northside Academy"

    content = _navigate(request)

    assert (
        _title_text(content) == f"Stubs — Northside Academy — {mock_site_context.name}"
    )


@pytest.mark.django_db
def test_an_instance_pages_tab_title_leads_with_the_instance_label_by_default(
    mock_site_context: Site,
) -> None:
    stub = make_stub(name="Labelled Stub")

    content = fetch(f"stubs/{stub.pk}", htmx=True, hx_target="main-content").content
    title = _title_text(content.decode())

    assert title == f"{stub} — {mock_site_context.name}"


@pytest.mark.django_db
def test_an_instance_view_names_its_own_page_in_the_tab_title(
    mock_site_context: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The tab title's first segment comes from get_document_heading, so a page
    whose record is the scope need not repeat the scope's name there. The h1
    still comes from the instance label."""
    stub = make_stub(name="Scoped Stub")
    monkeypatch.setattr(
        StubInstanceView,
        "get_document_heading",
        lambda self: "Settings",
        raising=False,
    )

    response = fetch(f"stubs/{stub.pk}", htmx=True, hx_target="main-content")
    content = response.content.decode()

    assert _title_text(content) == f"Settings — {mock_site_context.name}"
    assert str(stub) in content


@pytest.mark.django_db
def test_a_header_whose_tab_title_names_the_page_keeps_it_on_rename(
    mock_site_context: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The instanceTitleChanged listener renames the tab title's first segment.
    When that segment names the page rather than the instance, the header says
    so, and the listener leaves the tab title alone."""
    stub = make_stub(name="Scoped Stub")
    monkeypatch.setattr(
        StubInstanceView,
        "get_document_heading",
        lambda self: "Settings",
        raising=False,
    )

    html = fetch(f"stubs/{stub.pk}").content.decode()
    header = lxml.html.fromstring(html).get_element_by_id("instance-header")

    assert header.get("data-keeps-document-title") is not None


@pytest.mark.django_db
def test_a_header_whose_tab_title_names_the_instance_lets_a_rename_change_it(
    mock_site_context: Site,
) -> None:
    stub = make_stub(name="Labelled Stub")

    html = fetch(f"stubs/{stub.pk}").content.decode()
    header = lxml.html.fromstring(html).get_element_by_id("instance-header")

    assert header.get("data-keeps-document-title") is None


# ListViewConfig.refresh_events refreshes the list's table region.


def test_the_refresh_wiring_targets_the_list_panels_region(
    mock_site_context: Site,
) -> None:
    make_stub(name="row-2")

    html = fetch("stubs").content.decode()

    assert html.count('x-data="eventRefresh"') == 1
    assert 'data-refresh-events="itemChanged"' in html
    assert f'data-target="#{LIST_REGION_ID}"' in html
    assert f'id="{LIST_REGION_ID}"' in html


def test_a_region_refresh_skips_the_create_action(mock_site_context: Site) -> None:
    make_stub(name="row-1")

    html = fetch("stubs", htmx=True, hx_target=LIST_REGION_ID).content.decode()

    assert "row-1" in html
    assert "Create Item" not in html


def test_the_refresh_host_is_empty_and_the_create_action_sits_in_the_header(
    mock_site_context: Site,
) -> None:
    html = fetch("stubs").content.decode()

    (refresh_host,) = lxml.html.fromstring(html).cssselect("[x-data='eventRefresh']")
    assert len(refresh_host) == 0
    assert refresh_host.text_content().strip() == ""
    assert "Create Item" in html


# Tests for ListViewConfig.check_access and authorise_instance.
#
# These exercise the mechanism directly, on hand-built requests, because the
# scope is deliberately opaque to the framework. The end-to-end coverage --
# every configured surface 404ing for a user with no access, through the real
# client -- lives in educator_interface/tests/test_config_authorisation.py.


class _StubInstanceView(InstanceView):
    panel = StubDetailsPanel


class _NotFoundOnSubmitAction(PanelAction):
    """Resolves and is permitted, but not offered, and its submit 404s."""

    label = "Vanish"
    action_name = "vanish"

    def is_offered(self, ctx: PanelContext) -> bool:
        return False

    def handle_submit(self, ctx: PanelContext) -> HttpResponse:
        raise Http404("gone while submitting")


class _VanishingInstanceView(InstanceView):
    panel = StubDetailsPanel

    def get_actions(self) -> list[PanelAction]:
        return [_NotFoundOnSubmitAction()]


class VanishingConfig(ListViewConfig):
    url_name = "vanishing-stub"
    menu_label = "Vanishing Stub"
    model = StubModel
    instance_view = _VanishingInstanceView

    @classmethod
    def authorise_instance(cls, request: HttpRequest, instance: Model) -> None:
        return None


class DenyByDefaultConfig(ListViewConfig):
    """Defines model and instance_view but never overrides authorise_instance."""

    url_name = "deny-stub"
    menu_label = "Deny Stub"
    model = StubModel
    instance_view = _StubInstanceView


class PermissiveConfig(ListViewConfig):
    url_name = "allow-stub"
    menu_label = "Allow Stub"
    model = StubModel
    instance_view = _StubInstanceView

    @classmethod
    def authorise_instance(cls, request: HttpRequest, instance: Model) -> None:
        return None


class ScopedConfig(ListViewConfig):
    """Declares a scope attribute the framework has never heard of.

    "tenant" is deliberately not a word panel_framework knows: the prologue
    must deny on whatever name a config declares, not on a hard-coded one.
    """

    url_name = "scoped-stub"
    menu_label = "Scoped Stub"
    model = StubModel
    instance_view = _StubInstanceView
    required_request_attrs = ("tenant",)

    @classmethod
    def authorise_instance(cls, request: HttpRequest, instance: Model) -> None:
        return None


class ScopeDereferencingConfig(ListViewConfig):
    """authorise_instance dereferences the scope this config declares.

    Used to prove the prologue's checks run, and raise Http404, before this
    override ever executes — if it ran on a bare request this line would
    raise AttributeError instead.
    """

    url_name = "scope-deref-stub"
    menu_label = "Scope Deref Stub"
    model = StubModel
    instance_view = _StubInstanceView
    required_request_attrs = ("tenant",)

    @classmethod
    def authorise_instance(cls, request: HttpRequest, instance: Model) -> None:
        _ = request.tenant.pk


def _authenticated_request(path: str) -> HttpRequest:
    """A request carrying an authenticated user and no scope attribute at all.

    That is what a host app sends for a config that declares no
    required_request_attrs: get_scope's default needs nothing further, so
    the prologue is satisfied without one.
    """
    request = RequestFactory().get(path)
    request.user = make_staff_user()
    return request


@pytest.mark.django_db
class TestCheckAccessDenyByDefault:
    def test_config_without_authorise_instance_override_404s_on_detail_path(
        self, mock_site_context: None
    ) -> None:
        stub = make_stub(name="Denied Stub")
        request = _authenticated_request(f"/test-panel/deny-stub/{stub.pk}")
        with pytest.raises(Http404):
            panel_framework_view(
                config=[NavGroup("Stubs", [DenyByDefaultConfig])],
                request=request,
                path_string=f"deny-stub/{stub.pk}",
                url_name=INTERFACE_URL_NAME,
            )

    def test_config_declaring_no_scope_serves_a_detail_path_unscoped(
        self, mock_site_context: None
    ) -> None:
        """The standalone-host case: a config that overrides authorise_instance
        but declares no required_request_attrs is served on a request that
        carries no scope of any kind."""
        stub = make_stub(name="Allowed Stub")
        request = _authenticated_request(f"/test-panel/allow-stub/{stub.pk}")
        response = panel_framework_view(
            config=[NavGroup("Stubs", [PermissiveConfig])],
            request=request,
            path_string=f"allow-stub/{stub.pk}",
            url_name=INTERFACE_URL_NAME,
        )
        assert response.status_code == 200
        assert "Allowed Stub" in response.content.decode()


class TestCheckAccessPrologueIsNonBypassable:
    """The prologue denies on two independent grounds -- no authenticated user,
    and a declared scope attribute that is missing. Both are pinned against
    configs whose override would otherwise let the request through."""

    @pytest.mark.django_db
    def test_request_missing_a_declared_scope_attribute_is_denied(
        self, mock_site_context: None
    ) -> None:
        request = RequestFactory().get("/test-panel/scoped-stub/1")
        request.user = make_staff_user()

        with pytest.raises(Http404):
            ScopedConfig.check_access(request, StubModel(pk=1, name="unsaved"))

    def test_request_without_an_authenticated_user_is_denied(self) -> None:
        request = RequestFactory().get("/test-panel/scoped-stub/1")
        request.tenant = object()

        with pytest.raises(Http404):
            ScopedConfig.check_access(request, StubModel(pk=1, name="unsaved"))

    def test_bare_request_raises_http404_even_when_override_dereferences_the_scope(
        self,
    ) -> None:
        """The non-overridable prologue must deny before authorise_instance
        runs, even for a subclass whose override would blow up if it ran."""
        instance = StubModel(pk=1, name="unsaved")
        with pytest.raises(Http404):
            ScopeDereferencingConfig.check_access(HttpRequest(), instance)


@pytest.mark.django_db
class TestOutOfScopeActionRequests:
    """An action the page offered can 404 once its object leaves the user's
    scope. htmx drops a bare 404, so the user would see nothing happen."""

    def _dispatch(
        self, path_string: str, **headers: str
    ) -> HttpResponse | StreamingHttpResponse:
        request = RequestFactory().delete(f"/test-panel/{path_string}", **headers)
        request.user = make_staff_user()
        return panel_framework_view(
            config=[NavGroup("Stubs", [DenyByDefaultConfig])],
            request=request,
            path_string=path_string,
            url_name=INTERFACE_URL_NAME,
        )

    def test_htmx_action_request_gets_the_unavailable_fragment_with_404(
        self, mock_site_context: None
    ) -> None:
        stub = make_stub(name="Gone Stub")

        response = self._dispatch(
            f"deny-stub/{stub.pk}/__actions/delete", HTTP_HX_REQUEST="true"
        )

        assert isinstance(response, HttpResponse)
        assert response.status_code == 404
        html = response.content.decode()
        assert "data-htmx-swap-error" in html
        assert lxml.html.fromstring(html).cssselect(
            "[data-testid='action-unavailable']"
        )
        assert "Gone Stub" not in html

    def test_plain_action_request_still_raises_http404(
        self, mock_site_context: None
    ) -> None:
        stub = make_stub(name="Gone Stub")

        with pytest.raises(Http404):
            self._dispatch(f"deny-stub/{stub.pk}/__actions/delete")

    def test_htmx_request_for_a_page_still_raises_http404(
        self, mock_site_context: None
    ) -> None:
        stub = make_stub(name="Gone Stub")

        with pytest.raises(Http404):
            self._dispatch(f"deny-stub/{stub.pk}", HTTP_HX_REQUEST="true")


@pytest.mark.django_db
class TestActionsThatAreNotOffered:
    def _post(self, path_string: str, **headers: str) -> HttpResponse:
        request = RequestFactory().post(f"/test-panel/{path_string}", **headers)
        request.user = make_staff_user()
        response = panel_framework_view(
            config=[NavGroup("Stubs", [VanishingConfig])],
            request=request,
            path_string=path_string,
            url_name=INTERFACE_URL_NAME,
        )
        assert isinstance(response, HttpResponse)
        return response

    def test_an_action_that_is_not_offered_still_resolves_for_a_submit(
        self, mock_site_context: None
    ) -> None:
        stub = make_stub(name="Stale Stub")

        with pytest.raises(Http404, match="gone while submitting"):
            self._post(f"vanishing-stub/{stub.pk}/__actions/vanish")

    def test_a_404_raised_while_an_htmx_action_submits_gets_the_unavailable_fragment(
        self, mock_site_context: None
    ) -> None:
        stub = make_stub(name="Stale Stub")

        response = self._post(
            f"vanishing-stub/{stub.pk}/__actions/vanish", HTTP_HX_REQUEST="true"
        )

        assert response.status_code == 404
        assert lxml.html.fromstring(response.content.decode()).cssselect(
            "[data-testid='action-unavailable']"
        )


# Tests for build_breadcrumbs.


class _CrumbCohortsConfig(ListViewConfig):
    url_name = "cohorts"
    menu_label = "Cohorts"
    model = StubModel


class _CrumbUsersConfig(ListViewConfig):
    url_name = "users"
    menu_label = "Users"
    model = StubModel


class _CrumbOrganisationConfig(ObjectViewConfig):
    url_name = "organisation"
    menu_label = "Organisation"
    instance_view = InstanceView

    @classmethod
    def get_object(cls, request: HttpRequest) -> StubModel:
        raise NotImplementedError


class _CrumbDashboardConfig(BaseViewConfig):
    url_name = "dashboard"
    menu_label = "Dashboard"
    panel = StubDataTablePanel


CRUMB_SECTIONS = {
    "cohorts": _CrumbCohortsConfig,
    "users": _CrumbUsersConfig,
    "organisation": _CrumbOrganisationConfig,
    "dashboard": _CrumbDashboardConfig,
}


CRUMB_REQUEST = RequestFactory().get("/")


class _CrumbBackLinkConfig(ListViewConfig):
    url_name = "back-linked"
    menu_label = "Back linked"
    model = StubModel

    @classmethod
    def get_back_link(
        cls, request: HttpRequest, instance: Model
    ) -> tuple[str, str] | None:
        return ("Parent page", "/test-panel/parent")


class TestBuildBreadcrumbs:
    def test_root_no_parts(self) -> None:
        assert (
            build_breadcrumbs([], CRUMB_SECTIONS, INTERFACE_URL_NAME, CRUMB_REQUEST)
            == []
        )

    def test_section_list_page(self) -> None:
        crumbs = build_breadcrumbs(
            ["cohorts"], CRUMB_SECTIONS, INTERFACE_URL_NAME, CRUMB_REQUEST
        )

        assert crumbs == [{"label": "Cohorts"}]

    @pytest.mark.django_db
    def test_instance_page(self, mock_site_context: None) -> None:
        instance = make_stub(name="Test Cohort")

        crumbs = build_breadcrumbs(
            ["cohorts", str(instance.pk)],
            CRUMB_SECTIONS,
            INTERFACE_URL_NAME,
            CRUMB_REQUEST,
            current_instance=instance,
        )

        assert crumbs == [
            {"label": "Cohorts", "url": "/test-panel/cohorts"},
            {"label": "Test Cohort"},
        ]

    @pytest.mark.django_db
    def test_back_link_replaces_section_crumb(self, mock_site_context: None) -> None:
        instance = make_stub(name="Test Cohort")

        crumbs = build_breadcrumbs(
            ["back-linked", str(instance.pk)],
            {"back-linked": _CrumbBackLinkConfig},
            INTERFACE_URL_NAME,
            CRUMB_REQUEST,
            current_instance=instance,
        )

        assert crumbs == [
            {"label": "Parent page", "url": "/test-panel/parent"},
            {"label": "Test Cohort"},
        ]

    def test_unknown_section_returns_empty(self) -> None:
        assert (
            build_breadcrumbs(
                ["nonexistent"], CRUMB_SECTIONS, INTERFACE_URL_NAME, CRUMB_REQUEST
            )
            == []
        )

    @pytest.mark.django_db
    def test_extra_url_kwargs_merge_into_section_crumb_url(
        self, mock_site_context: None
    ) -> None:
        instance = make_stub(name="Test Cohort")

        crumbs = build_breadcrumbs(
            ["cohorts", str(instance.pk)],
            CRUMB_SECTIONS,
            "panel_framework_test:scoped_interface",
            CRUMB_REQUEST,
            current_instance=instance,
            extra_url_kwargs={"extra": "acme"},
        )

        assert crumbs[0] == {
            "label": "Cohorts",
            "url": "/test-panel/scoped/acme/cohorts",
        }

    @pytest.mark.django_db
    def test_tab_page_shows_instance_as_current(self, mock_site_context: None) -> None:
        instance = make_stub(name="Tab Test")

        crumbs = build_breadcrumbs(
            ["cohorts", str(instance.pk), "__tabs", "details"],
            CRUMB_SECTIONS,
            INTERFACE_URL_NAME,
            CRUMB_REQUEST,
            current_instance=instance,
        )

        assert crumbs == [
            {"label": "Cohorts", "url": "/test-panel/cohorts"},
            {"label": "Tab Test"},
        ]

    @pytest.mark.django_db
    def test_object_view_is_its_section_alone(self, mock_site_context: None) -> None:
        instance = make_stub(name="Acme")

        crumbs = build_breadcrumbs(
            ["organisation"],
            CRUMB_SECTIONS,
            INTERFACE_URL_NAME,
            CRUMB_REQUEST,
            current_instance=instance,
        )

        assert crumbs == [{"label": "Organisation"}]

    def test_base_view_is_its_section_alone(self) -> None:
        crumbs = build_breadcrumbs(
            ["dashboard"], CRUMB_SECTIONS, INTERFACE_URL_NAME, CRUMB_REQUEST
        )

        assert crumbs == [{"label": "Dashboard"}]


# Sections that need a capability to be seen at all.


class GatedListConfig(RecordingCapabilityConfig, ListViewConfig):
    """A list with no instance pages, shown only to a request holding the
    capability its `view_capability` names."""

    url_name = "gated"
    menu_label = "Gated"
    model = StubModel
    list_view = StubDataTable
    table_key = "gated"
    instance_view = None
    view_capability = "stubs.view_gated"


GATED_CONFIG = [NavGroup("Gated", [GatedListConfig, StubBaseConfig])]
GATED_LINK = 'href="/test-panel/framework/gated"'


class TestSectionVisibility:
    def test_a_section_the_request_may_not_see_is_left_out_of_the_menu(
        self, mock_site_context: Site
    ) -> None:
        GatedListConfig.reset(answer=False, scope=make_stub())

        response = call_view(
            make_request("stub-base"), "stub-base", config=GATED_CONFIG
        )

        assert GATED_LINK not in response.content.decode()

    def test_a_section_the_request_may_not_see_is_a_404(
        self, mock_site_context: Site
    ) -> None:
        GatedListConfig.reset(answer=False, scope=make_stub())

        with pytest.raises(Http404):
            call_view(make_request("gated"), "gated", config=GATED_CONFIG)

    def test_a_path_under_a_section_the_request_may_not_see_is_a_404(
        self, mock_site_context: Site
    ) -> None:
        GatedListConfig.reset(answer=False, scope=make_stub())

        with pytest.raises(Http404):
            call_view(
                make_request("gated/__actions/create"),
                "gated/__actions/create",
                config=GATED_CONFIG,
            )

    def test_a_section_the_request_may_see_is_in_the_menu(
        self, mock_site_context: Site
    ) -> None:
        GatedListConfig.reset(answer=True, scope=make_stub())

        response = call_view(
            make_request("stub-base"), "stub-base", config=GATED_CONFIG
        )

        assert GATED_LINK in response.content.decode()

    def test_a_section_the_request_may_see_renders(
        self, mock_site_context: Site
    ) -> None:
        GatedListConfig.reset(answer=True, scope=make_stub())

        response = call_view(make_request("gated"), "gated", config=GATED_CONFIG)

        assert response.status_code == 200

    def test_a_section_with_no_scope_is_hidden(self, mock_site_context: Site) -> None:
        GatedListConfig.reset(answer=True, scope=None)

        with pytest.raises(Http404):
            call_view(make_request("gated"), "gated", config=GATED_CONFIG)

    def test_a_section_with_no_view_capability_never_asks(
        self, mock_site_context: Site
    ) -> None:
        GatedListConfig.view_capability = None
        try:
            GatedListConfig.reset(answer=False, scope=make_stub())
            call_view(make_request("gated"), "gated", config=GATED_CONFIG)
        finally:
            GatedListConfig.view_capability = "stubs.view_gated"

        assert GatedListConfig.asked == []

    def test_the_first_visible_section_skips_one_the_request_may_not_see(
        self, mock_site_context: Site
    ) -> None:
        GatedListConfig.reset(answer=False, scope=make_stub())

        section = first_visible_section(GATED_CONFIG, make_request("stub-base"))

        assert section is StubBaseConfig

    def test_the_first_visible_section_is_the_first_the_request_may_see(
        self, mock_site_context: Site
    ) -> None:
        GatedListConfig.reset(answer=True, scope=make_stub())

        section = first_visible_section(GATED_CONFIG, make_request("stub-base"))

        assert section is GatedListConfig

    def test_there_is_no_first_visible_section_when_none_shows(
        self, mock_site_context: Site
    ) -> None:
        GatedListConfig.reset(answer=False, scope=make_stub())

        section = first_visible_section(
            [NavGroup("Gated", [GatedListConfig])], make_request("gated")
        )

        assert section is None


class TestListWithoutInstancePages:
    def test_the_list_renders(self, mock_site_context: Site) -> None:
        GatedListConfig.reset(answer=True, scope=make_stub())

        response = call_view(make_request("gated"), "gated", config=GATED_CONFIG)

        assert response.status_code == 200

    def test_an_instance_path_is_a_404(self, mock_site_context: Site) -> None:
        GatedListConfig.reset(answer=True, scope=make_stub())
        path = f"gated/{make_stub().pk}"

        with pytest.raises(Http404):
            call_view(make_request(path), path, config=GATED_CONFIG)

    def test_a_quick_view_path_is_a_404(self, mock_site_context: Site) -> None:
        GatedListConfig.reset(answer=True, scope=make_stub())
        path = f"gated/{make_stub().pk}/__quick-view"

        with pytest.raises(Http404):
            call_view(make_request(path), path, config=GATED_CONFIG)


class TestSectionOutsideTheMenu:
    def test_the_menu_omits_it_and_keeps_the_other_section(
        self, mock_site_context: Site
    ) -> None:
        groups = build_menu_items(
            MENULESS_CONFIG, INTERFACE_URL_NAME, make_request("stubs")
        )

        items = cast(list[dict[str, object]], groups[0]["items"])
        assert [item["label"] for item in items] == ["Stubs"]

    def test_the_first_visible_section_skips_it_when_listed_first(
        self, mock_site_context: Site
    ) -> None:
        section = first_visible_section(MENULESS_CONFIG, make_request("stubs"))

        assert section is StubListConfig

    def test_its_instance_path_renders(self, mock_site_context: Site) -> None:
        path = f"menuless/{make_stub().pk}"

        response = call_view(make_request(path), path, config=MENULESS_CONFIG)

        assert response.status_code == 200

    def test_its_quick_view_path_returns_the_drawer_frame(
        self, mock_site_context: Site
    ) -> None:
        stub = make_stub(name="Ada")
        path = f"menuless/{stub.pk}/__quick-view"

        response = call_view(
            make_request(path, htmx=True), path, config=MENULESS_CONFIG
        )

        assert f'data-entity-id="{stub.pk}"' in response.content.decode()

    @pytest.mark.parametrize("path", ["menuless", "menuless/__actions/x"])
    def test_a_path_that_needs_a_list_is_a_404(
        self, mock_site_context: Site, path: str
    ) -> None:
        with pytest.raises(Http404):
            call_view(make_request(path), path, config=MENULESS_CONFIG)

    def test_a_section_in_the_menu_with_no_list_fails_loudly_not_with_a_404(
        self, mock_site_context: Site
    ) -> None:
        class InMenuNoListConfig(StubMenulessConfig):
            url_name = "in-menu-no-list"
            in_menu = True

        with pytest.raises(ImproperlyConfigured, match="InMenuNoListConfig"):
            call_view(
                make_request("in-menu-no-list"),
                "in-menu-no-list",
                config=[NavGroup("Stubs", [InMenuNoListConfig])],
            )

    def test_it_is_found_by_url_name(self) -> None:
        sections = sections_by_url_name(MENULESS_CONFIG)

        assert sections["menuless"] is StubMenulessConfig


# ListViewConfig.get_cell_context reaches every cell template of the list.


class CellContextTable(StubDataTable):
    default_sort = ""  # the stub's sortable Name column is not among these

    @staticmethod
    def get_columns() -> list[Column]:
        return [
            Column(
                header="Context",
                template_name="panel_framework/test_cell_context.html",
                card="primary",
            )
        ]

    @staticmethod
    def get_filters() -> list[TableFilter]:
        return []


class CellContextConfig(RecordingCapabilityConfig, ListViewConfig):
    url_name = "cell-context"
    menu_label = "Cell context"
    model = StubModel
    list_view = CellContextTable
    table_key = "cell_context"
    instance_view = None

    @classmethod
    def get_cell_context(cls, request: HttpRequest) -> dict[str, object]:
        return {"stub_cell_value": "from the config"}


CELL_CONTEXT_CONFIG = [NavGroup("Cells", [CellContextConfig, StubBaseConfig])]


class TestCellContext:
    def test_a_configs_cell_context_is_present_in_its_cell_template(
        self, mock_site_context: Site
    ) -> None:
        CellContextConfig.reset(answer=True, scope=make_stub())
        make_stub()

        response = call_view(
            make_request("cell-context"), "cell-context", config=CELL_CONTEXT_CONFIG
        )

        document = lxml.html.fromstring(response.content.decode())
        cells = document.cssselect(".stub-cell-context")
        assert {cell.text_content() for cell in cells} == {"from the config"}


# ListViewConfig.intro_template_name renders above the list's table.


class IntroTable(StubDataTable):
    @staticmethod
    def get_filters() -> list[TableFilter]:
        return []


class IntroConfig(RecordingCapabilityConfig, ListViewConfig):
    url_name = "intro"
    menu_label = "Intro"
    model = StubModel
    list_view = IntroTable
    table_key = "intro"
    instance_view = None
    intro_template_name = "panel_framework/test_intro.html"

    @classmethod
    def get_intro_context(cls, request: HttpRequest) -> dict[str, object]:
        return {"greeting": "Read this first"}


INTRO_CONFIG = [NavGroup("Intro", [IntroConfig, StubBaseConfig])]


class TestIntro:
    def test_a_configs_intro_renders_with_its_context(
        self, mock_site_context: Site
    ) -> None:
        IntroConfig.reset(answer=True, scope=make_stub())

        response = call_view(make_request("intro"), "intro", config=INTRO_CONFIG)

        document = lxml.html.fromstring(response.content.decode())
        (intro,) = document.cssselect(".stub-intro")
        assert intro.text_content() == "Read this first"

    def test_a_configs_intro_renders_above_the_table(
        self, mock_site_context: Site
    ) -> None:
        IntroConfig.reset(answer=True, scope=make_stub())

        html = call_view(
            make_request("intro"), "intro", config=INTRO_CONFIG
        ).content.decode()

        assert html.index("stub-intro") < html.index("data-table-region")

    def test_a_configs_intro_renders_inside_the_lists_card(
        self, mock_site_context: Site
    ) -> None:
        """An intro above the card sat on the canvas, outside any box."""
        IntroConfig.reset(answer=True, scope=make_stub())

        html = call_view(
            make_request("intro"), "intro", config=INTRO_CONFIG
        ).content.decode()

        document = lxml.html.fromstring(html)
        assert document.cssselect("[data-panel-box] .stub-intro")

    def test_a_config_without_an_intro_renders_none(
        self, mock_site_context: Site
    ) -> None:
        CellContextConfig.reset(answer=True, scope=make_stub())

        response = call_view(
            make_request("cell-context"), "cell-context", config=CELL_CONTEXT_CONFIG
        )

        assert "stub-intro" not in response.content.decode()


# A list root's actions: footer ones render in the page header, row-scoped ones
# only through row_action_urls.


class _FooterThingAction(PanelAction):
    label = "Footer thing"
    action_name = "footer_thing"
    trigger_template_name = "panel_framework/test_action_url.html"
    template_name = "panel_framework/test_action_url.html"

    def handle_submit(self, ctx: PanelContext) -> HttpResponse:
        return changed_response({"itemChanged": []})


class _RowThingAction(_FooterThingAction):
    label = "Row thing"
    action_name = "row_thing"
    renders_in_footer = False


class RowActionsTable(StubDataTable):
    default_sort = ""  # the stub's sortable Name column is not among these

    @staticmethod
    def get_columns() -> list[Column]:
        return [
            Column(
                header="Row",
                template_name="panel_framework/test_row_action.html",
                card="primary",
            )
        ]

    @staticmethod
    def get_filters() -> list[TableFilter]:
        return []


class RowActionsConfig(RecordingCapabilityConfig, ListViewConfig):
    url_name = "row-actions"
    menu_label = "Row actions"
    model = StubModel
    list_view = RowActionsTable
    table_key = "row_actions"
    instance_view = None

    @classmethod
    def get_actions(cls, request: HttpRequest) -> list[PanelAction]:
        return [_FooterThingAction(), _RowThingAction()]


ROW_ACTIONS_CONFIG = [NavGroup("Rows", [RowActionsConfig, StubBaseConfig])]
FOOTER_URL = "/test-panel/framework/row-actions/__actions/footer_thing"
ROW_URL = "/test-panel/framework/row-actions/__actions/row_thing"


def _row_actions_page(*, empty: bool = False, **request_kwargs: object) -> str:
    RowActionsConfig.reset(answer=True, scope=make_stub())
    if empty:
        StubModel.objects.all().delete()
    request = make_request("row-actions", **request_kwargs)
    return call_view(request, "row-actions", config=ROW_ACTIONS_CONFIG).content.decode()


class TestListRootActions:
    def test_an_empty_table_offers_the_footer_action_only_in_the_page_header(
        self, mock_site_context: Site
    ) -> None:
        """The nothing-yet empty state used to repeat the header's add action."""
        html = _row_actions_page(empty=True)

        assert html.count(f'data-url="{FOOTER_URL}"') == 1
        assert ROW_URL not in html

    def test_the_card_repeats_neither_action(self, mock_site_context: Site) -> None:
        make_stub()

        html = _row_actions_page()

        assert html.count(f'data-url="{FOOTER_URL}"') == 1

    def test_a_cell_reads_the_row_actions_url_from_row_action_urls(
        self, mock_site_context: Site
    ) -> None:
        make_stub()

        html = _row_actions_page()

        cells = lxml.html.fromstring(html).cssselect("span.stub-row-action")
        assert {cell.text_content() for cell in cells} == {ROW_URL}

    def test_a_full_page_load_checks_each_actions_availability_once(
        self, mock_site_context: Site, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The page header and the table share one evaluation, so a permission
        check behind is_available runs once per action, not once per consumer."""
        make_stub()
        checked: list[str] = []
        real_is_available = PanelAction.is_available

        def counting(action: PanelAction, ctx: PanelContext) -> bool:
            checked.append(action.action_name)
            return real_is_available(action, ctx)

        monkeypatch.setattr(PanelAction, "is_available", counting)

        _row_actions_page()

        assert sorted(checked) == ["footer_thing", "row_thing"]

    @pytest.mark.parametrize("name", ["footer_thing", "row_thing"])
    def test_both_actions_resolve_and_submit_on_the_list_root(
        self, mock_site_context: Site, name: str
    ) -> None:
        RowActionsConfig.reset(answer=True, scope=make_stub())
        path = f"row-actions/__actions/{name}"

        response = call_view(
            make_request(path, method="post", htmx=True),
            path,
            config=ROW_ACTIONS_CONFIG,
        )

        assert response.status_code == 204


# Tests for SectionConfigBase.is_available.


class _HiddenSectionConfig(ListViewConfig):
    url_name = "hidden"
    menu_label = "Hidden"
    model = StubModel
    instance_view = _StubInstanceView

    @classmethod
    def is_available(cls, request: HttpRequest) -> bool:
        return False


class TestSectionAvailability:
    def test_a_section_is_available_by_default(self) -> None:
        assert _CrumbCohortsConfig.is_available(RequestFactory().get("/")) is True

    def test_the_menu_lists_available_sections_and_skips_unavailable_ones(self) -> None:
        groups = build_menu_items(
            [NavGroup("Group", [_CrumbCohortsConfig, _HiddenSectionConfig])],
            INTERFACE_URL_NAME,
            RequestFactory().get("/"),
        )

        items = cast("list[dict[str, str]]", groups[0]["items"])
        assert [item["label"] for item in items] == ["Cohorts"]

    def test_a_group_whose_sections_are_all_unavailable_is_left_out(self) -> None:
        groups = build_menu_items(
            [NavGroup("Group", [_HiddenSectionConfig])],
            INTERFACE_URL_NAME,
            RequestFactory().get("/"),
        )

        assert groups == []

    def test_an_unavailable_section_path_is_a_404(self) -> None:
        with pytest.raises(Http404):
            _resolve_path(
                ["hidden"],
                {"hidden": _HiddenSectionConfig},
                RequestFactory().get("/"),
                "/test-panel/hidden",
            )

    def test_an_unavailable_sections_instance_path_is_a_404(self) -> None:
        with pytest.raises(Http404):
            _resolve_path(
                ["hidden", "anything"],
                {"hidden": _HiddenSectionConfig},
                RequestFactory().get("/"),
                "/test-panel/hidden",
            )


def test_the_bulk_confirm_button_takes_its_variant_and_loading_text_from_the_action(
    mock_site_context: Site,
) -> None:
    stub = make_stub(name="row-x")

    response = fetch(
        f"stubs/{stub.pk}/__tabs/default/__actions/stub_bulk",
        method="post",
        data={"mode": "keys", "keys": [str(stub.pk)]},
        htmx=True,
    )

    document = lxml.html.fromstring(response.content.decode())
    (confirm,) = document.cssselect("form button[type=submit]")
    assert confirm.get("data-variant") == "primary"
    (loading,) = confirm.cssselect("[data-loading-label]")
    assert loading.get("data-loading-label")
    assert document.cssselect("#app-modal-title")[0].text_content().strip() == (
        "Mark processed 1 stub model?"
    )


# The sidebar's polled count reloads on the events its section names.


class _CountedSectionConfig(ListViewConfig):
    url_name = "counted"
    menu_label = "Counted"
    model = StubModel
    instance_view = _StubInstanceView

    @classmethod
    def get_menu_count_url(cls, request: HttpRequest) -> str | None:
        return "/count/"


class _EventCountedSectionConfig(_CountedSectionConfig):
    @classmethod
    def get_menu_count_events(cls) -> tuple[str, ...]:
        return ("thingChanged", "other:event")


class _SpacedEventSectionConfig(_CountedSectionConfig):
    @classmethod
    def get_menu_count_events(cls) -> tuple[str, ...]:
        return ("two words",)


class _CommaEventSectionConfig(_CountedSectionConfig):
    @classmethod
    def get_menu_count_events(cls) -> tuple[str, ...]:
        return ("a,b",)


def _count_trigger(section: type[ListViewConfig]) -> str:
    request = RequestFactory().get("/")
    groups = build_menu_items(
        [NavGroup("Group", [section])], INTERFACE_URL_NAME, request
    )
    html = render_to_string(
        "panel_framework/partials/sidebar_nav.html", {"menu_groups": groups}
    )
    document = lxml.html.fromstring(html)
    (count,) = document.cssselect('[x-data="refreshTimer"]')
    return str(count.get("hx-trigger"))


class TestMenuCountEvents:
    def test_a_named_event_is_listened_for_on_the_body(self) -> None:
        trigger = _count_trigger(_EventCountedSectionConfig)

        assert trigger == (
            "load, refresh, thingChanged from:body, other:event from:body"
        )

    def test_a_section_without_events_reloads_on_load_and_refresh_only(self) -> None:
        assert _count_trigger(_CountedSectionConfig) == "load, refresh"

    @pytest.mark.parametrize(
        "section", [_SpacedEventSectionConfig, _CommaEventSectionConfig]
    )
    def test_an_event_name_with_a_space_or_comma_is_rejected(
        self, section: type[ListViewConfig]
    ) -> None:
        with pytest.raises(ImproperlyConfigured):
            _count_trigger(section)


# A section's menu count can be toned, and the count fragment renders it.


class _WarningCountSectionConfig(_CountedSectionConfig):
    @classmethod
    def get_menu_count_tone(cls, request: HttpRequest) -> str | None:
        return "warning"


class _MisspeltToneSectionConfig(_CountedSectionConfig):
    @classmethod
    def get_menu_count_tone(cls, request: HttpRequest) -> str | None:
        return "alarming"


def _count_fragment(section: type[ListViewConfig], count: int) -> str:
    response = menu_count_fragment(RequestFactory().get("/"), section, count)
    return response.content.decode().strip()


class _InlineWarningSectionConfig(_WarningCountSectionConfig):
    @classmethod
    def get_menu_count_url(cls, request: HttpRequest) -> str | None:
        return None

    @classmethod
    def get_menu_count(cls, request: HttpRequest) -> int | None:
        return 2


def _sidebar_html(section: type[ListViewConfig]) -> str:
    groups = build_menu_items(
        [NavGroup("Group", [section])], INTERFACE_URL_NAME, RequestFactory().get("/")
    )
    return render_to_string(
        "panel_framework/partials/sidebar_nav.html", {"menu_groups": groups}
    )


class TestToneMenuCount:
    def test_a_toned_count_renders_a_badge_of_that_tone(self) -> None:
        document = lxml.html.fromstring(
            f"<div>{_count_fragment(_WarningCountSectionConfig, 3)}</div>"
        )

        (badge,) = document.cssselect("[data-tone]")
        assert badge.get("data-tone") == "warning"
        assert badge.text_content().strip() == "3"

    def test_a_toned_count_of_zero_renders_nothing(self) -> None:
        assert _count_fragment(_WarningCountSectionConfig, 0) == ""

    def test_an_untoned_count_renders_the_bare_number(self) -> None:
        assert _count_fragment(_CountedSectionConfig, 3) == "3"

    def test_an_untoned_count_of_zero_renders_the_zero(self) -> None:
        assert _count_fragment(_CountedSectionConfig, 0) == "0"

    def test_a_tone_outside_the_badge_tones_is_rejected(self) -> None:
        with pytest.raises(ImproperlyConfigured):
            _count_fragment(_MisspeltToneSectionConfig, 3)

    def test_the_sidebar_renders_an_inline_toned_count_as_a_badge(self) -> None:
        document = lxml.html.fromstring(_sidebar_html(_InlineWarningSectionConfig))

        (badge,) = document.cssselect("[data-tone]")
        assert badge.get("data-tone") == "warning"


def test_the_run_status_view_answers_404_for_a_run_of_another_site(
    mock_site_context: Site,
) -> None:
    requester = make_staff_user()
    run = BulkActionRun.objects.create(
        site=make_site("Other", "other.test"),
        requested_by=requester,
        action_path="panel_framework.tests.stub_panels.StubRecordedBulkAction",
        table_key="stubs",
        action_name="stub_recorded",
        status=RunStatus.DONE,
    )
    path = f"stubs/__runs/{run.pk}"
    request = make_request(path, htmx=True)
    request.user = requester

    response = call_view(request, path)

    assert response.status_code == 404


# ---------------------------------------------------------------------------
# The default shell
# ---------------------------------------------------------------------------


@pytest.fixture
def shell_page(mock_site_context: Site) -> lxml.html.HtmlElement:
    """The full-page response for the stub list, parsed."""
    return lxml.html.fromstring(fetch("stubs").content.decode())


@pytest.mark.django_db
def test_the_shell_holds_the_navigation_and_the_main_region(
    shell_page: lxml.html.HtmlElement,
) -> None:
    assert len(shell_page.cssselect("main#interface-main #main-content")) == 1
    assert len(shell_page.cssselect("dialog[data-shell-navigation] #sidebar-nav")) == 1


@pytest.mark.django_db
@pytest.mark.parametrize("host_id", ["app-modal", "quick-view", "scope-announcer"])
def test_each_overlay_host_sits_outside_the_main_region(
    shell_page: lxml.html.HtmlElement, host_id: str
) -> None:
    assert len(shell_page.cssselect(f"#{host_id}")) == 1
    assert shell_page.cssselect(f"#interface-main #{host_id}") == []


@pytest.mark.django_db
def test_the_body_carries_the_csrf_header_for_htmx(
    shell_page: lxml.html.HtmlElement,
) -> None:
    (body,) = shell_page.cssselect("body")

    assert "X-CSRFToken" in body.get("hx-headers", "")


@pytest.mark.django_db
def test_the_framework_scripts_load_before_the_alpine_csp_build(
    mock_site_context: Site,
) -> None:
    html = fetch("stubs").content.decode()
    htmx = html.index("panel_framework/vendor/htmx.min.js")
    shell = html.index("panel_framework/js/shell-components.js")
    components = html.index("panel_framework/js/alpine-components.js")
    alpine = html.index("panel_framework/vendor/alpine-csp.min.js")

    assert htmx < shell < components < alpine


@pytest.mark.django_db
def test_the_default_shell_loads_nothing_from_another_host(
    shell_page: lxml.html.HtmlElement,
) -> None:
    sources = [el.get("src") for el in shell_page.cssselect("script[src]")]
    sources += [el.get("href") for el in shell_page.cssselect("link[href]")]

    assert sources
    assert [source for source in sources if "//" in source] == []


@pytest.mark.django_db
def test_the_default_shell_links_the_compiled_stylesheet(
    shell_page: lxml.html.HtmlElement,
) -> None:
    (link,) = shell_page.cssselect('link[rel="stylesheet"]')

    assert link.get("href") == "/static/panel_framework/css/panel_framework.css"


@pytest.mark.django_db
def test_a_host_template_replaces_the_default_shell(mock_site_context: Site) -> None:
    response = panel_framework_view(
        config=STUB_CONFIG,
        request=make_request("stubs"),
        path_string="stubs",
        template_name="panel_framework/test_custom_shell.html",
        url_name=INTERFACE_URL_NAME,
    )
    page = lxml.html.fromstring(response.content.decode())

    assert len(page.cssselect('meta[name="test-custom-shell"]')) == 1
    assert len(page.cssselect("#interface-main #main-content")) == 1


@pytest.mark.django_db
def test_the_old_minimal_shell_name_still_renders_the_shell(
    mock_site_context: Site,
) -> None:
    response = panel_framework_view(
        config=STUB_CONFIG,
        request=make_request("stubs"),
        path_string="stubs",
        template_name="panel_framework/minimal_shell.html",
        url_name=INTERFACE_URL_NAME,
    )
    page = lxml.html.fromstring(response.content.decode())

    assert len(page.cssselect("#interface-main #main-content")) == 1


# An instance view's title actions sit beside the heading.


def _header_of(path: str) -> lxml.html.HtmlElement:
    html = fetch(path).content.decode()
    return lxml.html.fromstring(html).get_element_by_id("instance-header")


def _title_triggers(header: lxml.html.HtmlElement) -> list[lxml.html.HtmlElement]:
    return header.cssselect("a[aria-haspopup='dialog']")


def test_a_title_action_follows_the_heading_and_precedes_the_badge(
    mock_site_context: Site,
) -> None:
    stub = make_stub(name="Titled")

    header = _header_of(f"title-stubs/{stub.pk}")

    (heading,) = header.cssselect("h1")
    assert heading.text_content() == "Titled"
    (trigger,) = _title_triggers(header)
    assert heading.getnext() is trigger
    assert trigger.getnext().text_content().strip() == "Draft"


def test_a_title_action_keeps_its_id_across_a_tab_change(
    mock_site_context: Site,
) -> None:
    stub = make_stub(name="Titled")

    triggers = [
        _title_triggers(_header_of(path))[0]
        for path in (
            f"title-stubs/{stub.pk}",
            f"title-stubs/{stub.pk}/__tabs/details",
        )
    ]

    assert [trigger.get("id") for trigger in triggers] == ["title-action-retitle"] * 2


def test_a_title_actions_accessible_name_is_on_its_button(
    mock_site_context: Site,
) -> None:
    stub = make_stub(name="Titled")

    (trigger,) = _title_triggers(_header_of(f"title-stubs/{stub.pk}"))

    assert trigger.get("aria-label") == "Edit stub name"


def test_an_unavailable_title_action_does_not_render(
    mock_site_context: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    stub = make_stub(name="Titled")
    monkeypatch.setattr(StubRetitleAction, "has_permission", lambda self, ctx: False)

    assert _title_triggers(_header_of(f"title-stubs/{stub.pk}")) == []


def test_an_instance_view_has_no_title_actions_by_default(
    mock_site_context: Site,
) -> None:
    stub = make_stub(name="Plain")

    assert StubInstanceView(stub).get_title_actions() == []
    assert _title_triggers(_header_of(f"stubs/{stub.pk}")) == []


@pytest.mark.parametrize(
    "trigger_template",
    ["action_button", "modal_trigger", "post_trigger"],
)
@pytest.mark.parametrize("accessible_name", ["", "Edit stub name"])
def test_a_trigger_renders_an_accessible_name_and_id_only_when_given(
    trigger_template: str, accessible_name: str
) -> None:
    action = PanelAction()
    action.label = "Edit"
    action.accessible_name = accessible_name
    action.trigger_template_name = f"panel_framework/partials/{trigger_template}.html"
    ctx = _trigger_context()

    html = render_action(action, ctx)

    (button,) = lxml.html.fragments_fromstring(html)
    assert button.get("aria-label") == (accessible_name or None)
    assert button.get("id") is None


def _trigger_context() -> PanelContext:
    return cast(
        PanelContext,
        SimpleNamespace(request=make_request("stubs"), base_url="/stubs/1"),
    )


def _assert_disabled_with_its_reason(html: str) -> None:
    root = lxml.html.fragment_fromstring(html, create_parent="div")
    (button,) = root.xpath(".//button")
    assert button.get("disabled") is not None
    assert not root.xpath(".//*[@href or @hx-get or @hx-post]")
    (reason,) = root.xpath(".//*[@id=$id]", id=button.get("aria-describedby"))
    assert reason.text_content().strip() == "Add a title first."


@pytest.mark.parametrize(
    "trigger_template",
    ["action_button", "modal_trigger", "post_trigger"],
)
def test_a_trigger_with_a_disabled_reason_is_disabled_and_described_by_it(
    trigger_template: str,
) -> None:
    action = StubWaitingAction()
    action.trigger_template_name = f"panel_framework/partials/{trigger_template}.html"

    html = render_action(action, _trigger_context())

    _assert_disabled_with_its_reason(html)


def test_an_add_trigger_with_a_disabled_reason_is_disabled_and_described_by_it() -> (
    None
):
    add_trigger = StubWaitingAction().get_trigger_context(_trigger_context())

    html = render_to_string(
        "panel_framework/partials/editable_list_add_trigger.html",
        {"add_trigger": add_trigger},
    )

    _assert_disabled_with_its_reason(html)


def _row_actions_document(
    client: Client, path: str, **headers: str
) -> lxml.html.HtmlElement:
    """The page at `path` of the row actions interface, for a staff user."""
    client.force_login(make_staff_user())
    response = client.get(panel_url(path), **headers)
    return lxml.html.fromstring(response.content.decode())


def panel_url(path: str) -> str:
    return reverse("panel_framework_test:row-actions", kwargs={"path_string": path})


def _header_controls(header: lxml.html.HtmlElement) -> list[str]:
    """The header's buttons and menu entries in order, as a browser with
    JavaScript shows them."""
    entries = header.xpath(
        ".//*[@hx-get or @hx-post or @aria-haspopup='menu' or @role='separator']"
        "[not(ancestor::noscript)]"
    )
    return [
        "---"
        if entry.get("role") == "separator"
        else entry.get("aria-label") or entry.text_content().strip()
        for entry in entries
    ]


_GROUPED_HEADER = [
    "Add",
    "Export",
    "More actions",
    "Pin",
    "Renumber",
    "---",
    "Archive",
]


@pytest.mark.parametrize(
    ("path", "header_xpath"),
    [
        ("headers/{pk}", "//*[@id='instance-header']"),
        ("headers", "//*[@data-testid='page-header']"),
        ("header-panel", "//section[@data-panel]//header"),
    ],
)
def test_a_header_shows_its_always_actions_and_groups_the_rest_under_more(
    client: Client, mock_site_context: Site, path: str, header_xpath: str
) -> None:
    row = make_stub_sortable("Age", 1)

    page = _row_actions_document(client, path.format(pk=row.pk))

    [header] = page.xpath(header_xpath)
    assert _header_controls(header) == _GROUPED_HEADER


def test_a_panel_footer_keeps_a_destructive_action_as_a_button(
    client: Client, mock_site_context: Site
) -> None:
    page = _row_actions_document(client, "header-panel")

    [footer] = page.xpath("//section[@data-panel]//footer")
    assert _header_controls(footer) == ["Remove"]
    assert footer.xpath(".//*[@data-action-menu]") == []


def test_a_header_with_nothing_for_a_menu_draws_none(
    mock_site_context: Site,
) -> None:
    page = lxml.html.fromstring(fetch("stubs").content.decode())

    [header] = page.xpath("//*[@data-testid='page-header']")
    assert "Create Item" in header.text_content()
    assert header.xpath(".//*[@data-action-menu]") == []
    assert header.xpath(".//form") == []


def test_a_header_refreshed_on_its_own_returns_its_post_items_to_the_page(
    client: Client, mock_site_context: Site
) -> None:
    row = make_stub_sortable("Age", 1)
    url = panel_url(f"headers/{row.pk}")

    header = _row_actions_document(
        client,
        f"headers/{row.pk}",
        HTTP_HX_REQUEST="true",
        HTTP_HX_TARGET="instance-header",
        HTTP_HX_CURRENT_URL=f"http://testserver{url}?from=list",
    )

    [item, _copy] = header.xpath("//button[@formaction][normalize-space()='Pin']")
    query = parse_qs(urlsplit(item.get("formaction")).query)
    assert query["next"] == [f"{url}?from=list"]
