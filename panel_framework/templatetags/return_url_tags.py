"""Template tags a dialog template uses to link back to the page it opened over.

A host's hand-written dialog templates load this library; it needs no context
processor or setting.
"""

from __future__ import annotations

from html import unescape
from urllib.parse import urlsplit, urlunsplit

from django import template
from django.http import HttpRequest, QueryDict
from django.template import Context
from django.utils.safestring import SafeData

from panel_framework.return_url import RETURN_URL_PARAM, current_return_url

register = template.Library()


@register.simple_tag(takes_context=True)
def panel_return_url(context: Context) -> str:
    """The page a plain request to an action URL came from, or an empty string
    when the dialog was loaded by htmx and needs no link back."""
    request: HttpRequest | None = context.get("request")
    return str(getattr(request, "panel_return_url", "")) if request else ""


@register.simple_tag(takes_context=True)
def url_with_return_url(context: Context, url: str) -> str:
    """`url` with the page being rendered appended as its `next` parameter.
    A request that names no page leaves the url as it is."""
    request: HttpRequest | None = context.get("request")
    if request is None:
        return url
    return_url = current_return_url(request)
    if not return_url:
        return url
    # A url a template passed through an attribute is already HTML-escaped,
    # `&` as `&amp;`. The result is escaped again where it is printed.
    parts = urlsplit(unescape(url) if isinstance(url, SafeData) else url)
    query = QueryDict(parts.query, mutable=True)
    query[RETURN_URL_PARAM] = return_url
    return urlunsplit(
        (parts.scheme, parts.netloc, parts.path, query.urlencode(), parts.fragment)
    )
