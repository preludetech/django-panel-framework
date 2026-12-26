"""Browser flows for what a page shows while a navigation is in flight."""

from __future__ import annotations

import re
from collections.abc import Callable

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Locator, Page, ViewportSize, expect

from django.contrib.sites.models import Site
from django.urls import reverse

from tests.helpers import make_stub
from tests.playwright.assertions import expect_settled
from tests.playwright.helpers import (
    NAVIGATION_AREA_ICON,
    NAVIGATION_LOADING,
    NAVIGATION_PENDING,
    QA_VIEWPORTS,
    HeldRoutes,
    assert_no_horizontal_overflow,
    panel_path,
    resize_viewport,
    sign_in_as_staff,
    stop_clock,
)
from tests.stub_panels import StubDataTable

# transaction=True: the live server reads the rows on another connection.
pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]

_DEFAULT_VIEWPORT: ViewportSize = {"width": 1280, "height": 720}
_POLL_HEADER = "x-panel-poll-marker"
_EVENT_REFRESH_HEADER = "x-panel-event-refresh"
_SPINNER = "[data-navigation-control-spinner]"
_AREA_SPINNER = "[data-navigation-area-spinner]"
_SLOW_DELAY_MS = 300
# Notes when the clicked link was clicked, when any element went busy and what
# the announcer was given to say. Every node it watches outlives a navigation.
_RECORD = """() => {
    window.recorded = { clickedAt: null, busyAt: [], announced: [] };
    document.addEventListener(
        "click",
        () => { window.recorded.clickedAt = performance.now(); },
        { capture: true, once: true },
    );
    new MutationObserver((changes) => {
        for (const { target } of changes) {
            if (target.getAttribute("aria-busy") === "true") {
                window.recorded.busyAt.push(performance.now());
            }
        }
    }).observe(document.body, { subtree: true, attributeFilter: ["aria-busy"] });
    const announcer = document.getElementById("scope-announcer");
    new MutationObserver(() => {
        if (announcer.textContent) window.recorded.announced.push(announcer.textContent);
    }).observe(announcer, { childList: true });
}"""
# The boxes of everything in the area but the two spinners.
_CONTENT_BOXES = """(area) => [...area.querySelectorAll("*")]
    .filter((element) => !element.closest(
        "[data-navigation-area-spinner], [data-navigation-control-spinner]"))
    .map((element) => {
        const { x, y, width, height } = element.getBoundingClientRect();
        return { x, y, width, height };
    })"""
_TAKES_CLICK = """(element) => {
    element.scrollIntoView({ block: "center" });
    const { x, y, width, height } = element.getBoundingClientRect();
    return element.contains(document.elementFromPoint(x + width / 2, y + height / 2));
}"""
# Whether the menu is drawn over the area spinner when the spinner is moved onto
# it, and the spinner over the list where it rests, the menu aside. A hit test skips what takes
# no pointer events, so everything takes them while it runs.
_SPINNER_STACKING = """(menu) => {
    const spinner = document.querySelector("[data-navigation-area-spinner]");
    const disc = spinner.firstElementChild;
    const centre = (element) => {
        const { x, y, width, height } = element.getBoundingClientRect();
        return [x + width / 2, y + height / 2];
    };
    const style = document.head.appendChild(document.createElement("style"));
    style.textContent = "* { pointer-events: auto !important; }";
    menu.style.visibility = "hidden";
    const spinnerOverList = spinner.contains(document.elementFromPoint(...centre(disc)));
    menu.style.visibility = "";
    const [menuX, menuY] = centre(menu);
    const [discX, discY] = centre(disc);
    disc.style.translate = `${menuX - discX}px ${menuY - discY}px`;
    const menuOverSpinner = menu.contains(document.elementFromPoint(menuX, menuY));
    disc.style.translate = "";
    style.remove();
    return { menuOverSpinner, spinnerOverList };
}"""
# The opacity an element is seen at: its own times every ancestor's.
_SEEN_OPACITY = """(element) => {
    let opacity = 1;
    for (let node = element; node; node = node.parentElement) {
        opacity *= Number(getComputedStyle(node).opacity);
    }
    return opacity;
}"""
# How far below the foot of the area's toolbar, or else the top of the layer that
# holds it, the disc starts, in rem.
_SPINNER_CLEARANCE = """(disc) => {
    const layer = disc.parentElement;
    const toolbar = layer.parentElement.querySelector(":scope > [data-navigation-keep]");
    const edge = toolbar
        ? toolbar.getBoundingClientRect().bottom
        : layer.getBoundingClientRect().top;
    const rem = parseFloat(getComputedStyle(document.documentElement).fontSize);
    return (disc.getBoundingClientRect().top - edge) / rem;
}"""
# How far above the end of the layer that holds it the disc ends, in rem.
_SPINNER_ROOM_BELOW = """(disc) => {
    const rem = parseFloat(getComputedStyle(document.documentElement).fontSize);
    const end = disc.parentElement.getBoundingClientRect().bottom;
    return (end - disc.getBoundingClientRect().bottom) / rem;
}"""
_FOCUSED = """() => {
    const element = document.activeElement;
    return [element.tagName, element.id, element.getAttribute("href"),
            element.getAttribute("aria-label")];
}"""
_BOXES = """(elements) => elements.map((element) => {
    const { x, y, width, height } = element.getBoundingClientRect();
    return { x, y, width, height };
})"""


