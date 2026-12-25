"""A list page's header: the line under its heading, and the "?" beside it that
opens the page's help."""

from __future__ import annotations

import lxml.html
import pytest

from django.contrib.sites.models import Site
from django.http import HttpResponse

from tests.stub_panels import TABBED_CONFIG
from tests.view_helpers import call_view, make_request

pytestmark = pytest.mark.django_db

SECTION = "helped"
HELP = f"{SECTION}/__actions/help"


def _fetch(path: str, *, method: str = "get", htmx: bool = False) -> HttpResponse:
    request = make_request(path, method=method, htmx=htmx)
    return call_view(
        request, path, config=TABBED_CONFIG, url_name="panel_framework_test:tabbed"
    )


def _document(path: str, *, htmx: bool = False) -> lxml.html.HtmlElement:
    response = _fetch(path, htmx=htmx)
    assert response.status_code == 200
    return lxml.html.fromstring(response.content.decode())


@pytest.mark.parametrize(
    ("path", "lines"),
    [
        (SECTION, ["The section's line."]),
        (f"{SECTION}/__tab/own", ["The tab's line."]),
        (f"{SECTION}/__tab/bare", []),
    ],
    ids=["section", "replaced-on-a-tab", "none-on-a-tab"],
)
def test_the_subtitle_under_a_list_heading(
    mock_site_context: Site, path: str, lines: list[str]
) -> None:
    root = _document(path)

    # The heading's row is followed by the subtitle and nothing else.
    under_heading = root.xpath("//h1/ancestor::div[2]/following-sibling::p")
    assert [line.text for line in under_heading] == lines


def test_the_help_trigger_sits_beside_the_heading_and_not_among_the_actions(
    mock_site_context: Site,
) -> None:
    root = _document(SECTION)

    (trigger,) = root.xpath("//a[contains(@hx-get, '/__actions/help')]")
    assert root.xpath("//h1/following-sibling::a") == [trigger]
    assert trigger.get("id") == "title-action-help"
    assert trigger.get("aria-label") == "Help: What you need"


@pytest.mark.parametrize(
    ("htmx", "headings"),
    [(True, 0), (False, 1)],
    ids=["over-htmx", "without-script"],
)
def test_the_help_dialog_opens_at_its_url(
    mock_site_context: Site, htmx: bool, headings: int
) -> None:
    root = _document(HELP, htmx=htmx)

    assert len(root.xpath("//*[@id='stub-help-body']")) == 1
    # Without script the dialog comes with the page it opened over.
    assert len(root.xpath("//h1")) == headings


def test_a_tab_without_the_help_action_has_no_help_dialog(
    mock_site_context: Site,
) -> None:
    response = _fetch(f"{SECTION}/__tab/own/__actions/help", htmx=True)

    assert response.status_code == 404


def test_the_help_dialog_takes_no_submit(mock_site_context: Site) -> None:
    response = _fetch(HELP, method="post", htmx=True)

    assert response.status_code == 405
