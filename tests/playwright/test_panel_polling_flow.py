"""Browser flow for a polled table panel.

The stub poll view sits behind a login, so a `Client` signs in server-side and
its session cookie is added to this test's browser context only. Clearing the
cookies later is the logout.
"""

from __future__ import annotations

import io
import wave

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import Locator, Page, Request, Route, expect

from django.contrib.sites.models import Site

from tests.helpers import make_stub
from tests.playwright.helpers import HeldRoutes, panel_path, sign_in_as_staff
from tests.stub_panels import StubPollConfig, StubPollTablePanel

pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]

_POLL_PATH = "/test-panel/poll/stub-poll"
_POLL_HEADER = "x-panel-poll-marker"
# A poll runs every second, so a change shows within a few of them.
_SHOWS_WITHIN_MS = 6000
_QUIET_MS = 3500
_ANNOUNCEMENTS = "window.__announcements"
_RECORD_ANNOUNCEMENTS = """() => {
    window.__announcements = [];
    const status = document.querySelector('section[x-data="panelPoller"] [role="status"]');
    new MutationObserver(() => {
        if (status.textContent) window.__announcements.push(status.textContent);
    }).observe(status, { childList: true, characterData: true, subtree: true });
}"""
_SET_VISIBILITY = """(state) => {
    Object.defineProperty(document, "visibilityState", { value: state, configurable: true });
    document.dispatchEvent(new Event("visibilitychange"));
}"""
# Counts the poller's ticks, which go on whether or not a tick sends a poll.
_COUNT_TICKS = """() => {
    window.__ticks = 0;
    document.addEventListener("refresh", () => { window.__ticks += 1; }, true);
}"""
_PLAY = "(audio) => audio.play()"
_PAUSE = "(audio) => audio.pause()"
_IS_PLAYING = "(audio) => !audio.paused && audio.currentTime > 0"


class _PollCounter:
    """The polls the page has sent."""

    def __init__(self, page: Page) -> None:
        self.count = 0
        page.on("request", self._seen)

    def _seen(self, request: Request) -> None:
        if _POLL_HEADER in request.headers:
            self.count += 1


def _open(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    query: str = "",
) -> None:
    page.goto(f"{live_server.url}{_POLL_PATH}{query}")
    expect(page.locator("#polled-table")).to_be_visible()


def _row(page: Page, name: str) -> Locator:
    """The link that names a row of the table."""
    return page.locator("#polled-table table").get_by_role(
        "link", name=name, exact=True
    )


def _check_in_place_swap_keeps_an_open_row_detail(page: Page) -> None:
    detail = page.locator("#polled-table table").get_by_text("Detail for Row 5")
    page.locator("#polled-table table").get_by_role(
        "button", name="More about Row 5"
    ).click()
    expect(detail, "check 1: detail opens").to_be_visible()

    make_stub(name="Fresh row")

    expect(
        _row(page, "Fresh row"),
        "check 1: a new row is swapped in place",
    ).to_be_visible(timeout=_SHOWS_WITHIN_MS)
    expect(
        detail,
        "check 1: the open row detail stays open after the swap",
    ).to_be_visible()


def _card_top_below(page: Page, above: Locator, edge: str) -> float:
    """How far the polled card starts below the top or bottom edge of `above`."""
    card = page.locator('section[x-data="panelPoller"] > [data-panel-box]')
    card_box, box = card.bounding_box(), above.bounding_box()
    assert card_box is not None
    assert box is not None
    return card_box["y"] - box["y"] - (box["height"] if edge == "bottom" else 0)


def _check_prompt_on_page_two_and_under_a_filter(
    page: Page, live_server: pytest_django.live_server_helper.LiveServer
) -> None:
    prompt = page.get_by_role("button", name=StubPollTablePanel.poll_prompt_label)
    panel = page.locator('section[x-data="panelPoller"]')
    page.get_by_role("link", name="2", exact=True).first.click()
    expect(page).to_have_url(f"{live_server.url}{_POLL_PATH}?polled-page=2")
    assert _card_top_below(page, panel, "top") == 0, (
        "check 2: an empty prompt moves the card"
    )

    make_stub(name="Second page trigger")

    expect(prompt, "check 2: page two shows the prompt").to_be_visible(
        timeout=_SHOWS_WITHIN_MS
    )
    expect(
        _row(page, "Second page trigger"),
        "check 2: page two is not swapped under the reader",
    ).to_have_count(0)
    assert _card_top_below(page, prompt, "bottom") > 0, (
        "check 2: the prompt touches the card"
    )
    prompt.click()
    expect(
        _row(page, "Second page trigger"),
        "check 2: the prompt loads the first page",
    ).to_be_visible()
    expect(prompt, "check 2: the prompt goes once clicked").to_have_count(0)
    assert _card_top_below(page, panel, "top") == 0, (
        "check 2: a used prompt moves the card"
    )

    _open(page, live_server, "?polled-kind=b")
    make_stub(name="Filtered trigger", kind="b")

    expect(prompt, "check 2: a filter shows the prompt").to_be_visible(
        timeout=_SHOWS_WITHIN_MS
    )


