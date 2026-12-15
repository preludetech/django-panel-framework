"""Tests for EditorLayout: which areas it shows, in what order, and how a child
is addressed by URL."""

from __future__ import annotations

import lxml.html
import pytest

from django.contrib.sites.models import Site
from django.http import Http404
from django.test import RequestFactory

from panel_framework.context import PanelContext
from panel_framework.panels import region_id_for
from tests.helpers import make_stub
from tests.stub_panels import (
    SectionConfigBase,
    StubEditorNoMainLayout,
    StubEditorNoPaneLayout,
)
from tests.view_helpers import fetch

pytestmark = pytest.mark.django_db


def _tab_url(stub_pk: object, tab: str) -> str:
    return f"stubs/{stub_pk}/__tabs/{tab}"


def _layout(html: str) -> lxml.html.HtmlElement:
    (layout,) = lxml.html.fromstring(html).cssselect("[data-editor-layout]")
    return layout


def _areas(layout: lxml.html.HtmlElement) -> list[str]:
    return [
        area.get("data-editor-area") for area in layout.cssselect("[data-editor-area]")
    ]


def _ctx() -> PanelContext:
    return PanelContext(
        request=RequestFactory().get("/base"),
        instance=None,
        base_url="/base",
        name="editor",
        config=SectionConfigBase,
    )


def test_three_areas_render_in_dom_order_whatever_the_declared_order(
    mock_site_context: Site,
) -> None:
    stub = make_stub()

    layout = _layout(fetch(_tab_url(stub.pk, "editor")).content.decode())

    assert layout.get("data-editor-areas") == "rail-main-pane"
    assert _areas(layout) == ["rail", "main", "pane"]


def test_a_two_area_layout_renders_its_two_areas(mock_site_context: Site) -> None:
    stub = make_stub()

    layout = _layout(fetch(_tab_url(stub.pk, "editor_two")).content.decode())

    assert layout.get("data-editor-areas") == "main-pane"
    assert _areas(layout) == ["main", "pane"]


def test_a_hidden_pane_leaves_the_rail_and_main(mock_site_context: Site) -> None:
    stub = make_stub()

    layout = _layout(fetch(_tab_url(stub.pk, "editor_no_pane")).content.decode())

    assert layout.get("data-editor-areas") == "rail-main"
    assert _areas(layout) == ["rail", "main"]


def test_a_main_area_alone_renders_one_area(mock_site_context: Site) -> None:
    stub = make_stub()

    layout = _layout(fetch(_tab_url(stub.pk, "editor_main_only")).content.decode())

    assert layout.get("data-editor-areas") == "main"
    assert _areas(layout) == ["main"]


def test_a_hidden_main_hides_the_layout() -> None:
    assert StubEditorNoMainLayout(_ctx()).is_shown() is False
    assert StubEditorNoPaneLayout(_ctx()).is_shown() is True


def test_a_layout_without_main_has_no_tab(mock_site_context: Site) -> None:
    stub = make_stub()

    html = fetch(f"stubs/{stub.pk}").content.decode()

    assert "Editor no main" not in html
    assert "Editor no pane" in html


def test_an_area_has_its_own_url(mock_site_context: Site) -> None:
    stub = make_stub()

    url = _tab_url(stub.pk, "editor") + "/__areas/pane"

    response = fetch(
        url, htmx=True, hx_target=region_id_for(f"/test-panel/framework/{url}")
    )

    html = response.content.decode()
    assert "Pane line" in html
    assert "Rail line" not in html
    assert "data-editor-layout" not in html


def test_an_unknown_area_is_a_404(mock_site_context: Site) -> None:
    stub = make_stub()

    with pytest.raises(Http404):
        fetch(_tab_url(stub.pk, "editor") + "/__areas/footer")


def test_an_area_is_not_addressed_as_a_panel_in_a_stack(
    mock_site_context: Site,
) -> None:
    stub = make_stub()

    with pytest.raises(Http404):
        fetch(_tab_url(stub.pk, "editor") + "/__panels/pane")


def test_the_layout_renders_inside_the_instance_tab(mock_site_context: Site) -> None:
    stub = make_stub()

    html = fetch(_tab_url(stub.pk, "editor")).content.decode()

    document = lxml.html.fromstring(html)
    assert document.cssselect("#sidebar-nav")
    assert document.cssselect("[data-tab-set] [data-editor-layout]")
