"""A scoped interface: the slug in the URL is resolved and authorised, the
scope is remembered in the session and the sidebar names it."""

from __future__ import annotations

from typing import cast

import lxml.html
import pytest

from django.contrib.auth.base_user import AbstractBaseUser
from django.contrib.messages import get_messages
from django.contrib.sessions.backends.db import SessionStore
from django.core.exceptions import ImproperlyConfigured
from django.http import Http404, HttpRequest, HttpResponse
from django.test import Client, RequestFactory
from django.urls import resolve, reverse

from panel_framework.scoping import ScopeConfig, resolve_scope
from panel_framework.views import NavGroup, panel_framework_view, scope_root_view
from tests.helpers import add_member, make_staff_user, make_workspace
from tests.stub_models import StubModel, Workspace
from tests.stub_panels import STUB_CONFIG, StubMenulessConfig, scoped_stub_config
from tests.urls import SCOPED_URL_NAME, workspace_scope
from tests.view_helpers import call_view, fetch, fetch_scoped, make_request

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("mock_site_context")]

SCOPE_ATTRIBUTES = [
    "panel_scope_name",
    "panel_url_kwargs",
    "panel_accessible_scopes",
    "panel_scope_config",
    "panel_url_name",
]


def _user_with(*names: str) -> tuple[AbstractBaseUser, list[Workspace]]:
    user = cast(AbstractBaseUser, make_staff_user())
    workspaces = [make_workspace(name) for name in names]
    for workspace in workspaces:
        add_member(workspace, user)
    return user, workspaces


def _scoped_request(
    user: AbstractBaseUser, slug: str, path_string: str = "stubs/"
) -> HttpRequest:
    """A request that has been through URL resolution and holds a session,
    for calling the view directly where the test needs the request back."""
    url = reverse(
        SCOPED_URL_NAME, kwargs={"workspace_slug": slug, "path_string": path_string}
    )
    request = RequestFactory().get(url)
    request.user = user
    request.session = SessionStore()
    request.resolver_match = resolve(url)
    return request


def _switcher(response: HttpResponse) -> lxml.html.HtmlElement:
    document = lxml.html.fromstring(response.content.decode())
    found = document.cssselect("#scope-switcher")
    assert len(found) == 1
    return found[0]


class TestUnscopedInterface:
    def test_sets_no_scope_attribute(self) -> None:
        request = make_request("stubs/")
        call_view(request, "stubs/")

        assert [a for a in SCOPE_ATTRIBUTES if hasattr(request, a)] == []

    def test_navigation_bundle_holds_no_switcher(self) -> None:
        response = fetch("stubs/", htmx=True, hx_target="main-content")

        assert b'id="scope-switcher"' not in response.content

    def test_full_page_holds_no_switcher(self) -> None:
        response = fetch("stubs/")

        assert b'id="scope-switcher"' not in response.content


class TestResolution:
    def test_request_carries_each_scope_attribute(self) -> None:
        user, (acme, _) = _user_with("Acme", "Beta")
        request = _scoped_request(user, "acme")

        resolve_scope(request, workspace_scope(), "acme", url_name=SCOPED_URL_NAME)

        assert request.workspace == acme
        assert request.panel_scope_name == "Acme"
        assert request.panel_url_kwargs == {"workspace_slug": "acme"}
        assert request.panel_scope_config is workspace_scope()
        assert request.panel_url_name == SCOPED_URL_NAME

    def test_accessible_scopes_follow_accessible_to_order(self) -> None:
        user, _ = _user_with("Zed", "Acme", "Mid")
        request = _scoped_request(user, "zed")

        resolve_scope(request, workspace_scope(), "zed", url_name=SCOPED_URL_NAME)

        assert [w.name for w in request.panel_accessible_scopes] == [
            "Acme",
            "Mid",
            "Zed",
        ]

    def test_accessible_to_runs_once(self) -> None:
        user, _ = _user_with("Acme")
        calls: list[AbstractBaseUser] = []
        config = workspace_scope()

        def counting(u: AbstractBaseUser):
            calls.append(u)
            return config.accessible_to(u)

        counted = ScopeConfig(
            model=config.model,
            accessible_to=counting,
            request_attr=config.request_attr,
            url_kwarg=config.url_kwarg,
            session_key=config.session_key,
        )
        request = _scoped_request(user, "acme")

        resolve_scope(request, counted, "acme", url_name=SCOPED_URL_NAME)

        assert len(calls) == 1

    def test_unknown_slug_is_a_404(self) -> None:
        user, _ = _user_with("Acme")

        assert fetch_scoped(user, "nope", "stubs/").status_code == 404

    def test_inaccessible_slug_is_a_404(self) -> None:
        user, _ = _user_with("Acme")
        make_workspace("Other")

        assert fetch_scoped(user, "other", "stubs/").status_code == 404

    def test_extra_oob_set_earlier_survives_followed_by_the_switcher(self) -> None:
        user, _ = _user_with("Acme")
        request = _scoped_request(user, "acme")
        request.panel_extra_oob = ["host/own_fragment.html"]

        resolve_scope(request, workspace_scope(), "acme", url_name=SCOPED_URL_NAME)

        assert request.panel_extra_oob == [
            "host/own_fragment.html",
            "panel_framework/partials/scope_switcher.html",
        ]


