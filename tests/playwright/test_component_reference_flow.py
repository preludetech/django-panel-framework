"""Browser flow for the component reference page.

The isolated test URLconf carries no allauth login page, so the flow cannot
drive a UI login. A `Client` signs in server-side and its session cookie is
added to this test's browser context only; nothing is shared between tests.
"""

from __future__ import annotations

import io
import re

import pytest
import pytest_django.live_server_helper
from PIL import Image
from playwright.sync_api import Locator, Page, expect

from django.contrib.sites.models import Site

from tests.playwright.assertions import contrast_with_white
from tests.playwright.helpers import (
    QA_VIEWPORTS,
    assert_no_horizontal_overflow,
    sign_in_as_staff,
)

pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]

_PHONE_MAX_WIDTH = 640
# "plain" is `.panel-btn` with no variant class.
_BUTTON_VARIANTS = (
    "plain",
    "primary",
    "secondary",
    "ghost",
    "link",
    "accent",
    "success",
    "error",
)
_RGB_PATTERN = re.compile(r"rgb\((\d+), (\d+), (\d+)\)")

_RESOLVE_COLOUR = """(token) => {
    const probe = document.createElement('div');
    probe.style.backgroundColor = `var(${token})`;
    document.body.appendChild(probe);
    const colour = getComputedStyle(probe).backgroundColor;
    probe.remove();
    return colour;
}"""


_RESOLVE_TEXT_COLOUR = """() => {
    const probe = document.createElement('div');
    probe.style.color = 'var(--color-on-surface)';
    document.body.appendChild(probe);
    const colour = getComputedStyle(probe).color;
    probe.remove();
    return colour;
}"""


_MEASURE_BUTTON_HEIGHTS = """(variants) => {
    const heights = {};
    const host = document.createElement('div');
    document.body.appendChild(host);
    for (const size of ['', 'panel-btn-sm']) {
        for (const variant of variants) {
            const button = document.createElement('button');
            const modifier = variant === 'plain' ? '' : `panel-btn-${variant}`;
            button.className = `panel-btn ${modifier} ${size}`;
            button.textContent = 'Label';
            host.appendChild(button);
            heights[`${size || 'full'} ${variant}`] =
                button.getBoundingClientRect().height;
        }
    }
    host.remove();
    return heights;
}"""


def _text_colour(element: Locator) -> str:
    return element.evaluate("el => getComputedStyle(el).color")


def _marker(element: Locator) -> str:
    return element.evaluate("el => getComputedStyle(el).listStyleType")


def _check_callout_paragraphs_take_the_callout_colour(page: Page) -> None:
    """A host's base paragraph colour once overrode the tone a callout's text
    inherits, so a message wrapped in a <p> was drawn as normal text."""
    button = page.locator("#callout-action button")
    button_colour = _text_colour(button)
    host_style = page.add_style_tag(
        content="@layer base { p { color: rgb(26, 35, 50); } }"
    )
    for example in ("#callout-list", "#callout-action"):
        callout = page.locator(f"{example} [data-tone]")
        paragraph = callout.locator("p")
        assert _text_colour(paragraph) == _text_colour(callout), example
    assert _text_colour(button) == button_colour
    host_style.evaluate("el => el.remove()")


def _check_delete_list_keeps_its_own_indent(page: Page) -> None:
    """A host's base list margin once pushed the delete dialog's list of what else
    goes further in than its own padding."""
    host_style = page.add_style_tag(
        content="@layer base { ul { margin-left: 1.5rem; } }"
    )
    cascade_list = page.locator("#delete-dialog-refused [data-modal-scroll] ul")
    margin = cascade_list.evaluate("el => getComputedStyle(el).marginLeft")
    assert margin == "0px"
    host_style.evaluate("el => el.remove()")


