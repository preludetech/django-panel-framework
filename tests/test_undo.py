"""Undo tokens, and offering and running the undo of a post-on-click action."""

from __future__ import annotations

import json

import lxml.html
import pytest

from django.contrib import messages
from django.contrib.messages.storage.fallback import FallbackStorage
from django.core import signing
from django.core.exceptions import ImproperlyConfigured
from django.db import models
from django.http import HttpRequest, HttpResponse
from django.urls import reverse

from panel_framework.events import build_hx_trigger
from panel_framework.undo import UNDO_TOKEN_PARAM, read_undo_token, undo_token
from tests.helpers import make_stub, make_stub_entry, make_stub_sortable
from tests.stub_models import StubEntry, StubModel, StubSortable
from tests.stub_panels import UNDO_CONFIG
from tests.view_helpers import (
    URL_NAME,
    call_view,
    card_message,
    make_request,
    post_with_messages,
    still_queued,
    toasts,
)

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("mock_site_context")]


def _row(name: str = "Apple", **fields: object) -> StubSortable:
    return make_stub_sortable(name, 1, **fields)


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


def test_records_are_locked_in_one_order_however_they_are_given() -> None:
    first, second = _row("Apple"), _row("Banana")

    token = undo_token("Swapped.", [second, first])

    assert read_undo_token(token).lock() == [first, second]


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


def _offered_undo(item: StubSortable, action: str = "archive") -> dict[str, str]:
    """Run `action` on `item`, and give what its Undo button posts."""
    _, response = _post(action, {"sortable": str(item.pk)})
    (values,) = _undo_values(response)
    return values


def _is_archived(item: StubSortable) -> bool:
    return StubSortable.objects.get(pk=item.pk).is_archived


def _dialog_message(response: HttpResponse) -> str:
    document = lxml.html.fromstring(f"<div>{response.content.decode()}</div>")
    (message,) = document.cssselect("p")
    return message.text_content().strip()


def test_a_post_on_click_message_offers_to_post_the_undo_action() -> None:
    item = _row()

    _, response = _post("archive", {"sortable": str(item.pk)})

    (card,) = _cards(response)
    (button,) = card.cssselect("[hx-post]")
    assert card.get("data-toast-undo") is not None
    assert button.get("hx-post") == reverse(
        URL_NAME, kwargs={"path_string": _path("restore")}
    )
    assert button.get("hx-target") == "#app-modal-body"
    assert button.get("data-post-on-click") is not None
    values = json.loads(button.get("hx-vals"))
    assert values["sortable"] == str(item.pk)
    assert read_undo_token(values[UNDO_TOKEN_PARAM]).message == "Archived Apple."


def test_undo_reverses_through_the_undo_action_and_offers_no_undo() -> None:
    item = _row()
    values = _offered_undo(item)

    _, response = _post("restore", values)

    assert not _is_archived(item)
    assert response.status_code == 200
    assert toasts(response, "polite") == ["Undone."]
    assert _undo_values(response) == []


def test_an_undo_actions_own_message_shows_in_place_of_the_default() -> None:
    values = _offered_undo(_row(), "archive_announced")

    _, response = _post("restore_announced", values)

    assert toasts(response, "polite") == ["Restored"]
    assert _undo_values(response) == []


def test_a_change_in_between_refuses_the_undo_and_is_kept() -> None:
    item = _row()
    values = _offered_undo(item)
    StubSortable.objects.filter(pk=item.pk).update(name="Pear")

    _, response = _post("restore", values)

    assert response.status_code == 422
    assert _is_archived(item)
    assert response["HX-Trigger"] == build_hx_trigger(
        {"sortableChanged": [str(item.pk)]}
    )
    assert _dialog_message(response) == (
        '"Archived Apple" was not undone: the record has changed since. '
        "Check it and make the change there."
    )


def test_a_deleted_record_refuses_the_undo_in_its_own_words() -> None:
    item = _row()
    values = _offered_undo(item)
    item.delete()

    _, response = _post("restore", values)

    assert response.status_code == 422
    assert response["HX-Trigger"] == build_hx_trigger({"sortableChanged": []})
    assert _dialog_message(response) == (
        '"Archived Apple" was not undone: the record no longer exists.'
    )


def test_a_tampered_token_runs_nothing() -> None:
    item = _row()
    values = _offered_undo(item)
    values[UNDO_TOKEN_PARAM] += "x"

    _, response = _post("restore", values)

    assert response.status_code == 400
    assert _is_archived(item)


def test_an_undo_the_action_refuses_keeps_nothing_it_wrote() -> None:
    item = _row()
    values = _offered_undo(item, "archive_refusing")

    _, response = _post("restore_refusing", values)

    assert response.status_code == 422
    assert _is_archived(item)


@pytest.mark.parametrize(
    ("archive", "restore"),
    [
        ("archive_refusing", "restore_refusing"),
        ("archive_invalid", "restore_invalid"),
    ],
)
def test_a_refused_undo_drops_the_message_it_queued(archive: str, restore: str) -> None:
    item = _row()
    values = _offered_undo(item, archive)

    request, response = _post(restore, values)

    assert response.status_code == 422
    assert _is_archived(item)
    assert still_queued(request, response) == []


@pytest.mark.parametrize("action", ["lock_missing", "restore_missing"])
def test_work_undone_by_a_404_drops_the_message_it_queued(action: str) -> None:
    item = _row()
    data = {"sortable": str(item.pk)}
    if action == "restore_missing":
        data = _offered_undo(item)
    path = _path(action)
    request = post_with_messages(path, data=data)
    messages.info(request, "From an earlier page")

    response = call_view(request, path, UNDO_CONFIG)

    assert response.status_code == 404
    assert still_queued(request, response) == ["From an earlier page"]


