"""A scoped interface: the slug in the URL is resolved and authorised, the
scope is remembered in the session and the sidebar names it."""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Callable
from typing import cast

import lxml.html
import pytest
from pytest_django import DjangoAssertNumQueries

from django import forms
from django.contrib.auth.base_user import AbstractBaseUser
from django.contrib.messages import get_messages
from django.contrib.sessions.backends.db import SessionStore
from django.core.exceptions import ImproperlyConfigured, PermissionDenied
from django.db import IntegrityError
from django.db.models import QuerySet
from django.http import Http404, HttpRequest, HttpResponse
from django.template.loader import render_to_string
from django.test import Client, RequestFactory
from django.urls import resolve, reverse

from panel_framework.scoping import ScopeConfig, resolve_scope, scope_switcher
from panel_framework.views import (
    NavGroup,
    panel_framework_view,
    scope_create_view,
    scope_redirect_view,
    scope_root_view,
)
from tests.helpers import add_member, make_staff_user, make_workspace
from tests.stub_models import StubModel, Workspace
from tests.stub_panels import (
    STUB_CONFIG,
    CreateFormCalls,
    ScopeCreationGate,
    StubMenulessConfig,
    scoped_stub_config,
)
from tests.urls import (
    SCOPED_URL_NAME,
    ActivationLog,
    workspace_scope,
    workspace_scope_activating,
    workspace_scope_without_create,
)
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


@pytest.fixture
def creation_allowed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ScopeCreationGate, "allowed", True)


@pytest.fixture(autouse=True)
def _no_creator(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ScopeCreationGate, "creator", None)


def _create_client(user: AbstractBaseUser) -> Client:
    client = Client()
    client.force_login(user)
    return client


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

    def test_resolving_runs_one_query_matching_the_slug(
        self, django_assert_num_queries: DjangoAssertNumQueries
    ) -> None:
        user, _ = _user_with("Acme", "Beta", "Mid")
        request = _scoped_request(user, "beta")

        with django_assert_num_queries(1) as queries:
            resolve_scope(request, workspace_scope(), "beta", url_name=SCOPED_URL_NAME)

        # The slug is matched in the query, so only the one row is fetched.
        assert "slug" in queries.captured_queries[0]["sql"].split("WHERE", 1)[1]
        assert request.workspace.name == "Beta"

    def test_the_accessible_list_loads_once_when_first_read(self) -> None:
        user, _ = _user_with("Acme", "Beta")
        calls: list[AbstractBaseUser] = []
        config = workspace_scope()

        def counting(u: AbstractBaseUser) -> QuerySet:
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

        assert len(request.panel_accessible_scopes) == 2
        assert [w.name for w in request.panel_accessible_scopes] == ["Acme", "Beta"]
        assert len(calls) == 2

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


class TestSwitcherImages:
    """A scope config's `image_url_of` puts each scope's image in place of
    its initials tile."""

    @staticmethod
    def _image_scope() -> ScopeConfig:
        return dataclasses.replace(
            workspace_scope(),
            image_url_of=lambda w: f"/media/{w.slug}.png" if w.slug == "acme" else None,
        )

    def _resolved(self, *names: str) -> HttpRequest:
        user, _ = _user_with(*names)
        request = _scoped_request(user, "acme")
        resolve_scope(request, self._image_scope(), "acme", url_name=SCOPED_URL_NAME)
        request.path_string = "stubs/"
        return request

    def test_switcher_carries_each_scopes_image_url(self) -> None:
        switcher = scope_switcher(self._resolved("Acme", "Beta"))

        assert switcher.image_url == "/media/acme.png"
        assert [o.image_url for o in switcher.options] == ["/media/acme.png", None]

    def test_a_scope_with_an_image_shows_it_in_place_of_its_initials(self) -> None:
        html = render_to_string(
            "panel_framework/partials/scope_switcher.html",
            {"request": self._resolved("Acme", "Beta")},
        )
        switcher = lxml.html.fromstring(html)

        trigger = switcher.cssselect("button[aria-haspopup='menu']")[0]
        image = trigger.cssselect("img[data-scope-image]")[0]
        assert image.get("src") == "/media/acme.png"
        assert image.get("alt") == ""
        assert trigger.cssselect("[data-scope-initials]") == []
        acme, beta = switcher.cssselect("[role='menuitemradio']")
        assert acme.cssselect("img[data-scope-image]")
        assert beta.cssselect("img[data-scope-image]") == []
        assert beta.cssselect("[data-scope-initials]")

    def test_a_single_scope_with_an_image_shows_it(self) -> None:
        html = render_to_string(
            "panel_framework/partials/scope_switcher.html",
            {"request": self._resolved("Acme")},
        )

        assert lxml.html.fromstring(html).cssselect("img[data-scope-image]")

    def test_without_image_url_of_no_scope_has_an_image(self) -> None:
        user, _ = _user_with("Acme", "Beta")
        request = _scoped_request(user, "acme")
        resolve_scope(request, workspace_scope(), "acme", url_name=SCOPED_URL_NAME)
        request.path_string = "stubs/"

        switcher = scope_switcher(request)

        assert switcher.image_url is None
        assert [o.image_url for o in switcher.options] == [None, None]


