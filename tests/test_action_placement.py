"""Tests for which actions show as buttons, which go in the menu and which come
last."""

from __future__ import annotations

from typing import Literal

from panel_framework.action_placement import PlacedActions, place_actions
from panel_framework.actions import PanelAction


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
