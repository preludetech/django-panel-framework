"""Messages an action queues, and the toasts that show them over htmx."""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Literal

from django.contrib import messages
from django.contrib.messages.storage.base import BaseStorage, Message
from django.http import HttpRequest, HttpResponse, StreamingHttpResponse
from django.template.loader import render_to_string
from django.template.response import SimpleTemplateResponse

#: A response carrying one of these loads a whole page, which draws its own
#: messages.
_LOADS_A_PAGE = ("HX-Redirect", "HX-Refresh")

#: The extra tag of a message held for the navigation an `HX-Location` starts.
_AFTER_NAVIGATION = "after-navigation"


@dataclass(frozen=True)
class UndoButton:
    """What a toast's Undo button posts, and where."""

    url: str
    values: Mapping[str, str]


def waiting_count(request: HttpRequest) -> int:
    """How many messages wait on the request. Counting does not mark them read."""
    return len(messages.get_messages(request))


def drop_queued_since(request: HttpRequest, waiting_before: int) -> None:
    """Take out the messages queued since `waiting_before` was counted, for work
    that was rolled back: they would report something that did not happen."""
    storage = _unread_storage(request)
    if storage is None or len(storage) <= waiting_before:
        return
    # Django has no public way to take one back. Reading the storage would leave
    # every message in it, for a page this request goes on to draw.
    del storage._queued_messages[waiting_before - len(storage) :]


@contextmanager
def drop_queued_on_error(request: HttpRequest) -> Iterator[None]:
    """Drop the messages the block queued when it raises, as its transaction
    drops what it wrote."""
    waiting_before = waiting_count(request)
    try:
        yield
    except Exception:
        drop_queued_since(request, waiting_before)
        raise


def queue_success(request: HttpRequest, text: str) -> None:
    # A host without the messages framework still runs its actions, and shows no toast.
    before = waiting_count(request)
    messages.success(request, text, fail_silently=True)
    # The host's `MESSAGE_LEVEL` can drop a message, which then has no index.
    if waiting_count(request) > before:
        request.panel_queued_success = before


def forget_queued_success(request: HttpRequest) -> None:
    """Drop the note of an earlier `queue_success`, so `offer_undo` can only
    reach a message queued after this."""
    request.panel_queued_success = None


def offer_undo(request: HttpRequest, button: UndoButton) -> None:
    """Put `button` on the toast of the message `queue_success` last queued. The
    offer lasts for this request: a message shown later has no button."""
    index = getattr(request, "panel_queued_success", None)
    if index is not None:
        request.panel_undo = (index, button)


def offered_undo(request: HttpRequest) -> UndoButton | None:
    """The button this request offers, if any."""
    _, button = getattr(request, "panel_undo", None) or (None, None)
    return button


def withdraw_undo(request: HttpRequest) -> None:
    request.panel_undo = None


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
    response, as out-of-band toasts. A navigation of the main content also shows
    the messages held for it. Every other message stays queued."""
    # A live form's save and a row move are answered to scripts that drop or
    # misread a 204 turned into a 200.
    if getattr(request, "panel_keeps_messages", False):
        return response
    if response.streaming or not 200 <= response.status_code < 300:
        return response
    if any(header in response for header in _LOADS_A_PAGE):
        return response
    if "HX-Location" in response:
        _hold_for_navigation(request, waiting_before)
        return response
    if not response.get("Content-Type", "").startswith("text/html"):
        return response
    navigating = request.headers.get("HX-Target") == "main-content"
    storage = _unread_storage(request)
    if storage is None or len(storage) <= (0 if navigating else waiting_before):
        return response
    if isinstance(response, SimpleTemplateResponse) and not response.is_rendered:
        # Rendering replaces whatever was written before it, and the template
        # may list the messages itself.
        response.render()
        if storage.used:
            return response
    shown: list[tuple[int, Message]] = []
    kept: list[Message] = []
    # Iterating marks the storage used, so nothing else shows these again.
    for index, message in enumerate(storage):
        held = navigating and _AFTER_NAVIGATION in (message.extra_tags or "").split()
        if held or index >= waiting_before:
            shown.append((index, message))
        else:
            kept.append(message)
    _put_back(storage, kept)
    if not shown:
        return response
    undo_index, button = getattr(request, "panel_undo", None) or (None, None)
    for index, message in shown:
        context = {"message": message.message, "level": toast_level(message.level)}
        if index == undo_index:
            context["undo_url"] = button.url
            context["undo_values"] = json.dumps(dict(button.values))
        response.write(render_to_string("panel_framework/partials/toast.html", context))
    if response.status_code == 204:
        # htmx drops a 204's body. The 200 swaps nothing.
        response.status_code = 200
        response["HX-Reswap"] = "none"
    return response


def _unread_storage(request: HttpRequest) -> BaseStorage | None:
    """The request's message storage, unless something has already shown it."""
    storage = messages.get_messages(request)
    if not isinstance(storage, BaseStorage) or storage.used:
        return None
    return storage


def _hold_for_navigation(request: HttpRequest, waiting_before: int) -> None:
    """Tag the messages this request queued, for the navigation to show."""
    storage = _unread_storage(request)
    if storage is None or len(storage) <= waiting_before:
        return
    waiting = list(storage)
    for message in waiting[waiting_before:]:
        tags = (message.extra_tags, _AFTER_NAVIGATION)
        message.extra_tags = " ".join(str(tag) for tag in tags if tag)
    _put_back(storage, waiting)


def _put_back(storage: BaseStorage, kept: list[Message]) -> None:
    """Queue again messages that reading the storage took out."""
    level = storage.level
    # `add` drops a message below the storage's level, which the request may
    # have raised since the message was queued.
    storage.level = 0
    for message in kept:
        storage.add(message.level, message.message, message.extra_tags)
    storage.level = level