class TestSwitcherInitials:
    """A scope config's `initials_of` sets the letters each scope's tile
    draws when it has no image."""

    @staticmethod
    def _hook_scope() -> ScopeConfig:
        return dataclasses.replace(
            workspace_scope(),
            initials_of=lambda w: w.name[:2].lower(),
            image_url_of=lambda w: "/media/a.png" if w.slug == "acme" else None,
        )

    @staticmethod
    def _resolved(scope_config: ScopeConfig, *names: str) -> HttpRequest:
        user, _ = _user_with(*names)
        request = _scoped_request(user, "acme")
        resolve_scope(request, scope_config, "acme", url_name=SCOPED_URL_NAME)
        request.path_string = "stubs/"
        return request

    @staticmethod
    def _hook_only() -> ScopeConfig:
        return dataclasses.replace(
            workspace_scope(), initials_of=lambda w: w.name[:2].lower()
        )

    def test_switcher_carries_the_hooks_letters(self) -> None:
        switcher = scope_switcher(self._resolved(self._hook_only(), "Acme", "Beta"))

        assert switcher.initials == "ac"
        assert [o.initials for o in switcher.options] == ["ac", "be"]

    def test_the_tiles_draw_the_hooks_letters_unchanged(self) -> None:
        html = render_to_string(
            "panel_framework/partials/scope_switcher.html",
            {"request": self._resolved(self._hook_only(), "Acme", "Beta")},
        )
        switcher = lxml.html.fromstring(html)

        trigger = switcher.cssselect("button[aria-haspopup='menu']")[0]
        assert trigger.cssselect("[data-scope-initials]")[0].text == "ac"
        acme, beta = switcher.cssselect("[role='menuitemradio']")
        assert acme.cssselect("[data-scope-initials]")[0].text == "ac"
        assert beta.cssselect("[data-scope-initials]")[0].text == "be"

    def test_without_the_hook_the_letters_come_from_the_label(self) -> None:
        switcher = scope_switcher(self._resolved(workspace_scope(), "Acme", "Beta"))

        assert switcher.initials == "A"
        assert [o.initials for o in switcher.options] == ["A", "B"]

    def test_without_the_hook_the_tile_draws_the_labels_letters(self) -> None:
        user, _ = _user_with("Northside")
        request = _scoped_request(user, "northside")
        resolve_scope(request, workspace_scope(), "northside", url_name=SCOPED_URL_NAME)
        request.path_string = "stubs/"

        html = render_to_string(
            "panel_framework/partials/scope_switcher.html", {"request": request}
        )

        tile = lxml.html.fromstring(html).cssselect("[data-scope-initials]")[0]
        assert tile.text == "N"

    def test_an_empty_string_from_the_hook_becomes_none(self) -> None:
        scope_config = dataclasses.replace(workspace_scope(), initials_of=lambda w: "")

        assert scope_config.initials_of_scope(make_workspace("Acme")) is None

    def test_an_image_still_wins_over_the_hooks_letters(self) -> None:
        html = render_to_string(
            "panel_framework/partials/scope_switcher.html",
            {"request": self._resolved(self._hook_scope(), "Acme", "Beta")},
        )
        switcher = lxml.html.fromstring(html)

        trigger = switcher.cssselect("button[aria-haspopup='menu']")[0]
        assert trigger.cssselect("img[data-scope-image]")
        assert trigger.cssselect("[data-scope-initials]") == []
        acme, beta = switcher.cssselect("[role='menuitemradio']")
        assert acme.cssselect("img[data-scope-image]")
        assert acme.cssselect("[data-scope-initials]") == []
        assert beta.cssselect("[data-scope-initials]")[0].text == "be"

    @staticmethod
    def _render(request: HttpRequest) -> lxml.html.HtmlElement:
        return lxml.html.fromstring(
            render_to_string(
                "panel_framework/partials/scope_switcher.html", {"request": request}
            )
        )

    @pytest.mark.parametrize("letters", [None, ""], ids=["none", "empty"])
    def test_a_scope_with_no_letters_draws_the_unknown_icon(
        self, letters: str | None
    ) -> None:
        scope_config = dataclasses.replace(
            workspace_scope(), initials_of=lambda w: letters
        )
        switcher = self._render(self._resolved(scope_config, "Acme", "Beta"))

        trigger = switcher.cssselect("button[aria-haspopup='menu']")[0]
        acme, beta = switcher.cssselect("[role='menuitemradio']")
        assert trigger.cssselect("[data-scope-icon] svg[data-icon='unknown']")
        assert acme.cssselect("[data-scope-icon] svg[data-icon='unknown']")
        assert beta.cssselect("[data-scope-icon] svg[data-icon='unknown']")
        assert switcher.cssselect("[data-scope-initials]") == []
        assert trigger.cssselect("[data-scope-icon]")[0].get("aria-hidden") == "true"

    def test_the_single_scope_shell_draws_the_unknown_icon(self) -> None:
        scope_config = dataclasses.replace(
            workspace_scope(), initials_of=lambda w: None
        )

        switcher = self._render(self._resolved(scope_config, "Acme"))

        assert switcher.cssselect("[data-scope-icon] svg[data-icon='unknown']")
        assert switcher.cssselect("[data-scope-initials]") == []

    def test_a_blank_label_without_the_hook_draws_the_unknown_icon(self) -> None:
        user = cast(AbstractBaseUser, make_staff_user())
        workspace = Workspace.objects.create(name=" ", slug="blank")
        add_member(workspace, user)
        request = _scoped_request(user, "blank")
        resolve_scope(request, workspace_scope(), "blank", url_name=SCOPED_URL_NAME)
        request.path_string = "stubs/"

        switcher = self._render(request)

        assert switcher.cssselect("[data-scope-icon] svg[data-icon='unknown']")
        assert switcher.cssselect("[data-scope-initials]") == []

    def test_an_image_still_wins_over_the_unknown_icon(self) -> None:
        scope_config = dataclasses.replace(
            workspace_scope(),
            initials_of=lambda w: None,
            image_url_of=lambda w: "/media/a.png" if w.slug == "acme" else None,
        )
        switcher = self._render(self._resolved(scope_config, "Acme", "Beta"))

        trigger = switcher.cssselect("button[aria-haspopup='menu']")[0]
        assert trigger.cssselect("img[data-scope-image]")
        assert trigger.cssselect("[data-scope-icon]") == []