class TestSession:
    def test_first_visit_remembers_the_slug(self) -> None:
        user, _ = _user_with("Acme")
        request = _scoped_request(user, "acme")

        panel_framework_view(
            config=STUB_CONFIG,
            request=request,
            path_string="stubs/",
            url_name=SCOPED_URL_NAME,
            scope_config=workspace_scope(),
        )

        assert request.session[workspace_scope().session_key] == "acme"

    def test_repeat_visit_does_not_dirty_the_session(self) -> None:
        user, _ = _user_with("Acme")
        request = _scoped_request(user, "acme")
        request.session[workspace_scope().session_key] = "acme"
        request.session.save()
        request.session.modified = False

        panel_framework_view(
            config=STUB_CONFIG,
            request=request,
            path_string="stubs/",
            url_name=SCOPED_URL_NAME,
            scope_config=workspace_scope(),
        )

        assert request.session.modified is False


class TestEmptyPath:
    def test_redirects_to_the_first_visible_section(self) -> None:
        user, _ = _user_with("Acme")

        response = fetch_scoped(user, "acme", "")

        assert response.status_code == 302
        assert response["Location"] == reverse(
            SCOPED_URL_NAME,
            kwargs={"workspace_slug": "acme", "path_string": "stubs"},
        )

    def test_is_a_404_when_the_scope_shows_no_section(self) -> None:
        user, _ = _user_with("Acme")
        request = _scoped_request(user, "acme", "")

        with pytest.raises(Http404):
            panel_framework_view(
                config=[NavGroup("Hidden", [StubMenulessConfig])],
                request=request,
                path_string="",
                url_name=SCOPED_URL_NAME,
                scope_config=workspace_scope(),
            )


class TestSwitcherRendering:
    def _assert_names_the_scope(self, switcher: lxml.html.HtmlElement) -> None:
        assert switcher.cssselect("p")[0].text_content().strip() == "Workspace"
        tile = switcher.cssselect("[data-scope-initials]")[0]
        assert tile.text_content().strip() == "A"
        assert tile.get("aria-hidden") == "true"
        label = switcher.cssselect("[title]")[0]
        assert label.text_content().strip() == "Acme"
        assert label.get("title") == "Acme"

    def test_full_page_renders_the_switcher(self) -> None:
        user, _ = _user_with("Acme")

        switcher = _switcher(fetch_scoped(user, "acme", "stubs/"))

        self._assert_names_the_scope(switcher)
        assert switcher.get("hx-swap-oob") is None

    def test_htmx_navigation_renders_the_switcher_out_of_band(self) -> None:
        user, _ = _user_with("Acme")

        switcher = _switcher(fetch_scoped(user, "acme", "stubs/", htmx=True))

        self._assert_names_the_scope(switcher)
        assert switcher.get("hx-swap-oob") == "true"


class TestSwitcherOptions:
    def test_two_scopes_render_a_menu_of_radio_options(self) -> None:
        user, _ = _user_with("Acme", "Beta")

        switcher = _switcher(fetch_scoped(user, "acme", "stubs/"))

        trigger = switcher.cssselect("button[aria-haspopup='menu']")[0]
        assert trigger.get("aria-label") == "Switch workspace"
        assert trigger.cssselect("[data-scope-initials]")
        assert trigger.cssselect("svg[data-icon='dropdown']")
        options = switcher.cssselect("[role='menuitemradio']")
        assert [o.text_content().split()[-1] for o in options] == ["Acme", "Beta"]
        assert [o.get("aria-checked") for o in options] == ["true", "false"]
        assert all(o.cssselect("[data-scope-initials]") for o in options)

    def test_the_check_sits_in_the_current_option_only(self) -> None:
        user, _ = _user_with("Acme", "Beta")

        options = _switcher(fetch_scoped(user, "acme", "stubs/")).cssselect(
            "[role='menuitemradio']"
        )

        assert [bool(o.cssselect("svg[data-icon='check']")) for o in options] == [
            True,
            False,
        ]

    def test_one_scope_renders_static_text_with_no_caret(self) -> None:
        user, _ = _user_with("Acme")

        switcher = _switcher(fetch_scoped(user, "acme", "stubs/"))

        assert switcher.cssselect("[role='menuitemradio']") == []
        assert switcher.cssselect("button") == []
        assert switcher.cssselect("svg[data-icon='dropdown']") == []

    def test_each_option_swaps_main_content_and_marks_the_switch(self) -> None:
        user, _ = _user_with("Acme", "Beta")

        option = _switcher(fetch_scoped(user, "acme", "stubs/")).cssselect(
            "[role='menuitemradio']"
        )[1]

        assert option.get("hx-get") == reverse(
            SCOPED_URL_NAME,
            kwargs={"workspace_slug": "beta", "path_string": "stubs/"},
        )
        assert option.get("hx-headers") == '{"X-Scope-Switch": "true"}'
        assert option.get("hx-target") == "#main-content"
        assert option.get("hx-push-url") == "true"
        assert option.get("hx-swap") == "outerHTML"

    def test_options_follow_the_section_the_visitor_navigates_to(self) -> None:
        user, _ = _user_with("Acme", "Beta")

        switcher = _switcher(fetch_scoped(user, "acme", "stub-base/", htmx=True))

        hrefs = [o.get("hx-get") for o in switcher.cssselect("[role='menuitemradio']")]
        assert hrefs == [
            reverse(
                SCOPED_URL_NAME,
                kwargs={"workspace_slug": slug, "path_string": "stub-base/"},
            )
            for slug in ("acme", "beta")
        ]