def _check_no_polls_while_hidden(page: Page, polls: _PollCounter) -> None:
    page.evaluate(_SET_VISIBILITY, "hidden")
    sent = polls.count

    page.wait_for_timeout(_QUIET_MS)

    assert polls.count == sent, "check 3: a hidden tab sent a poll"
    page.evaluate(_SET_VISIBILITY, "visible")
    page.wait_for_function("() => true")
    expect(page.locator("#polled-table")).to_be_visible()
    page.wait_for_timeout(500)
    assert polls.count == sent + 1, "check 3: coming back to the tab did not poll once"


def _check_no_polls_while_a_dialog_is_open(page: Page, polls: _PollCounter) -> None:
    page.get_by_role("link", name="Create Item").first.click()
    expect(page.locator("#app-modal"), "check 4: the dialog opens").to_be_visible()
    sent = polls.count

    page.wait_for_timeout(_QUIET_MS)

    assert polls.count == sent, "check 4: a poll was sent while a dialog was open"
    # Closing it lets the next tick through.
    with page.expect_request(lambda request: _POLL_HEADER in request.headers):
        page.keyboard.press("Escape")
    expect(page.locator("#app-modal")).to_be_hidden()


def _check_one_announcement(
    page: Page, live_server: pytest_django.live_server_helper.LiveServer
) -> None:
    _open(page, live_server)
    page.evaluate(_RECORD_ANNOUNCEMENTS)

    make_stub(name="Announced row")

    expect(
        _row(page, "Announced row"),
        "check 5: the row arrives",
    ).to_be_visible(timeout=_SHOWS_WITHIN_MS)
    page.wait_for_timeout(_QUIET_MS)
    assert page.evaluate(_ANNOUNCEMENTS) == [StubPollTablePanel.poll_prompt_label], (
        "check 5: new items were not announced exactly once"
    )


def _check_polling_stops_after_logout(page: Page, polls: _PollCounter) -> None:
    """A poll answered 401 with HX-Redirect used to send the whole tab to the
    login page before the poller could drop the response."""
    url = page.url
    page.context.clear_cookies()
    page.wait_for_timeout(_QUIET_MS)
    sent = polls.count

    page.wait_for_timeout(_QUIET_MS)

    assert polls.count == sent, "check 6: the page kept polling after logout"
    assert page.url == url, "check 6: the tab navigated away after logout"
    expect(
        page.locator("#polled-table"),
        "check 6: the login page was swapped into the panel",
    ).to_be_visible()


def test_panel_polling_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    for number in range(1, 6):
        make_stub(name=f"Row {number}")
    sign_in_as_staff(page, live_server)
    _open(page, live_server)
    polls = _PollCounter(page)

    _check_in_place_swap_keeps_an_open_row_detail(page)
    _check_prompt_on_page_two_and_under_a_filter(page, live_server)
    _open(page, live_server)
    _check_no_polls_while_hidden(page, polls)
    _check_no_polls_while_a_dialog_is_open(page, polls)
    _check_one_announcement(page, live_server)
    _check_polling_stops_after_logout(page, polls)


# Records when an htmx.ajax request settles. Added after the page's own load, so
# it also sees the requests of a component that has since left the page.
_COUNT_ANSWERS = """() => {
    window.__answers = 0;
    const ajax = htmx.ajax;
    htmx.ajax = (...args) => {
        const answer = ajax(...args);
        const count = () => { window.__answers += 1; };
        answer.then(count, count);
        return answer;
    };
}"""


