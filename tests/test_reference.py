"""The component reference page: staff-only, every component, no query cost.

`component_reference` is a plain `staff_member_required` view, so most tests
run against the isolated test URLconf at `/test-panel/components/`
(`tests/urls.py`, `tests/root_urls.py`). That URLconf answers every unknown
address with 200, so one test mounts the page the way a host does, with
`tests/host_urls.py`.
"""

from __future__ import annotations

import re
from collections import Counter
from html.parser import HTMLParser
from urllib.parse import urljoin

import lxml.html
import pytest
from pytest_django.fixtures import SettingsWrapper

from django.contrib.auth import get_user_model
from django.http import HttpRequest, HttpResponse
from django.template.loader import render_to_string
from django.test import Client, RequestFactory
from django.urls import reverse

from panel_framework.actions import CHOOSE_AGAIN_MESSAGE
from panel_framework.reference import example_context
from panel_framework.sites import resolve_site
from tests.helpers import make_staff_user, make_stub
from tests.view_helpers import fetch

pytestmark = pytest.mark.django_db

# One id prefix per component family the reference page documents, matching
# the section headings in _examples.html. `attention-list` and
# `attention-row` are separate names: both `panel-attention-list` and
# `panel-attention-row` are public components with their own example ids.
COMPONENT_NAMES = [
    "page-header",
    "page-header-more",
    "stat-tile",
    "stat-row",
    "status-badge",
    "avatar-chip",
    "attention-list",
    "attention-row",
    "progress-bar",
    "copy-value",
    "card",
    "definition-list",
    "definition-row",
    "toolbar",
    "search-field",
    "filter-toggle",
    "applied-filter",
    "empty-state",
    "skeleton",
    "table",
    "list",
    "heading",
    "file-field",
    "search-choice",
    "callout",
    "reason-dialog",
    "delete-dialog",
    "after-fields",
    "lazy-panel",
    "editable-list",
    "editor-layout",
    "data-table",
    "data-table-row-actions",
    "entry-stream",
    "editor-widgets",
    "toasts",
]


def _render_examples(request: HttpRequest | None = None) -> str:
    return render_to_string(
        "panel_framework/reference/_examples.html",
        example_context(request or RequestFactory().get("/test-panel/components/")),
    )


def test_examples_partial_renders_with_no_queries(
    django_assert_num_queries, mock_site_context: object
) -> None:
    request = RequestFactory().get("/test-panel/components/")
    # The host's context processor looks the site up once per request. That is
    # the host's query, not one of the page's.
    resolve_site(request)

    with django_assert_num_queries(0):
        _render_examples(request)


class _SidePanelDialogs(HTMLParser):
    """Records, per `x-data="sidePanel"` element, whether a `<dialog>` sits inside it."""

    VOID = {"input", "br", "hr", "img", "meta", "link"}

    def __init__(self) -> None:
        super().__init__()
        self.stack: list[tuple[str, int | None]] = []
        self.has_dialog: list[bool] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self.VOID:
            return
        index: int | None = None
        if dict(attrs).get("x-data") == "sidePanel":
            index = len(self.has_dialog)
            self.has_dialog.append(False)
        if tag == "dialog":
            for _, open_index in self.stack:
                if open_index is not None:
                    self.has_dialog[open_index] = True
        self.stack.append((tag, index))

    def handle_endtag(self, tag: str) -> None:
        while self.stack:
            open_tag, _ = self.stack.pop()
            if open_tag == tag:
                break


def test_every_side_panel_in_the_examples_holds_a_dialog() -> None:
    """A sidePanel with no <dialog> throws in its init on the reference page."""
    html = _render_examples()
    parser = _SidePanelDialogs()
    parser.feed(html)
    assert False not in parser.has_dialog


def test_examples_partial_has_no_duplicate_ids() -> None:
    html = _render_examples()
    # `data-refocus-id="…"` names an element's id without being one.
    ids = Counter(re.findall(r'(?<![-\w])id="([^"]+)"', html))
    duplicates = {element_id: count for element_id, count in ids.items() if count > 1}
    assert duplicates == {}


