"""Browser flow for the live form on the stub editor tab.

The stub views have no authentication, so the flow needs no login. The editor
tab holds a live form in `main` and the preview it refreshes in `pane`.
"""

from __future__ import annotations

import time
from collections.abc import Callable

import pytest
import pytest_django.live_server_helper
from playwright.sync_api import APIResponse, Locator, Page, Request, Route, expect
from playwright.sync_api import Error as PlaywrightError

from django.contrib.sites.models import Site

from tests.helpers import make_stub
from tests.playwright.helpers import (
    QA_VIEWPORTS,
    assert_no_horizontal_overflow,
    resize_viewport,
)
from tests.stub_models import StubModel

pytestmark = [pytest.mark.playwright, pytest.mark.django_db(transaction=True)]

SENTENCE = "The quick brown fox jumps over the lazy dog"
SAVE_URL = "**/__areas/main/__actions/edit"
PREVIEW_URL = "**/__areas/pane"

# The 500 ms debounce, with room for a slow runner.
DEBOUNCE_MS = 500
DEBOUNCE_TOLERANCE_MS = 350


class HeldRoutes:
    """Requests a test holds until it chooses to answer them.

    `fetch=True` asks the server at once and holds only the response, so a
    held answer is the render of the moment it was asked, however late the
    test releases it.
    """

    def __init__(
        self,
        page: Page,
        pattern: str,
        *,
        fetch: bool = False,
        only: Callable[[Request], bool] | None = None,
    ) -> None:
        self.page = page
        self.pattern = pattern
        self.fetch = fetch
        self.only = only
        self.held: list[tuple[Route, APIResponse | None]] = []
        self.open = False
        page.route(pattern, self._handle)

    def _handle(self, route: Route) -> None:
        if self.open or (self.only and not self.only(route.request)):
            route.continue_()
        elif self.fetch:
            self.held.append((route, route.fetch()))
        else:
            self.held.append((route, None))

    def wait_for_count(self, count: int) -> None:
        deadline = time.monotonic() + 5
        while len(self.held) < count:
            assert time.monotonic() < deadline, f"{len(self.held)} of {count} held"
            self.page.wait_for_timeout(20)

    def release(self, *indexes: int) -> None:
        """Answer the held requests at `indexes`, in that order."""
        for index in indexes:
            route, response = self.held[index]
            try:
                if response is None:
                    route.continue_()
                else:
                    route.fulfill(response=response)
            except PlaywrightError:
                # The browser already abandoned a request that was aborted.
                pass

    def release_all_and_stop_holding(self) -> None:
        self.open = True
        self.release(*range(len(self.held)))
        self.page.unroute(self.pattern, self._handle)


def _record_announcements(page: Page) -> None:
    """Record each text the `role="status"` element takes, in order."""
    page.evaluate(
        """() => {
            const region = document.querySelector("[data-live-status-region]");
            window.announced = [];
            new MutationObserver(() => window.announced.push(region.textContent))
                .observe(region, { childList: true, characterData: true, subtree: true });
        }"""
    )


def _announced(page: Page) -> list[str]:
    """The non-empty texts recorded since `_record_announcements`."""
    texts: list[str] = page.evaluate("window.announced")
    return [text for text in texts if text]


def _status(page: Page) -> str:
    return page.locator("[data-live-status]").inner_text()


def _replace_name(page: Page, text: str) -> None:
    """Select the name field's value and type `text` over it."""
    page.click("#id_name")
    page.keyboard.press("Control+A")
    page.keyboard.type(text, delay=30)


def _stored(stub: StubModel) -> StubModel:
    stub.refresh_from_db()
    return stub


def _save_posts(page: Page) -> list[Request]:
    posts: list[Request] = []

    def record(request: Request) -> None:
        if request.method == "POST" and request.url.endswith("/__actions/edit"):
            posts.append(request)

    page.on("request", record)
    return posts


