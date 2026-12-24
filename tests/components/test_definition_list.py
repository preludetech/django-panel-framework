"""Tests for the <c-panel-definition-list /> and <c-panel-definition-row /> cotton components."""

from __future__ import annotations

import lxml.html

from tests.cotton_helpers import render_cotton


def test_root_is_a_dl() -> None:
    html = render_cotton("<c-panel-definition-list>Body</c-panel-definition-list>")

    (dl,) = _parse(html).cssselect("dl")
    assert dl.text_content().strip() == "Body"


def test_a_row_renders_one_dt_then_one_dd() -> None:
    html = render_cotton(
        '<c-panel-definition-row label="Name">Value</c-panel-definition-row>'
    )

    terms = _parse(html).cssselect("dt, dd")
    assert [(term.tag, term.text_content().strip()) for term in terms] == [
        ("dt", "Name"),
        ("dd", "Value"),
    ]


def test_an_unknown_columns_value_still_renders_a_dl() -> None:
    html = render_cotton(
        '<c-panel-definition-list columns="7">Body</c-panel-definition-list>'
    )

    assert len(_parse(html).cssselect("dl")) == 1


def _parse(html: str) -> lxml.html.HtmlElement:
    return lxml.html.fragment_fromstring(html, create_parent="div")


def _list(layout: str) -> lxml.html.HtmlElement:
    source = (
        f'<c-panel-definition-list layout="{layout}">'
        '<c-panel-definition-row label="Name">Ada</c-panel-definition-row>'
        '<c-panel-definition-row label="Email">ada@example.com</c-panel-definition-row>'
        "</c-panel-definition-list>"
    )
    return _parse(render_cotton(source))


def test_both_layouts_render_each_row_as_a_term_and_a_value() -> None:
    for layout in ("stacked", "inline"):
        document = _list(layout)

        (dl,) = document.cssselect("dl")
        assert [dt.text_content() for dt in dl.cssselect("dt")] == ["Name", "Email"]
        assert [dd.text_content() for dd in dl.cssselect("dd")] == [
            "Ada",
            "ada@example.com",
        ]


def test_extra_attributes_land_on_the_list() -> None:
    document = lxml.html.fromstring(
        "<div>"
        + render_cotton(
            '<c-panel-definition-list layout="inline" data-test-list="x">Body</c-panel-definition-list>'
        )
        + "</div>"
    )

    assert document.cssselect("dl[data-test-list]")


def test_a_class_joins_the_lists_own_classes_in_both_layouts() -> None:
    for layout in ("stacked", "inline"):
        html = render_cotton(
            f'<c-panel-definition-list layout="{layout}" class="mt-3">Body</c-panel-definition-list>'
        )

        assert html.count("class=") == 1
        (dl,) = lxml.html.fromstring(f"<div>{html}</div>").cssselect("dl")
        assert "mt-3" in dl.get("class").split()
