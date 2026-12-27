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
from tests.view_helpers import call_view, make_request, toasts

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("mock_site_context")]

ANNOUNCE = "toast-stubs/__actions/announce"


def _post(path: str, *, data: dict[str, str] | None = None) -> HttpRequest:
    request = make_request(path, method="post", data=data, htmx=True)
    request.session = {}
    request._messages = FallbackStorage(request)
    return request


def _next_request(
    request: HttpRequest, response: HttpResponse, **request_kwargs: object
) -> HttpRequest:
    """The request the browser makes once this response has gone out."""
    messages.get_messages(request).update(response)
    next_request = make_request("toast-stubs", **request_kwargs)
    next_request.session = request.session
    # A cookie the response does not set again is still in the browser.
    next_request.COOKIES = request.COOKIES | {
        name: cookie.value for name, cookie in response.cookies.items()
    }
    next_request._messages = FallbackStorage(next_request)
    return next_request


def _still_queued(request: HttpRequest, response: HttpResponse) -> list[str]:
    """What the next request finds waiting."""
    waiting = messages.get_messages(_next_request(request, response))
    return [str(message) for message in waiting]


def _navigate(request: HttpRequest) -> HttpResponse:
    return call_view(request, "toast-stubs", TOAST_CONFIG)


def _waiting_details(
    request: HttpRequest, response: HttpResponse
) -> list[tuple[int, str, str]]:
    waiting = messages.get_messages(_next_request(request, response))
    return [(item.level, item.extra_tags, str(item)) for item in waiting]


def test_a_post_on_click_message_comes_back_as_a_polite_toast() -> None:
    request = _post(ANNOUNCE)

    response = call_view(request, ANNOUNCE, TOAST_CONFIG)

    assert response.status_code == 200
    assert response["HX-Reswap"] == "none"
    assert response["HX-Trigger"] == build_hx_trigger(
        {"announced": []}, close_modal=True
    )
    assert toasts(response, "polite") == ["Announced"]
    assert toasts(response, "assertive") == []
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
    assert toasts(response, "polite") == ["Stub renamed"]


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

    assert toasts(response, "polite") == ["For information", "It worked"]
    assert toasts(response, "assertive") == ["Take care", "It broke"]


def test_a_message_already_waiting_stays_queued() -> None:
    request = _post(ANNOUNCE)
    messages.info(request, "From an earlier page")

    response = call_view(request, ANNOUNCE, TOAST_CONFIG)

    assert toasts(response, "polite") == ["Announced"]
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
    assert [
        card.text_content().strip()
        for card in page.cssselect("#toast-region-polite [data-toast-level]")
    ] == ["Saved earlier"]


ANSWER = "toast-stubs/__actions/answer"


@pytest.mark.parametrize(
    ("answer", "status", "shown", "queued"),
    [
        ("html", 200, ["Answered"], []),
        ("unrendered", 200, ["Answered"], []),
        ("lists_messages", 200, [], []),
        ("location", 204, [], ["Answered"]),
        ("redirect", 204, [], ["Answered"]),
        ("refresh", 204, [], ["Answered"]),
        ("stream", 200, [], ["Answered"]),
        ("json", 200, [], ["Answered"]),
        ("refused", 422, [], ["Answered"]),
    ],
)
def test_each_kind_of_response_shows_or_keeps_the_message(
    answer: str, status: int, shown: list[str], queued: list[str]
) -> None:
    request = _post(ANSWER, data={"answer": answer})

    response = call_view(request, ANSWER, TOAST_CONFIG)

    fragment = HttpResponse(b"".join(response))
    assert response.status_code == status
    assert toasts(fragment, "polite") == shown
    assert _still_queued(request, response) == queued


def test_a_204_takes_a_toast_and_keeps_its_other_headers() -> None:
    request = _post(ANSWER, data={"answer": "no_content"})

    response = call_view(request, ANSWER, TOAST_CONFIG)

    assert response.status_code == 200
    assert response["HX-Reswap"] == "none"
    assert response["HX-Trigger"] == "done"
    assert toasts(response, "polite") == ["Answered"]
    assert _still_queued(request, response) == []


@pytest.mark.parametrize(
    ("path", "data"),
    [
        ("toast-live-stubs/__actions/live_save", {"live": "1"}),
        ("toast-stubs/__actions/move", {"position": "before"}),
    ],
    ids=["live form save", "row move"],
)
def test_a_204_whose_script_cannot_take_a_toast_keeps_the_message(
    path: str, data: dict[str, str]
) -> None:
    row = make_stub(name="Moved row")
    anchor = make_stub(name="Anchor row")
    request = _post(path, data={**data, "item": str(row.pk), "anchor": str(anchor.pk)})

    response = call_view(request, path, TOAST_CONFIG)

    assert response.status_code == 204
    assert response.content == b""
    assert len(_still_queued(request, response)) == 1


@pytest.mark.parametrize("path", ["toast-stubs/__actions/silent", ANNOUNCE])
def test_an_older_message_survives_another_request_with_its_level_and_tags(
    path: str,
) -> None:
    """Also when the storage now records only levels above the message's."""
    request = _post(path)
    messages.info(request, "From an earlier page", extra_tags="mine")
    messages.set_level(request, messages.SUCCESS)

    response = call_view(request, path, TOAST_CONFIG)

    assert _waiting_details(request, response) == [
        (messages.INFO, "mine", "From an earlier page")
    ]
    assert messages.get_level(request) == messages.SUCCESS


def test_the_navigation_after_an_hx_location_shows_its_message_once() -> None:
    request = _post(ANSWER, data={"answer": "location"})
    messages.info(request, "From an earlier page", extra_tags="mine")
    response = call_view(request, ANSWER, TOAST_CONFIG)
    navigation = _next_request(request, response, htmx=True, hx_target="main-content")

    page = _navigate(navigation)

    assert toasts(page, "polite") == ["Answered"]
    assert _waiting_details(navigation, page) == [
        (messages.INFO, "mine", "From an earlier page")
    ]


def test_only_a_navigation_shows_a_message_kept_for_it() -> None:
    request = _post(ANSWER, data={"answer": "location"})
    response = call_view(request, ANSWER, TOAST_CONFIG)
    refresh = _next_request(request, response, htmx=True, hx_target="some-panel")

    fragment = _navigate(refresh)

    assert toasts(fragment, "polite") == []
    assert _waiting_details(refresh, fragment) == [
        (messages.SUCCESS, "after-navigation", "Answered")
    ]


def _attach_unless_used(request: HttpRequest, response: HttpResponse) -> HttpResponse:
    """What a host middleware does with messages nothing has shown."""
    storage = messages.get_messages(request)
    if not storage.used:
        response.write("".join(str(item) for item in storage))
    return response


def test_a_host_middleware_that_checks_used_adds_no_second_toast() -> None:
    request = _post(ANNOUNCE)

    response = _attach_unless_used(request, call_view(request, ANNOUNCE, TOAST_CONFIG))

    assert response.content.decode().count("Announced") == 1