def test_live_form_flow(
    page: Page,
    live_server: pytest_django.live_server_helper.LiveServer,
    live_server_site: Site,
    mock_site_context: None,
) -> None:
    """One journey through the live form: typing loses nothing, the preview
    follows the last save in any order, a request inside the preview is not
    aborted by its refresh, a change, Enter and an IME composition each
    save when they should, an invalid value shows its error, and a failed or
    unanswered save says so and recovers on Retry.
    """
    stub = make_stub(name="Live Stub")
    page.set_viewport_size({"width": 1920, "height": 1080})
    page.goto(f"{live_server.url}/test-panel/framework/stubs/{stub.pk}/__tabs/editor")
    status = page.locator("[data-live-status]")
    announcer = page.locator("[data-live-status-region]")
    preview = page.locator("[data-preview-name]")
    expect(status).to_have_text("")
    expect(announcer).to_have_text("")
    _record_announcements(page)

    _type_a_sentence_at_speed(page, stub, status, announcer, preview)
    _a_burst_ends_on_the_last_edit(page, stub, preview)
    _a_request_inside_the_preview_survives_its_refresh(page, stub)
    _a_change_and_enter_save_at_once(page, stub)
    _an_ime_composition_saves_after_it_ends(page, stub)
    _saved_never_shows_while_an_edit_is_pending(page, stub, status)
    _an_invalid_value_shows_its_error_and_saving_carries_on(page, stub, status)
    _a_stale_invalid_answer_leaves_newer_typing_alone(page, stub, status)
    _a_failed_save_says_so_and_retry_recovers(page, stub, status)
    _a_save_that_never_answers_fails_after_ten_seconds(page, stub, status)

    for viewport in QA_VIEWPORTS:
        resize_viewport(page, viewport)
        assert_no_horizontal_overflow(page)


def _type_a_sentence_at_speed(
    page: Page,
    stub: StubModel,
    status: Locator,
    announcer: Locator,
    preview: Locator,
) -> None:
    held = HeldRoutes(page, SAVE_URL)

    _replace_name(page, SENTENCE)
    held.wait_for_count(1)
    expect(page.locator("#id_name")).to_have_value(SENTENCE)
    assert page.evaluate("document.activeElement.id") == "id_name"
    assert page.evaluate("document.activeElement.selectionStart") == len(SENTENCE)
    expect(status).to_have_text("Saving…")

    held.release_all_and_stop_holding()

    expect(status).to_have_text("Saved")
    expect(announcer).to_have_text("Saved")
    expect(preview).to_have_text(SENTENCE)
    assert _stored(stub).name == SENTENCE
    assert _announced(page) == ["Saved"]
    # The saved form was not swapped in: focus and caret are where typing ended.
    assert page.evaluate("document.activeElement.id") == "id_name"
    assert page.evaluate("document.activeElement.selectionStart") == len(SENTENCE)


def _a_burst_ends_on_the_last_edit(
    page: Page, stub: StubModel, preview: Locator
) -> None:
    refreshes = HeldRoutes(page, PREVIEW_URL, fetch=True)
    edits = ["Burst one", "Burst two", "Burst three"]

    for edit in edits:
        _replace_name(page, edit)
        page.keyboard.press("Enter")
        refreshes.wait_for_count(edits.index(edit) + 1)

    # The newest render lands first and the older ones after it.
    refreshes.release(2, 1, 0)
    refreshes.release_all_and_stop_holding()

    expect(preview).to_have_text("Burst three")
    assert _stored(stub).name == "Burst three"


