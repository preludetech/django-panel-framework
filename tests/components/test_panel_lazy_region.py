"""Tests for the <c-panel-lazy-region /> cotton component."""

from __future__ import annotations

import lxml.html

from tests.cotton_helpers import render_cotton


def _region() -> lxml.html.HtmlElement:
    return lxml.html.fromstring(
        render_cotton(
            '<c-panel-lazy-region url="/content/" link_url="/page/" '
            'link_label="Open the file" />'
        )
    )


def test_the_region_fetches_its_content_when_it_loads() -> None:
    region = _region()

    assert (
        region.get("hx-get"),
        region.get("hx-trigger"),
        region.get("hx-target"),
        region.get("hx-swap"),
    ) == ("/content/", "load", "this", "innerHTML")


def test_the_region_starts_busy_and_names_its_alpine_component() -> None:
    region = _region()

    assert (region.get("aria-busy"), region.get("x-data")) == ("true", "lazyRegion")


def test_the_region_clears_its_busy_state_only_for_its_own_request() -> None:
    assert _region().get("x-on:htmx:after-swap.self") == "loaded"


def test_the_region_keeps_its_own_errors() -> None:
    assert _region().get("data-htmx-owns-errors") is not None


def test_the_placeholder_holds_a_skeleton() -> None:
    assert len(_region().xpath(".//*[@data-skeleton-line]")) == 6


def test_the_noscript_link_goes_to_the_page() -> None:
    [noscript] = _region().xpath(".//noscript")

    assert 'href="/page/"' in lxml.html.tostring(noscript).decode()


def test_the_region_goes_to_its_failed_state_on_each_kind_of_failed_request() -> None:
    region = _region()

    assert (
        region.get("x-on:htmx:response-error.self"),
        region.get("x-on:htmx:send-error.self"),
        region.get("x-on:htmx:timeout.self"),
    ) == ("fail", "fail", "fail")


def test_the_placeholder_is_hidden_once_the_region_has_failed() -> None:
    [placeholder] = _region().xpath(".//*[@data-lazy-placeholder]")

    assert placeholder.get("x-bind:hidden") == "failed"


def test_the_failure_notice_is_an_error_callout_hidden_until_the_region_fails() -> None:
    [notice] = _region().xpath(".//*[@data-lazy-failure]")

    assert (notice.get("role"), notice.get("hidden"), notice.get("x-bind:hidden")) == (
        "alert",
        "",
        "working",
    )
