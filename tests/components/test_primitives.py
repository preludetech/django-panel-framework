"""Tests for the framework's default primitives, rendered through their <c-panel-*> names."""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import lxml.html
import pytest
import pytest_django.fixtures

from django.core.paginator import Page, Paginator
from django.template import TemplateDoesNotExist
from django.utils import formats, timezone

from panel_framework import field_display
from tests.cotton_helpers import render_cotton


def _page(number: int) -> Page:
    return Paginator(list(range(30)), 10).page(number)


PRIMITIVE_DEFAULTS = [
    pytest.param(
        '<c-panel-chip variant="success" size="xs" data-testid="x">Active</c-panel-chip>',
        [("span[data-testid='x']", "Active")],
        id="panel-chip",
    ),
    pytest.param(
        '<c-panel-button variant="error" size="small" data-testid="x">Delete</c-panel-button>',
        [("button[type='button'][data-variant='error'][data-testid='x']", "Delete")],
        id="panel-button",
    ),
    pytest.param(
        '<c-panel-button dropdown="true">Delete</c-panel-button>',
        [("button[role='menuitem']", "Delete")],
        id="panel-button-menu-item",
    ),
    pytest.param(
        '<c-panel-button-group variant="right" class="ms-auto">Go</c-panel-button-group>',
        [("div.ms-auto", "Go")],
        id="panel-button-group",
    ),
    pytest.param(
        '<c-panel-dropdown-menu aria_label="More" trigger_variant="ghost" trigger_size="small" '
        'panel_class="fixed w-64"><c-panel-button dropdown="true">Edit</c-panel-button>'
        "<c-panel-dropdown-menu-separator /></c-panel-dropdown-menu>",
        [
            ("[x-data='panelDropdownMenu'] > button[aria-label='More']", None),
            ("[role='menu'][aria-label='More'] [role='separator']", None),
            ("[role='menu'] button[role='menuitem']", "Edit"),
            (".fixed.w-64 > [role='menu']", None),
        ],
        id="panel-dropdown-menu",
    ),
    pytest.param(
        '<c-panel-dropdown-menu aria_label="Switch" trigger_class="flex w-full border">'
        '<c-panel-button dropdown="true">Edit</c-panel-button></c-panel-dropdown-menu>',
        [("button.flex.w-full.border[aria-label='Switch']", None)],
        id="panel-dropdown-menu-with-trigger-class",
    ),
    pytest.param(
        '<c-panel-callout tone="warning" title="Careful" class="mt-2">Body</c-panel-callout>',
        [("[data-tone='warning'].mt-2", "Careful Body"), ("strong", "Careful")],
        id="panel-callout",
    ),
    pytest.param(
        '<c-panel-back-link href="/x/" hx-get="/x/">Back</c-panel-back-link>',
        [("a[href='/x/'][hx-get='/x/']", "Back")],
        id="panel-back-link",
    ),
    pytest.param(
        '<c-panel-page width="narrow" flush="true" class="extra">Body</c-panel-page>',
        [("div.extra", "Body")],
        id="panel-page",
    ),
    pytest.param(
        '<c-panel-date :value="value" />',
        [("time[datetime='2026-11-03']", None)],
        id="panel-date",
    ),
    pytest.param(
        '<c-panel-date :value="value" short />',
        [("time[datetime='2026-11-03']", "3 Nov")],
        id="panel-date-short",
    ),
    pytest.param(
        '<c-panel-datetime :value="moment" />',
        [("time[datetime^='2026-11-03T09:37']", None)],
        id="panel-datetime",
    ),
    pytest.param(
        '<c-panel-icon name="close" class="size-4" />',
        [("svg.size-4[aria-hidden='true'][data-icon='close'] > path", None)],
        id="panel-icon",
    ),
    pytest.param(
        '<c-panel-icon name="close" aria_label="Close" />',
        [("svg[role='img'][aria-label='Close'][data-icon='close']", None)],
        id="panel-icon-labelled",
    ),
]

PRIMITIVE_OVERRIDES = {
    "panel-chip": "<c-panel-chip>Hi</c-panel-chip>",
    "panel-button": "<c-panel-button>Hi</c-panel-button>",
    "panel-button-group": "<c-panel-button-group>Hi</c-panel-button-group>",
    "panel-dropdown-menu": "<c-panel-dropdown-menu>Hi</c-panel-dropdown-menu>",
    "panel-pagination": '<c-panel-pagination :page_obj="page_obj" />',
    "panel-dropdown-menu-separator": "<c-panel-dropdown-menu-separator />",
    "panel-callout": "<c-panel-callout>Hi</c-panel-callout>",
    "panel-back-link": "<c-panel-back-link>Hi</c-panel-back-link>",
    "panel-page": "<c-panel-page>Hi</c-panel-page>",
    "panel-date": '<c-panel-date :value="value" />',
    "panel-datetime": '<c-panel-datetime :value="moment" />',
    "panel-icon": '<c-panel-icon name="close" />',
    "panel-time-since": '<c-panel-time-since :value="moment" />',
}