def _check_callouts_in_a_card(page: Page) -> None:
    text_colour = page.evaluate(_RESOLVE_TEXT_COLOUR)
    for tone in ("error", "warning", "info", "success"):
        plain, titled = page.locator(f"#callout-{tone} [data-tone]").all()
        tone_colour = _text_colour(plain)
        assert contrast_with_white(page, tone_colour) >= 4.5, tone
        assert _text_colour(titled.locator("strong")) == tone_colour, tone
        assert _text_colour(titled) == text_colour, tone
        assert tone_colour != text_colour, tone

    # A list of two or more keeps its markers; a list left with one item loses
    # its marker and its indent.
    items = page.locator("#callout-list li")
    assert _marker(items.first) == "disc"
    items.last.evaluate("el => el.remove()")
    assert _marker(items.first) == "none"
    indent = page.locator("#callout-list ul").evaluate(
        "el => getComputedStyle(el).paddingLeft"
    )
    assert indent == "0px"

    button = page.locator("#callout-action button").bounding_box()
    text = page.locator("#callout-action p").bounding_box()
    assert button is not None
    assert text is not None
    assert button["y"] >= text["y"] + text["height"]

    # A host's error colour can be too pale for small text as it stands.
    page.evaluate(
        "document.documentElement.style.setProperty('--color-error', '#E8553D')"
    )
    error_text = _text_colour(page.locator("#callout-error [data-tone]").first)
    assert contrast_with_white(page, error_text) >= 4.5
    page.evaluate("document.documentElement.style.removeProperty('--color-error')")


def _check_text_callouts(page: Page) -> None:
    for tone in ("error", "warning", "info", "success"):
        icon = page.locator(f'#callout-text [data-tone="{tone}"] svg').first
        assert contrast_with_white(page, _text_colour(icon)) >= 4.5, (
            f"{tone} icon contrast"
        )

    page.set_viewport_size(QA_VIEWPORTS[0])
    wrapped = page.locator("#callout-text-two-lines [data-tone]")
    line_height = wrapped.evaluate("el => parseFloat(getComputedStyle(el).lineHeight)")
    paragraph = wrapped.bounding_box()
    icon_box = wrapped.locator("svg").bounding_box()
    words = wrapped.locator("span").bounding_box()
    assert paragraph is not None
    assert icon_box is not None
    assert words is not None
    assert words["height"] >= 2 * line_height, "the message wraps"
    icon_middle = icon_box["y"] + icon_box["height"] / 2
    assert abs(icon_middle - (paragraph["y"] + line_height / 2)) <= 1, (
        "the icon is centred on the first line"
    )
    assert words["x"] >= icon_box["x"] + icon_box["width"], (
        "the words sit beside the icon"
    )

    footer = page.locator("#callout-text-footer-long footer")
    callout = footer.locator("[data-tone]").bounding_box()
    button = footer.get_by_role("button", name="Save").bounding_box()
    assert callout is not None
    assert button is not None
    assert button["y"] >= callout["y"] + callout["height"], (
        "the long callout sits above the button"
    )

    beside = page.locator("#callout-text-footer-short footer")
    callout = beside.locator("[data-tone]").bounding_box()
    button = beside.get_by_role("button", name="Save").bounding_box()
    assert callout is not None
    assert button is not None
    assert callout["x"] + callout["width"] <= button["x"], (
        "the short callout sits left of the button"
    )
    callout_middle = callout["y"] + callout["height"] / 2
    assert abs(callout_middle - (button["y"] + button["height"] / 2)) <= 1, (
        "the short callout and the button are centred on each other"
    )
    assert_no_horizontal_overflow(page)


def _check_avatar_fallback_icon_scales_with_its_circle(page: Page) -> None:
    """The icon that stands in for initials stayed 16px in a 128px circle."""
    icons = page.locator("#avatar-chip-fallback-icon svg").all()
    widths = [
        icon.evaluate(
            "el => [el.closest('.rounded-full').getBoundingClientRect().width,"
            " el.getBoundingClientRect().width]"
        )
        for icon in icons
    ]
    # [circle, icon] for the default, sm, lg and xl sizes.
    assert widths == [[32, 16], [24, 16], [52, 24], [128, 64]]