def test_a_poll_answered_after_back_left_the_list_is_ignored_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    """The answer raises no script error and changes nothing, although the list
    it is for has gone."""
    make_stub(name="Row 1")
    sign_in_as_staff(page, live_server)
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    earlier_url = live_server.url + panel_path("poll", "stub-base")
    page.goto(earlier_url)
    page.get_by_role("navigation", name="Sections").get_by_role(
        "link", name=StubPollConfig.menu_label, exact=True
    ).click()
    expect(page.locator("#polled-table")).to_be_visible()
    page.evaluate(_COUNT_ANSWERS)
    held = HeldRoutes(
        page,
        f"**{_POLL_PATH}*",
        only=lambda request: _POLL_HEADER in request.headers,
    )
    held.wait_for_count(1)
    make_stub(name="Arrived by poll")
    page.go_back()
    expect(page.locator("#polled-table")).to_have_count(0)

    held.release_all_and_stop_holding()

    page.wait_for_function("window.__answers === 1")
    # An error thrown while handling the answer is reported after that task.
    page.evaluate("() => new Promise((done) => setTimeout(done, 0))")
    assert errors == []
    expect(page).to_have_url(earlier_url)
    expect(page.locator("#polled-table")).to_have_count(0)


def _silent_clip() -> bytes:
    """Thirty seconds of silence, long enough to outlast every wait here."""
    clip = io.BytesIO()
    with wave.open(clip, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(1)
        writer.setframerate(8000)
        writer.writeframes(b"\x80" * 8000 * 30)
    return clip.getvalue()


def _serve_clip(route: Route) -> None:
    route.fulfill(body=_silent_clip(), content_type="audio/wav")


def _open_row_media(
    page: Page, live_server: pytest_django.live_server_helper.LiveServer
) -> Locator:
    """The player in the open row detail: every row has its own, hidden."""
    make_stub(name="Row 1")
    sign_in_as_staff(page, live_server)
    page.route("**/stub-clip.wav", _serve_clip)
    _open(page, live_server)
    table = page.locator("#polled-table table")
    table.get_by_role("button", name="More about Row 1").click()
    return table.locator("tr[data-row-detail]:not([hidden]) audio")


def _play(page: Page, media: Locator) -> None:
    media.evaluate(_PLAY)
    page.wait_for_function(_IS_PLAYING, arg=media.element_handle())


def _wait_for_ticks(page: Page, count: int) -> None:
    page.wait_for_function(
        "(target) => window.__ticks >= target",
        arg=page.evaluate("window.__ticks") + count,
    )


def _check_playing_media_holds_off_polls_until_it_stops(
    page: Page, media: Locator
) -> None:
    page.evaluate(_COUNT_TICKS)
    _play(page, media)
    player = media.element_handle()
    polls = _PollCounter(page)

    make_stub(name="Fresh row")
    _wait_for_ticks(page, 3)

    assert polls.count == 0, "a poll was sent while media played"
    assert player.evaluate(_IS_PLAYING), "the player stopped or was replaced"
    media.evaluate(_PAUSE)
    expect(
        _row(page, "Fresh row"),
        "the change shows once playback stops",
    ).to_be_visible(timeout=_SHOWS_WITHIN_MS)


def _check_a_poll_answered_after_playback_started_is_not_swapped_in(
    page: Page, media: Locator
) -> None:
    held = HeldRoutes(
        page,
        f"**{_POLL_PATH}*",
        only=lambda request: _POLL_HEADER in request.headers,
    )
    held.wait_for_count(1)
    make_stub(name="Later row")
    _play(page, media)
    player = media.element_handle()
    page.evaluate(
        """() => document.addEventListener(
            "htmx:afterRequest", () => { window.__answered = true; }, { once: true })"""
    )

    held.release_all_and_stop_holding()
    page.wait_for_function("window.__answered")

    assert player.evaluate("(audio) => audio.isConnected"), "the player was replaced"
    assert player.evaluate(_IS_PLAYING), "the player stopped"
    expect(_row(page, "Later row")).to_have_count(0)
    media.evaluate(_PAUSE)
    expect(
        _row(page, "Later row"),
        "the change shows once playback stops",
    ).to_be_visible(timeout=_SHOWS_WITHIN_MS)


def test_media_playing_in_the_region_holds_off_polls_until_it_stops(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: Site,
) -> None:
    media = _open_row_media(page, live_server)

    _check_playing_media_holds_off_polls_until_it_stops(page, media)
    _check_a_poll_answered_after_playback_started_is_not_swapped_in(page, media)
