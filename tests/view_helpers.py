"""Calling panel_framework_view the way the stub URLconf does, and reading the
response."""

from __future__ import annotations

import lxml.html

from django.contrib import messages
from django.contrib.auth.base_user import AbstractBaseUser
from django.contrib.messages.storage.fallback import FallbackStorage
from django.http import HttpRequest, HttpResponse, StreamingHttpResponse
from django.test import Client, RequestFactory
from django.urls import reverse

from panel_framework.context import PanelContext
from panel_framework.panels import DataTablePanel
from panel_framework.views import NavGroup, SectionConfigBase, panel_framework_view
from tests.helpers import make_staff_user
from tests.stub_panels import STUB_CONFIG

URL_NAME = "panel_framework_test:framework"


def make_request(
    path_string: str,
    *,
    method: str = "get",
    data: dict[str, str] | None = None,
    htmx: bool = False,
    hx_target: str = "",
    hx_trigger: str = "",
    restore: bool = False,
    current_url: str = "",
    event_refresh: bool = False,
    poll_marker: str | None = None,
    open_groups: str | None = None,
) -> HttpRequest:
    """A request from a logged-in staff user for `path_string` under the stub URLconf."""
    headers: dict[str, str] = {}
    if htmx:
        headers["HTTP_HX_REQUEST"] = "true"
    if hx_target:
        headers["HTTP_HX_TARGET"] = hx_target
    if hx_trigger:
        headers["HTTP_HX_TRIGGER"] = hx_trigger
    if restore:
        headers["HTTP_HX_HISTORY_RESTORE_REQUEST"] = "true"
    if current_url:
        headers["HTTP_HX_CURRENT_URL"] = current_url
    if event_refresh:
        headers["HTTP_X_PANEL_EVENT_REFRESH"] = "true"
    if poll_marker is not None:
        headers["HTTP_X_PANEL_POLL_MARKER"] = poll_marker
    if open_groups is not None:
        headers["HTTP_X_PANEL_OPEN_GROUPS"] = open_groups
    request: HttpRequest = getattr(RequestFactory(), method)(
        f"/test-panel/framework/{path_string}", data or {}, **headers
    )
    request.user = make_staff_user()
    return request


def call_view(
    request: HttpRequest,
    path_string: str,
    config: list[NavGroup] | None = None,
    url_name: str = URL_NAME,
) -> HttpResponse | StreamingHttpResponse:
    return panel_framework_view(
        config=STUB_CONFIG if config is None else config,
        request=request,
        path_string=path_string,
        url_name=url_name,
    )


def post_with_messages(
    path: str, *, data: dict[str, str] | None = None, htmx: bool = True
) -> HttpRequest:
    """A POST with a session and the messages framework."""
    request = make_request(path, method="post", data=data, htmx=htmx)
    request.session = {}
    request._messages = FallbackStorage(request)
    return request


def next_request(
    request: HttpRequest, response: HttpResponse, **request_kwargs: object
) -> HttpRequest:
    """The request the browser makes once this response has gone out."""
    messages.get_messages(request).update(response)
    following = make_request("toast-stubs", **request_kwargs)
    following.session = request.session
    # A cookie the response does not set again is still in the browser.
    following.COOKIES = request.COOKIES | {
        name: cookie.value for name, cookie in response.cookies.items()
    }
    following._messages = FallbackStorage(following)
    return following


def still_queued(request: HttpRequest, response: HttpResponse) -> list[str]:
    """What the next request finds waiting."""
    waiting = messages.get_messages(next_request(request, response))
    return [str(message) for message in waiting]


def fetch(
    path_string: str, **request_kwargs: object
) -> HttpResponse | StreamingHttpResponse:
    """Build a request for `path_string` and dispatch it through the stub config."""
    return call_view(make_request(path_string, **request_kwargs), path_string)


def fetch_scoped(
    user: AbstractBaseUser,
    workspace_slug: str,
    path_string: str = "",
    *,
    client: Client | None = None,
    htmx: bool = False,
    **headers: str,
) -> HttpResponse:
    """GET a path of the scoped test interface as ``user`` through the test client.

    The scoped view reads ``request.resolver_match`` and the session, so it
    needs the real URL resolution a client gives. Extra ``headers`` are sent
    as given, in WSGI form (``HTTP_X_SCOPE_SWITCH``).
    """
    client = client or Client()
    client.force_login(user)
    if htmx:
        headers["HTTP_HX_REQUEST"] = "true"
        headers.setdefault("HTTP_HX_TARGET", "main-content")
    url = reverse(
        "panel_framework_test:scoped_framework",
        kwargs={"workspace_slug": workspace_slug, "path_string": path_string},
    )
    return client.get(url, **headers)


def bind_table_panel(panel_class: type[DataTablePanel]) -> DataTablePanel:
    """The panel as a plain GET of its own page builds it."""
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


def oob_texts(response: HttpResponse, swap: str) -> list[str]:
    """The text of each out-of-band fragment the response swaps in that way."""
    fragment = lxml.html.fromstring(f"<div>{response.content.decode()}</div>")
    carriers = fragment.cssselect(f'[hx-swap-oob="{swap}"]')
    return [carrier.text_content().strip() for carrier in carriers]


def card_message(card: lxml.html.HtmlElement) -> str:
    """The message of a toast card, without what its buttons say."""
    return card.find("p").text_content().strip()


def toasts(response: HttpResponse, region: str) -> list[str]:
    """The message of each toast the response appends to a region."""
    fragment = lxml.html.fromstring(f"<div>{response.content.decode()}</div>")
    carrier = f'[hx-swap-oob="beforeend:#toast-region-{region}"]'
    return [
        card_message(card)
        for card in fragment.cssselect(f"{carrier} > [data-toast-level]")
    ]
