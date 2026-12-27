"""Messages an action queues, shown as toasts in the htmx response."""

from __future__ import annotations

import lxml.html
import pytest

from django.contrib import messages
from django.contrib.messages.storage.fallback import FallbackStorage
from django.http import HttpRequest, HttpResponse

from panel_framework.events import build_hx_trigger
from tests.helpers import make_stub
from tests.stub_panels import TOAST_CONFIG
from tests.test_scoping import _toasts
from tests.view_helpers import call_view, make_request

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("mock_site_context")]

ANNOUNCE = "toast-stubs/__actions/announce"


def _post(path: str, *, data: dict[str, str] | None = None) -> HttpRequest:
    request = make_request(path, method="post", data=data, htmx=True)
    request.session = {}
    request._messages = FallbackStorage(request)
    return request


def _still_queued(request: HttpRequest, response: HttpResponse) -> list[str]:
    """What the next request finds waiting, once this response has gone out."""
    messages.get_messages(request).update(response)
    next_request = make_request("toast-stubs")
    next_request.session = request.session
    next_request.COOKIES = {
        name: cookie.value for name, cookie in response.cookies.items()
    }
    return [str(message) for message in FallbackStorage(next_request)]


def test_a_post_on_click_message_comes_back_as_a_polite_toast() -> None:
    request = _post(ANNOUNCE)

    response = call_view(request, ANNOUNCE, TOAST_CONFIG)

    assert response.status_code == 200
    assert response["HX-Reswap"] == "none"
    assert response["HX-Trigger"] == build_hx_trigger(
        {"announced": []}, close_modal=True
    )
    assert _toasts(response, "polite") == ["Announced"]
    assert _toasts(response, "assertive") == []
    assert _still_queued(request, response) == []


def test_an_edit_message_comes_back_as_a_polite_toast() -> None:
    item = make_stub(name="Old Name")
    path = f"title-stubs/{item.pk}/__actions/retitle"
    request = _post(path, data={"name": "New Name"})

    response = call_view(request, path)

    assert response.status_code == 200
    assert response["HX-Reswap"] == "none"
    assert response["HX-Trigger"] == build_hx_trigger(
        {"itemChanged": [str(item.pk)]}, close_modal=True, title="New Name"
    )
    assert _toasts(response, "polite") == ["Stub renamed"]


def test_an_action_with_no_message_still_answers_204() -> None:
    path = "toast-stubs/__actions/silent"

    response = call_view(_post(path), path, TOAST_CONFIG)

    assert response.status_code == 204
    assert "HX-Reswap" not in response
    assert response.content == b""


def test_each_level_reaches_its_region_whatever_the_host_names_it(settings) -> None:
    settings.MESSAGE_TAGS = {
        messages.INFO: "a",
        messages.SUCCESS: "b",
        messages.WARNING: "c",
        messages.ERROR: "d",
    }
    path = "toast-stubs/__actions/every_level"

    response = call_view(_post(path), path, TOAST_CONFIG)

    assert _toasts(response, "polite") == ["For information", "It worked"]
    assert _toasts(response, "assertive") == ["Take care", "It broke"]


def test_a_message_already_waiting_stays_queued() -> None:
    request = _post(ANNOUNCE)
    messages.info(request, "From an earlier page")

    response = call_view(request, ANNOUNCE, TOAST_CONFIG)

    assert _toasts(response, "polite") == ["Announced"]
    assert _still_queued(request, response) == ["From an earlier page"]


def test_an_action_runs_without_the_messages_framework() -> None:
    request = make_request(ANNOUNCE, method="post", htmx=True)

    response = call_view(request, ANNOUNCE, TOAST_CONFIG)

    assert response.status_code == 204
    assert response["HX-Trigger"] == build_hx_trigger(
        {"announced": []}, close_modal=True
    )


def test_a_history_restore_gets_no_toast() -> None:
    """It is a full page, which shows its own messages."""
    request = make_request("toast-stubs", htmx=True, restore=True)
    request.session = {}
    request._messages = FallbackStorage(request)
    messages.info(request, "Saved earlier")

    response = call_view(request, "toast-stubs", TOAST_CONFIG)

    page = lxml.html.fromstring(response.content)
    assert page.cssselect("[hx-swap-oob]") == []
    assert [item.text_content() for item in page.cssselect("[role=status] li")] == [
        "Saved earlier"
    ]