def test_reference_has_each_example() -> None:
    html = _render_examples()
    example_ids = [
        "reason-dialog-required",
        "reason-dialog-choices",
        "reason-dialog-choices-required",
        "modal-footer-stepping",
        "lazy-panel-as-of",
        "data-table-row-detail",
        "data-table-child-rows",
        "data-table-compact",
        "data-table-end-note",
        "data-table-reorder",
        "data-table-post-button",
        "data-table-polling",
        "form-field-optional",
        "file-field-dialog",
        "file-field-error",
        "file-field-inline",
        "editable-list-default",
        "editable-list-empty",
        "editable-list-cap",
        "editable-list-table",
        "editable-list-pictures",
        "editable-list-table-pictures",
        "editable-list-reorder",
        "editor-widgets-live",
        "editor-widgets-segmented-wrap",
        "editor-widgets-segmented-empty",
        "editor-widgets-position-empty",
        "editor-widgets-position-refused",
        "editor-widgets-swatches-white",
        "editor-widgets-swatches-custom",
        "editor-widgets-swatches-no-custom",
        "editor-widgets-swatches-refused",
        "editor-widgets-slider-no-unit",
        "editor-widgets-counted-over",
        "editor-widgets-counted-refused",
        "tile-picker-single",
        "tile-picker-several",
        "tile-picker-refused",
        "tile-picker-empty",
        "tile-picker-narrow",
        "data-table-tile-layout",
    ]

    assert [name for name in example_ids if f'id="{name}"' not in html] == []


def test_reference_shows_a_still_toast_card_at_each_level_and_one_with_undo() -> None:
    """A still card has no component to time it out, and its button is off."""
    (fieldset,) = _reference_document().xpath(
        '//div[@id="toasts-levels"]//fieldset[@disabled]'
    )
    cards = fieldset.cssselect("[data-toast-level]")

    assert [card.get("data-toast-level") for card in cards] == [
        "success",
        "info",
        "warning",
        "error",
        "success",
    ]
    assert len(fieldset.cssselect("[data-toast-undo] [hx-post]")) == 1
    assert fieldset.cssselect("[x-data], [x-cloak]") == []


def test_reference_lazy_panel_shows_its_as_of_stamp() -> None:
    document = lxml.html.fromstring(_render_examples())

    assert document.cssselect("#lazy-panel-as-of [data-testid='as-of']")


def test_reference_child_rows_example_has_a_chevron_that_starts_open() -> None:
    html = _render_examples()
    assert 'aria-expanded="true"' in html


def test_reference_reason_dialogs_are_inert() -> None:
    html = _render_examples()
    assert html.count("hx-disable") >= 3


def test_reference_delete_dialog_shows_a_refusal_at_the_top() -> None:
    (body,) = _reference_document().xpath(
        '//div[@id="delete-dialog-refused"]//*[@data-modal-scroll]'
    )

    first_visible = next(child for child in body if child.get("hidden") is None)
    assert first_visible.get("data-error-summary") is not None


def test_reference_delete_dialog_lists_what_else_goes() -> None:
    items = _reference_document().xpath('//div[@id="delete-dialog-refused"]//li')

    assert len(items) == 2


def test_reference_blocked_delete_dialog_lists_what_blocks_it() -> None:
    (dialog,) = _reference_document().xpath('//div[@id="delete-dialog-blocked"]')

    assert len(dialog.cssselect("[data-error-summary] li")) == 2
    assert not dialog.cssselect("button[type='submit']")


def test_reference_delete_dialog_cannot_submit() -> None:
    (form,) = _reference_document().xpath('//div[@id="delete-dialog-refused"]//form')

    assert form.xpath("ancestor::*[@hx-disable]")


def test_anonymous_user_is_redirected_to_admin_login(client: Client) -> None:
    response = client.get("/test-panel/components/")
    assert response.status_code == 302
    assert response["Location"].startswith(reverse("admin:login"))


def test_non_staff_user_is_redirected_to_admin_login(
    client: Client, mock_site_context: object
) -> None:
    user = get_user_model().objects.create_user(
        email="learner@test.local",
        password="testpass",  # pragma: allowlist secret
        is_staff=False,
    )
    client.force_login(user)
    response = client.get("/test-panel/components/")
    assert response.status_code == 302
    assert response["Location"].startswith(reverse("admin:login"))


