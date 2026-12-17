"""Tests for panel_framework/row_keys.py."""

from __future__ import annotations

import pytest

from panel_framework.row_keys import RowKey
from tests.helpers import make_stub, make_stub_entry
from tests.stub_models import StubEntry, StubModel

pytestmark = pytest.mark.django_db


def test_a_key_names_its_model_by_lower_case_label_and_its_pk() -> None:
    stub = make_stub()

    assert str(RowKey.of(stub)) == f"panel_framework.stubmodel:{stub.pk}"


def test_a_key_parses_back_to_the_key_it_was_written_from() -> None:
    entry = make_stub_entry(make_stub(), "Entry")

    assert RowKey.parse(str(RowKey.of(entry))) == RowKey.of(entry)


def test_a_key_keeps_a_pk_that_contains_the_separator() -> None:
    assert RowKey.parse("shop.item:a:b").pk == "a:b"


@pytest.mark.parametrize("value", ["", "5", "shop.item", "shop.item:", "item:5", ":5"])
def test_a_value_that_is_not_a_key_does_not_parse(value: str) -> None:
    with pytest.raises(ValueError, match="not a row key"):
        RowKey.parse(value)


@pytest.mark.parametrize(("model", "expected"), [(StubModel, True), (StubEntry, False)])
def test_a_key_names_only_the_model_it_was_made_for(
    model: type[StubModel] | type[StubEntry], expected: bool
) -> None:
    assert RowKey.of(make_stub()).names(model) is expected