class TestSwitching:
    def test_a_switch_returns_the_list_in_the_new_scope_with_an_announcement(
        self,
    ) -> None:
        user, _ = _user_with("Acme", "Beta")

        response = fetch_scoped(
            user, "beta", "stubs/", htmx=True, HTTP_X_SCOPE_SWITCH="true"
        )

        assert response.status_code == 200
        (announcement,) = _announcements(response)
        assert "Beta" in announcement
        switcher = _switcher(response)
        assert (
            switcher.cssselect("[aria-checked='true']")[0].text_content().split()[-1]
            == "Beta"
        )

    def test_the_same_request_without_the_header_has_no_announcement(self) -> None:
        user, _ = _user_with("Acme", "Beta")

        response = fetch_scoped(user, "beta", "stubs/", htmx=True)

        assert response.status_code == 200
        assert "".join(_announcements(response)) == ""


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
        (toast,) = _toasts(response, "polite")
        assert "Beta" in toast
        assert str(StubModel._meta.verbose_name) in toast
        assert list(get_messages(response.wsgi_request)) == []
        (announcement,) = _announcements(response)
        assert "Beta" in announcement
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

    def test_a_switch_on_a_childs_instance_page_lands_on_its_menu_parent(
        self,
    ) -> None:
        user, _ = _user_with("Acme", "Beta")
        acme_row = StubModel.objects.create(name="acme-1")

        response = fetch_scoped(
            user,
            "beta",
            f"scoped-children/{acme_row.pk}",
            htmx=True,
            HTTP_X_SCOPE_SWITCH="true",
        )

        assert response["HX-Push-Url"] == reverse(
            SCOPED_URL_NAME,
            kwargs={"workspace_slug": "beta", "path_string": "scoped-stubs"},
        )
        (toast,) = _toasts(response, "polite")
        assert "Beta" in toast
        assert str(StubModel._meta.verbose_name) in toast

    def test_a_switch_on_a_childs_bare_url_lands_on_its_menu_parent_quietly(
        self,
    ) -> None:
        user, _ = _user_with("Acme", "Beta")

        response = fetch_scoped(
            user,
            "beta",
            "scoped-children/",
            htmx=True,
            HTTP_X_SCOPE_SWITCH="true",
        )

        assert response["HX-Push-Url"] == reverse(
            SCOPED_URL_NAME,
            kwargs={"workspace_slug": "beta", "path_string": "scoped-stubs"},
        )
        assert _toasts(response, "polite") == []

    def test_a_switch_whose_menu_parent_is_hidden_lands_on_the_first_section(
        self,
    ) -> None:
        user, _ = _user_with("Acme", "Beta")

        response = fetch_scoped(
            user, "beta", "gated-children/1", htmx=True, HTTP_X_SCOPE_SWITCH="true"
        )

        assert response["HX-Push-Url"] == reverse(
            SCOPED_URL_NAME, kwargs={"workspace_slug": "beta", "path_string": "stubs"}
        )
        assert _toasts(response, "polite") == []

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