def _url(
    live_server: pytest_django.live_server_helper.LiveServer, name: str, path: str
) -> str:
    return live_server.url + panel_path(name, path)


def _check_pending_until_the_response_lands(
    page: Page,
    control: Locator,
    neighbours: Locator,
    held_path: str,
    step: str,
    *,
    while_held: tuple[dict[str, int], ...] = (),
    menu: Locator | None = None,
    menu_over_list: bool = False,
    in_icons_place: bool = False,
) -> None:
    """Click `control` with its response held, then let the response land."""
    held = HeldRoutes(page, f"**{held_path}")
    control.scroll_into_view_if_needed()
    before = neighbours.evaluate_all(_BOXES)

    control.click()
    held.wait_for_count(1)

    expect(
        page.locator(NAVIGATION_PENDING), f"{step}: one control is pending"
    ).to_have_count(1)
    expect(control.locator(_SPINNER), f"{step}: it shows a spinner").to_be_visible()
    # A host's icon may carry the `inline` utility, which beats any display the
    # package gives it, and an inline icon sits below the middle of the label.
    icon = control.locator(f"{_SPINNER} > *")
    icon.evaluate("(element) => { element.style.display = 'inline'; }")
    expect(icon, f"{step}: an inline icon is still a box").to_have_css(
        "display", "block"
    )
    assert neighbours.evaluate_all(_BOXES) == before, f"{step}: a neighbour moved"
    expect(control, f"{step}: focus stays on the control").to_be_focused()
    if in_icons_place:
        expect(control, f"{step}: placement").to_have_attribute(
            "data-navigation-pending", "icon"
        )
        own_icon = control.locator(":scope > :not([data-navigation-control-spinner])")
        expect(own_icon, f"{step}: the icon gives way").to_have_css("opacity", "0")
        # With no spinner to stand in for it, the icon stays.
        control.locator(_SPINNER).evaluate("(element) => element.remove()")
        expect(own_icon, f"{step}: icon with no spinner").to_have_css("opacity", "1")
    if menu is not None:
        expect(control, f"{step}: the spinner is inside").to_have_attribute(
            "data-navigation-pending", re.compile("^inside")
        )
        assert menu.evaluate(
            "(element) => element.scrollWidth <= element.clientWidth"
        ), f"{step}: the menu scrolls sideways"
    if menu is not None and menu_over_list:
        expect(
            page.locator(NAVIGATION_AREA_ICON), f"{step}: area spinner"
        ).to_be_visible()
        assert menu.evaluate(_SPINNER_STACKING) == {
            "menuOverSpinner": True,
            "spinnerOverList": True,
        }, f"{step}: stacking"
    for viewport in while_held:
        resize_viewport(page, viewport)
        expect(
            control.locator(_SPINNER), f"{step}: spinner at {viewport}"
        ).to_be_visible()
        assert_no_horizontal_overflow(page)

    with page.expect_event(
        "requestfinished", lambda request: request == held.held[0][0].request
    ):
        held.release_all_and_stop_holding()

    expect(
        page.locator(NAVIGATION_PENDING), f"{step}: nothing stays pending"
    ).to_have_count(0)
    expect(page.locator(_SPINNER), f"{step}: no spinner stays").to_have_count(0)


