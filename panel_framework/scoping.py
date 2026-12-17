"""Scoped interfaces: one interface whose URL names the scope it works inside.

A host describes its scope with a `ScopeConfig` and hands it to
`panel_framework_view`. The view resolves the slug in the URL against what the
requesting user may reach, remembers the scope in the session and names it in
the sidebar. This module imports nothing from `panel_framework.views`, so the
views can import it.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from functools import cached_property
from typing import cast, overload

from django.contrib.auth.base_user import AbstractBaseUser
from django.core.exceptions import FieldDoesNotExist, ImproperlyConfigured
from django.db.models import Model, QuerySet
from django.forms import ModelForm
from django.http import Http404, HttpRequest
from django.urls import reverse
from django.utils.text import capfirst

from panel_framework.initials import name_initials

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

    A host that lets some users create a scope sets `may_create`,
    `create_form_class` and `create_url_name` together: who may, the
    `ModelForm` of `model` that makes one, and the URL name the host mounted
    `scope_create_view` under. The framework never grants access to a scope it
    creates; the form's `save` must leave the new scope in `accessible_to` for
    the user who made it.

    `image_url_of` returns the URL of an image the switcher draws for a scope.
    `initials_of` returns the letters it draws when there is no image, drawn as
    given. Unset, the letters are the first letters of the label's first and
    last words.

    `no_scope_url_name` names a URL for a user who reaches no scope and may not
    create one. `activate` returns a context manager that
    `panel_framework_view` holds open around everything it does once the scope
    is resolved. The root, create and redirect views do not call it.

    A host that can say why a user is refused sets `refuse`. It is called with
    the request and the slug just before the framework answers 404 for a scope
    the user cannot reach, and with `None` where the user reaches no scope at
    all and may not create one. It may raise `PermissionDenied` to give a
    reason; returning lets the 404 stand. The framework knows nothing of why a
    host refuses.
    """

    model: type[Model]
    accessible_to: Callable[[AbstractBaseUser], QuerySet]
    request_attr: str
    url_kwarg: str
    session_key: str
    slug_field: str = "slug"
    label_field: str = "name"
    noun: str | None = None
    may_create: Callable[[AbstractBaseUser], bool] | None = None
    create_form_class: type[ModelForm] | None = None
    create_url_name: str | None = None
    # Extra keyword arguments for create_form_class, built from the request. A
    # form whose save must grant its creator access needs to know who that is.
    create_form_kwargs: Callable[[HttpRequest], dict[str, object]] | None = None
    image_url_of: Callable[[Model], str | None] | None = None
    initials_of: Callable[[Model], str | None] | None = None
    # Where a user who reaches no scope and may not create one is sent, in place
    # of a 404. The page must sit outside the interface's shell.
    no_scope_url_name: str | None = None
    # Wraps the rest of a scoped request once the scope is resolved, for
    # example to activate the scope's timezone.
    activate: Callable[[Model], AbstractContextManager[None]] | None = None
    refuse: Callable[[HttpRequest, str | None], None] | None = None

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
        create_settings = (
            self.may_create,
            self.create_form_class,
            self.create_url_name,
        )
        if any(value is not None for value in create_settings) and not all(
            value is not None for value in create_settings
        ):
            raise ImproperlyConfigured(
                "ScopeConfig needs may_create, create_form_class and "
                "create_url_name all set, or none of them."
            )
        if self.create_form_kwargs is not None and self.create_form_class is None:
            raise ImproperlyConfigured(
                "ScopeConfig.create_form_kwargs needs create_form_class."
            )
        form_class = self.create_form_class
        if form_class is not None and not (
            isinstance(form_class, type)
            and issubclass(form_class, ModelForm)
            and form_class._meta.model is self.model
        ):
            raise ImproperlyConfigured(
                f"ScopeConfig.create_form_class must be a ModelForm of "
                f"{self.model.__name__}."
            )

    @property
    def resolved_noun(self) -> str:
        """What the interface calls a scope: `noun`, else the model's verbose name."""
        return str(self.noun) if self.noun else str(self.model._meta.verbose_name)

    def can_create(self, user: AbstractBaseUser) -> bool:
        """Whether `user` may create a scope: false when the host set no `may_create`."""
        return self.may_create is not None and self.may_create(user)

    def refuse_access(self, request: HttpRequest, slug: str | None) -> None:
        """Give the host's `refuse` the chance to turn a 404 into a reason."""
        if self.refuse is not None:
            self.refuse(request, slug)

    def slug_of(self, scope: Model) -> str:
        return str(getattr(scope, self.slug_field))

    def label_of(self, scope: Model) -> str:
        return str(getattr(scope, self.label_field))

    def image_url_of_scope(self, scope: Model) -> str | None:
        """The image the switcher draws for `scope` in place of its initials,
        or None when the host set no `image_url_of` or it has none for `scope`."""
        return self.image_url_of(scope) if self.image_url_of else None

    def initials_of_scope(self, scope: Model) -> str | None:
        """The letters the switcher draws for `scope` when it has no image:
        the host's `initials_of`, else the first letters of its label's first
        and last words. None when there is nothing to draw."""
        letters = (
            self.initials_of(scope)
            if self.initials_of
            else name_initials(self.label_of(scope))
        )
        return letters or None


