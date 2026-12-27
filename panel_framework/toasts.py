"""Messages an action queues, and the toasts that show them over htmx."""

from __future__ import annotations

from typing import Literal

from django.contrib import messages
from django.contrib.messages.storage.base import BaseStorage
from django.http import HttpRequest, HttpResponse, StreamingHttpResponse
from django.template.loader import render_to_string

#: A response carrying one of these sends the browser elsewhere, so it has no
#: page to put a toast on.
_LEAVES_THE_PAGE = ("HX-Location", "HX-Redirect", "HX-Refresh")


def waiting_count(request: HttpRequest) -> int:
    """How many messages wait on the request. Counting does not mark them read."""
    return len(messages.get_messages(request))


def queue_success(request: HttpRequest, text: str) -> None:
    # A host without the messages framework still runs its actions, and shows no toast.
    messages.success(request, text, fail_silently=True)


def toast_level(level: int) -> Literal["success", "info", "warning", "error"]:
    """By number, because a host may rename the level tags."""
    if level >= messages.ERROR:
        return "error"
    if level >= messages.WARNING:
        return "warning"
    if level >= messages.SUCCESS:
        return "success"
    return "info"


def attach_queued_toasts(
    request: HttpRequest,
    response: HttpResponse | StreamingHttpResponse,
    waiting_before: int,
) -> HttpResponse | StreamingHttpResponse:
    """Append the messages queued since `waiting_before` was counted to an htmx
    response, as out-of-band toasts. Earlier messages stay queued for the page
    that asked for them."""
    if not _can_carry_toasts(response):
        return response
    storage = messages.get_messages(request)
    if not isinstance(storage, BaseStorage) or storage.used:
        return response
    if len(storage) <= waiting_before:
        return response
    # Iterating marks the storage used, so nothing else shows these again.
    waiting = list(storage)
    for message in waiting[:waiting_before]:
        storage.add(message.level, message.message, message.extra_tags)
    for message in waiting[waiting_before:]:
        response.write(
            render_to_string(
                "panel_framework/partials/toast.html",
                {"message": message.message, "level": toast_level(message.level)},
            )
        )
    if response.status_code == 204:
        # htmx drops a 204's body. The 200 swaps nothing.
        response.status_code = 200
        response["HX-Reswap"] = "none"
    return response


def _can_carry_toasts(response: HttpResponse | StreamingHttpResponse) -> bool:
    return (
        not response.streaming
        and 200 <= response.status_code < 300
        and response.get("Content-Type", "").startswith("text/html")
        and not any(header in response for header in _LEAVES_THE_PAGE)
    )
