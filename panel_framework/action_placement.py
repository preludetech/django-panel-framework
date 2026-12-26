"""Where a row's or a header's actions show, and how they are drawn."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from django.template.loader import render_to_string
from django.utils.safestring import SafeString, mark_safe

from panel_framework.actions import FRAMEWORK_TRIGGER_TEMPLATES, PanelAction
from panel_framework.context import PanelContext

__all__ = [
    "MAX_ROW_BUTTONS",
    "PlacedActions",
    "place_actions",
    "render_header_actions",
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


def _row_button(
    action: PanelAction, ctx: PanelContext, row: object, row_label: str
) -> dict[str, object]:
    """What `row_actions.html` needs for one button: the drawn `html` of an
    action with its own trigger template, else the trigger's context."""
    context = action.get_row_trigger_context(ctx, row, row_label)
    if action.trigger_template_name not in FRAMEWORK_TRIGGER_TEMPLATES:
        return {"html": render_trigger(action, ctx, context)}
    return {**context, "opens_dialog": action.opens_dialog}


def _menus(
    placed: PlacedActions,
    ctx: PanelContext,
    context_for: Callable[[PanelAction], dict[str, object]],
    form_id: str,
) -> dict[str, list[SafeString]]:
    """The drawn items of one menu, as `c-panel-action-menu` takes them.
    `context_for` gives an action's trigger context where the menu is."""

    def items(actions: list[PanelAction], tone: str) -> list[SafeString]:
        return [
            render_to_string(
                action.get_menu_item_template_name(),
                {**context_for(action), "tone": tone, "form_id": form_id},
                request=ctx.request,
            )
            for action in actions
        ]

    return {
        "menu_items": items(placed.menu, ""),
        "destructive_items": items(placed.destructive, "error"),
    }


def render_row_actions(
    ctx: PanelContext,
    actions: Sequence[PanelAction],
    row: object,
    row_label: str,
    menu_key: str,
    form_id: str,
) -> SafeString:
    """The buttons and menu one row draws for those of `actions` that act on it
    and are offered for it, empty when there are none. `menu_key` names the
    row's menu wherever the row is drawn. `form_id` is the form a button or menu
    item that posts submits."""
    offered = [
        action
        for action in actions
        if action.acts_on(row) and action.is_offered_for_row(ctx, row)
    ]
    if not offered:
        return mark_safe("")
    placed = place_actions(offered, max_buttons=MAX_ROW_BUTTONS)
    context: dict[str, object] = {
        "buttons": [
            _row_button(action, ctx, row, row_label) for action in placed.buttons
        ],
        **_menus(
            placed,
            ctx,
            lambda action: action.get_row_trigger_context(ctx, row, row_label),
            form_id,
        ),
        "menu_key": menu_key,
        "menu_label": f"More actions for {row_label}",
        "form_id": form_id,
    }
    return render_to_string(
        "panel_framework/partials/row_actions.html", context, request=ctx.request
    )


def render_header_actions(
    actions: Sequence[PanelAction], ctx: PanelContext, menu_key: str
) -> SafeString:
    """The buttons and More menu a page or panel header draws for `actions`,
    empty when there are none, so that the header's slot stays empty. `menu_key`
    names the menu, and the form its posting items submit."""
    if not actions:
        return mark_safe("")
    placed = place_actions(actions)
    form_id = f"{menu_key}-post-form"
    context: dict[str, object] = {
        "buttons": [
            render_trigger(
                action,
                ctx,
                {"trigger_id": action.trigger_id, **action.get_trigger_context(ctx)},
            )
            for action in placed.buttons
        ],
        **_menus(placed, ctx, lambda action: action.get_trigger_context(ctx), form_id),
        "menu_key": menu_key,
        "form_id": form_id,
    }
    return render_to_string(
        "panel_framework/partials/header_actions.html", context, request=ctx.request
    )
