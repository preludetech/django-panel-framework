"""Test-only URL configuration for panel_framework tests."""

from __future__ import annotations

import dataclasses
import functools
from collections.abc import Iterator
from contextlib import contextmanager
from typing import ClassVar

from django.apps import apps
from django.contrib.auth.base_user import AbstractBaseUser
from django.db.models import Model, QuerySet
from django.http import HttpRequest, HttpResponse, StreamingHttpResponse
from django.shortcuts import redirect
from django.urls import path, re_path

from panel_framework.reference import component_reference
from panel_framework.scoping import ScopeConfig
from panel_framework.views import (
    NavGroup,
    panel_framework_view,
    scope_create_view,
    scope_redirect_view,
    scope_root_view,
)
from tests.stub_panels import (
    COUNTED_CONFIG,
    CREATING_CONFIG,
    REORDER_CONFIG,
    ROW_ACTIONS_CONFIG,
    STREAM_CONFIG,
    STUB_CONFIG,
    TABBED_CONFIG,
    TOAST_CONFIG,
    UNDO_CONFIG,
    StubBaseConfig,
    StubPollConfig,
    creator_workspace_create_form,
    may_create_workspace,
    scoped_stub_config,
    unreachable_workspace_create_form,
    workspace_create_form,
)

app_name = "panel_framework_test"


def _stub_view(request: HttpRequest, path_string: str = "") -> HttpResponse:
    return HttpResponse("ok")


def _framework_view(
    request: HttpRequest, path_string: str = ""
) -> HttpResponse | StreamingHttpResponse:
    return panel_framework_view(
        config=STUB_CONFIG,
        request=request,
        path_string=path_string,
        url_name="panel_framework_test:framework",
    )


def _tabbed_view(
    request: HttpRequest, path_string: str = ""
) -> HttpResponse | StreamingHttpResponse:
    return panel_framework_view(
        config=TABBED_CONFIG,
        request=request,
        path_string=path_string,
        url_name="panel_framework_test:tabbed",
    )


def _reorder_view(
    request: HttpRequest, path_string: str = ""
) -> HttpResponse | StreamingHttpResponse:
    return panel_framework_view(
        config=REORDER_CONFIG,
        request=request,
        path_string=path_string,
        url_name="panel_framework_test:reorder",
    )


def _creating_view(
    request: HttpRequest, path_string: str = ""
) -> HttpResponse | StreamingHttpResponse:
    return panel_framework_view(
        config=CREATING_CONFIG,
        request=request,
        path_string=path_string,
        url_name="panel_framework_test:creating",
    )


def _row_actions_view(
    request: HttpRequest, path_string: str = ""
) -> HttpResponse | StreamingHttpResponse:
    return panel_framework_view(
        config=ROW_ACTIONS_CONFIG,
        request=request,
        path_string=path_string,
        url_name="panel_framework_test:row-actions",
    )


# A second section that does not poll, for a flow that leaves the polled one.
_POLL_AND_UNPOLLED_CONFIG = [NavGroup("Poll", [StubPollConfig, StubBaseConfig])]


def _poll_view(
    request: HttpRequest, path_string: str = ""
) -> HttpResponse | StreamingHttpResponse:
    """The polled stub panel behind a login: a signed-out request is sent to
    the login URL, as a host's login-required middleware does: an htmx
    request gets a 401 that carries an HX-Redirect header."""
    if not request.user.is_authenticated:
        if request.headers.get("HX-Request"):
            response = HttpResponse(status=401)
            response["HX-Redirect"] = "/test-panel/login/"
            return response
        return redirect("/test-panel/login/")
    return panel_framework_view(
        config=_POLL_AND_UNPOLLED_CONFIG,
        request=request,
        path_string=path_string,
        url_name="panel_framework_test:poll",
    )


def _stream_view(
    request: HttpRequest, path_string: str = ""
) -> HttpResponse | StreamingHttpResponse:
    """The stub entry stream behind a login."""
    if not request.user.is_authenticated:
        return redirect("/test-panel/login/")
    return panel_framework_view(
        config=STREAM_CONFIG,
        request=request,
        path_string=path_string,
        url_name="panel_framework_test:stream",
    )


def _toast_view(
    request: HttpRequest, path_string: str = ""
) -> HttpResponse | StreamingHttpResponse:
    """The panel whose actions queue messages."""
    return panel_framework_view(
        config=TOAST_CONFIG,
        request=request,
        path_string=path_string,
        url_name="panel_framework_test:toast",
    )


def _undo_view(
    request: HttpRequest, path_string: str = ""
) -> HttpResponse | StreamingHttpResponse:
    """The lists whose actions offer Undo."""
    return panel_framework_view(
        config=UNDO_CONFIG,
        request=request,
        path_string=path_string,
        url_name="panel_framework_test:undo",
    )


def _counted_view(
    request: HttpRequest, path_string: str = ""
) -> HttpResponse | StreamingHttpResponse:
    """A page whose sidebar polls a menu count behind a login."""
    if not request.user.is_authenticated:
        return redirect("/test-panel/login/")
    return panel_framework_view(
        config=COUNTED_CONFIG,
        request=request,
        path_string=path_string,
        url_name="panel_framework_test:counted",
    )