def _a_request_inside_the_preview_survives_its_refresh(
    page: Page, stub: StubModel
) -> None:
    inside = HeldRoutes(
        page,
        SAVE_URL,
        only=lambda request: "Inside" in (request.post_data or ""),
    )
    page.evaluate(
        """() => {
            const pane = document.querySelector("[data-panel='pane']");
            const button = document.createElement("button");
            button.type = "button";
            button.id = "inside-the-preview";
            button.textContent = "Inside";
            button.setAttribute("hx-post", document.querySelector("[data-live-form]").action);
            button.setAttribute("hx-include", "[data-live-form]");
            button.setAttribute("hx-vals", JSON.stringify({ name: "Inside" }));
            button.setAttribute("hx-swap", "none");
            pane.appendChild(button);
            htmx.process(button);
        }"""
    )
    page.click("#inside-the-preview")
    inside.wait_for_count(1)

    # A save outside the preview fires the event that refreshes it, while the
    # request inside it is still on its way.
    page.click("#id_name")
    with page.expect_response(lambda response: response.url.endswith("/__areas/pane")):
        page.keyboard.press("Enter")
    page.wait_for_function(
        "document.querySelector('[data-live-status]').textContent === 'Saved'"
    )

    with page.expect_response(
        lambda response: "Inside" in (response.request.post_data or "")
    ) as observed:
        inside.release_all_and_stop_holding()
    assert observed.value.status == 204
    assert _stored(stub).name == "Inside"


def _a_change_and_enter_save_at_once(page: Page, stub: StubModel) -> None:
    started = time.monotonic()
    with page.expect_request(
        lambda request: (
            request.method == "POST" and "kind=b" in (request.post_data or "")
        ),
        timeout=DEBOUNCE_MS - 100,
    ):
        page.select_option("#id_kind", "b")
    assert time.monotonic() - started < DEBOUNCE_MS / 1000
    expect(page.locator("[data-preview-kind]")).to_have_text("b")
    assert _stored(stub).kind == "b"

    page.evaluate("window.pageLoadMarker = 'still here'")
    page.click("#id_name")
    page.keyboard.press("End")
    page.keyboard.type("!")
    with page.expect_response(
        lambda response: (
            response.request.method == "POST"
            and "Burst%20three!" in (response.request.post_data or "")
        ),
        timeout=DEBOUNCE_MS - 100,
    ):
        page.keyboard.press("Enter")
    assert page.evaluate("window.pageLoadMarker") == "still here"
    expect(page.locator("[data-preview-name]")).to_have_text("Burst three!")
    assert _stored(stub).name == "Burst three!"


def _an_ime_composition_saves_after_it_ends(page: Page, stub: StubModel) -> None:
    posts = _save_posts(page)
    page.click("#id_name")
    page.keyboard.press("End")
    page.evaluate(
        "document.querySelector('#id_name').dispatchEvent("
        "new CompositionEvent('compositionstart', { bubbles: true }))"
    )
    page.keyboard.type("ab")
    page.wait_for_timeout(DEBOUNCE_MS + DEBOUNCE_TOLERANCE_MS)
    assert posts == []

    ended = time.monotonic()
    page.evaluate(
        "document.querySelector('#id_name').dispatchEvent("
        "new CompositionEvent('compositionend', { bubbles: true }))"
    )
    while not posts:
        assert time.monotonic() - ended < 3
        page.wait_for_timeout(10)
    elapsed_ms = (time.monotonic() - ended) * 1000
    assert DEBOUNCE_MS - 100 <= elapsed_ms <= DEBOUNCE_MS + DEBOUNCE_TOLERANCE_MS
    page.wait_for_function(
        "document.querySelector('[data-live-status]').textContent === 'Saved'"
    )
    expect(page.locator("[data-preview-name]")).to_have_text("Burst three!ab")
    assert _stored(stub).name == "Burst three!ab"


def _saved_never_shows_while_an_edit_is_pending(
    page: Page, stub: StubModel, status: Locator
) -> None:
    held = HeldRoutes(page, SAVE_URL)
    page.click("#id_name")
    page.keyboard.press("End")
    page.keyboard.type("1")
    held.wait_for_count(1)
    expect(status).to_have_text("Saving…")

    # A second edit starts a debounce while the first save is in flight.
    page.keyboard.type("2")
    with page.expect_response(lambda response: response.request.method == "POST"):
        held.release(0)
    assert _status(page) != "Saved"

    held.release_all_and_stop_holding()
    expect(status).to_have_text("Saved")
    expect(page.locator("[data-preview-name]")).to_have_text("Burst three!ab12")
    assert _stored(stub).name == "Burst three!ab12"


