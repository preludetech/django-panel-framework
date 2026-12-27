"""Undo tokens, and offering and running the undo of a post-on-click action."""

from __future__ import annotations

import json
from typing import cast

import lxml.html
import pytest

from django.contrib import messages
from django.core import signing
from django.core.exceptions import ImproperlyConfigured
from django.db import models
from django.http import HttpRequest, HttpResponse

from panel_framework.events import build_hx_trigger
from panel_framework.undo import UNDO_TOKEN_PARAM, read_undo_token, undo_token
from tests.stub_models import StubSortable
from tests.stub_panels import UNDO_CONFIG
from tests.view_helpers import call_view, post_with_messages, toasts

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("mock_site_context")]


def _row(name: str = "Apple", **fields: object) -> StubSortable:
    return cast(
        StubSortable, StubSortable.objects.create(name=name, position=1, **fields)
    )


def _refusal(token: str) -> str | None:
    read = read_undo_token(token)
    return read.refusal(read.lock())


def test_an_unchanged_record_is_not_refused() -> None:
    item = _row()

    token = undo_token("Archived Apple.", [item])

    assert read_undo_token(token).message == "Archived Apple."
    assert _refusal(token) is None


def test_a_changed_record_is_refused() -> None:
    item = _row()
    token = undo_token("Archived Apple.", [item])
    StubSortable.objects.filter(pk=item.pk).update(name="Pear")

    assert _refusal(token) == "changed"


def test_a_deleted_record_is_refused() -> None:
    item = _row()
    token = undo_token("Archived Apple.", [item])
    item.delete()

    assert _refusal(token) == "gone"


def test_a_null_and_the_text_none_differ() -> None:
    item = _row(name="None")
    token = read_undo_token(undo_token("Archived.", [item]))
    item.name = None

    assert token.refusal([item]) == "changed"


class _HidingManager(models.Manager):
    def get_queryset(self) -> models.QuerySet:
        return super().get_queryset().filter(is_archived=False)