class TestSwitching:
    def test_a_switch_returns_the_list_in_the_new_scope_with_an_announcement(
        self,
    ) -> None:
        user, _ = _user_with("Acme", "Beta")

        response = fetch_scoped(
            user, "beta", "stubs/", htmx=True, HTTP_X_SCOPE_SWITCH="true"
        )

        assert response.status_code == 200
        assert "Now viewing Beta" in response.content.decode()
        switcher = _switcher(response)
        assert (
            switcher.cssselect("[aria-checked='true']")[0].text_content().split()[-1]
            == "Beta"
        )

    def test_the_same_request_without_the_header_has_no_announcement(self) -> None:
        user, _ = _user_with("Acme", "Beta")

        response = fetch_scoped(user, "beta", "stubs/", htmx=True)

        assert response.status_code == 200
        assert "Now viewing" not in response.content.decode()


class TestSwitchThatCannotKeepItsPage:
    def test_a_switch_onto_a_section_the_new_scope_hides_lands_on_a_visible_one(
        self,
    ) -> None:
        user, _ = _user_with("Acme", "Beta")

        response = fetch_scoped(
            user, "beta", "gated/", htmx=True, HTTP_X_SCOPE_SWITCH="true"
        )

        assert response.status_code == 200
        assert response["HX-Push-Url"] == reverse(
            SCOPED_URL_NAME, kwargs={"workspace_slug": "beta", "path_string": "stubs"}
        )
        options = _switcher(response).cssselect("[role='menuitemradio']")
        assert [option.get("hx-get") for option in options] == [
            reverse(
                SCOPED_URL_NAME,
                kwargs={"workspace_slug": "acme", "path_string": "stubs"},
            ),
            reverse(
                SCOPED_URL_NAME,
                kwargs={"workspace_slug": "beta", "path_string": "stubs"},
            ),
        ]

    def test_the_same_url_without_the_header_is_a_404(self) -> None:
        user, _ = _user_with("Acme", "Beta")

        response = fetch_scoped(user, "beta", "gated/", htmx=True)

        assert response.status_code == 404

    def test_a_visible_section_keeps_its_page_and_sets_no_push_url(self) -> None:
        user, _ = _user_with("Acme", "Beta")

        response = fetch_scoped(
            user, "acme", "gated/", htmx=True, HTTP_X_SCOPE_SWITCH="true"
        )

        assert response.status_code == 200
        assert "HX-Push-Url" not in response

    def test_a_switch_onto_an_object_of_another_scope_lands_on_the_list(self) -> None:
        user, _ = _user_with("Acme", "Beta")
        acme_row = StubModel.objects.create(name="acme-1")

        response = fetch_scoped(
            user,
            "beta",
            f"scoped-stubs/{acme_row.pk}",
            htmx=True,
            HTTP_X_SCOPE_SWITCH="true",
        )

        assert response.status_code == 200
        assert response["HX-Push-Url"] == reverse(
            SCOPED_URL_NAME,
            kwargs={"workspace_slug": "beta", "path_string": "scoped-stubs"},
        )
        assert [str(m) for m in get_messages(response.wsgi_request)] == [
            "Switched to Beta \u2014 that stub model isn't in this workspace"
        ]
        assert "Now viewing Beta" in response.content.decode()
        assert (
            _switcher(response)
            .cssselect("[hx-get]")[0]
            .get("hx-get")
            .endswith("scoped-stubs")
        )

    def test_an_object_of_another_scope_without_the_header_is_a_404(self) -> None:
        user, _ = _user_with("Acme", "Beta")
        acme_row = StubModel.objects.create(name="acme-1")

        response = fetch_scoped(user, "beta", f"scoped-stubs/{acme_row.pk}", htmx=True)

        assert response.status_code == 404

    def test_a_forged_switch_header_on_a_missing_section_is_a_404(self) -> None:
        user, _ = _user_with("Acme", "Beta")

        response = fetch_scoped(
            user, "beta", "nowhere/", htmx=True, HTTP_X_SCOPE_SWITCH="true"
        )

        assert response.status_code == 404

    def test_a_forged_switch_header_on_a_missing_object_is_a_404(self) -> None:
        user, _ = _user_with("Acme", "Beta")

        response = fetch_scoped(
            user, "beta", "scoped-stubs/99999", htmx=True, HTTP_X_SCOPE_SWITCH="true"
        )

        assert response.status_code == 404