def _count_view(request: HttpRequest) -> HttpResponse:
    """The menu count fragment. A signed-out htmx request gets a 401 that
    carries an HX-Redirect header, as a host's login-required middleware
    answers."""
    if not request.user.is_authenticated:
        response = HttpResponse(status=401)
        response["HX-Redirect"] = "/test-panel/login/"
        return response
    return HttpResponse("3")


def _workspaces_for(user: AbstractBaseUser) -> QuerySet:
    return (
        apps.get_model("panel_framework", "Workspace")
        .objects.filter(workspacemember__user=user)
        .order_by("name")
    )


@functools.cache
def workspace_scope() -> ScopeConfig:
    """The scope the scoped test interface runs on. Built on first use because
    the stub model is fetched at call time, not at import."""
    return ScopeConfig(
        model=apps.get_model("panel_framework", "Workspace"),
        accessible_to=_workspaces_for,
        request_attr="workspace",
        url_kwarg="workspace_slug",
        session_key="test_last_workspace_slug",
        may_create=may_create_workspace,
        create_form_class=workspace_create_form(),
        create_url_name="panel_framework_test:scope_create",
    )


@functools.cache
def workspace_scope_without_create() -> ScopeConfig:
    """The same scope with no way to create one."""
    return dataclasses.replace(
        workspace_scope(),
        may_create=None,
        create_form_class=None,
        create_url_name=None,
    )


@functools.cache
def workspace_scope_with_unreachable_create() -> ScopeConfig:
    """A scope whose create form saves a workspace `accessible_to` never returns."""
    return dataclasses.replace(
        workspace_scope(),
        create_form_class=unreachable_workspace_create_form(),
        create_url_name="panel_framework_test:scope_create_unreachable",
    )


@functools.cache
def workspace_scope_with_creator_form() -> ScopeConfig:
    """A scope whose create form is built with the requesting user as its creator."""
    return dataclasses.replace(
        workspace_scope(),
        create_form_class=creator_workspace_create_form(),
        create_url_name="panel_framework_test:scope_create_creator",
        create_form_kwargs=lambda request: {"creator": request.user},
    )


class ActivationLog:
    """The slugs of the scopes `workspace_scope_activating` was entered for."""

    entered: ClassVar[list[str]] = []


@contextmanager
def _record_activation(scope: Model) -> Iterator[None]:
    ActivationLog.entered.append(workspace_scope().slug_of(scope))
    yield


@functools.cache
def workspace_scope_activating() -> ScopeConfig:
    """The scope with an activation hook that logs the scopes it is entered for."""
    return dataclasses.replace(workspace_scope(), activate=_record_activation)


@functools.cache
def workspace_scope_with_no_scope_url() -> ScopeConfig:
    """A scope nobody may create, naming a page for users who reach none."""
    return dataclasses.replace(
        workspace_scope_without_create(),
        no_scope_url_name="panel_framework_test:no_workspace",
    )


SCOPED_URL_NAME = "panel_framework_test:scoped_framework"


def _scoped_framework_view(
    request: HttpRequest, workspace_slug: str, path_string: str = ""
) -> HttpResponse | StreamingHttpResponse:
    return panel_framework_view(
        config=[*STUB_CONFIG, *scoped_stub_config()],
        request=request,
        path_string=path_string,
        url_name=SCOPED_URL_NAME,
        scope_config=workspace_scope(),
    )


def _scoped_root_view(request: HttpRequest) -> HttpResponse:
    return scope_root_view(
        request,
        config=[*STUB_CONFIG, *scoped_stub_config()],
        scope_config=workspace_scope(),
        url_name=SCOPED_URL_NAME,
    )


def _scoped_activating_view(
    request: HttpRequest, workspace_slug: str, path_string: str = ""
) -> HttpResponse | StreamingHttpResponse:
    return panel_framework_view(
        config=[*STUB_CONFIG, *scoped_stub_config()],
        request=request,
        path_string=path_string,
        url_name=SCOPED_URL_NAME,
        scope_config=workspace_scope_activating(),
    )


def _root_with_no_scope_url_view(request: HttpRequest) -> HttpResponse:
    return scope_root_view(
        request,
        config=[*STUB_CONFIG, *scoped_stub_config()],
        scope_config=workspace_scope_with_no_scope_url(),
        url_name=SCOPED_URL_NAME,
    )


def _scope_redirect_view(request: HttpRequest, path_string: str) -> HttpResponse:
    return scope_redirect_view(
        request,
        config=[*STUB_CONFIG, *scoped_stub_config()],
        scope_config=workspace_scope(),
        url_name=SCOPED_URL_NAME,
    )


def _scope_redirect_without_create_view(
    request: HttpRequest, path_string: str
) -> HttpResponse:
    return scope_redirect_view(
        request,
        config=[*STUB_CONFIG, *scoped_stub_config()],
        scope_config=workspace_scope_without_create(),
        url_name=SCOPED_URL_NAME,
    )


