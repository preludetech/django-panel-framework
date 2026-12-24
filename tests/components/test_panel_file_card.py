"""Tests for the <c-panel-file-card /> cotton component."""

from __future__ import annotations

import lxml.html

from tests.cotton_helpers import render_cotton


def _card(attrs: str) -> lxml.html.HtmlElement:
    return lxml.html.fromstring(render_cotton(f"<c-panel-file-card {attrs} />"))


def test_a_card_shows_the_format_name_and_size() -> None:
    card = _card('name="programme.pdf" file_format="PDF" size="24 KB"')

    assert card.text_content().split() == ["PDF", "programme.pdf", "24", "KB"]


def test_href_gives_a_download_button_named_after_the_file() -> None:
    [link] = _card('name="programme.pdf" href="/files/1/"').xpath(".//a")

    assert (link.get("href"), link.get("aria-label")) == (
        "/files/1/",
        "Download programme.pdf",
    )


def test_download_puts_the_download_attribute_on_the_link() -> None:
    [link] = _card('name="programme.pdf" href="/files/1/" download="true"').xpath(
        ".//a"
    )

    assert link.get("download") is not None


def test_without_download_the_link_has_no_download_attribute() -> None:
    [link] = _card('name="programme.pdf" href="/files/1/"').xpath(".//a")

    assert link.get("download") is None


def test_without_href_the_note_stands_in_for_the_button() -> None:
    card = _card('name="programme.pdf" note="No longer available"')

    assert card.xpath(".//a") == []
    assert "No longer available" in card.text_content()


def test_the_note_is_left_out_when_the_file_can_be_downloaded() -> None:
    card = _card('name="programme.pdf" href="/files/1/" note="No longer available"')

    assert "No longer available" not in card.text_content()


def test_an_unknown_format_reads_file() -> None:
    label = _card('name="programme"').cssselect("span")[0]

    assert label.text_content().strip()


def test_the_name_is_escaped() -> None:
    html = render_cotton(
        '<c-panel-file-card :name="name" />', name="<script>alert(1)</script>.pdf"
    )

    assert "<script>" not in html


def test_preview_url_wraps_the_format_name_and_size_in_one_dialog_link() -> None:
    card = _card(
        'name="photo.png" file_format="PNG" size="24 KB" '
        'href="/files/1/" preview_url="/files/1/preview/"'
    )

    [link] = card.xpath(".//a[@data-file-card-preview]")

    assert (
        link.get("href"),
        link.get("hx-get"),
        link.get("hx-target"),
        link.get("hx-swap"),
        link.get("hx-disabled-elt"),
        link.get("aria-haspopup"),
        link.get("aria-label"),
        link.text_content().split(),
    ) == (
        "/files/1/preview/",
        "/files/1/preview/",
        "#app-modal-body",
        "innerHTML",
        "this",
        "dialog",
        "Preview photo.png",
        ["PNG", "photo.png", "24", "KB"],
    )


def test_download_is_beside_the_preview_link_not_inside_it() -> None:
    card = _card('name="photo.png" href="/files/1/" preview_url="/files/1/preview/"')

    assert card.xpath(".//a[@data-file-card-preview]//a") == []
    assert card.xpath('.//a[@aria-label="Download photo.png"]/@href') == ["/files/1/"]


def test_without_preview_url_there_is_no_preview_link() -> None:
    card = _card('name="photo.png" href="/files/1/"')

    assert card.xpath(".//a[@data-file-card-preview]") == []


def test_the_preview_link_label_is_escaped() -> None:
    html = render_cotton(
        '<c-panel-file-card :name="name" preview_url="/p/" />', name='"><b>x</b>.png'
    )

    assert "<b>x</b>" not in html