def test_pending_control_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    stubs = [
        make_stub(name=f"Row {number:02}")
        for number in range(StubDataTable.get_page_size() + 1)
    ]
    sign_in_as_staff(page, live_server)

    page.goto(_url(live_server, "framework", f"stubs/{stubs[0].pk}"))
    tabs = page.get_by_role("navigation", name="Stub sections")
    details_tab = tabs.get_by_role("link", name="Details")
    _check_pending_until_the_response_lands(
        page,
        details_tab,
        tabs.get_by_role("link"),
        panel_path("framework", f"stubs/{stubs[0].pk}/__tabs/details"),
        "region tab",
    )
    expect(details_tab, "region tab: the tab row survives").to_have_attribute(
        "aria-current", "page"
    )

    sections = page.get_by_role("navigation", name="Sections")
    _check_pending_until_the_response_lands(
        page,
        sections.get_by_role("link", name="Stub base"),
        sections.get_by_role("link"),
        panel_path("framework", "stub-base"),
        "sidebar item",
    )
    expect(page).to_have_url(_url(live_server, "framework", "stub-base"))

    page.goto(_url(live_server, "framework", "stubs"))
    second_page = page.get_by_role("link", name="2", exact=True).first
    _check_pending_until_the_response_lands(
        page,
        second_page,
        second_page.locator("xpath=..").locator("> *"),
        f"{panel_path('framework', 'stubs')}*page=2*",
        "table page link",
    )
    expect(page.get_by_role("link", name="1", exact=True).first).to_be_visible()

    # A filter menu clips what overhangs a choice, and Apply's white spinner
    # cannot be seen outside the button: both sit in 8px of end padding.
    page.goto(_url(live_server, "framework", "stubs"))
    page.locator("summary:visible", has_text="Kind").click()
    choice = page.locator("a[data-filter-option]:visible").first
    _check_pending_until_the_response_lands(
        page,
        choice,
        choice.locator("xpath=..").locator("> *"),
        f"{panel_path('framework', 'stubs')}*kind=*",
        "filter menu choice",
        menu=choice.locator("xpath=.."),
        menu_over_list=True,
    )

    page.goto(live_server.url + reverse("panel_framework_test:component_reference"))
    add_filter = page.locator("#data-table-free-input-filters-region").get_by_test_id(
        "add-filter"
    )
    add_filter.locator("summary").first.click()
    add_filter.locator("summary", has_text="Pages").click()
    form = add_filter.locator("details", has_text="Pages").locator("form")
    form.get_by_label("From").fill("18")
    apply = form.get_by_role("button", name="Apply")
    _check_pending_until_the_response_lands(
        page,
        apply,
        form.get_by_role("button"),
        f"{reverse('panel_framework_test:component_reference')}*",
        "filter Apply",
        menu=form,
    )

    # A filter chip's remove link holds only an icon, with the chip's chevron
    # right after it on a wide screen.
    for viewport in QA_VIEWPORTS:
        resize_viewport(page, viewport)
        page.goto(_url(live_server, "framework", "stubs") + "?stubs-kind=a")
        remove = page.locator("[data-navigation-keep] a[aria-label][hx-get]:visible")
        _check_pending_until_the_response_lands(
            page,
            remove,
            remove.locator("xpath=..").locator("> *"),
            f"{panel_path('framework', 'stubs')}*",
            f"remove filter at {viewport['width']}",
            in_icons_place=True,
        )
    resize_viewport(page, _DEFAULT_VIEWPORT)

    page.goto(_url(live_server, "framework", "host-link"))
    host_link = page.get_by_role("link", name="Host link")
    _check_pending_until_the_response_lands(
        page,
        host_link,
        page.locator("[data-host-neighbour], a:has-text('Host link')"),
        panel_path("framework", "stubs"),
        "host link",
        while_held=QA_VIEWPORTS,
    )
    expect(page).to_have_url(_url(live_server, "framework", "stubs"))

    # A shell that does not carry the feedback markup still navigates.
    page.goto(_url(live_server, "framework", "host-link"))
    page.evaluate(
        "document.querySelectorAll('template[data-navigation-template]')"
        ".forEach((template) => template.remove())"
    )
    held = HeldRoutes(page, f"**{panel_path('framework', 'stubs')}")
    host_link.click()
    held.wait_for_count(1)
    expect(host_link, "no markup: still pending").to_have_attribute(
        "data-navigation-pending", "outside"
    )
    expect(page.locator(_SPINNER)).to_have_count(0)
    held.release_all_and_stop_holding()
    expect(page).to_have_url(_url(live_server, "framework", "stubs"))
    expect(page.locator(NAVIGATION_PENDING)).to_have_count(0)