class ScopeDenied(Http404):
    """The object exists but belongs to another scope."""


@dataclass(frozen=True)
class ScopeOption:
    """One scope the switcher offers."""

    label: str
    url: str
    is_current: bool
    image_url: str | None = None
    initials: str | None = None


@dataclass(frozen=True)
class ScopeSwitcher:
    """What `scope_switcher.html` draws.

    `options` lists every accessible scope in `accessible_to`'s order.
    `create_url` is set when the user may create a scope. The template shows a
    menu when there are two or more options or a `create_url`.
    """

    heading: str
    noun: str
    label: str
    options: list[ScopeOption]
    create_url: str | None = None
    image_url: str | None = None
    initials: str | None = None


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
    accessible: Sequence[Model],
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


class _AccessibleScopes(Sequence[Model]):
    """The scopes a user may reach, fetched the first time they are read.

    Only the switcher reads them, so a page that draws none, such as a file
    download, never runs the query.
    """

    def __init__(self, scope_config: ScopeConfig, user: AbstractBaseUser) -> None:
        self._scope_config = scope_config
        self._user = user

    @cached_property
    def _scopes(self) -> list[Model]:
        return list(self._scope_config.accessible_to(self._user))

    @overload
    def __getitem__(self, index: int) -> Model: ...

    @overload
    def __getitem__(self, index: slice) -> Sequence[Model]: ...

    def __getitem__(self, index: int | slice) -> Model | Sequence[Model]:
        return self._scopes[index]

    def __len__(self) -> int:
        return len(self._scopes)


def resolve_scope(
    request: HttpRequest, scope_config: ScopeConfig, slug: str, *, url_name: str
) -> Model:
    """Authorise the scope named by `slug` for `request.user` and attach it.

    Raises Http404 for a slug that matches no scope the user can reach, unless
    the host's `refuse` raises PermissionDenied for it first.
    """
    # Looked up inside what accessible_to returns, so an unknown slug and one
    # the user cannot reach give the same 404 and no slug can be probed, unless
    # the host's `refuse` chooses to say more.
    scope: Model | None = (
        scope_config.accessible_to(request.user)
        .filter(**{scope_config.slug_field: slug})
        .first()
    )
    if scope is None:
        scope_config.refuse_access(request, slug)
        raise Http404
    accessible = _AccessibleScopes(scope_config, request.user)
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
    current_scope = getattr(request, scope_config.request_attr)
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
            image_url=scope_config.image_url_of_scope(scope),
            initials=scope_config.initials_of_scope(scope),
        )
        for scope in request.panel_accessible_scopes
    ]
    return ScopeSwitcher(
        heading=capfirst(scope_config.resolved_noun),
        noun=scope_config.resolved_noun,
        label=str(getattr(request, "panel_scope_name", "")),
        options=options,
        image_url=scope_config.image_url_of_scope(current_scope),
        initials=scope_config.initials_of_scope(current_scope),
        create_url=(
            reverse(scope_config.create_url_name)
            if scope_config.create_url_name and scope_config.can_create(request.user)
            else None
        ),
    )