def test_staff_user_gets_200(client: Client, mock_site_context: object) -> None:
    client.force_login(make_staff_user())
    response = client.get("/test-panel/components/")
    assert response.status_code == 200


def test_the_reference_page_under_the_default_shell_has_its_own_title_and_examples(
    client: Client, mock_site_context: object
) -> None:
    client.force_login(make_staff_user())

    response = client.get("/test-panel/components/")

    html = response.content.decode()
    title = lxml.html.fromstring(html).findtext(".//title").strip()
    default_shell = render_to_string(
        "panel_framework/shell/base.html", request=response.wsgi_request
    )
    main_start = html.index('id="interface-main"')
    assert title
    assert title != lxml.html.fromstring(default_shell).findtext(".//title").strip()
    assert main_start < html.index('id="table-default"')


def test_every_component_has_at_least_one_example_id(
    client: Client, mock_site_context: object
) -> None:
    client.force_login(make_staff_user())

    html = client.get("/test-panel/components/").content.decode()

    assert [name for name in COMPONENT_NAMES if f'id="{name}-' not in html] == []


def _addresses(main: lxml.html.HtmlElement, *attributes: str) -> set[str]:
    """The addresses those attributes hold, without fragments and data URLs."""
    return {
        element.get(attribute)
        for attribute in attributes
        for element in main.xpath(f".//*[@{attribute}]")
        if not element.get(attribute).startswith(("#", "data:"))
    }


def test_every_address_on_the_page_is_served_in_a_host(
    client: Client, settings: SettingsWrapper, mock_site_context: object
) -> None:
    settings.ROOT_URLCONF = "tests.host_urls"
    # Its default of DENY is what a host has, and it would stop the PDF frame.
    settings.MIDDLEWARE = [
        *settings.MIDDLEWARE,
        "django.middleware.clickjacking.XFrameOptionsMiddleware",
    ]
    client.force_login(make_staff_user())
    page_url = reverse("panel_framework:component_reference")

    page = client.get(page_url)

    main = lxml.html.fromstring(page.content.decode()).get_element_by_id(
        "interface-main"
    )
    got = {
        address: client.get(urljoin(page_url, address)).status_code
        for address in _addresses(main, "src", "data-src", "href", "hx-get")
    }
    posted = {
        address: client.post(urljoin(page_url, address)).status_code
        for address in _addresses(main, "hx-post", "action")
    }
    # The missing picture is an example of a file that cannot load.
    assert {a: s for a, s in got.items() if s != 200} == {
        "/test-panel/missing-image.png": 404
    }
    assert posted
    assert {a: s for a, s in posted.items() if s == 404} == {}

    (lazy_address,) = main.xpath('.//*[@id="lazy-region-default"]//@hx-get')
    lazy = client.get(urljoin(page_url, lazy_address), headers={"HX-Request": "true"})
    assert lxml.html.fromstring(lazy.content.decode()).xpath(
        'descendant-or-self::*[@id="lazy-region-content"]'
    )

    (pdf_address,) = main.xpath('.//*[@data-example="pdf"]//iframe/@data-src')
    pdf = client.get(urljoin(page_url, pdf_address))
    assert pdf["Content-Type"] == "application/pdf"
    assert pdf["Content-Disposition"].startswith("inline")
    assert pdf["X-Frame-Options"] == "SAMEORIGIN"
    assert pdf.content.startswith(b"%PDF-")


def test_an_unknown_example_value_leaves_the_answer_as_it_was(
    client: Client, mock_site_context: object
) -> None:
    client.force_login(make_staff_user())
    page_url = reverse("panel_framework_test:component_reference")

    response = client.get(f"{page_url}?example=unknown", headers={"HX-Request": "true"})

    assert lxml.html.fromstring(response.content.decode()).xpath(
        'descendant-or-self::*[@id="data-table-free-input-filters-region"]'
    )


def test_a_post_with_an_example_value_is_answered_as_the_page(
    client: Client, mock_site_context: object
) -> None:
    client.force_login(make_staff_user())
    page_url = reverse("panel_framework_test:component_reference")

    response = client.post(f"{page_url}?example=sample-pdf")

    assert response["Content-Type"].startswith("text/html")


ROLE_BY_TONE = {"info": None, "warning": None, "error": "alert", "success": "status"}