class TestScopeRoot:
    def _fetch_root(
        self, user: AbstractBaseUser, remembered: str | None = None
    ) -> HttpResponse:
        client = Client()
        client.force_login(user)
        if remembered is not None:
            session = client.session
            session[workspace_scope().session_key] = remembered
            session.save()
        return client.get(reverse("panel_framework_test:scoped_root"))

    def _target(self, slug: str, section: str = "stubs") -> str:
        return reverse(
            SCOPED_URL_NAME,
            kwargs={"workspace_slug": slug, "path_string": section},
        )

    def test_the_remembered_scope_wins(self) -> None:
        user, _ = _user_with("Acme", "Zeta")

        response = self._fetch_root(user, remembered="zeta")

        assert response.status_code == 302
        assert response["Location"] == self._target("zeta")

    def test_a_remembered_slug_the_user_cannot_reach_is_ignored(self) -> None:
        user, _ = _user_with("Acme", "Zeta")
        make_workspace("Other")

        response = self._fetch_root(user, remembered="other")

        assert response["Location"] == self._target("acme")

    def test_the_first_accessible_scope_is_used_when_nothing_is_remembered(
        self,
    ) -> None:
        user, _ = _user_with("Zeta", "Acme")

        response = self._fetch_root(user)

        assert response["Location"] == self._target("acme")

    def test_redirects_to_the_first_section_visible_in_the_scope(self) -> None:
        user, _ = _user_with("Acme")
        request = RequestFactory().get(reverse("panel_framework_test:scoped_root"))
        request.user = user
        request.session = SessionStore()

        response = scope_root_view(
            request,
            config=[NavGroup("Hidden", [StubMenulessConfig]), *scoped_stub_config()],
            scope_config=workspace_scope(),
            url_name=SCOPED_URL_NAME,
        )

        assert response["Location"] == self._target("acme", "scoped-stubs")

    def test_is_a_404_when_the_user_reaches_no_scope(self) -> None:
        user = make_staff_user()
        make_workspace("Other")

        assert self._fetch_root(user).status_code == 404

    def test_is_a_404_when_the_scope_shows_no_section(self) -> None:
        user, _ = _user_with("Acme")
        request = RequestFactory().get(reverse("panel_framework_test:scoped_root"))
        request.user = user
        request.session = SessionStore()

        with pytest.raises(Http404):
            scope_root_view(
                request,
                config=[NavGroup("Hidden", [StubMenulessConfig])],
                scope_config=workspace_scope(),
                url_name=SCOPED_URL_NAME,
            )


class TestScopeConfig:
    def test_a_missing_slug_field_is_improperly_configured(self) -> None:
        with pytest.raises(ImproperlyConfigured, match="nope"):
            ScopeConfig(
                model=Workspace,
                accessible_to=lambda user: Workspace.objects.none(),
                request_attr="workspace",
                url_kwarg="workspace_slug",
                session_key="k",
                slug_field="nope",
            )

    def test_a_missing_label_field_is_improperly_configured(self) -> None:
        with pytest.raises(ImproperlyConfigured, match="nope"):
            ScopeConfig(
                model=Workspace,
                accessible_to=lambda user: Workspace.objects.none(),
                request_attr="workspace",
                url_kwarg="workspace_slug",
                session_key="k",
                label_field="nope",
            )

    def test_resolved_noun_is_the_noun_when_set(self) -> None:
        config = ScopeConfig(
            model=Workspace,
            accessible_to=lambda user: Workspace.objects.none(),
            request_attr="workspace",
            url_kwarg="workspace_slug",
            session_key="k",
            noun="team",
        )

        assert config.resolved_noun == "team"

    def test_resolved_noun_falls_back_to_the_verbose_name(self) -> None:
        assert workspace_scope().resolved_noun == "workspace"