def _oob_texts(response: HttpResponse, swap: str) -> list[str]:
    """The text of each out-of-band fragment the response swaps in that way."""
    fragment = lxml.html.fromstring(f"<div>{response.content.decode()}</div>")
    carriers = fragment.cssselect(f'[hx-swap-oob="{swap}"]')
    return [carrier.text_content().strip() for carrier in carriers]


def _toasts(response: HttpResponse, region: str) -> list[str]:
    """The text of each toast the response appends to a region."""
    return _oob_texts(response, f"beforeend:#toast-region-{region}")


def _announcements(response: HttpResponse) -> list[str]:
    """The text of each announcement the response puts in the live region."""
    return _oob_texts(response, "innerHTML:#scope-announcer")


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

    def test_is_a_404_when_the_user_reaches_no_scope_and_may_not_create(self) -> None:
        user = make_staff_user()
        make_workspace("Other")

        assert self._fetch_root(user).status_code == 404

    def test_is_a_404_when_the_user_reaches_no_scope_and_the_config_has_no_create(
        self,
    ) -> None:
        user = make_staff_user()
        request = RequestFactory().get(reverse("panel_framework_test:scoped_root"))
        request.user = user
        request.session = SessionStore()

        with pytest.raises(Http404):
            scope_root_view(
                request,
                config=scoped_stub_config(),
                scope_config=workspace_scope_without_create(),
                url_name=SCOPED_URL_NAME,
            )

    @pytest.mark.usefixtures("creation_allowed")
    def test_a_user_with_no_scope_who_may_create_gets_the_create_only_landing(
        self,
    ) -> None:
        user = make_staff_user()
        make_workspace("Other")

        response = self._fetch_root(user)

        assert response.status_code == 200
        document = lxml.html.fromstring(response.content.decode())
        (heading,) = document.cssselect("#main-content h1")
        assert "workspaces" in heading.text_content()
        assert document.cssselect("#main-content [data-testid='scope-empty']")
        trigger = document.cssselect("#main-content a[hx-get]")
        assert len(trigger) == 1
        assert "workspace" in trigger[0].text_content()
        assert trigger[0].get("aria-haspopup") == "dialog"
        create_url = reverse("panel_framework_test:scope_create")
        assert trigger[0].get("hx-get").startswith(f"{create_url}?next=")
        assert not document.cssselect("#scope-switcher")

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


class TestSwitcherCreateItem:
    """The switcher's four states: how many scopes, and whether the user may create."""

    def _items(self, switcher: lxml.html.HtmlElement) -> list[lxml.html.HtmlElement]:
        return switcher.cssselect("[role='menuitem']")

    def test_one_scope_and_no_create_renders_static_text(self) -> None:
        user, _ = _user_with("Acme")

        switcher = _switcher(fetch_scoped(user, "acme", "stubs/"))

        assert switcher.cssselect("button") == []
        assert switcher.cssselect("[role='separator']") == []
        assert self._items(switcher) == []

    @pytest.mark.usefixtures("creation_allowed")
    def test_one_scope_and_create_renders_a_dropdown_with_the_create_item(
        self,
    ) -> None:
        user, _ = _user_with("Acme")

        switcher = _switcher(fetch_scoped(user, "acme", "stubs/"))

        assert switcher.cssselect("button[aria-haspopup='menu']")
        options = switcher.cssselect("[role='menuitemradio']")
        assert [o.get("aria-checked") for o in options] == ["true"]
        assert len(switcher.cssselect("[role='separator']")) == 1
        assert len(self._items(switcher)) == 1

    def test_two_scopes_and_no_create_renders_a_dropdown_without_the_item(
        self,
    ) -> None:
        user, _ = _user_with("Acme", "Beta")

        switcher = _switcher(fetch_scoped(user, "acme", "stubs/"))

        assert len(switcher.cssselect("[role='menuitemradio']")) == 2
        assert switcher.cssselect("[role='separator']") == []
        assert self._items(switcher) == []

    @pytest.mark.usefixtures("creation_allowed")
    def test_two_scopes_and_create_renders_a_dropdown_with_the_create_item(
        self,
    ) -> None:
        user, _ = _user_with("Acme", "Beta")

        switcher = _switcher(fetch_scoped(user, "acme", "stubs/"))

        assert len(switcher.cssselect("[role='menuitemradio']")) == 2
        assert len(switcher.cssselect("[role='separator']")) == 1
        assert len(self._items(switcher)) == 1

    @pytest.mark.usefixtures("creation_allowed")
    def test_the_create_item_sits_outside_the_scrolling_group_and_opens_the_dialog(
        self,
    ) -> None:
        user, _ = _user_with("Acme", "Beta")

        switcher = _switcher(fetch_scoped(user, "acme", "stubs/"))

        item = self._items(switcher)[0]
        assert item.tag == "button"
        assert item.get("type") == "button"
        assert item.text_content().strip() == "Create workspace"
        assert item.cssselect("svg[data-icon='add']")
        assert item.get("hx-get") == reverse("panel_framework_test:scope_create")
        assert item.get("hx-target") == "#app-modal-body"
        assert item.get("hx-swap") == "innerHTML"
        assert item.get("aria-haspopup") == "dialog"
        group = switcher.cssselect("[role='group']")[0]
        assert group not in item.iterancestors()
        assert not group.cssselect("[role='menuitem']")
        assert not group.cssselect("[role='separator']")