def test_a_refusal_drawn_over_the_page_shows_only_the_earlier_messages() -> None:
    path = _path("lock")
    data = {"sortable": str(_row().pk)}
    request = post_with_messages(path, data=data, htmx=False)
    messages.info(request, "From an earlier page")

    response = call_view(request, path, UNDO_CONFIG)

    page = lxml.html.fromstring(response.content.decode())
    cards = page.cssselect("[id^=toast-region] > [data-toast-level]")
    assert response.status_code == 422
    assert [card_message(card) for card in cards] == ["From an earlier page"]


def test_a_refused_undo_refreshes_every_record_it_watched() -> None:
    item, other = _row(), make_stub()
    values = _offered_undo(item, "archive_watching_two")
    StubSortable.objects.filter(pk=item.pk).update(name="Pear")

    _, response = _post("restore", values)

    assert response["HX-Trigger"] == build_hx_trigger(
        {"sortableChanged": [str(other.pk), str(item.pk)]}
    )


def test_an_action_that_changed_no_row_offers_no_undo() -> None:
    _, response = _post("archive_nothing", {"sortable": str(_row().pk)})

    assert response.status_code == 200
    assert _undo_values(response) == []


@pytest.mark.parametrize(("earlier", "offered"), [("Apple", 1), ("Not yours", 0)])
def test_the_right_to_undo_is_asked_for_the_row_the_undo_acts_on(
    earlier: str, offered: int
) -> None:
    _row(earlier, is_pinned=True)
    new = _row("Banana")

    _, response = _post("make_primary_owned", {"sortable": str(new.pk)})

    assert toasts(response, "polite") == ["Banana is now primary."]
    assert len(_undo_values(response)) == offered


def test_the_right_to_undo_is_asked_as_a_post_after_a_delete_request() -> None:
    _row("Not yours", is_pinned=True)
    path = _path("make_primary_owned")
    request = make_request(
        f"{path}?sortable={_row('Banana').pk}", method="delete", htmx=True
    )
    request.session = {}
    request._messages = FallbackStorage(request)

    response = call_view(request, path, UNDO_CONFIG)

    assert toasts(response, "polite") == ["Banana is now primary."]
    assert _undo_values(response) == []


@pytest.mark.parametrize("action", ["archive_denied", "archive_hidden"])
def test_the_message_has_no_undo_without_the_right_to_undo(action: str) -> None:
    item = _row()

    _, response = _post(action, {"sortable": str(item.pk)})

    assert toasts(response, "polite") == ["Archived Apple."]
    assert _undo_values(response) == []


def test_a_hand_made_undo_without_permission_is_forbidden() -> None:
    item = _row()
    values = _offered_undo(item)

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
        "archive_watching_nothing",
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


def test_an_undos_data_replaces_neither_the_token_nor_the_row() -> None:
    item = _row()

    values = _offered_undo(item, "archive_shadowing")

    assert values["sortable"] == str(item.pk)
    assert read_undo_token(values[UNDO_TOKEN_PARAM]).message == "Archived Apple."
    assert values["note"] == "kept"


def _primary_rows() -> tuple[StubSortable, StubSortable]:
    """The primary row, and another."""
    return _row("Apple", is_pinned=True), _row("Banana")


def _primary_pks() -> list[int]:
    return list(
        StubSortable.objects.filter(is_pinned=True).values_list("pk", flat=True)
    )


def test_undoing_make_primary_returns_the_earlier_row() -> None:
    earlier, new = _primary_rows()
    values = _offered_undo(new, "make_primary")

    _, response = _post("make_primary", values)

    assert values["sortable"] == str(earlier.pk)
    assert _primary_pks() == [earlier.pk]
    assert _undo_values(response) == []


@pytest.mark.parametrize("changed", [0, 1], ids=["earlier", "new"])
def test_a_change_to_either_row_refuses_undoing_make_primary(changed: int) -> None:
    rows = _primary_rows()
    values = _offered_undo(rows[1], "make_primary")
    StubSortable.objects.filter(pk=rows[changed].pk).update(name="Pear")

    _, response = _post("make_primary", values)

    assert response.status_code == 422
    assert _primary_pks() == [rows[1].pk]


def test_making_the_first_primary_offers_no_undo() -> None:
    item = _row()

    _, response = _post("make_primary", {"sortable": str(item.pk)})

    assert toasts(response, "polite") == ["Apple is now primary."]
    assert _undo_values(response) == []


def _entries(parent: StubModel) -> list[tuple[str, str]]:
    return list(StubEntry.objects.filter(parent=parent).values_list("title", "detail"))


def _removed_entry(parent: StubModel) -> dict[str, str]:
    """Remove an entry of `parent`, and give what its Undo button posts."""
    entry = make_stub_entry(parent, "Milk", "2 litres")
    _, response = _post("remove_entry", {"entry": str(entry.pk)})
    (values,) = _undo_values(response)
    return values


def test_undoing_a_removal_adds_the_entry_back() -> None:
    parent = make_stub()
    values = _removed_entry(parent)

    _, response = _post("add_entry_back", values)

    assert response.status_code == 200
    assert _entries(parent) == [("Milk", "2 litres")]


def test_a_change_to_the_parent_refuses_undoing_a_removal() -> None:
    parent = make_stub()
    values = _removed_entry(parent)
    StubModel.objects.filter(pk=parent.pk).update(kind="b")

    _, response = _post("add_entry_back", values)

    assert response.status_code == 422
    assert _entries(parent) == []


def test_a_hand_made_add_back_cannot_reach_a_hidden_parent() -> None:
    parent = make_stub(is_active=False)
    data = {"parent": str(parent.pk), "title": "Milk"}

    _, response = _post("add_entry_back", data)

    assert response.status_code == 404
    assert _entries(parent) == []
