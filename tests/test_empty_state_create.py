"""The create button a table with nothing yet offers under its message."""

from __future__ import annotations

from collections import Counter

import lxml.html
import pytest

from django.contrib.sites.models import Site

from panel_framework.actions import PanelAction
from tests.helpers import make_stub
from tests.stub_panels import (
    CREATING_CONFIG,
    STUB_CONFIG,
    StubAddAction,
    StubCreatingTablePanel,
    StubDisabledAddAction,
    StubForbiddenAddAction,
    StubImportAction,
    StubRowAddAction,
)
from tests.view_helpers import bind_table_panel, call_view, make_request

pytestmark = pytest.mark.django_db

_REGION = "//*[@data-table-region or @data-entry-stream]"
_TRIGGER = "*[contains(@hx-get, '/__actions/')]"


def _page(
    path: str, data: dict[str, str] | None = None, *, stub_list: bool = False
) -> lxml.html.HtmlElement:
    request = make_request(path, data=data)
    config = STUB_CONFIG if stub_list else CREATING_CONFIG
    response = call_view(request, path, config=config)
    return lxml.html.fromstring(response.content.decode())


@pytest.mark.parametrize(
    ("actions", "offered"),
    [
        ([StubAddAction()], StubAddAction),
        ([], type(None)),
        ([StubAddAction(), StubImportAction()], type(None)),
        ([StubForbiddenAddAction()], type(None)),
        ([StubDisabledAddAction()], type(None)),
        ([StubRowAddAction()], type(None)),
        ([StubForbiddenAddAction(), StubAddAction()], StubAddAction),
    ],
    ids=[
        "one",
        "none",
        "two",
        "not-permitted",
        "disabled",
        "row-action",
        "one-of-two-permitted",
    ],
)
def test_create_action_is_the_only_one_that_adds_a_row(
    actions: list[PanelAction], offered: type[object]
) -> None:
    panel = bind_table_panel(StubCreatingTablePanel)
    assert isinstance(panel, StubCreatingTablePanel)
    panel.actions = actions

    assert type(panel.create_action) is offered


@pytest.mark.parametrize(
    ("path", "stub_list", "buttons"),
    [
        ("stubs", True, 2),
        ("creating-tabs", False, 2),
        ("creating-table", False, 2),
        ("creating-stream", False, 1),
    ],
    ids=["list-page", "list-tab", "table-panel", "entry-stream"],
)
def test_an_empty_table_offers_the_header_trigger_under_its_message(
    mock_site_context: Site, path: str, stub_list: bool, buttons: int
) -> None:
    root = _page(path, stub_list=stub_list)

    triggers = root.xpath(f"//{_TRIGGER}")
    under_message = root.xpath(f"{_REGION}//{_TRIGGER}")
    assert len(under_message) == buttons
    assert len(triggers) == buttons + 1
    assert len({trigger.get("hx-get") for trigger in triggers}) == 1
    assert [trigger.get("id") for trigger in under_message] == [None] * buttons
    ids = Counter(root.xpath("//@id"))
    assert [name for name, count in ids.items() if count > 1] == []


@pytest.mark.parametrize(
    "path", ["creating-table", "creating-stream"], ids=["table", "entry-stream"]
)
def test_only_the_header_trigger_takes_the_actions_own_id(
    mock_site_context: Site, monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    monkeypatch.setattr(StubAddAction, "trigger_id", "add-stub")

    root = _page(path)

    under_message = root.xpath(f"{_REGION}//{_TRIGGER}")
    assert under_message
    assert [trigger.get("id") for trigger in under_message] == [None] * len(
        under_message
    )
    assert len(root.xpath("//*[@id='add-stub']")) == 1


def test_a_search_with_no_match_offers_no_create_button(
    mock_site_context: Site,
) -> None:
    root = _page("creating-table", {"creating-q": "nobody"})

    assert root.xpath(f"{_REGION}//*[@data-clear-filters]")
    assert root.xpath(f"{_REGION}//{_TRIGGER}") == []


def test_rows_hidden_by_filter_defaults_offer_no_create_button(
    mock_site_context: Site,
) -> None:
    make_stub(kind="a")

    root = _page("defaulted-table")

    assert root.xpath(f"{_REGION}//*[@data-testid='table-reset']")
    assert root.xpath(f"{_REGION}//{_TRIGGER}") == []