def _reference_document() -> lxml.html.HtmlElement:
    return lxml.html.fromstring(_render_examples())


@pytest.mark.parametrize("tone", ["info", "warning", "error", "success"])
def test_reference_shows_a_callout_in_a_card_in_each_tone(tone: str) -> None:
    """Each tone shows both with and without a title."""
    callouts = _reference_document().xpath(
        f'//*[@data-panel-box]//div[@id="callout-{tone}"]//*[@data-tone="{tone}"]'
    )

    assert [bool(callout.xpath("./strong")) for callout in callouts] == [False, True]
    assert [callout.get("role") for callout in callouts] == [ROLE_BY_TONE[tone]] * 2


@pytest.mark.parametrize(
    ("example_id", "inside"),
    [
        ("callout-two-lines", ".//*[@data-tone]"),
        ("callout-list", ".//*[@data-tone]/ul/li[2]"),
        ("callout-action", ".//*[@data-tone]//button"),
        ("callout-table", ".//*[@data-tone]/following::table"),
    ],
)
def test_reference_shows_each_shape_of_a_callout_in_a_card(
    example_id: str, inside: str
) -> None:
    (example,) = _reference_document().xpath(f'//div[@id="{example_id}"]')

    assert example.xpath(inside)


@pytest.mark.parametrize(
    ("example_id", "inside"),
    [
        ("callout-text-two-lines", ".//*[@data-tone]//svg"),
        ("callout-text-cell", ".//td/*[@data-tone]"),
        ("callout-text-row", ".//li//*[@data-item-footer]/*[@data-tone]"),
        ("callout-text-definition", ".//dd/*[@data-tone]"),
        ("callout-text-field", ".//input/following-sibling::*//*[@data-tone]"),
        ("callout-text-footer", ".//footer//*[@data-tone]/following-sibling::button"),
    ],
)
def test_reference_shows_a_text_callout_in_each_of_its_places(
    example_id: str, inside: str
) -> None:
    (example,) = _reference_document().xpath(f'//div[@id="{example_id}"]')

    assert example.xpath(inside)


def test_reference_shows_a_text_callout_in_each_tone() -> None:
    tones = _reference_document().xpath(
        '//div[@id="callout-text-tones"]//*[@data-tone]'
    )

    assert [callout.get("data-tone") for callout in tones] == [
        "error",
        "warning",
        "info",
    ]


def test_reference_shows_a_text_callout_without_an_icon() -> None:
    bare = _reference_document().xpath(
        '//div[@id="callout-text-no-icon"]//*[@data-tone]'
    )

    assert [callout.xpath(".//svg") for callout in bare] == [[]]


def test_reference_shows_the_success_text_callout_only_in_a_footer() -> None:
    success = _reference_document().xpath(
        '//*[@id="callout-text"]//*[@data-tone="success"]'
    )

    assert [bool(callout.xpath("ancestor::footer")) for callout in success] == [True]


@pytest.mark.parametrize("tone", ["info", "warning", "error", "success"])
def test_reference_shows_a_page_callout_in_each_tone(tone: str) -> None:
    """Each tone shows bare, then with a title and an action."""
    cards = _reference_document().xpath(
        f'//div[@id="callout-page-{tone}"]//*[@data-panel-box][@data-tone="{tone}"]'
    )

    assert [bool(card.xpath(".//strong")) for card in cards] == [False, True]
    assert [bool(card.xpath(".//a")) for card in cards] == [False, True]


def test_reference_shows_a_page_callout_with_a_two_line_message() -> None:
    (example,) = _reference_document().xpath('//div[@id="callout-page-two-lines"]')

    assert example.xpath(".//*[@data-panel-box][@data-tone]")


def test_reference_shows_a_merged_notice_with_five_items() -> None:
    (example,) = _reference_document().xpath('//div[@id="callout-page-merged"]')

    assert len(example.xpath(".//*[@data-panel-box]//ul/li")) == 5


@pytest.mark.parametrize("tone", ["info", "warning", "error", "success"])
def test_reference_shows_a_form_callout_in_each_tone(tone: str) -> None:
    callouts = _reference_document().xpath(
        f'//div[@id="callout-form-{tone}"]/*[@data-panel-callout-form]'
    )

    assert [callout.get("data-tone") for callout in callouts] == [tone]


