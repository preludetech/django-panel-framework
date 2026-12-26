"""Where a row's or a header's actions show, and how they are drawn."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from django.template.loader import render_to_string
from django.utils.safestring import SafeString, mark_safe

from panel_framework.actions import PanelAction
from panel_framework.context import PanelContext

__all__ = [
    "MAX_ROW_BUTTONS",
    "PlacedActions",
    "place_actions",
    "render_row_actions",
    "render_trigger",
]

#: How many actions a table row shows as buttons. The others go in its menu.
MAX_ROW_BUTTONS = 2


@dataclass(frozen=True)
class PlacedActions:
    buttons: list[PanelAction]
    menu: list[PanelAction]
    #: Drawn after `menu`, below a divider when `menu` has an item.
    destructive: list[PanelAction]


def place_actions(
    actions: Sequence[PanelAction], *, max_buttons: int | None = None
) -> PlacedActions:
    """Splits `actions`, in order, into buttons and menu items. Buttons past
    `max_buttons` come first in the menu. None sets no limit."""
    kept = [action for action in actions if not action.destructive]
    always = [action for action in kept if action.show == "always"]
    buttons = always if max_buttons is None else always[:max_buttons]
    return PlacedActions(
        buttons=buttons,
        menu=always[len(buttons) :]
        + [action for action in kept if action.show == "menu"],
        destructive=[action for action in actions if action.destructive],
    )


def render_trigger(
    action: PanelAction, ctx: PanelContext, context: dict[str, object]
) -> SafeString:
    """The action's own trigger template, drawn with `context`."""
    return render_to_string(action.trigger_template_name, context, request=ctx.request)


def _menu_item(
    action: PanelAction,
    ctx: PanelContext,
    row: object,
    row_label: str,
    tone: str,
) -> SafeString:
    return render_to_string(
        action.get_menu_item_template_name(),
        {**action.get_row_trigger_context(ctx, row, row_label), "tone": tone},
        request=ctx.request,
    )


def render_row_actions(
    ctx: PanelContext,
    actions: Sequence[PanelAction],
    row: object,
    row_label: str,
    menu_key: str,
) -> SafeString:
    """The buttons and menu one row draws for `actions`, empty when there are
    none. `menu_key` names the row's menu wherever the row is drawn."""
    if not actions:
        return mark_safe("")
    placed = place_actions(actions, max_buttons=MAX_ROW_BUTTONS)
    context: dict[str, object] = {
        "buttons": [
            {
                **action.get_row_trigger_context(ctx, row, row_label),
                "opens_dialog": action.opens_dialog,
            }
            for action in placed.buttons
        ],
        "menu_items": [
            _menu_item(action, ctx, row, row_label, "") for action in placed.menu
        ],
        "destructive_items": [
            _menu_item(action, ctx, row, row_label, "error")
            for action in placed.destructive
        ],
        "menu_key": menu_key,
        "menu_label": f"More actions for {row_label}",
    }
    return render_to_string(
        "panel_framework/partials/row_actions.html", context, request=ctx.request
    )