def _render(source: str) -> lxml.html.HtmlElement:
    """The rendered primitive, under one wrapper, with fixed values to show."""
    with timezone.override("Africa/Johannesburg"):
        html = render_cotton(
            source,
            page_obj=_page(2),
            value=date(2026, 11, 3),
            moment=datetime(2026, 11, 3, 7, 37, tzinfo=UTC),
        )
    return lxml.html.fragment_fromstring(html, create_parent="div")


def _text(element: lxml.html.HtmlElement) -> str:
    return " ".join(element.text_content().split())


@pytest.mark.parametrize(("source", "expected"), PRIMITIVE_DEFAULTS)
def test_a_primitive_renders_its_documented_props_and_slot(
    source: str, expected: list[tuple[str, str | None]]
) -> None:
    root = _render(source)

    missing = [
        (selector, text)
        for selector, text in expected
        if not any(
            text is None or _text(element) == text
            for element in root.cssselect(selector)
        )
    ]
    assert missing == []


def test_pagination_shows_the_current_page_as_text_and_the_others_as_links() -> None:
    root = _render(
        '<c-panel-pagination :page_obj="page_obj" base_url="/t/" table_id="tbl" '
        'sort_by="name" page_param_name="p" />'
    )

    numbered_links = {
        _text(link): link.get("hx-get")
        for link in root.cssselect("a[hx-target='#tbl']")
        if _text(link).isdigit()
    }
    assert numbered_links == {
        "1": "/t/?p=1&sort=name&order=asc",
        "3": "/t/?p=3&sort=name&order=asc",
    }
    assert "2" in [_text(span) for span in root.cssselect("span")]
    assert "Page 2 of 3" in _text(root)


@pytest.mark.parametrize(
    ("source", "forbidden"),
    [
        pytest.param(
            "<c-panel-button>Hi</c-panel-button>",
            "[disabled], [autofocus], [aria-label]",
            id="panel-button-has-no-default-flags",
        ),
        pytest.param(
            '<c-panel-icon name="close" />',
            "[role], [aria-label]",
            id="panel-icon-without-a-label-is-decorative",
        ),
        pytest.param(
            '<c-panel-icon name="close" aria_label="Close" />',
            "[aria-hidden]",
            id="panel-icon-with-a-label-is-not-hidden",
        ),
    ],
)
def test_a_primitive_omits_what_its_props_leave_unset(
    source: str, forbidden: str
) -> None:
    assert _render(source).cssselect(forbidden) == []


def test_a_template_at_the_first_template_dir_replaces_a_primitive(
    tmp_path: Path, settings: pytest_django.fixtures.SettingsWrapper
) -> None:
    (tmp_path / "cotton").mkdir()
    for name in PRIMITIVE_OVERRIDES:
        (tmp_path / "cotton" / f"{name}.html").write_text(f"<i>{name} replaced</i>")
    settings.TEMPLATES[0]["DIRS"] = [str(tmp_path), *settings.TEMPLATES[0]["DIRS"]]

    not_replaced = [
        name
        for name, source in PRIMITIVE_OVERRIDES.items()
        if f"{name} replaced" not in _text(_render(source))
    ]

    assert not_replaced == []


def test_the_date_primitive_uses_the_display_format_field_display_uses() -> None:
    root = _render('<c-panel-date :value="value" />')

    assert _text(root) == formats.date_format(
        date(2026, 11, 3), field_display.DATE_DISPLAY_FORMAT
    )


def test_the_datetime_primitive_joins_the_date_and_time_display_formats() -> None:
    root = _render('<c-panel-datetime :value="moment" />')

    local = datetime(2026, 11, 3, 9, 37, tzinfo=ZoneInfo("Africa/Johannesburg"))
    with timezone.override("Africa/Johannesburg"):
        expected = formats.date_format(local, field_display.DATETIME_DISPLAY_FORMAT)
    assert _text(root) == expected


def test_the_icon_primitive_raises_for_a_name_with_no_icon_body() -> None:
    with pytest.raises(TemplateDoesNotExist, match="no_such_icon"):
        render_cotton('<c-panel-icon name="no_such_icon" />')


def test_a_host_adds_an_icon_by_adding_its_body_template(
    tmp_path: Path, settings: pytest_django.fixtures.SettingsWrapper
) -> None:
    icons = tmp_path / "panel_framework" / "icons"
    icons.mkdir(parents=True)
    (icons / "host_icon.html").write_text('<path d="M0 0h24" />')
    settings.TEMPLATES[0]["DIRS"] = [str(tmp_path), *settings.TEMPLATES[0]["DIRS"]]

    html = render_cotton('<c-panel-icon name="host_icon" />')

    assert 'data-icon="host_icon"><path d="M0 0h24" /></svg>' in html