def _token_colour(page: Page, token: str) -> tuple[int, ...]:
    match = _RGB_PATTERN.match(page.evaluate(_RESOLVE_COLOUR, token))
    assert match is not None
    return tuple(int(part) for part in match.groups())


def _check_editor_widgets(page: Page) -> None:
    page.set_viewport_size(QA_VIEWPORTS[0])
    example = page.locator("#editor-widgets-live")
    alignment = example.get_by_role("group", name="Alignment")
    status = example.locator("[data-live-status]")
    title = example.get_by_role("textbox", name="Title")
    title_count = example.locator("[data-count]").first

    title.focus()
    title.press("End")
    with page.expect_response("**?example=editor-widgets") as by_typing:
        page.keyboard.type("!!!")
    assert by_typing.value.status == 204
    expect(title_count).to_have_text("1 character over the limit of 60")

    description = example.get_by_role("textbox", name="Description")
    description.click()
    with page.expect_response("**?example=editor-widgets") as by_text_box:
        description.fill("Doors open at 10:00.")
    assert by_text_box.value.status == 204
    expect(example.locator("[data-count]").nth(1)).to_have_text("20 of 200 characters")

    alignment.get_by_role("radio", name="Left").focus()
    with page.expect_response("**?example=editor-widgets") as by_keyboard:
        page.keyboard.press("ArrowRight")
    assert by_keyboard.value.status == 204
    expect(alignment.get_by_role("radio", name="Centre")).to_be_checked()
    expect(status).to_have_text("Saved")

    segment = alignment.locator("label").filter(has_text="Right")
    with page.expect_response("**?example=editor-widgets") as by_mouse:
        segment.click()
    assert by_mouse.value.status == 204
    expect(alignment.get_by_role("radio", name="Right")).to_be_checked()

    background = example.get_by_role("group", name="Background colour")
    background.get_by_role("radio", name="Plum").focus()
    with page.expect_response("**?example=editor-widgets") as by_swatch_key:
        page.keyboard.press("ArrowRight")
    assert by_swatch_key.value.status == 204
    expect(background.get_by_role("radio", name="Coral")).to_be_checked()
    with page.expect_response("**?example=editor-widgets") as by_swatch:
        background.locator("label").filter(has_text="Sand").click()
    assert by_swatch.value.status == 204
    expect(background.get_by_role("radio", name="Sand")).to_be_checked()
    with page.expect_response("**?example=editor-widgets") as by_colour:
        background.get_by_label("Custom colour").fill("#3a5f0b")
    assert by_colour.value.status == 204
    expect(background.get_by_role("radio", name="Custom", exact=True)).to_be_checked()

    position = example.get_by_role("group", name="Text position")
    position.get_by_role("radio", name="Bottom left").focus()
    with page.expect_response("**?example=editor-widgets") as by_arrow:
        page.keyboard.press("ArrowUp")
    assert by_arrow.value.status == 204
    expect(position.get_by_role("radio", name="Middle left")).to_be_checked()
    with page.expect_response("**?example=editor-widgets") as by_cell:
        position.locator("label").filter(has_text="Top right").click()
    assert by_cell.value.status == 204
    expect(position.get_by_role("radio", name="Top right")).to_be_checked()

    size = example.get_by_role("slider", name="Text size")
    size.focus()
    with page.expect_response("**?example=editor-widgets") as by_slider_key:
        page.keyboard.press("ArrowRight")
    assert by_slider_key.value.status == 204
    expect(size).to_have_attribute("aria-valuetext", "60 px")
    with page.expect_response("**?example=editor-widgets") as by_track:
        # A press on the track's far end takes the thumb there.
        box = size.bounding_box()
        assert box is not None
        size.click(position={"x": box["width"] - 1, "y": box["height"] / 2})
    assert by_track.value.status == 204
    expect(size).to_have_attribute("aria-valuetext", "96 px")
    assert_no_horizontal_overflow(page)