INVALID_TEXT = "Not saved. Fix the highlighted field."


def _an_invalid_value_shows_its_error_and_saving_carries_on(
    page: Page, stub: StubModel, status: Locator
) -> None:
    make_stub(name="Taken")
    stored_before = _stored(stub).name

    _replace_name(page, "Taken")

    expect(status).to_have_text(INVALID_TEXT)
    expect(page.locator("#id_name_error")).to_be_visible()
    expect(page.locator("#id_name")).to_have_attribute("aria-invalid", "true")
    assert page.evaluate("document.activeElement.id") == "id_name"
    expect(page.locator("[data-live-status-region]")).to_have_text(INVALID_TEXT)
    assert _stored(stub).name == stored_before

    _replace_name(page, "Corrected")

    expect(status).to_have_text("Saved")
    expect(page.locator("#id_name_error")).to_have_count(0)
    expect(page.locator("#id_name")).not_to_have_attribute("aria-invalid", "true")
    expect(page.locator("[data-preview-name]")).to_have_text("Corrected")
    assert _stored(stub).name == "Corrected"

    # Saving is still live after the error cleared.
    page.keyboard.type("!")
    expect(page.locator("[data-preview-name]")).to_have_text("Corrected!")
    assert _stored(stub).name == "Corrected!"


def _a_stale_invalid_answer_leaves_newer_typing_alone(
    page: Page, stub: StubModel, status: Locator
) -> None:
    held = HeldRoutes(page, SAVE_URL)

    _replace_name(page, "Taken")
    held.wait_for_count(1)
    page.keyboard.type("xyz", delay=30)
    held.release_all_and_stop_holding()

    expect(status).to_have_text("Saved")
    expect(page.locator("#id_name")).to_have_value("Takenxyz")
    expect(page.locator("#id_name_error")).to_have_count(0)
    assert page.evaluate("document.activeElement.id") == "id_name"
    assert _stored(stub).name == "Takenxyz"


FAILED_TEXT = "Not saved. Check your connection."


def _a_failed_save_says_so_and_retry_recovers(
    page: Page, stub: StubModel, status: Locator
) -> None:
    retry = page.get_by_role("button", name="Retry")
    announced_before = len(_announced(page))
    expect(retry).to_be_hidden()

    # A routine save in between announces nothing.
    page.click("#id_name")
    page.keyboard.press("End")
    page.keyboard.type("1")
    expect(status).to_have_text("Saved")
    assert len(_announced(page)) == announced_before

    page.route(SAVE_URL, lambda route: route.abort())
    page.keyboard.type("2")

    expect(status).to_have_text(FAILED_TEXT)
    expect(retry).to_be_visible()
    expect(page.locator("[data-live-status-region]")).to_have_text(FAILED_TEXT)
    assert not _stored(stub).name.endswith("2")

    page.unroute(SAVE_URL)
    retry.click()

    expect(status).to_have_text("Saved")
    expect(retry).to_be_hidden()
    expect(page.locator("[data-live-status-region]")).to_have_text("Saved")
    assert _stored(stub).name == "Takenxyz12"
    assert _announced(page)[announced_before:] == [FAILED_TEXT, "Saved"]


def _a_save_that_never_answers_fails_after_ten_seconds(
    page: Page, stub: StubModel, status: Locator
) -> None:
    held = HeldRoutes(page, SAVE_URL)
    page.click("#id_name")
    page.keyboard.press("End")
    page.keyboard.type("3")
    held.wait_for_count(1)
    expect(status).to_have_text("Saving…")

    expect(status).to_have_text(FAILED_TEXT, timeout=15_000)
    expect(page.get_by_role("button", name="Retry")).to_be_visible()

    held.release_all_and_stop_holding()
    page.get_by_role("button", name="Retry").click()

    expect(status).to_have_text("Saved")
    assert _stored(stub).name == "Takenxyz123"
