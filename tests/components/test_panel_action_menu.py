"""Tests for the <c-panel-action-menu /> cotton component."""

from __future__ import annotations

import lxml.html

from tests.cotton_helpers import render_cotton


def test_items_written_in_the_slot_are_also_in_the_menu_shown_without_javascript() -> (
    None
):
    root = lxml.html.fromstring(
        render_cotton(
            '<c-panel-action-menu menu_key="row-1" aria_label="More actions">'
            '<c-panel-button dropdown="true" href="/edit/">Edit</c-panel-button>'
            "</c-panel-action-menu>"
        )
    )

    item = "//*[@role='menuitem' and @href='/edit/']"
    assert len(root.xpath(f"{item}[not(ancestor::noscript)]")) == 1
    assert len(root.xpath(f"//noscript//details{item}")) == 1