def test_a_record_the_default_manager_hides_is_still_found(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    item = _row(is_archived=True)
    hiding = _HidingManager()
    hiding.model = StubSortable
    monkeypatch.setitem(StubSortable._meta.__dict__, "default_manager", hiding)

    token = undo_token("Archived Apple.", [item])

    assert _refusal(token) is None


def test_a_tampered_token_is_not_read() -> None:
    token = undo_token("Archived Apple.", [_row()])

    with pytest.raises(signing.BadSignature):
        read_undo_token(f"{token}x")


def _path(action: str, section: str = "undo-stubs") -> str:
    return f"{section}/__actions/{action}"


def _post(
    action: str,
    data: dict[str, str],
    *,
    section: str = "undo-stubs",
    htmx: bool = True,
) -> tuple[HttpRequest, HttpResponse]:
    path = _path(action, section)
    request = post_with_messages(path, data=data, htmx=htmx)
    return request, call_view(request, path, UNDO_CONFIG)


def _cards(response: HttpResponse) -> list[lxml.html.HtmlElement]:
    return lxml.html.fromstring(f"<div>{response.content.decode()}</div>").cssselect(
        "[data-toast-level]"
    )


def _undo_values(response: HttpResponse) -> list[dict[str, str]]:
    """What each Undo button in the response posts."""
    return [
        json.loads(button.get("hx-vals"))
        for card in _cards(response)
        for button in card.cssselect("[hx-post]")
    ]


def _archived(item: StubSortable, action: str = "archive") -> dict[str, str]:
    """Run `action` on `item`, and give what its Undo button posts."""
    _, response = _post(action, {"sortable": str(item.pk)})
    (values,) = _undo_values(response)
    return values


def _is_archived(item: StubSortable) -> bool:
    return StubSortable.objects.get(pk=item.pk).is_archived


def _dialog(response: HttpResponse) -> tuple[str, str]:
    """The message dialog's title and message."""
    document = lxml.html.fromstring(f"<div>{response.content.decode()}</div>")
    (title,) = document.cssselect("h2")
    (message,) = document.cssselect("p")
    return title.text_content().strip(), message.text_content().strip()


def test_a_post_on_click_message_offers_to_post_the_undo_action() -> None:
    item = _row()

    _, response = _post("archive", {"sortable": str(item.pk)})

    (card,) = _cards(response)
    (button,) = card.cssselect("[hx-post]")
    assert card.get("data-toast-undo") is not None
    assert button.get("hx-post") == "/test-panel/framework/undo-stubs/__actions/restore"
    assert button.get("hx-target") == "#app-modal-body"
    values = json.loads(button.get("hx-vals"))
    assert values["sortable"] == str(item.pk)
    assert read_undo_token(values[UNDO_TOKEN_PARAM]).message == "Archived Apple."


def test_undo_reverses_through_the_undo_action_and_offers_no_undo() -> None:
    item = _row()
    values = _archived(item)

    _, response = _post("restore", values)

    assert not _is_archived(item)
    assert response.status_code == 200
    assert toasts(response, "polite") == ["Undone."]
    assert _undo_values(response) == []


def test_an_undo_actions_own_message_shows_in_place_of_the_default() -> None:
    values = _archived(_row(), "archive_announced")

    _, response = _post("restore_announced", values)

    assert toasts(response, "polite") == ["Restored"]
    assert _undo_values(response) == []


def test_a_change_in_between_refuses_the_undo_and_is_kept() -> None:
    item = _row()
    values = _archived(item)
    StubSortable.objects.filter(pk=item.pk).update(name="Pear")

    _, response = _post("restore", values)

    assert response.status_code == 422
    assert _is_archived(item)
    assert response["HX-Trigger"] == build_hx_trigger(
        {"sortableChanged": [str(item.pk)]}
    )
    assert _dialog(response) == (
        "Not undone",
        '"Archived Apple" was not undone: the record has changed since. '
        "Check it and make the change there.",
    )


def test_a_deleted_record_refuses_the_undo_in_its_own_words() -> None:
    item = _row()
    values = _archived(item)
    item.delete()

    _, response = _post("restore", values)

    assert response.status_code == 422
    assert response["HX-Trigger"] == build_hx_trigger({"sortableChanged": []})
    assert _dialog(response) == (
        "Not undone",
        '"Archived Apple" was not undone: the record no longer exists.',
    )


def test_a_tampered_token_runs_nothing() -> None:
    item = _row()
    values = _archived(item)
    values[UNDO_TOKEN_PARAM] += "x"

    _, response = _post("restore", values)

    assert response.status_code == 400
    assert _is_archived(item)


def test_an_undo_the_action_refuses_keeps_nothing_it_wrote() -> None:
    item = _row()
    values = _archived(item, "archive_refusing")

    _, response = _post("restore_refusing", values)

    assert response.status_code == 422
    assert _is_archived(item)


@pytest.mark.parametrize("action", ["archive_denied", "archive_hidden"])
def test_the_message_has_no_undo_without_the_right_to_undo(action: str) -> None:
    item = _row()

    _, response = _post(action, {"sortable": str(item.pk)})

    assert toasts(response, "polite") == ["Archived Apple."]
    assert _undo_values(response) == []


def test_a_hand_made_undo_without_permission_is_forbidden() -> None:
    item = _row()
    values = _archived(item)

    _, response = _post("restore_denied", values)

    assert response.status_code == 403
    assert _is_archived(item)


def test_undo_goes_on_the_actions_message_and_no_other() -> None:
    item = _row()

    _, response = _post("archive_chatty", {"sortable": str(item.pk)})

    offered = [bool(card.cssselect("[hx-post]")) for card in _cards(response)]
    assert toasts(response, "assertive") == ["From perform"]
    assert offered == [False, True]


def test_a_success_response_that_queues_nothing_offers_no_undo() -> None:
    item = _row()

    _, response = _post("archive_overridden", {"sortable": str(item.pk)})

    assert toasts(response, "assertive") == ["From perform"]
    assert _undo_values(response) == []


def test_a_message_the_level_setting_drops_passes_its_undo_to_no_other(
    settings,
) -> None:
    settings.MESSAGE_LEVEL = messages.WARNING
    item = _row()

    _, response = _post("archive_chatty", {"sortable": str(item.pk)})

    assert toasts(response, "assertive") == ["From perform"]
    assert _undo_values(response) == []


def test_without_htmx_the_message_waits_and_has_no_undo() -> None:
    item = _row()

    request, response = _post("archive", {"sortable": str(item.pk)}, htmx=False)

    assert response.status_code == 303
    assert [str(message) for message in messages.get_messages(request)] == [
        "Archived Apple."
    ]


@pytest.mark.parametrize(
    "action",
    [
        "archive_unlisted",
        "archive_bulk",
        "archive_clashing",
        "archive_unsaid",
        "archive_unwatched",
        "archive_vanishing",
        "archive_untargeted",
    ],
)
def test_a_misdeclared_undo_raises_and_writes_nothing(action: str) -> None:
    item = _row()
    path = _path(action, "misdeclared-undo-stubs")
    request = post_with_messages(path, data={"sortable": str(item.pk)})

    with pytest.raises(ImproperlyConfigured):
        call_view(request, path, UNDO_CONFIG)

    assert not _is_archived(item)
