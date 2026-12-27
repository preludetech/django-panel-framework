"""The default shell page: its document, and the parent document a host can name."""

from __future__ import annotations

import copy
import json
from pathlib import PurePosixPath

import lxml.html
import pytest
from pytest_django.fixtures import SettingsWrapper

from django.contrib import messages
from django.contrib.messages.storage.base import Message
from django.contrib.sites.models import Site
from django.template.loader import render_to_string
from django.test import RequestFactory

from panel_framework.checks import SHELL_PARENT_PROCESSOR
from panel_framework.context_processors import shell_parent
from panel_framework.views import panel_framework_view
from tests.stub_panels import STUB_CONFIG
from tests.view_helpers import URL_NAME, fetch, make_request


def stub_page_html() -> str:
    return fetch("stubs").content.decode()


@pytest.mark.django_db
def test_the_default_shell_gives_a_page_what_it_relies_on(
    mock_site_context: Site,
) -> None:
    """The live regions, landmarks, dialogs, meta tags and scripts.

    The htmx history settings matter because the server answers a history
    restore with a full page: htmx must neither cache a page nor ask for one
    as an htmx request.
    """
    page = lxml.html.document_fromstring(stub_page_html())

    (polite,) = page.cssselect("#toast-region-polite")
    (assertive,) = page.cssselect("#toast-region-assertive")
    assert (polite.get("role"), polite.get("aria-live")) == ("status", "polite")
    assert (assertive.get("role"), assertive.get("aria-live")) == ("alert", "assertive")
    # Both roles imply atomic, which would read every card on each arrival.
    assert polite.get("aria-atomic") == "false"
    assert assertive.get("aria-atomic") == "false"
    assert page.cssselect("#interface-main #toast-region-polite") == []
    assert page.cssselect("#interface-main #toast-region-assertive") == []

    (announcer,) = page.cssselect("#scope-announcer")
    assert announcer.get("aria-live") == "polite"
    assert announcer.get("aria-atomic") == "true"

    assert len(page.cssselect("#page-title")) == 1
    (main_content,) = page.cssselect("#main-content")
    assert main_content.get("tabindex") == "-1"

    (modal,) = page.cssselect("dialog#app-modal")
    (quick_view,) = page.cssselect("#quick-view")
    assert modal.get("aria-labelledby") == "app-modal-title"
    assert quick_view.get("aria-labelledby") == "quick-view-title"

    (sidebar_nav,) = page.cssselect("#sidebar-nav")
    # Tables and menus have toggles of their own; the navigation one is the one
    # the shell's sidePanel controller binds.
    (toggle,) = page.xpath(
        "//button[@*[name()='x-on:click']='toggle']"
        "[ancestor::*[@x-data][1][@data-desktop-lock]]"
    )
    assert sidebar_nav.get("aria-label")
    assert toggle.get("x-bind:aria-expanded")

    (navigation,) = page.cssselect("dialog[data-shell-navigation]")
    assert navigation.get("aria-label")
    assert navigation.get("data-variant")
    (side_panel,) = page.cssselect('[x-data="sidePanel"][data-desktop-lock]')
    assert side_panel.get("data-storage-key")

    (htmx_config,) = page.cssselect('meta[name="htmx-config"]')
    config = json.loads(htmx_config.get("content", ""))
    assert config["historyCacheSize"] == 0
    assert config["historyRestoreAsHxRequest"] is False

    (viewport,) = page.cssselect('meta[name="viewport"]')
    assert page.cssselect("meta[charset]")
    assert "viewport-fit=cover" in viewport.get("content", "")
    assert page.get("lang")

    scripts = page.cssselect("script[src]")
    assert [PurePosixPath(script.get("src", "")).name for script in scripts] == [
        "htmx.min.js",
        "shell-components.js",
        "alpine-components.js",
        "alpine-csp.min.js",
    ]
    assert [script.get("defer") is not None for script in scripts] == [
        False,
        True,
        True,
        True,
    ]


PARENT = "panel_framework/test_shell_parent.html"


def add_shell_parent_processor(settings: SettingsWrapper) -> None:
    """List the context processor on a copy of the test TEMPLATES; mutating
    the existing OPTIONS in place would not reset the template engine."""
    templates = copy.deepcopy(settings.TEMPLATES)
    templates[0]["OPTIONS"]["context_processors"].append(SHELL_PARENT_PROCESSOR)
    settings.TEMPLATES = templates


@pytest.fixture
def parent_page(mock_site_context: Site, settings: SettingsWrapper) -> str:
    """The stub page rendered with a host-named parent document."""
    add_shell_parent_processor(settings)
    settings.PANEL_FRAMEWORK_SHELL_PARENT = PARENT
    return stub_page_html()


@pytest.mark.django_db
def test_the_shell_renders_inside_the_named_parent(parent_page: str) -> None:
    position = {
        marker: parent_page.index(marker)
        for marker in ("marker-header", 'id="interface-main"', "marker-footer")
    }

    assert (
        position["marker-header"]
        < position['id="interface-main"']
        < position["marker-footer"]
    )