def _check_tile_picker(page: Page) -> None:
    page.set_viewport_size(QA_VIEWPORTS[0])
    single = page.locator("#tile-picker-single")
    ridge = single.get_by_role("button", name="Mountain ridge")
    city = single.get_by_role("button", name="City at night")
    expect(ridge).to_have_attribute("aria-pressed", "true")

    city.focus()
    page.keyboard.press("Enter")
    expect(city).to_have_attribute("aria-pressed", "true")
    expect(ridge).to_have_attribute("aria-pressed", "false")
    city.click()
    expect(city).to_have_attribute("aria-pressed", "false")

    required = page.locator("#tile-picker-refused")
    pools = required.get_by_role("button", name="Tide pools")
    pools.click()
    pools.focus()
    page.keyboard.press("Space")
    expect(pools).to_have_attribute("aria-pressed", "true")
    assert_no_horizontal_overflow(page)


def _check_tile_layout(page: Page) -> None:
    page.set_viewport_size(QA_VIEWPORTS[0])
    example = page.locator("#data-table-tile-layout")
    tiles = example.locator("[data-table-tiles] > li")
    switch = example.get_by_role("group", name="Layout")

    switch.get_by_role("link", name="Table").focus()
    page.keyboard.press("Enter")
    expect(tiles).to_have_count(0)
    expect(example.locator("tbody tr")).to_have_count(3)
    expect(switch.get_by_role("link", name="Table")).to_be_focused()

    page.set_viewport_size(QA_VIEWPORTS[-1])
    switch.get_by_role("link", name="Tiles").click()
    expect(tiles).to_have_count(3)
    expect(switch.get_by_role("link", name="Tiles")).to_be_focused()
    assert_no_horizontal_overflow(page)

    # Its tick boxes work by keyboard and by mouse, and the bulk action is
    # answered without opening a dialog.
    bar = example.locator("[data-total-count]")
    boxes = tiles.get_by_role("checkbox")
    boxes.first.focus()
    page.keyboard.press("Space")
    expect(boxes.first).to_be_checked()
    boxes.nth(1).click()
    expect(bar).to_contain_text("2 selected")
    with page.expect_response(lambda response: response.status == 204):
        bar.get_by_role("button", name="Archive").click()
    expect(page.locator("#app-modal")).to_be_hidden()
    assert_no_horizontal_overflow(page)


