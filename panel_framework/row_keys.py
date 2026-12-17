"""The key that names one row of a list over several models."""

from __future__ import annotations

from dataclasses import dataclass

from django.db.models import Model

SEPARATOR = ":"


@dataclass(frozen=True)
class RowKey:
    """A model label and a primary key, written `app_label.model:pk`.

    A list over several models cannot name a row by its pk alone, since two
    models may share one. The key is what a row's URL segment, and a row
    action's row parameter, carry instead.
    """

    model_label: str
    pk: str

    def __str__(self) -> str:
        return f"{self.model_label}{SEPARATOR}{self.pk}"

    @classmethod
    def of(cls, instance: Model) -> RowKey:
        """The key naming `instance`."""
        return cls(instance._meta.label_lower, str(instance.pk))

    @classmethod
    def parse(cls, value: str) -> RowKey:
        """The key `value` writes. Raises `ValueError` when it is not of the
        form `app_label.model:pk` with a non-empty pk."""
        model_label, separator, pk = value.partition(SEPARATOR)
        if not separator or "." not in model_label or not pk:
            raise ValueError(f"'{value}' is not a row key")
        return cls(model_label.lower(), pk)

    def names(self, model: type[Model]) -> bool:
        """Whether this key is for a row of `model`."""
        return self.model_label == model._meta.label_lower


def row_key_of(row: object) -> str:
    """A stable name for one row of a table: its `RowKey` when the row is a
    model instance, else its `pk` attribute, else the empty string."""
    if isinstance(row, Model):
        return str(RowKey.of(row))
    return str(getattr(row, "pk", ""))
