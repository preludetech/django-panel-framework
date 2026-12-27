"""Tests for which actions show as buttons, which go in the menu and which come
last."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Literal

import pytest

from django.test import RequestFactory

from panel_framework.action_placement import (
    PlacedActions,
    place_actions,
    render_row_actions,
)
from panel_framework.actions import PanelAction
from panel_framework.context import PanelContext
from panel_framework.views import SectionConfigBase


def _action(
    show: Literal["always", "menu"] = "always", *, destructive: bool = False
) -> PanelAction:
    action = PanelAction()
    action.show = show
    action.destructive = destructive
    return action


def test_an_always_action_past_the_limit_leads_the_menu() -> None:
    first, hidden, second, third = _action(), _action("menu"), _action(), _action()

    placed = place_actions([first, hidden, second, third], max_buttons=2)

    assert placed == PlacedActions(
        buttons=[first, second], menu=[third, hidden], destructive=[]
    )


def test_a_destructive_action_is_never_a_button_even_alone() -> None:
    delete = _action("always", destructive=True)

    placed = place_actions([delete], max_buttons=2)

    assert placed == PlacedActions(buttons=[], menu=[], destructive=[delete])


def test_no_limit_keeps_every_always_action_a_button() -> None:
    actions = [_action(), _action(), _action()]

    placed = place_actions(actions)

    assert placed == PlacedActions(buttons=actions, menu=[], destructive=[])


class _DialogTriggerAction(PanelAction):
    """Opens a dialog by naming the framework's dialog trigger, without
    subclassing ModalPanelAction."""

    label = "Archive"
    action_name = "archive"
    row_param = "pk"
    trigger_template_name = "panel_framework/partials/modal_trigger.html"


@pytest.mark.django_db
def test_the_dialog_trigger_opens_a_dialog_from_a_row_button_and_menu_item() -> None:
    """Both used to post at once, running the action with no confirmation."""
    in_menu = _DialogTriggerAction()
    in_menu.show = "menu"
    ctx = PanelContext(
        request=RequestFactory().get("/"),
        instance=None,
        base_url="/things",
        name="things",
        config=SectionConfigBase,
    )

    html = render_row_actions(
        ctx,
        [_DialogTriggerAction(), in_menu],
        SimpleNamespace(pk=1),
        "Thing",
        "thing-1",
        "post-form",
    )

    assert "hx-post" not in html
    # The button, the menu item, and the menu item's copy for no JavaScript.
    assert html.count('aria-haspopup="dialog"') == 3