def test_component_reference_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    sign_in_as_staff(page, live_server)

    page.goto(f"{live_server.url}/test-panel/components/")

    # A rejected cookie would land on the admin login instead.
    expect(page).to_have_url(re.compile(r"/test-panel/components/$"))
    # The entry stream example sits far down the page, which must not scroll to
    # it as it starts. Its button for new entries loses its cloak once it has.
    stream = page.locator("#entry-stream-default")
    expect(stream.locator("[data-entry-stream-new]")).not_to_have_attribute(
        "x-cloak", ""
    )
    expect(stream).not_to_be_in_viewport()

    show_more = stream.locator("[data-entry-toggle]")
    full_text = stream.locator("[data-entry-full]")
    expect(full_text).to_be_hidden()
    show_more.click()
    expect(show_more).to_have_attribute("aria-expanded", "true")
    expect(full_text).to_be_visible()

    _check_callout_paragraphs_take_the_callout_colour(page)
    _check_callouts_in_a_card(page)
    _check_delete_list_keeps_its_own_indent(page)
    _check_text_callouts(page)
    _check_avatar_fallback_icon_scales_with_its_circle(page)
    _check_editor_widgets(page)
    _check_tile_picker(page)
    _check_tile_layout(page)

    # The progress bar's fill is the primary colour, not the browser default.
    # Chromium drops a whole CSS rule when one selector in a list uses an
    # unknown pseudo-element, and getComputedStyle does not resolve the native
    # <progress> shadow pseudo-elements, so this samples the painted pixel.
    progress = page.locator("#progress-bar-default progress")
    expect(progress).to_be_visible()
    # The example renders at 42%, so the left edge sits inside the fill.
    image = Image.open(io.BytesIO(progress.screenshot())).convert("RGB")
    left_edge_pixel = image.getpixel((2, image.size[1] // 2))
    assert left_edge_pixel == _token_colour(page, "--color-primary")

    # The empty end of the track differs from surface-2. A host may paint a hovered
    # table row that colour, which would hide an empty bar.
    track_pixel = image.getpixel((image.size[0] - 4, image.size[1] // 2))
    assert track_pixel != _token_colour(page, "--color-surface-2")

    # A progress bar inside a stat tile keeps a usable width. The global `dl`
    # rule's `align-items: baseline` once collapsed it to nothing.
    tile_progress = page.locator("#stat-tile-with-progress progress")
    expect(tile_progress).to_be_visible()
    box = tile_progress.bounding_box()
    assert box is not None
    assert box["width"] > 50

    # In a narrow container the file card's button wraps below the name, which keeps
    # a readable width.
    narrow_card = page.locator("#file-card-default [data-file-card]").filter(
        has_text="Programme for the autumn gathering"
    )
    name_box = narrow_card.locator("p").first.bounding_box()
    button_box = narrow_card.locator("a").bounding_box()
    assert name_box is not None
    assert button_box is not None
    assert name_box["width"] > 120
    assert button_box["y"] >= name_box["y"] + name_box["height"]

    # Buttons of one size are one height whatever their variant: the secondary
    # outline is drawn inside its box instead of adding to it.
    page.set_viewport_size({"width": 1920, "height": 1080})
    heights = page.evaluate(_MEASURE_BUTTON_HEIGHTS, list(_BUTTON_VARIANTS))
    for size in ("full", "panel-btn-sm"):
        of_size = {name: heights[f"{size} {name}"] for name in _BUTTON_VARIANTS}
        assert of_size == dict.fromkeys(_BUTTON_VARIANTS, of_size["primary"])

    # Form controls, h3 headings and table row rules are styled by the shell's
    # own base layer: an input once had no border or padding, its label sat
    # beside it, an h3 rendered at body weight and body rows had no rule.
    page.set_viewport_size({"width": 1920, "height": 1080})
    reason_field = page.locator("#reason-dialog-required").locator("[name=reason]")
    reason_label = page.locator("#reason-dialog-required label").first
    field_style = reason_field.evaluate(
        "el => { const s = getComputedStyle(el);"
        " return [s.borderTopWidth, s.paddingTop, s.display]; }"
    )
    assert field_style[0] != "0px"
    assert field_style[1] != "0px"
    assert reason_label.evaluate("el => getComputedStyle(el).display") == "block"
    label_box = reason_label.bounding_box()
    field_box = reason_field.bounding_box()
    assert label_box is not None
    assert field_box is not None
    assert label_box["y"] + label_box["height"] <= field_box["y"] + 1
    heading_weight = page.locator("#page-header-level-3 h3").evaluate(
        "el => getComputedStyle(el).fontWeight"
    )
    assert int(heading_weight) >= 600
    body_row = page.locator("#data-table-child-rows tbody tr").first
    assert body_row.evaluate("el => getComputedStyle(el).borderBottomWidth") != "0px"

    # A short table with cards shows them on a phone and the table when wide.
    cards = page.locator("#table-cards [data-row-cards]")
    static_table = page.locator("#table-cards table")
    expect(static_table).to_be_visible()
    expect(cards).to_be_hidden()
    page.set_viewport_size(QA_VIEWPORTS[0])
    expect(cards).to_be_visible()
    expect(static_table).to_be_hidden()

    # With forced colours on, the status badge and the progress bar keep an edge.
    page.emulate_media(forced_colors="active")
    for edged in (page.locator("#status-badge-success [data-tone]"), progress):
        expect(edged).not_to_have_css("border-top-width", "0px")
    page.emulate_media(forced_colors="null")

    # The child-rows example's chevron closes and opens the rows under it.
    page.set_viewport_size(QA_VIEWPORTS[2])
    child_table = page.locator("#data-table-child-rows table")
    group_chevron = child_table.get_by_role("button", name="Handbook", exact=True)
    nested_row = child_table.get_by_text("Welcome")
    expect(nested_row).to_be_visible()
    group_chevron.click()
    expect(group_chevron).to_have_attribute("aria-expanded", "false")
    expect(nested_row).to_be_hidden()
    group_chevron.click()
    expect(group_chevron).to_have_attribute("aria-expanded", "true")
    expect(nested_row).to_be_visible()

    # The reorderable example moves its rows and cards, and saves nothing.
    example = page.locator("#data-table-reorder")
    rows = example.locator("tbody tr[data-sortable-item]")
    names = [row.get_attribute("data-sortable-label") for row in rows.all()]
    posts: list[str] = []
    page.on("request", lambda r: posts.append(r.url) if r.method == "POST" else None)
    handle = example.get_by_role("button", name="Reorder Annual review")
    # A drag near an edge of the window scrolls the page, which would move the rows
    # away from the places measured here.
    handle.evaluate("el => el.scrollIntoView({ block: 'center', behavior: 'instant' })")
    grip = handle.bounding_box()
    first = rows.first.bounding_box()
    assert grip is not None
    assert first is not None
    x = grip["x"] + grip["width"] / 2
    page.mouse.move(x, grip["y"] + grip["height"] / 2)
    page.mouse.down()
    page.mouse.move(x, first["y"] + 2, steps=8)
    page.mouse.up()
    moved = [names[2], names[0], names[1]]
    for place, name in enumerate(moved):
        expect(rows.nth(place)).to_have_attribute("data-sortable-label", name)
    expect(example.locator("[data-sortable-disabled], [aria-busy]")).to_have_count(0)

    page.set_viewport_size(QA_VIEWPORTS[0])
    cards = example.locator("li[data-sortable-item]")
    down = example.get_by_role("button", name=f"Move {names[0]} down")
    up = example.get_by_role("button", name=f"Move {names[0]} up")
    expect(up).to_be_disabled()
    down.click()
    expect(cards.nth(1)).to_have_attribute("data-sortable-label", names[0])
    expect(up, "no longer first, so it can go up").to_be_enabled()
    down.click()
    expect(down, "now last").to_be_disabled()
    up.click()
    up.click()
    expect(cards.first).to_have_attribute("data-sortable-label", names[0])
    expect(up).to_be_disabled()
    assert posts == []

    # The reorderable list moves by keyboard and by its buttons at phone width,
    # and saves nothing.
    entry_list = page.locator("#editable-list-reorder")
    entries = entry_list.locator("li[data-sortable-item]")
    first_title = entries.first.get_attribute("data-entry-title")
    assert first_title is not None
    entry_handle = entries.first.locator("[data-sortable-handle]")
    entry_handle.focus()
    entry_handle.press("Space")
    entry_handle.press("ArrowDown")
    entry_handle.press("Space")
    expect(entries.nth(1)).to_have_attribute("data-entry-title", first_title)
    expect(entries.nth(1).locator("[data-sortable-handle]")).to_be_focused()
    entries.nth(1).locator('[data-direction="up"]').click()
    expect(entries.first).to_have_attribute("data-entry-title", first_title)
    assert posts == []

    for viewport in QA_VIEWPORTS:
        page.set_viewport_size(viewport)
        assert_no_horizontal_overflow(page)
        if viewport["width"] >= _PHONE_MAX_WIDTH:
            continue

        # Below md the row's link stretches over the whole <li> via ::after,
        # so the reason text is not the topmost element at its own point;
        # force skips the obscured-element check, which is the tap-target
        # behaviour being proved.
        page.locator("#attention-list-default li").first.get_by_text(
            "4 days idle"
        ).click(force=True)
        expect(page).to_have_url(re.compile(r"#attention-row-target$"))

        header = page.locator("#page-header-with-actions")
        heading_box = header.locator("h1").bounding_box()
        action_box = header.get_by_role("link", name="Add learner").bounding_box()
        assert heading_box is not None
        assert action_box is not None
        assert action_box["y"] > heading_box["y"] + heading_box["height"]
