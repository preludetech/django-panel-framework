"""What an editable list and its actions share: an entry's summary and the panel."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from django import forms
from django.db.models import Model, QuerySet


@dataclass(frozen=True)
class EditableListSummary:
    """How one entry reads in the list: its name, an optional line under it,
    optional longer text under that and an optional small picture before it."""

    title: str
    detail: str = ""
    #: Plain text, drawn with its line breaks kept.
    body: str = ""
    #: A list where any entry has one draws a placeholder for those without.
    image_url: str = ""


class EditableList(Protocol):
    """The panel an editable-list action adds to, edits or removes from."""

    @property
    def refresh_events(self) -> tuple[str, ...]: ...
    @property
    def entry_model(self) -> type[Model]: ...
    @property
    def parent_field(self) -> str: ...
    @property
    def max_entries(self) -> int | None: ...
    @property
    def add_another(self) -> bool: ...
    @property
    def loaded_entries(self) -> list[Model]: ...

    def get_form_class(self) -> type[forms.ModelForm]: ...
    def get_noun(self) -> str: ...
    def at_cap(self, count: int | None = None) -> bool: ...
    def get_cap_line(self) -> str: ...
    def get_entries(self) -> QuerySet[Model]: ...
    def get_summary(self, entry: Model) -> EditableListSummary: ...