@pytest.mark.parametrize(
    ("example_id", "inside"),
    [
        ("callout-form-title", "./*[@data-panel-callout-form]/strong"),
        ("callout-form-list", "./*[@data-panel-callout-form]/ul/li[2]"),
        ("callout-form-two-lines", "./*[@data-panel-callout-form]"),
        ("callout-form-top", ".//*[@data-panel-callout-form]/following::input"),
    ],
)
def test_reference_shows_each_shape_of_a_form_callout(
    example_id: str, inside: str
) -> None:
    (example,) = _reference_document().xpath(f'//div[@id="{example_id}"]')

    assert example.xpath(inside)


def test_reference_gives_every_callout_an_element_of_its_own() -> None:
    callouts = _reference_document().xpath('//section[./h2="Callout"]//*[@data-tone]')

    assert len(callouts) == len({callout.getparent() for callout in callouts})


def _example_block(html: str, example_id: str) -> str:
    """The markup of one example wrapper, up to the next example or section.

    A wrapper whose id starts with "id_" belongs to a form field, such as its
    error, and does not end the example.
    """
    start = html.index(f'id="{example_id}"')
    next_example = re.compile(r'<div id="(?!id_)|</section>').search(html, start)
    return html[start : next_example.start() if next_example else len(html)]


def test_file_field_dialog_example_shows_the_current_file_and_a_remove_checkbox() -> (
    None
):
    block = _example_block(_render_examples(), "file-field-dialog")

    root = lxml.html.fragment_fromstring(block + "</div>", create_parent="div")
    assert "first-aid-certificate.pdf" in block
    assert "certificates/2026/" not in block
    assert root.cssselect("input[type='checkbox'][name$='-clear']")
    assert root.cssselect("input[type='file']")


def test_file_field_error_example_shows_the_choose_again_message_and_a_summary() -> (
    None
):
    block = _example_block(_render_examples(), "file-field-error")
    assert CHOOSE_AGAIN_MESSAGE in block
    assert "data-error-summary" in block


def test_file_field_inline_example_posts_multipart_with_no_remove_checkbox() -> None:
    block = _example_block(_render_examples(), "file-field-inline")
    assert 'hx-encoding="multipart/form-data"' in block
    assert 'type="checkbox"' not in block


def test_file_field_inline_example_wrapper_disables_htmx() -> None:
    """The inline example's Save used to post for real and nest a copy of the page."""
    html = _render_examples()
    start = html.index('<div id="file-field-inline"')
    assert "hx-disable" in html[start : html.index(">", start)]


def test_no_file_field_dialog_example_can_post() -> None:
    html = _render_examples()
    for example_id in ("file-field-dialog", "file-field-error"):
        assert "hx-post" not in _example_block(html, example_id)


def test_reference_editable_list_cap_example_hides_the_add_trigger() -> None:
    block = _example_block(_render_examples(), "editable-list-cap")
    assert "data-editable-list-cap" in block
    assert 'data-editable-list-action="add_entry"' not in block


def _add_trigger_looks(html: str) -> set[str]:
    buttons = lxml.html.fromstring(f"<div>{html}</div>").xpath(
        "//*[@data-editable-list-action='add_entry']"
    )
    return {button.get("class") for button in buttons}


def test_reference_editable_list_draws_add_the_way_a_real_panel_does(
    mock_site_context: object,
) -> None:
    """The examples drew Add as a secondary button while a real editable list
    draws it primary."""
    path = f"stubs/{make_stub().pk}/__tabs/entries"
    real = fetch(path, htmx=True).content.decode()

    assert _add_trigger_looks(_render_examples()) == _add_trigger_looks(real)


def test_reference_shows_pictures_in_a_table_layout_editable_list() -> None:
    """Pictures in the table layout were never shown: its only example had none."""
    rows = _reference_document().xpath(
        '//div[@id="editable-list-table-pictures"]//tr[@data-editable-list-entry]'
    )

    assert [len(row.xpath(".//img")) for row in rows] == [1, 1, 0]
    assert len(rows[2].xpath('.//*[@aria-hidden="true"]//*[local-name()="svg"]')) == 1


def test_reference_editor_layout_example_shows_rail_main_and_pane() -> None:
    block = _example_block(_render_examples(), "editor-layout-default")
    assert 'data-editor-areas="rail-main-pane"' in block


