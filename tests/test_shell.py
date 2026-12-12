"""The default shell page: its document, and the parent document a host can name."""

from __future__ import annotations

import copy
import re
from pathlib import Path

import lxml.etree
import lxml.html
import pytest
from pytest_django.fixtures import SettingsWrapper

from django.contrib.sites.models import Site
from django.template.loader import render_to_string
from django.test import RequestFactory

from panel_framework.checks import SHELL_PARENT_PROCESSOR
from panel_framework.context_processors import shell_parent
from panel_framework.views import panel_framework_view
from tests.stub_panels import STUB_CONFIG
from tests.view_helpers import URL_NAME, fetch, make_request

FIXTURES = Path(__file__).parent / "fixtures"
CSRF_VALUE = re.compile(
    r'("X-CSRFToken":\s*"|name="csrfmiddlewaretoken" value=")[^"]*(")'
)


def canonical(html: str) -> str:
    """The page's structure with whitespace between nodes, the spacing of class
    attributes and the CSRF tokens removed, so moving markup between templates
    does not change it."""
    page = lxml.html.document_fromstring(CSRF_VALUE.sub(r"\1MASKED\2", html))
    for element in page.iter():
        if not isinstance(element.tag, str):
            continue
        element.text = (element.text or "").strip() or None
        element.tail = (element.tail or "").strip() or None
        classes = element.get("class")
        if classes is not None:
            element.set("class", " ".join(classes.split()))
    return lxml.etree.tostring(page, encoding="unicode", method="html")


def stub_page_html() -> str:
    return fetch("stubs").content.decode()


@pytest.mark.django_db
def test_the_default_shell_renders_the_stored_document(mock_site_context: Site) -> None:
    expected = (FIXTURES / "shell_document.html").read_text()

    assert canonical(stub_page_html()) == canonical(expected)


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
