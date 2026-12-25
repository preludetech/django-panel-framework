"""Shared browser assertions for panel_framework's Playwright tests."""

from __future__ import annotations

from playwright.sync_api import Locator, Page, expect


def expect_no_nested_panel(page: Page, name: str = "default") -> None:
    """Exactly one panel called `name`, holding no other <section>.

    An htmx swap that returned a whole panel into its own region would nest a
    second frame inside the first, and repeat on every swap.
    """
    panel = page.locator(f"[data-panel='{name}']")
    expect(panel).to_have_count(1)
    expect(panel.locator("section")).to_have_count(0)


# Every visible text node and control on the canvas with no box around it.
# A box is a card or boxed stat tile ([data-panel-box]); a raised surface
# (.panel-surface: a card, the header band, a dialog) counts too.
_LOOSE_CANVAS_CONTENT = """
() => {
    const boxed = (element) =>
        element.closest(
            "[data-panel-box], .panel-surface, dialog, template, script, style, noscript"
        ) !== null;
    const shown = (element) => {
        if (!element.checkVisibility({ visibilityProperty: true })) return false;
        const box = element.getBoundingClientRect();
        return box.width > 1 && box.height > 1;
    };
    const loose = [];
    for (const canvas of document.querySelectorAll(".panel-canvas")) {
        const walker = document.createTreeWalker(canvas, NodeFilter.SHOW_TEXT);
        for (let node = walker.nextNode(); node; node = walker.nextNode()) {
            const text = node.textContent.trim();
            const parent = node.parentElement;
            if (text && !boxed(parent) && shown(parent)) loose.push(text.slice(0, 80));
        }
        const controls = "button, a[href], input:not([type=hidden]), select, textarea, img, svg";
        for (const control of canvas.querySelectorAll(controls)) {
            if (boxed(control) || !shown(control)) continue;
            if (control.textContent.trim()) continue;
            loose.push(control.outerHTML.slice(0, 80));
        }
    }
    return [...new Set(loose)];
}
"""


def assert_canvas_holds_only_boxes(page: Page) -> None:
    """Nothing visible sits on the page canvas outside a box.

    A notice, a date line, a button or an empty state belongs inside the card
    it is about, never between or beside the cards.
    """
    loose = page.evaluate(_LOOSE_CANVAS_CONTENT)
    assert loose == [], f"content on the canvas outside any box: {loose}"


def expect_settled(page: Page) -> None:
    """No htmx request or swap is under way."""
    expect(page.locator(".htmx-request, .htmx-swapping, .htmx-settling")).to_have_count(
        0
    )


def assert_is_error_callout(alert: Locator) -> None:
    """`alert` is the request-error callout: toned text, with no box and no icon."""
    expect(alert).to_be_visible()
    is_holder, background, icons, colour, text_colour = alert.evaluate(
        """el => [
            el.hasAttribute("data-request-error"),
            getComputedStyle(el).backgroundColor,
            el.querySelectorAll("svg").length,
            getComputedStyle(el).color,
            (() => {
                const probe = el.parentElement.appendChild(document.createElement("i"));
                probe.style.color = "var(--color-on-surface)";
                const normal = getComputedStyle(probe).color;
                probe.remove();
                return normal;
            })(),
        ]"""
    )
    assert is_holder, "the alert is not the request-error callout"
    assert background == "rgba(0, 0, 0, 0)", "the error callout has a tint"
    assert icons == 0, "the error callout has an icon"
    assert colour != text_colour, "the error text is not in the error colour"


# A computed colour can be written as rgb(), oklch() or color(srgb ...), so it
# is painted and read back as bytes instead of parsed.
_PAINTED_RGB = """colour => {
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = 1;
    const context = canvas.getContext("2d");
    context.fillStyle = colour;
    context.fillRect(0, 0, 1, 1);
    return Array.from(context.getImageData(0, 0, 1, 1).data.slice(0, 3));
}"""


def _linear(channel: int) -> float:
    value = channel / 255
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


def contrast_with_white(page: Page, colour: str) -> float:
    """The WCAG contrast ratio of a computed CSS `colour` against white."""
    red, green, blue = (_linear(c) for c in page.evaluate(_PAINTED_RGB, colour))
    luminance = 0.2126 * red + 0.7152 * green + 0.0722 * blue
    return 1.05 / (luminance + 0.05)
