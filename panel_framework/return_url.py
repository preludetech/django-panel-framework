"""The page a dialog's links lead back to when JavaScript is off.

With JavaScript on, a dialog opens over the page in `#app-modal` and closing
it needs no URL. With it off, the dialog's URL renders the page again with the
dialog open, and Cancel and close are links. The trigger carries the page the
person came from, filters, sort and page included, in a `next` parameter.
"""

from __future__ import annotations

from urllib.parse import unquote, urlsplit, urlunsplit

from django.http import HttpRequest
from django.utils.http import url_has_allowed_host_and_scheme

__all__ = [
    "FRAGMENT_SEGMENTS",
    "RETURN_URL_PARAM",
    "current_return_url",
    "is_fragment_path",
    "validated_return_url",
]

RETURN_URL_PARAM = "next"

#: Path segments that name a piece of a page, never a page of their own.
FRAGMENT_SEGMENTS = frozenset({"__actions", "__runs", "__quick-view"})


def is_fragment_path(path: str) -> bool:
    """Whether `path` names a piece of a page, so there is no page to return to."""
    return not FRAGMENT_SEGMENTS.isdisjoint(unquote(path).split("/"))


def validated_return_url(request: HttpRequest, page_url: str) -> str:
    """The same-site page the person came from, as path and query, when it
    lies at or under `page_url`; otherwise `page_url`. The value is
    client-supplied, so it is never trusted beyond that page."""
    raw = request.POST.get(RETURN_URL_PARAM) or request.GET.get(RETURN_URL_PARAM, "")
    if not url_has_allowed_host_and_scheme(
        raw, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return page_url
    parts = urlsplit(raw)
    segments = unquote(parts.path).split("/")
    # A browser resolves dot segments when it follows the link, so a path
    # that starts under the page could still land outside it.
    if "." in segments or ".." in segments:
        return page_url
    if is_fragment_path(parts.path):
        return page_url
    root = page_url.rstrip("/")
    if not (parts.path.rstrip("/") == root or parts.path.startswith(root + "/")):
        return page_url
    return urlunsplit(("", "", parts.path, parts.query, ""))


def current_return_url(request: HttpRequest) -> str:
    """The return URL a trigger on the page being rendered carries."""
    if (set_on_request := getattr(request, "panel_return_url", None)) is not None:
        return str(set_on_request)
    if request.headers.get("HX-Request") == "true":
        current = urlsplit(request.headers.get("HX-Current-URL", ""))
        return urlunsplit(("", "", current.path, current.query, ""))
    return request.get_full_path()
