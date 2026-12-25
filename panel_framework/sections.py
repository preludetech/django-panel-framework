"""The base class of every sidebar destination: its menu entry and access checks."""

from __future__ import annotations

from django.db.models import Model
from django.http import Http404, HttpRequest


class SectionConfigBase:
    """What every sidebar destination shares: its menu entry and access checks."""

    url_name: str = ""
    menu_label: str = ""
    #: A semantic icon name shown beside the menu label.
    icon: str = ""

    #: Set to a short reason string on a config that deliberately does not
    #: authorise its detail views yet. Introspectable, so a test can assert
    #: every exemption is declared rather than accidental.
    check_access_exempt_reason: str | None = None
    #: Deprecated: use `get_subtitle` and a `HelpAction`.
    #: A template rendered inside the list's card, above the toolbar, for a
    #: notice about the list. The card is flush, so the template pads itself.
    #: None renders nothing there.
    intro_template_name: str | None = None

    #: Names of request attributes that must be resolved and non-None before
    #: a detail view is served. A host app that scopes its requests — to an
    #: organisation, a tenant, a workspace — names those attributes here, and
    #: authorise_instance can then dereference them without a None check of
    #: its own. Empty by default: the framework asks get_scope for a scope
    #: object rather than assuming one, so a host that names none here still
    #: requires no request attribute of its own.
    required_request_attrs: tuple[str, ...] = ()

    #: The capability a request needs to see this section at all, asked on
    #: get_scope's object. None means the section shows whenever the
    #: interface itself is reachable. A section the request cannot see is
    #: left out of the menu and every path under it is a 404, so its
    #: existence is never confirmed to someone outside its audience.
    view_capability: str | None = None

    #: False keeps the section out of the menu while its paths still resolve,
    #: for a record reached from another section's page rather than a list.
    in_menu: bool = True
    #: The `url_name` of the section whose menu item is marked on this section's
    #: pages. Read only while `in_menu` is False. Empty marks nothing.
    menu_parent: str = ""

    @classmethod
    def is_in_menu(cls, request: HttpRequest) -> bool:
        """Whether the menu lists this section for `request`."""
        return cls.in_menu and cls.is_visible(request) and cls.is_available(request)

    @classmethod
    def is_visible(cls, request: HttpRequest) -> bool:
        """Whether `request` may see this section in the menu and reach its paths."""
        if cls.view_capability is None:
            return True
        scope = cls.get_scope(request)
        if scope is None:
            return False
        return cls.has_capability(request, cls.view_capability, scope)

    @classmethod
    def is_available(cls, request: HttpRequest) -> bool:
        """Whether this section exists for `request`. An unavailable section
        has no menu entry and every path under it is a 404."""
        return True

    @classmethod
    def get_menu_count(cls, request: HttpRequest) -> int | None:
        """A number to show beside the menu label, or None to show none."""
        return None

    @classmethod
    def get_menu_count_url(cls, request: HttpRequest) -> str | None:
        """A URL returning the menu count as an HTML fragment, or None.

        When set, the sidebar renders a self-polling element that fetches the
        count from this URL instead of rendering `get_menu_count` with the
        page, so navigating never pays for the count query."""
        return None

    @classmethod
    def get_menu_count_tone(cls, request: HttpRequest) -> str | None:
        """A `panel-status-badge` tone for the menu count, or None.

        None shows the count as plain muted text. A tone (`success`,
        `warning`, `error`, `info` or `muted`) shows it as a badge of that
        tone, and a count of zero then shows nothing."""
        return None

    @classmethod
    def get_menu_count_poll_seconds(cls) -> int:
        """Seconds between polls of `get_menu_count_url`."""
        return 60

    @classmethod
    def get_menu_count_events(cls) -> tuple[str, ...]:
        """Names of events on `<body>` that make the polled count reload.

        The count reloads on page load and on its poll; each name here adds
        a reload when that event fires. A name is letters, digits, `-`, `_`
        or `:`."""
        return ()

    @classmethod
    def get_instance_label(cls, instance: Model) -> str:
        """How the page heading, the sidebar sub-item and the back link name
        one of this section's instances. `str(instance)` by default; a
        section whose model's `str()` is not a name overrides this."""
        return str(instance)

    @classmethod
    def get_scope(cls, request: HttpRequest) -> Model | None:
        """The object a list-level action or panel is asked about, when this
        section scopes its requests to one. None by default."""
        return None

    @classmethod
    def has_capability(
        cls, request: HttpRequest, capability: str, scope: Model
    ) -> bool:
        """Whether `request` may exercise `capability` on `scope`.

        Deny by default, like authorise_instance: a config that does not
        override this cannot grant anything, so a new config that forgets to
        wire capability checks fails closed instead of leaking.
        """
        return False

    @classmethod
    def check_request(cls, request: HttpRequest) -> None:
        """The fail-closed prologue: a request with no authenticated user, or
        missing any attribute named in required_request_attrs, is a 404."""
        user = getattr(request, "user", None)
        if user is None or not user.is_authenticated:
            raise Http404
        for attr in cls.required_request_attrs:
            if getattr(request, attr, None) is None:
                raise Http404

    @classmethod
    def check_access(cls, request: HttpRequest, instance: Model) -> None:
        """Entry point for detail-view authorisation. Do not override —
        override authorise_instance instead.

        Runs check_request before any subclass code runs, so a subclass
        overriding authorise_instance can never turn that denial into an
        AttributeError by dereferencing one of the required attributes.
        """
        cls.check_request(request)
        cls.authorise_instance(request, instance)

    @classmethod
    def authorise_instance(cls, request: HttpRequest, instance: Model) -> None:
        """Raise Http404 unless this request may see this instance.

        Deny by default: a config that does not override this cannot serve
        detail views at all, so a new config that forgets to consider
        authorisation fails closed instead of leaking.
        """
        raise Http404

    @classmethod
    def get_denied_context(
        cls, request: HttpRequest, capability: str | None, scope: Model | None
    ) -> dict[str, str]:
        """Copy for the 403 fragment shown when a visible action is denied.

        `capability` and `scope` may both be `None`, because a consumer's own
        `has_permission` can deny an action that declares no capability. A
        section with an audience to name overrides this with something more
        specific than the generic default.
        """
        return {"who_to_ask": "Ask an administrator."}
