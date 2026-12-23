"""Tests for the <c-panel-file-preview /> cotton component."""

from __future__ import annotations

import lxml.html

from tests.cotton_helpers import render_cotton


def _preview(attrs: str) -> lxml.html.HtmlElement:
    return lxml.html.fromstring(render_cotton(f"<c-panel-file-preview {attrs} />"))


def test_an_image_shows_the_file_with_its_name_as_the_alt_text() -> None:
    [image] = _preview('url="/files/1/preview/" name="Roof.png" kind="image"').xpath(
        ".//img"
    )

    assert (image.get("src"), image.get("alt")) == ("/files/1/preview/", "Roof.png")


def test_the_component_names_its_kind_and_its_alpine_component() -> None:
    preview = _preview('url="/files/1/preview/" name="Roof.png" kind="image"')

    assert (preview.get("data-file-preview"), preview.get("x-data")) == (
        "image",
        "filePreview",
    )


def test_the_failure_callout_starts_hidden_and_says_to_download() -> None:
    [callout] = _preview('url="/f/" name="Roof.png" kind="image"').xpath(
        './/*[@role="status"]'
    )

    assert (callout.get("hidden") is not None, "Download it instead" in callout.text_content()) == (
        True,
        True,
    )


def test_open_in_a_new_tab_goes_to_the_same_address_without_opener_access() -> None:
    [link] = _preview('url="/f/" name="Roof.png" kind="image"').xpath(".//a")

    assert (link.get("href"), link.get("target"), link.get("rel")) == (
        "/f/",
        "_blank",
        "noopener noreferrer",
    )


def test_the_name_and_address_are_escaped() -> None:
    html = render_cotton(
        '<c-panel-file-preview :url="url" :name="name" kind="image" />',
        url='/f/"><script>x</script>',
        name='"><b>x</b>.png',
    )

    assert ("<script>x" in html, "<b>x</b>" in html) == (False, False)