def _check_slow_navigation(
    page: Page,
    start_url: str,
    control: Callable[[], Locator],
    area_selector: str,
    held_path: str,
    step: str,
    *,
    kept: tuple[str, ...],
    dimmed: str,
    scrolls: bool = False,
) -> None:
    """Click `control` on `start_url` twice over: answered at once, then held."""
    area = page.locator(area_selector)

    page.goto(start_url)
    page.evaluate(_RECORD)
    # However long a loaded machine takes to answer, the delay cannot pass first.
    stop_clock(page)
    with page.expect_response(
        lambda response: "hx-request" in response.request.headers
    ):
        control().click()
    expect_settled(page)
    page.clock.run_for(_SLOW_DELAY_MS * 2)
    assert page.evaluate("window.recorded.busyAt") == [], f"{step}: fast went busy"
    focused_after = page.evaluate(_FOCUSED)
    page.clock.resume()

    page.goto(start_url)
    page.evaluate(_RECORD)
    held = HeldRoutes(page, f"**{held_path}")
    control().scroll_into_view_if_needed()
    before = area.evaluate(_CONTENT_BOXES)
    control().click()
    held.wait_for_count(1)

    expect(area, f"{step}: busy").to_have_attribute("aria-busy", "true")
    expect(area, f"{step}: dimmed").to_have_attribute("data-navigation-loading", "")
    recorded = page.evaluate("window.recorded")
    waited = recorded["busyAt"][0] - recorded["clickedAt"]
    assert waited >= _SLOW_DELAY_MS - 1, f"{step}: busy after only {waited} ms"
    expect(page.locator(NAVIGATION_AREA_ICON), f"{step}: area spinner").to_be_visible()
    assert area.evaluate(_CONTENT_BOXES) == before, f"{step}: the content moved"
    page.wait_for_function("window.recorded.announced.length > 0")

    for viewport in QA_VIEWPORTS:
        resize_viewport(page, viewport)
        at = f"{step} at {viewport['width']}"
        for selector in kept:
            kept_control = page.locator(f"{selector}:visible").first
            assert kept_control.evaluate(_TAKES_CLICK), f"{at}: {selector} is blocked"
        old = page.locator(f"{dimmed}:visible").first
        assert not old.evaluate(_TAKES_CLICK), f"{at}: old content takes a click"
        spinner = page.locator(NAVIGATION_AREA_ICON)
        expect(spinner, f"{at}: area spinner").to_be_visible()
        assert spinner.evaluate(_SEEN_OPACITY) == 1, f"{at}: the area spinner is faded"
        assert old.evaluate(_SEEN_OPACITY) == 0.5, (
            f"{at}: old content is not dimmed once"
        )
        clearance = spinner.evaluate(_SPINNER_CLEARANCE)
        assert clearance >= 4, f"{at}: the area spinner is cramped, {clearance}rem"
        below = spinner.evaluate(_SPINNER_ROOM_BELOW)
        assert below >= 3, f"{at}: the area spinner is at the area's foot, {below}rem"
        page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        expect(spinner, f"{at}: spinner after scrolling").to_be_in_viewport()
        assert_no_horizontal_overflow(page)

    if scrolls:
        resize_viewport(page, {"width": 1280, "height": 400})
        page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        top = area.evaluate("(element) => element.getBoundingClientRect().top")
        assert top < 0, f"{step}: the page did not scroll past the area's top"
        expect(
            page.locator(NAVIGATION_AREA_ICON), f"{step}: spinner stays in view"
        ).to_be_in_viewport()

    resize_viewport(page, _DEFAULT_VIEWPORT)
    control().focus()
    held.release_all_and_stop_holding()

    expect(
        page.locator(NAVIGATION_LOADING), f"{step}: nothing stays dimmed"
    ).to_have_count(0)
    expect(page.locator("[aria-busy='true']"), f"{step}: busy").to_have_count(0)
    expect(page.locator(_AREA_SPINNER), f"{step}: area spinner").to_have_count(0)
    expect_settled(page)
    assert page.evaluate(_FOCUSED) == focused_after, f"{step}: focus moved elsewhere"
    announced = page.evaluate("window.recorded.announced")
    assert announced.count(announced[0]) == 1, f"{step}: announced {announced}"
    expect(page.locator("#scope-announcer"), step).not_to_have_text(announced[0])