def _scope_redirect_with_no_scope_url_view(
    request: HttpRequest, path_string: str
) -> HttpResponse:
    return scope_redirect_view(
        request,
        config=[*STUB_CONFIG, *scoped_stub_config()],
        scope_config=workspace_scope_with_no_scope_url(),
        url_name=SCOPED_URL_NAME,
    )


def _scope_create_view(request: HttpRequest) -> HttpResponse:
    return scope_create_view(
        request,
        config=[*STUB_CONFIG, *scoped_stub_config()],
        scope_config=workspace_scope(),
        url_name=SCOPED_URL_NAME,
    )


def _scope_create_unconfigured_view(request: HttpRequest) -> HttpResponse:
    return scope_create_view(
        request,
        config=[*STUB_CONFIG, *scoped_stub_config()],
        scope_config=workspace_scope_without_create(),
        url_name=SCOPED_URL_NAME,
    )


def _scope_create_unreachable_view(request: HttpRequest) -> HttpResponse:
    return scope_create_view(
        request,
        config=[*STUB_CONFIG, *scoped_stub_config()],
        scope_config=workspace_scope_with_unreachable_create(),
        url_name=SCOPED_URL_NAME,
    )


def _scope_create_creator_view(request: HttpRequest) -> HttpResponse:
    return scope_create_view(
        request,
        config=[*STUB_CONFIG, *scoped_stub_config()],
        scope_config=workspace_scope_with_creator_form(),
        url_name=SCOPED_URL_NAME,
    )


urlpatterns = [
    path("workspaces/", _scoped_root_view, name="scoped_root"),
    # Ahead of the scoped catch-all, which would read "create" as a slug.
    path("workspaces/create/", _scope_create_view, name="scope_create"),
    path(
        "workspaces/create-unconfigured/",
        _scope_create_unconfigured_view,
        name="scope_create_unconfigured",
    ),
    path(
        "workspaces/create-creator/",
        _scope_create_creator_view,
        name="scope_create_creator",
    ),
    path(
        "workspaces/create-unreachable/",
        _scope_create_unreachable_view,
        name="scope_create_unreachable",
    ),
    path("workspaces-elsewhere/", _root_with_no_scope_url_view, name="root_elsewhere"),
    path("no-workspace/", _stub_view, name="no_workspace"),
    re_path(
        r"^unscoped/(?P<path_string>.*)$", _scope_redirect_view, name="scope_redirect"
    ),
    re_path(
        r"^unscoped-plain/(?P<path_string>.*)$",
        _scope_redirect_without_create_view,
        name="scope_redirect_without_create",
    ),
    re_path(
        r"^unscoped-elsewhere/(?P<path_string>.*)$",
        _scope_redirect_with_no_scope_url_view,
        name="scope_redirect_elsewhere",
    ),
    re_path(
        r"^activating/(?P<workspace_slug>[\w-]+)/(?P<path_string>.*)$",
        _scoped_activating_view,
        name="scoped_activating",
    ),
    re_path(r"^framework/(?P<path_string>.*)$", _framework_view, name="framework"),
    re_path(r"^tabbed/(?P<path_string>.*)$", _tabbed_view, name="tabbed"),
    re_path(r"^reorder/(?P<path_string>.*)$", _reorder_view, name="reorder"),
    re_path(r"^creating/(?P<path_string>.*)$", _creating_view, name="creating"),
    re_path(r"^poll/(?P<path_string>.*)$", _poll_view, name="poll"),
    re_path(
        r"^row-actions/(?P<path_string>.*)$", _row_actions_view, name="row-actions"
    ),
    re_path(r"^stream/(?P<path_string>.*)$", _stream_view, name="stream"),
    re_path(r"^toast/(?P<path_string>.*)$", _toast_view, name="toast"),
    re_path(r"^undo/(?P<path_string>.*)$", _undo_view, name="undo"),
    re_path(r"^counted/(?P<path_string>.*)$", _counted_view, name="counted"),
    path("counted-count/", _count_view, name="counted_count"),
    re_path(
        r"^workspaces/(?P<workspace_slug>[\w-]+)/(?P<path_string>.*)$",
        _scoped_framework_view,
        name="scoped_framework",
    ),
    # Exists only so tests can prove request.panel_url_kwargs reaches reverse()
    # calls: a second, generic kwarg alongside path_string. Not hit by any
    # dispatch in these tests, only reversed.
    re_path(
        r"^scoped/(?P<extra>[\w-]+)/(?P<path_string>.*)$",
        _stub_view,
        name="scoped_interface",
    ),
    # The same reference-page view config/urls.py includes under DEBUG,
    # exposed here unconditionally so it can be tested without a real dev
    # server. Placed ahead of the catch-all below, which would otherwise
    # swallow it.
    path("components/", component_reference, name="component_reference"),
    re_path(r"^(?P<path_string>.*)$", _stub_view, name="interface"),
]