class TestScopeCreate:
    URL = "panel_framework_test:scope_create"

    @pytest.mark.usefixtures("creation_allowed")
    def test_get_returns_the_dialog_with_one_submit_button(self) -> None:
        user, _ = _user_with("Acme")

        response = _create_client(user).get(reverse(self.URL))

        assert response.status_code == 200
        document = lxml.html.fromstring(response.content.decode())
        assert "Create workspace" in document.text_content()
        assert document.cssselect("form input[name='name']")
        # The first submit is a hidden Enter-key default; the rest are visible.
        buttons = document.cssselect("button[type='submit']:not([hidden])")
        assert len(buttons) == 1

    @pytest.mark.parametrize("method", ["get", "post"])
    def test_a_user_who_may_not_create_gets_a_403(self, method: str) -> None:
        user, _ = _user_with("Acme")

        response = getattr(_create_client(user), method)(reverse(self.URL))

        assert response.status_code == 403

    @pytest.mark.usefixtures("creation_allowed")
    @pytest.mark.parametrize("method", ["get", "post"])
    def test_a_config_with_no_create_gets_a_403(self, method: str) -> None:
        user, _ = _user_with("Acme")

        response = getattr(_create_client(user), method)(
            reverse("panel_framework_test:scope_create_unconfigured")
        )

        assert response.status_code == 403

    @pytest.mark.usefixtures("creation_allowed")
    def test_other_methods_are_a_405(self) -> None:
        user, _ = _user_with("Acme")

        response = _create_client(user).put(reverse(self.URL))

        assert response.status_code == 405

    @pytest.mark.usefixtures("creation_allowed")
    def test_an_invalid_post_is_a_422_with_the_form_re_rendered(self) -> None:
        user, _ = _user_with("Acme")

        response = _create_client(user).post(reverse(self.URL), {"name": "Acme"})

        assert response.status_code == 422
        document = lxml.html.fromstring(response.content.decode())
        assert document.cssselect("input[name='name'][aria-invalid='true']")
        assert Workspace.objects.count() == 1

    @pytest.mark.usefixtures("creation_allowed")
    def test_a_valid_post_from_a_user_with_a_scope_saves_and_navigates(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        user, _ = _user_with("Acme")
        monkeypatch.setattr(ScopeCreationGate, "creator", user)
        client = _create_client(user)

        response = client.post(reverse(self.URL), {"name": "Beta Co"})

        assert response.status_code == 204
        assert json.loads(response["HX-Location"]) == {
            "path": reverse(
                SCOPED_URL_NAME,
                kwargs={"workspace_slug": "beta-co", "path_string": "stubs"},
            ),
            "target": "#main-content",
            "swap": "outerHTML",
        }
        assert "closeModal" in json.loads(response["HX-Trigger"])
        assert client.session[workspace_scope().session_key] == "beta-co"

    @pytest.mark.usefixtures("creation_allowed")
    def test_a_valid_post_from_a_user_with_no_scope_redirects_the_whole_page(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        user = cast(AbstractBaseUser, make_staff_user())
        monkeypatch.setattr(ScopeCreationGate, "creator", user)

        response = _create_client(user).post(reverse(self.URL), {"name": "First"})

        assert response.status_code == 204
        assert response["HX-Redirect"] == reverse(
            SCOPED_URL_NAME, kwargs={"workspace_slug": "first", "path_string": "stubs"}
        )
        assert "HX-Location" not in response

    @pytest.mark.usefixtures("creation_allowed")
    def test_a_save_that_loses_a_race_is_a_422_with_a_form_error(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        user, _ = _user_with("Acme")

        def clashing_save(form: forms.ModelForm, commit: bool = True) -> Workspace:
            raise IntegrityError("duplicate key value violates unique constraint")

        form_class = cast(type[forms.ModelForm], workspace_scope().create_form_class)
        monkeypatch.setattr(form_class, "save", clashing_save)

        response = _create_client(user).post(reverse(self.URL), {"name": "Beta Co"})

        assert response.status_code == 422
        document = lxml.html.fromstring(response.content.decode())
        (summary,) = document.cssselect("[data-error-summary]")
        assert summary.text_content().strip()
        assert not Workspace.objects.filter(name="Beta Co").exists()

    @pytest.mark.usefixtures("creation_allowed")
    def test_a_form_whose_scope_is_unreachable_is_improperly_configured_and_rolls_back(
        self,
    ) -> None:
        user, _ = _user_with("Acme")
        client = _create_client(user)
        client.raise_request_exception = True

        with pytest.raises(ImproperlyConfigured):
            client.post(
                reverse("panel_framework_test:scope_create_unreachable"),
                {"name": "Ghost"},
            )

        assert not Workspace.objects.filter(name="Ghost").exists()


class TestScopeCreateFormKwargs:
    URL = "panel_framework_test:scope_create_creator"

    @pytest.fixture(autouse=True)
    def _reset_calls(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(CreateFormCalls, "creators", [])

    @pytest.mark.usefixtures("creation_allowed")
    def test_a_get_builds_the_form_with_the_kwargs(self) -> None:
        user, _ = _user_with("Acme")

        _create_client(user).get(reverse(self.URL))

        assert CreateFormCalls.creators == [user]

    @pytest.mark.usefixtures("creation_allowed")
    def test_a_post_builds_the_form_with_the_kwargs(self) -> None:
        user, _ = _user_with("Acme")

        _create_client(user).post(reverse(self.URL), {"name": "Beta Co"})

        assert CreateFormCalls.creators == [user]

    @pytest.mark.usefixtures("creation_allowed")
    def test_a_form_that_grants_its_creator_access_saves(self) -> None:
        user, _ = _user_with("Acme")

        response = _create_client(user).post(reverse(self.URL), {"name": "Beta Co"})

        assert response.status_code == 204
        assert Workspace.objects.filter(
            name="Beta Co", workspacemember__user=user
        ).exists()


class TestScopeConfigCreateRules:
    @staticmethod
    def _config(
        may_create: Callable[[AbstractBaseUser], bool] | None = None,
        create_form_class: type[forms.ModelForm] | None = None,
        create_url_name: str | None = None,
    ) -> ScopeConfig:
        return ScopeConfig(
            model=Workspace,
            accessible_to=lambda user: Workspace.objects.none(),
            request_attr="workspace",
            url_kwarg="workspace_slug",
            session_key="k",
            may_create=may_create,
            create_form_class=create_form_class,
            create_url_name=create_url_name,
        )

    def test_can_create_is_false_without_may_create(self) -> None:
        user = cast(AbstractBaseUser, make_staff_user())

        assert self._config().can_create(user) is False

    def test_can_create_asks_may_create(self) -> None:
        user = cast(AbstractBaseUser, make_staff_user())
        form = forms.modelform_factory(Workspace, fields=["name"])

        config = self._config(lambda u: True, form, "x:create")

        assert config.can_create(user) is True

    @pytest.mark.parametrize(
        ("may_create", "form_kind", "url_name"),
        [
            (lambda u: True, None, None),
            (None, "workspace", "x:create"),
            (lambda u: True, "workspace", None),
            (lambda u: True, "other_model", "x:create"),
            (lambda u: True, "not_a_model_form", "x:create"),
        ],
        ids=[
            "only may_create",
            "no may_create",
            "no url name",
            "form of another model",
            "form that is not a ModelForm",
        ],
    )
    def test_a_partial_or_mismatched_create_config_is_improperly_configured(
        self,
        may_create: Callable[[AbstractBaseUser], bool] | None,
        form_kind: str | None,
        url_name: str | None,
    ) -> None:
        forms_by_kind: dict[str, type[forms.ModelForm]] = {
            "workspace": forms.modelform_factory(Workspace, fields=["name"]),
            "other_model": forms.modelform_factory(StubModel, fields=["name"]),
            "not_a_model_form": cast(type[forms.ModelForm], forms.Form),
        }
        form = forms_by_kind[form_kind] if form_kind else None

        with pytest.raises(ImproperlyConfigured):
            self._config(may_create, form, url_name)


class TestScopeConfigCreateFormKwargs:
    def test_kwargs_without_a_form_class_are_improperly_configured(self) -> None:
        with pytest.raises(ImproperlyConfigured):
            ScopeConfig(
                model=Workspace,
                accessible_to=lambda user: Workspace.objects.none(),
                request_attr="workspace",
                url_kwarg="workspace_slug",
                session_key="k",
                create_form_kwargs=lambda request: {},
            )


def _fetch_unscoped(
    user: AbstractBaseUser,
    url_name: str,
    path: str,
    *,
    remembered: str | None = None,
    method: str = "get",
    **extra: str,
) -> HttpResponse:
    client = _create_client(user)
    if remembered is not None:
        session = client.session
        session[workspace_scope().session_key] = remembered
        session.save()
    return getattr(client, method)(
        reverse(url_name, kwargs={"path_string": path}), **extra
    )


def _scoped_target(slug: str, path: str) -> str:
    return reverse(
        SCOPED_URL_NAME, kwargs={"workspace_slug": slug, "path_string": path}
    )


class TestScopeRedirect:
    URL = "panel_framework_test:scope_redirect"

    def test_keeps_the_path(self) -> None:
        user, _ = _user_with("Acme")

        response = _fetch_unscoped(user, self.URL, "stubs/3")

        assert response.status_code == 302
        assert response["Location"] == _scoped_target("acme", "stubs/3")

    def test_keeps_the_query_string(self) -> None:
        user, _ = _user_with("Acme")

        response = _fetch_unscoped(user, self.URL, "stubs/3", QUERY_STRING="q=x&a=1")

        assert response["Location"] == _scoped_target("acme", "stubs/3") + "?q=x&a=1"

    def test_the_remembered_scope_wins(self) -> None:
        user, _ = _user_with("Acme", "Zeta")

        response = _fetch_unscoped(user, self.URL, "stubs", remembered="zeta")

        assert response["Location"] == _scoped_target("zeta", "stubs")

    def test_the_first_accessible_scope_is_used_when_nothing_is_remembered(
        self,
    ) -> None:
        user, _ = _user_with("Zeta", "Acme")

        response = _fetch_unscoped(user, self.URL, "stubs")

        assert response["Location"] == _scoped_target("acme", "stubs")

    def test_a_remembered_slug_the_user_cannot_reach_is_ignored(self) -> None:
        user, _ = _user_with("Acme")
        make_workspace("Other")

        response = _fetch_unscoped(user, self.URL, "stubs", remembered="other")

        assert response["Location"] == _scoped_target("acme", "stubs")

    def test_answers_head(self) -> None:
        user, _ = _user_with("Acme")

        response = _fetch_unscoped(user, self.URL, "stubs", method="head")

        assert response.status_code == 302

    @pytest.mark.parametrize("method", ["post", "put", "delete"])
    def test_other_methods_are_a_404(self, method: str) -> None:
        user, _ = _user_with("Acme")

        response = _fetch_unscoped(user, self.URL, "stubs", method=method)

        assert response.status_code == 404

    def test_does_not_check_that_the_path_exists(self) -> None:
        user, _ = _user_with("Acme")

        response = _fetch_unscoped(user, self.URL, "nonsense")

        assert response["Location"] == _scoped_target("acme", "nonsense")

    @pytest.mark.usefixtures("creation_allowed")
    def test_a_user_with_no_scope_who_may_create_gets_the_landing(self) -> None:
        user = make_staff_user()

        response = _fetch_unscoped(user, self.URL, "stubs")

        assert response.status_code == 200
        document = lxml.html.fromstring(response.content.decode())
        assert document.cssselect("#main-content [data-testid='scope-empty']")

    def test_is_a_404_for_a_user_with_no_scope_who_may_not_create(self) -> None:
        user = make_staff_user()

        response = _fetch_unscoped(
            user, "panel_framework_test:scope_redirect_without_create", "stubs"
        )

        assert response.status_code == 404

    def test_redirects_a_user_with_no_scope_to_the_no_scope_url(self) -> None:
        user = make_staff_user()

        response = _fetch_unscoped(
            user, "panel_framework_test:scope_redirect_elsewhere", "stubs"
        )

        assert response["Location"] == reverse("panel_framework_test:no_workspace")

    def test_sends_an_htmx_request_with_no_scope_to_the_no_scope_url_by_header(
        self,
    ) -> None:
        user = make_staff_user()

        response = _fetch_unscoped(
            user,
            "panel_framework_test:scope_redirect_elsewhere",
            "stubs",
            HTTP_HX_REQUEST="true",
        )

        assert response.status_code == 204
        assert response["HX-Redirect"] == reverse("panel_framework_test:no_workspace")


class TestScopeRootNoScopeUrl:
    URL = "panel_framework_test:root_elsewhere"

    def test_redirects_to_the_no_scope_url(self) -> None:
        user = make_staff_user()

        response = _create_client(user).get(reverse(self.URL))

        assert response.status_code == 302
        assert response["Location"] == reverse("panel_framework_test:no_workspace")

    def test_answers_an_htmx_request_with_hx_redirect(self) -> None:
        user = make_staff_user()

        response = _create_client(user).get(reverse(self.URL), HTTP_HX_REQUEST="true")

        assert response.status_code == 204
        assert response["HX-Redirect"] == reverse("panel_framework_test:no_workspace")

    def test_still_redirects_into_a_scope_the_user_reaches(self) -> None:
        user, _ = _user_with("Acme")

        response = _create_client(user).get(reverse(self.URL))

        assert response["Location"] == _scoped_target("acme", "stubs")


@pytest.fixture
def activation_log() -> list[str]:
    ActivationLog.entered.clear()
    return ActivationLog.entered


class TestScopeActivation:
    def test_is_entered_for_a_scoped_request(self, activation_log: list[str]) -> None:
        user, _ = _user_with("Acme")

        response = _create_client(user).get(
            reverse(
                "panel_framework_test:scoped_activating",
                kwargs={"workspace_slug": "acme", "path_string": "stubs/"},
            )
        )

        assert response.status_code == 200
        assert activation_log == ["acme"]

    def test_is_not_entered_for_the_root(self, activation_log: list[str]) -> None:
        user, _ = _user_with("Acme")
        request = RequestFactory().get("/")
        request.user = user
        request.session = SessionStore()

        scope_root_view(
            request,
            config=scoped_stub_config(),
            scope_config=workspace_scope_activating(),
            url_name=SCOPED_URL_NAME,
        )

        assert activation_log == []

    def test_is_not_entered_for_the_redirect(self, activation_log: list[str]) -> None:
        user, _ = _user_with("Acme")
        request = RequestFactory().get("/")
        request.user = user
        request.session = SessionStore()
        request.resolver_match = resolve(
            reverse(
                "panel_framework_test:scope_redirect", kwargs={"path_string": "stubs"}
            )
        )

        scope_redirect_view(
            request,
            config=scoped_stub_config(),
            scope_config=workspace_scope_activating(),
            url_name=SCOPED_URL_NAME,
        )

        assert activation_log == []

    @pytest.mark.usefixtures("creation_allowed")
    def test_is_not_entered_for_the_create_dialog(
        self, activation_log: list[str]
    ) -> None:
        user, _ = _user_with("Acme")
        request = RequestFactory().get("/")
        request.user = user
        request.session = SessionStore()

        scope_create_view(
            request,
            config=scoped_stub_config(),
            scope_config=dataclasses.replace(
                workspace_scope_activating(),
                create_url_name="panel_framework_test:scope_create",
            ),
            url_name=SCOPED_URL_NAME,
        )

        assert activation_log == []


class TestRefuse:
    """A host's `refuse` can turn the framework's 404 into a reason."""

    def _config_refusing(self, calls: list[str | None]) -> ScopeConfig:
        def refuse(request: HttpRequest, slug: str | None) -> None:
            calls.append(slug)
            raise PermissionDenied

        return dataclasses.replace(workspace_scope_without_create(), refuse=refuse)

    def _root_request(self, user: AbstractBaseUser) -> HttpRequest:
        request = RequestFactory().get(reverse("panel_framework_test:scoped_root"))
        request.user = user
        request.session = SessionStore()
        return request

    def test_resolve_scope_raises_permission_denied_with_the_slug(self) -> None:
        user = make_staff_user()
        calls: list[str | None] = []
        request = _scoped_request(user, "other")

        with pytest.raises(PermissionDenied):
            resolve_scope(
                request,
                self._config_refusing(calls),
                "other",
                url_name=SCOPED_URL_NAME,
            )

        assert calls == ["other"]

    def test_resolve_scope_without_refuse_is_a_404(self) -> None:
        user = make_staff_user()
        request = _scoped_request(user, "other")

        with pytest.raises(Http404):
            resolve_scope(
                request,
                workspace_scope_without_create(),
                "other",
                url_name=SCOPED_URL_NAME,
            )

    def test_resolve_scope_that_returns_lets_the_404_stand(self) -> None:
        user = make_staff_user()
        calls: list[str | None] = []
        config = dataclasses.replace(
            workspace_scope_without_create(),
            refuse=lambda request, slug: calls.append(slug),
        )

        with pytest.raises(Http404):
            resolve_scope(
                _scoped_request(user, "other"),
                config,
                "other",
                url_name=SCOPED_URL_NAME,
            )

        assert calls == ["other"]

    def test_resolve_scope_for_a_reachable_scope_never_calls_it(self) -> None:
        user, _ = _user_with("Acme")
        calls: list[str | None] = []

        resolve_scope(
            _scoped_request(user, "acme"),
            dataclasses.replace(
                workspace_scope_without_create(),
                refuse=lambda request, slug: calls.append(slug),
            ),
            "acme",
            url_name=SCOPED_URL_NAME,
        )

        assert calls == []

    def test_scope_root_calls_it_with_none_for_a_user_who_reaches_nothing(
        self,
    ) -> None:
        calls: list[str | None] = []

        with pytest.raises(PermissionDenied):
            scope_root_view(
                self._root_request(make_staff_user()),
                config=scoped_stub_config(),
                scope_config=self._config_refusing(calls),
                url_name=SCOPED_URL_NAME,
            )

        assert calls == [None]

    def test_scope_root_for_a_user_who_reaches_a_scope_never_calls_it(self) -> None:
        user, _ = _user_with("Acme")
        calls: list[str | None] = []

        response = scope_root_view(
            self._root_request(user),
            config=scoped_stub_config(),
            scope_config=dataclasses.replace(
                workspace_scope_without_create(),
                refuse=lambda request, slug: calls.append(slug),
            ),
            url_name=SCOPED_URL_NAME,
        )

        assert response.status_code == 302
        assert calls == []

    def test_scope_root_without_refuse_is_a_404(self) -> None:
        with pytest.raises(Http404):
            scope_root_view(
                self._root_request(make_staff_user()),
                config=scoped_stub_config(),
                scope_config=workspace_scope_without_create(),
                url_name=SCOPED_URL_NAME,
            )