def test_slow_navigation_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    stubs = [
        make_stub(name=f"Row {number:02}")
        for number in range(StubDataTable.get_page_size() + 1)
    ]
    sign_in_as_staff(page, live_server)
    page.set_viewport_size(_DEFAULT_VIEWPORT)
    page.clock.install()
    instance_url = _url(live_server, "framework", f"stubs/{stubs[0].pk}")
    tabs = page.get_by_role("navigation", name="Stub sections")

    _check_slow_navigation(
        page,
        instance_url,
        lambda: tabs.get_by_role("link", name="Details"),
        "[data-tab-set]",
        panel_path("framework", f"stubs/{stubs[0].pk}/__tabs/details"),
        "region tab",
        kept=("#breadcrumbs a", "nav[aria-label='Stub sections'] a"),
        dimmed="[data-tab-set] h2",
    )
    _check_slow_navigation(
        page,
        instance_url,
        lambda: page.get_by_role("navigation", name="Sections").get_by_role(
            "link", name="Stub base"
        ),
        "#main-content",
        panel_path("framework", "stub-base"),
        "sidebar item",
        kept=("#breadcrumbs a", "nav[aria-label='Stub sections'] a"),
        dimmed="[data-tab-set] h2",
    )
    # A tab with no table puts no toolbar in the page's body, so nothing there
    # is kept and only the spinner keeps the canvas from dimming as one piece.
    _check_slow_navigation(
        page,
        _url(live_server, "framework", f"stubs/{stubs[0].pk}/__tabs/details"),
        lambda: page.get_by_role("navigation", name="Sections").get_by_role(
            "link", name="Stub base"
        ),
        "#main-content",
        panel_path("framework", "stub-base"),
        "sidebar item from a tab with no toolbar",
        kept=("#breadcrumbs a", "nav[aria-label='Stub sections'] a"),
        dimmed="[data-tab-set] h2",
    )
    _check_slow_navigation(
        page,
        _url(live_server, "framework", "stubs"),
        lambda: page.get_by_role("link", name="2", exact=True).first,
        "[data-table-region]",
        f"{panel_path('framework', 'stubs')}*page=2*",
        "table page link",
        kept=("[data-table-region] input[type='search']",),
        dimmed="[data-table-region] tbody a, [data-table-region] li a",
        scrolls=True,
    )


def test_entry_stream_filter_shows_the_loading_area(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    sign_in_as_staff(page, live_server)
    page.goto(_url(live_server, "stream", "stub-stream"))
    stream = page.locator("[data-entry-stream]")

    held = HeldRoutes(page, f"**{panel_path('stream', 'stub-stream')}?*")
    page.locator("#stream-table summary:visible", has_text="Side").click()
    page.locator("#stream-table a[data-filter-option]:visible").first.click()
    held.wait_for_count(1)

    expect(stream).to_have_attribute("aria-busy", "true")
    expect(stream.locator(NAVIGATION_AREA_ICON)).to_be_visible()

    held.release_all_and_stop_holding()

    expect(page.locator(NAVIGATION_LOADING)).to_have_count(0)
    expect(page.locator(_AREA_SPINNER)).to_have_count(0)


def _expect_nothing_marked(page: Page, held: HeldRoutes, request_name: str) -> None:
    held.wait_for_count(1)
    page.clock.run_for(_SLOW_DELAY_MS * 2)
    expect(
        page.locator(NAVIGATION_LOADING), f"{request_name} dimmed an area"
    ).to_have_count(0)
    expect(
        page.locator(NAVIGATION_PENDING), f"{request_name} marked a control"
    ).to_have_count(0)
    expect(page.locator(_SPINNER), f"{request_name} showed a spinner").to_have_count(0)
    held.release_all_and_stop_holding()


def test_background_requests_mark_nothing(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    make_stub(name="Row 1")
    sign_in_as_staff(page, live_server)
    # Lets the test move past the delay before the loading state without waiting.
    page.clock.install()

    polls = HeldRoutes(
        page,
        f"**{panel_path('poll', 'stub-poll')}*",
        only=lambda request: _POLL_HEADER in request.headers,
    )
    page.goto(_url(live_server, "poll", "stub-poll"))
    _expect_nothing_marked(page, polls, "a panel poll")

    counts = HeldRoutes(page, f"**{reverse('panel_framework_test:counted_count')}")
    page.goto(_url(live_server, "counted", "stub-counted"))
    _expect_nothing_marked(page, counts, "a menu count")

    page.goto(_url(live_server, "framework", "stub-base"))
    refreshes = HeldRoutes(
        page,
        f"**{panel_path('framework', 'stub-base')}*",
        only=lambda request: _EVENT_REFRESH_HEADER in request.headers,
    )
    page.evaluate("document.body.dispatchEvent(new Event('itemChanged'))")
    _expect_nothing_marked(page, refreshes, "a panel event refresh")

    older = HeldRoutes(page, f"**{panel_path('stream', 'stub-stream')}?*")
    page.goto(_url(live_server, "stream", "stub-stream"))
    page.get_by_role("link", name="Load older").click()
    _expect_nothing_marked(page, older, '"Load older"')