@pytest.mark.django_db
@pytest.mark.parametrize(
    "package_asset",
    ["panel_framework.css", "htmx.min.js", "alpine-csp.min.js", "toast-region-polite"],
)
def test_the_named_parent_replaces_the_package_documents_assets(
    parent_page: str, package_asset: str
) -> None:
    assert package_asset not in parent_page


@pytest.mark.django_db
def test_the_shell_renders_in_the_package_document_without_a_request(
    settings: SettingsWrapper,
) -> None:
    settings.PANEL_FRAMEWORK_SHELL_PARENT = PARENT

    html = render_to_string("panel_framework/shell/base.html", {})

    assert "marker-header" not in html
    assert "panel_framework.css" in html


@pytest.mark.django_db
def test_the_shell_ignores_the_setting_without_the_context_processor(
    mock_site_context: Site, settings: SettingsWrapper
) -> None:
    settings.PANEL_FRAMEWORK_SHELL_PARENT = PARENT

    assert "marker-header" not in stub_page_html()


def test_the_context_processor_offers_the_setting(settings: SettingsWrapper) -> None:
    settings.PANEL_FRAMEWORK_SHELL_PARENT = "myapp/base.html"

    context = shell_parent(RequestFactory().get("/"))

    assert context == {"panel_framework_shell_parent": "myapp/base.html"}


def hooks_page(template_name: str) -> lxml.html.HtmlElement:
    response = panel_framework_view(
        config=STUB_CONFIG,
        request=make_request("stubs"),
        path_string="stubs",
        template_name=template_name,
        url_name=URL_NAME,
    )
    return lxml.html.fromstring(response.content.decode())


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("selector", "attribute", "marker"),
    [
        ('[x-data="sidePanel"][data-desktop-lock]', "class", "marker-wrapper-class"),
        (
            '[x-data="sidePanel"][data-desktop-lock]',
            "data-marker-wrapper-attr",
            "marker-wrapper-attr",
        ),
        (
            '[x-data="sidePanel"][data-desktop-lock]',
            "data-storage-key",
            "marker-storage-key",
        ),
        (".side-panel-grid", "class", "marker-grid-class"),
        ("dialog[data-shell-navigation]", "data-variant", "marker-variant"),
        ("dialog[data-shell-navigation]", "aria-label", "marker-label"),
        (
            "dialog[data-shell-navigation] .side-panel-body",
            "class",
            "marker-body-class",
        ),
        ("#interface-main", "class", "marker-main-class"),
    ],
)
def test_a_host_fill_lands_on_its_element(
    mock_site_context: Site, selector: str, attribute: str, marker: str
) -> None:
    page = hooks_page("panel_framework/test_shell_hooks.html")

    (element,) = page.cssselect(selector)
    assert marker in (element.get(attribute) or "").split()


@pytest.mark.django_db
def test_a_host_fill_of_the_navigation_content_renders_inside_the_dialog(
    mock_site_context: Site,
) -> None:
    page = hooks_page("panel_framework/test_shell_hooks.html")

    assert (
        len(page.cssselect("dialog[data-shell-navigation] #marker-navigation-content"))
        == 1
    )
    assert page.cssselect("dialog[data-shell-navigation] #sidebar-nav") == []


@pytest.mark.django_db
def test_a_host_that_fills_the_whole_navigation_renders_only_its_fill(
    mock_site_context: Site,
) -> None:
    page = hooks_page("panel_framework/test_shell_whole_navigation.html")

    assert len(page.cssselect(".side-panel-grid > #marker-whole-navigation")) == 1
    assert page.cssselect("dialog[data-shell-navigation]") == []


def test_a_full_page_draws_a_card_for_each_message_in_the_region_for_its_level() -> (
    None
):
    """Close is cloaked, so a page with no JavaScript shows no button that
    could not work."""
    waiting = [
        Message(messages.INFO, "For information"),
        Message(messages.SUCCESS, "It worked"),
        Message(messages.WARNING, "Take care"),
        Message(messages.ERROR, "It broke"),
    ]

    page = lxml.html.fragment_fromstring(
        render_to_string("panel_framework/shell/toasts.html", {"messages": waiting}),
        create_parent=True,
    )

    assert [
        (card.get("data-toast-level"), card.text_content().strip())
        for card in page.cssselect("#toast-region-polite > [data-toast-level]")
    ] == [("info", "For information"), ("success", "It worked")]
    assert [
        (card.get("data-toast-level"), card.text_content().strip())
        for card in page.cssselect("#toast-region-assertive > [data-toast-level]")
    ] == [("warning", "Take care"), ("error", "It broke")]
    assert len(page.cssselect("[role] > [data-toast-level] [x-cloak] button")) == 4
    # The card the script copies when a post fails to save.
    assert (
        len(page.cssselect('template[data-post-failed] > [data-toast-level="error"]'))
        == 1
    )
