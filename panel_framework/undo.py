"""What an undo acts on, and the signed token that proves nothing has changed
since the action it reverses."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal, cast

from django.apps import apps
from django.core import signing
from django.core.exceptions import ImproperlyConfigured
from django.core.serializers.json import DjangoJSONEncoder
from django.db.models import Model
from django.utils.crypto import salted_hmac

__all__ = [
    "UNDO_TOKEN_PARAM",
    "Undo",
    "UndoTarget",
    "UndoToken",
    "read_undo_token",
    "undo_token",
]

#: The POST parameter that carries the token, and so marks a request as an undo.
UNDO_TOKEN_PARAM = "__undo"  # noqa: S105  # a parameter name, not a secret

_TOKEN_SALT = "panel_framework.undo.token"  # noqa: S105  # a salt, not a secret
_DIGEST_SALT = "panel_framework.undo.digest"


@dataclass(frozen=True)
class Undo:
    """How one run of an action is reversed."""

    #: The row the undo action acts on; None for an action on the page's own instance.
    row: Model | None = None
    #: The records that must not have changed since. None means the row, or the
    #: page's instance. An action locks, in `perform`, a record named here that
    #: it does not write.
    unchanged: tuple[Model, ...] | None = None
    #: Extra parameters the button posts to the undo action. They are request
    #: input: a POST can be made by hand with no token, so the undo action checks
    #: them as it checks any POST. The token and the row value are added after
    #: them, so no key here replaces either.
    data: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class UndoTarget:
    """Where an undo is posted. The view builds it, because an action cannot see
    its siblings."""

    url: str
    row_param: str | None
    row_value: Callable[[Model], str]


@dataclass(frozen=True)
class _WatchedRecord:
    """A record as it was just after the action: which one, and a digest of it."""

    label: str
    pk: str
    digest: str


@dataclass(frozen=True)
class UndoToken:
    """A token that has been read: the action's message and the records it
    watches, in the order they are locked."""

    message: str
    watched: tuple[_WatchedRecord, ...]

    def lock(self) -> list[Model | None]:
        """Each watched record as it is now, locked until the transaction ends,
        or None for one that no longer exists."""
        return [
            _lock(apps.get_model(record.label), record.pk) for record in self.watched
        ]

    def refusal(
        self, records: Sequence[Model | None]
    ) -> Literal["changed", "gone"] | None:
        """Why the undo may not run over `records`, as `lock` gave them, or None
        when every one of them is as the action left it."""
        if any(record is None for record in records):
            return "gone"
        for watched, record in zip(self.watched, records, strict=True):
            if _digest(cast(Model, record)) != watched.digest:
                return "changed"
        return None


def undo_token(message: str, records: Sequence[Model]) -> str:
    """Locks and re-reads each record, then signs the message and each record's
    label, pk and digest. Call it inside the transaction that changed them.

    Raises `ImproperlyConfigured` for a record that no longer exists.
    """
    watched: list[list[str]] = []
    # One order for every token, so two undos cannot lock each other out.
    for record in sorted(records, key=lambda each: (each._meta.label, each.pk)):
        current = _lock(record._meta.model, record.pk)
        if current is None:
            raise ImproperlyConfigured(
                f"An Undo watches a {record._meta.label} that no longer exists."
            )
        watched.append([record._meta.label, str(current.pk), _digest(current)])
    return signing.dumps(
        {"message": str(message), "watched": watched}, salt=_TOKEN_SALT
    )


def read_undo_token(raw: str) -> UndoToken:
    """The token `raw` holds. Raises `BadSignature` when it was not signed here."""
    payload = cast(dict[str, object], signing.loads(raw, salt=_TOKEN_SALT))
    watched = cast(list[list[str]], payload["watched"])
    return UndoToken(
        message=cast(str, payload["message"]),
        watched=tuple(_WatchedRecord(*record) for record in watched),
    )


def _lock(model: type[Model], pk: object) -> Model | None:
    # The base manager: a default manager that hides rows, such as archived
    # ones, would make one look gone.
    return model._base_manager.select_for_update().filter(pk=pk).first()


def _digest(record: Model) -> str:
    """A keyed digest of every concrete field's value, so the token can show
    that nothing changed without holding any value."""
    values = [
        [
            field.attname,
            # `value_to_string` turns a null into the text "None".
            None
            if getattr(record, field.attname) is None
            else field.value_to_string(record),
        ]
        for field in record._meta.concrete_fields
    ]
    # Encoded, because a JSONField gives its value as it is, not as text.
    encoded = json.dumps(values, cls=DjangoJSONEncoder, sort_keys=True)
    return salted_hmac(_DIGEST_SALT, encoded, algorithm="sha256").hexdigest()
