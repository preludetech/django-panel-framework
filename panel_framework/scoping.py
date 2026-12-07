"""Scoped interfaces: one interface whose URL names the scope it works inside.

A host describes its scope with a `ScopeConfig` and hands it to
`panel_framework_view`. The view resolves the slug in the URL against what the
requesting user may reach, remembers the scope in the session and names it in
the sidebar. This module imports nothing from `panel_framework.views`, so the
views can import it.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import cast

from django.contrib.auth.base_user import AbstractBaseUser
from django.core.exceptions import FieldDoesNotExist, ImproperlyConfigured
from django.db.models import Model, QuerySet
from django.http import Http404, HttpRequest
from django.urls import reverse
from django.utils.text import capfirst

__all__ = [
    "ScopeConfig",
    "ScopeDenied",
    "resolve_scope",
]

SWITCHER_TEMPLATE = "panel_framework/partials/scope_switcher.html"


@dataclass(frozen=True)
class ScopeConfig:
    """How an interface finds, authorises and remembers its scope.

    `accessible_to` returns the scopes a user may reach, in the order the
    switcher lists them. `request_attr` is the request attribute the resolved
    scope is set on, `url_kwarg` the URL keyword that carries its slug and
    `session_key` where the last scope visited is remembered.
    """

    model: type[Model]
    accessible_to: Callable[[AbstractBaseUser], QuerySet]
    request_attr: str
    url_kwarg: str
    session_key: str
    slug_field: str = "slug"
    label_field: str = "name"
    noun: str | None = None

    def __post_init__(self) -> None:
        # A system check cannot find a dataclass handed to a view, so a bad
        # config fails here, when the host module is imported.
        for field_name in (self.slug_field, self.label_field):
            try:
                self.model._meta.get_field(field_name)
            except FieldDoesNotExist:
                raise ImproperlyConfigured(
                    f"ScopeConfig names the field '{field_name}', which "
                    f"{self.model.__name__} does not have."
                ) from None

    @property
    def resolved_noun(self) -> str:
        """What the interface calls a scope: `noun`, else the model's verbose name."""
        return str(self.noun) if self.noun else str(self.model._meta.verbose_name)

    def slug_of(self, scope: Model) -> str:
        return str(getattr(scope, self.slug_field))

    def label_of(self, scope: Model) -> str:
        return str(getattr(scope, self.label_field))


class ScopeDenied(Http404):
    """The object exists but belongs to another scope."""


@dataclass(frozen=True)
class ScopeOption:
    """One scope the switcher offers."""

    label: str
    url: str
    is_current: bool


@dataclass(frozen=True)
class ScopeSwitcher:
    """What `scope_switcher.html` draws.

    `options` lists every accessible scope in `accessible_to`'s order; the
    template shows a menu only when there are two or more.
    """

    heading: str
    label: str
    options: list[ScopeOption]


def scope_url(
    scope_config: ScopeConfig, url_name: str, slug: str, path_string: str
) -> str:
    return reverse(
        url_name, kwargs={scope_config.url_kwarg: slug, "path_string": path_string}
    )


def remember_scope(request: HttpRequest, scope_config: ScopeConfig, slug: str) -> None:
    # Guarded, because an unconditional assignment marks the session dirty on
    # every page load.
    if request.session.get(scope_config.session_key) != slug:
        request.session[scope_config.session_key] = slug


def attach_scope(
    request: HttpRequest,
    scope_config: ScopeConfig,
    scope: Model,
    accessible: list[Model],
    *,
    url_name: str,
) -> None:
    """Put an already-authorised scope on the request."""
    attributes: dict[str, object] = {
        scope_config.request_attr: scope,
        "panel_scope_name": scope_config.label_of(scope),
        "panel_url_kwargs": {scope_config.url_kwarg: scope_config.slug_of(scope)},
        "panel_accessible_scopes": accessible,
        "panel_scope_config": scope_config,
        "panel_url_name": url_name,
        # Appended, because a host may already ride its own template on the
        # bundle.
        "panel_extra_oob": [
            *getattr(request, "panel_extra_oob", []),
            SWITCHER_TEMPLATE,
        ],
    }
    for name, value in attributes.items():
        setattr(request, name, value)


def resolve_scope(
    request: HttpRequest, scope_config: ScopeConfig, slug: str, *, url_name: str
) -> Model:
    """Authorise the scope named by `slug` for `request.user` and attach it.

    Raises Http404 for a slug that matches no scope the user can reach.
    """
    accessible = list(scope_config.accessible_to(request.user))
    # Matched inside the accessible list, so an unknown slug and one the user
    # cannot reach give the same 404 and no slug can be probed.
    scope = next((s for s in accessible if scope_config.slug_of(s) == slug), None)
    if scope is None:
        raise Http404
    attach_scope(request, scope_config, scope, accessible, url_name=url_name)
    return scope


def scope_switcher(request: HttpRequest) -> ScopeSwitcher:
    """The heading, current label and options the switcher draws.

    Each option's URL is built from `request.path_string`, never
    `request.path`: a host may render a different path than the one requested,
    and a standalone page sets its own.
    """
    scope_config = cast(ScopeConfig, getattr(request, "panel_scope_config", None))
    current_slug = request.panel_url_kwargs[scope_config.url_kwarg]
    options = [
        ScopeOption(
            label=scope_config.label_of(scope),
            url=scope_url(
                scope_config,
                request.panel_url_name,
                scope_config.slug_of(scope),
                request.path_string,
            ),
            is_current=scope_config.slug_of(scope) == current_slug,
        )
        for scope in request.panel_accessible_scopes
    ]
    return ScopeSwitcher(
        heading=capfirst(scope_config.resolved_noun),
        label=str(getattr(request, "panel_scope_name", "")),
        options=options,
    )
