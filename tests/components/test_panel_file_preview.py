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

    assert (
        callout.get("hidden") is not None,
        "Download it instead" in callout.text_content(),
    ) == (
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


def _pdf_frame() -> lxml.html.HtmlElement:
    [frame] = _preview('url="/f/1/" name="Roof.pdf" kind="pdf"').xpath(".//iframe")
    return frame


def test_a_pdf_is_framed_with_the_file_name_as_its_title() -> None:
    assert _pdf_frame().get("title") == "Roof.pdf"


def test_a_pdf_frame_has_no_address_until_the_script_gives_it_one() -> None:
    frame = _pdf_frame()

    assert (frame.get("src"), frame.get("data-src")) == (None, "/f/1/")


def test_a_pdf_frame_has_no_sandbox() -> None:
    assert _pdf_frame().get("sandbox") is None


def test_a_pdf_frame_starts_inside_a_hidden_wrapper() -> None:
    [wrapper] = _preview('url="/f/1/" name="Roof.pdf" kind="pdf"').xpath(
        ".//div[iframe]"
    )

    assert wrapper.get("hidden") is not None


def test_a_pdf_frame_carries_no_hidden_binding() -> None:
    assert _pdf_frame().get("x-bind:hidden") is None


def test_a_pdf_has_no_image() -> None:
    assert _preview('url="/f/1/" name="Roof.pdf" kind="pdf"').xpath(".//img") == []


def test_an_image_has_no_frame() -> None:
    assert _preview('url="/f/1/" name="Roof.png" kind="image"').xpath(".//iframe") == []


def test_the_pdf_title_and_address_are_escaped() -> None:
    html = render_cotton(
        '<c-panel-file-preview :url="url" :name="name" kind="pdf" />',
        url='/f/"><script>x</script>',
        name='"><b>x</b>.pdf',
    )

    assert ("<script>x" in html, "<b>x</b>" in html) == (False, False)