def test_reference_editor_layout_example_holds_a_live_form() -> None:
    block = _example_block(_render_examples(), "editor-layout-default")
    assert 'x-data="liveForm"' in block
    assert "data-live-form" in block


def test_reference_tab_counts_example_shows_labelled_and_plain_counts() -> None:
    block = _example_block(_render_examples(), "tab-counts-default")

    assert "2 open" in block
    assert "3 closed" in block
    assert block.count('aria-hidden="true"') == 1
    visible_counts = lxml.html.fromstring(block).xpath(
        '//span[not(@aria-hidden) and normalize-space(text())="4"]'
    )
    assert len(visible_counts) == 1


def test_reference_reorder_example_offers_moves_with_nowhere_to_post() -> None:
    document = lxml.html.fromstring(_render_examples())

    [example] = document.cssselect("#data-table-reorder")

    assert len(example.cssselect("tbody [data-sortable-handle]")) == 3
    assert len(example.cssselect("ul [data-direction]")) == 6
    assert example.cssselect("[data-reorder-url]") == []


def test_reference_entry_stream_example_shows_each_kind_of_entry() -> None:
    root = lxml.html.fromstring(_render_examples())

    [example] = root.cssselect("#entry-stream-default")

    assert set(example.xpath(".//article/@data-placement")) == {
        "start",
        "end",
        "centre",
    }
    assert set(example.xpath(".//article/@data-background")) == {
        "neutral",
        "own",
        "private",
    }
    assert len(example.cssselect("time[data-entry-day]")) == 2
    assert len(example.cssselect("[data-entry-toggle]")) == 1
    # The page has no panel to answer the request.
    assert example.cssselect("[data-entry-stream-older]") == []


def test_the_empty_table_example_shows_its_create_button() -> None:
    root = lxml.html.fromstring(_render_examples())

    assert len(root.xpath("//*[@id='empty-state-table']//button")) == 1


def _post_editor_widgets(client: Client, alignment: str) -> HttpResponse:
    client.force_login(make_staff_user())
    return client.post(
        reverse("panel_framework_test:component_reference") + "?example=editor-widgets",
        {
            "editor-widgets-title": "Open day",
            "editor-widgets-description": "Doors open at 09:00.",
            "editor-widgets-text_size": "56",
            "editor-widgets-text_position": "bottom_left",
            "editor-widgets-alignment": alignment,
        },
        HTTP_HX_REQUEST="true",
    )


def test_the_editor_widgets_example_saves_a_valid_value(
    client: Client, mock_site_context: object
) -> None:
    response = _post_editor_widgets(client, "centre")

    assert response.status_code == 204


def test_the_editor_widgets_example_redraws_its_form_for_an_unknown_value(
    client: Client, mock_site_context: object
) -> None:
    response = _post_editor_widgets(client, "diagonal")

    assert response.status_code == 422
    root = lxml.html.fromstring(response.content.decode())
    assert root.get("id") == "editor-widgets-form"
    assert root.cssselect("#id_editor-widgets-alignment_error")


@pytest.mark.parametrize(
    ("query", "tables"),
    [("", 0), ("?images-layout=table", 1)],
    ids=["tiles", "table"],
)
def test_the_tile_layout_example_answers_with_its_own_region(
    client: Client, mock_site_context: object, query: str, tables: int
) -> None:
    client.force_login(make_staff_user())

    response = client.get(
        reverse("panel_framework_test:component_reference") + query,
        HTTP_HX_REQUEST="true",
        HTTP_HX_TARGET="data-table-tile-layout-region",
    )

    root = lxml.html.fromstring(response.content.decode())
    assert root.get("id") == "data-table-tile-layout-region"
    assert len(root.cssselect("table")) == tables


def test_the_tile_layout_examples_bulk_action_changes_nothing(
    client: Client, mock_site_context: object
) -> None:
    client.force_login(make_staff_user())

    response = client.post(
        reverse("panel_framework_test:component_reference"),
        {"mode": "keys", "keys": ["harbour", "city"]},
        HTTP_HX_REQUEST="true",
        HTTP_HX_TARGET="app-modal-body",
    )

    assert response.status_code == 204
