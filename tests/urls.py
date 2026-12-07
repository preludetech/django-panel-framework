"""Test-only URL configuration for panel_framework tests."""

from __future__ import annotations

import dataclasses
import functools

from django.apps import apps
from django.contrib.auth.base_user import AbstractBaseUser
from django.db.models import QuerySet
from django.http import HttpRequest, HttpResponse, StreamingHttpResponse
from django.urls import path, re_path

from panel_framework.reference import component_reference
from panel_framework.scoping import ScopeConfig
from panel_framework.views import (
    panel_framework_view,
    scope_create_view,
    scope_root_view,
)
from tests.stub_panels import (
    STUB_CONFIG,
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
        "workspaces/create-unreachable/",
        _scope_create_unreachable_view,
        name="scope_create_unreachable",
    ),
    re_path(r"^framework/(?P<path_string>.*)$", _framework_view, name="framework"),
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
