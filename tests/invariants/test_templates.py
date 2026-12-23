"""The template contract: no |safe, and both routes a downstream extends by."""

from __future__ import annotations

import copy
import re
from pathlib import Path

import lxml.html
import pytest
import pytest_django.fixtures

from django.contrib.sites.models import Site
from django.db.models import Model
from django.template.loader import render_to_string
from django.test import RequestFactory

from panel_framework.actions import PanelAction
from panel_framework.context import PanelContext
from panel_framework.panels import Panel, TabSet
from panel_framework.testing import action_rules, template_rules
from panel_framework.views import SectionConfigBase
from tests.helpers import make_stub
from tests.stub_panels import StubDetailsPanel, StubHiddenPanel

FRAMEWORK_ROOT = Path(__file__).resolve().parents[2] / "panel_framework"
TESTS_DIR = Path(__file__).resolve().parent.parent
TEMPLATES_DIR = FRAMEWORK_ROOT / "templates"
OVERRIDES_DIR = TESTS_DIR / "template_overrides"
COMPONENTS_DIR = TEMPLATES_DIR / "cotton"
FRAMEWORK_CSS = FRAMEWORK_ROOT / "css" / "panel_framework.css"
MODAL_HOST = TEMPLATES_DIR / "panel_framework" / "partials" / "modal_host.html"
SIDE_PANEL_HOST = FRAMEWORK_ROOT / "css" / "side_panel.css"
PARTIALS_DIR = TEMPLATES_DIR / "panel_framework" / "partials"
FRAMEWORK_SCRIPT = (
    FRAMEWORK_ROOT / "static" / "panel_framework" / "js" / "alpine-components.js"
)
INLINE_FORM = PARTIALS_DIR / "inline_record_form.html"
PANELS_DIR = TEMPLATES_DIR / "panel_framework" / "panels"
# Every template that renders inside #app-modal or a bottom sheet.
DIALOG_TEMPLATES = (
    *sorted((TEMPLATES_DIR / "panel_framework" / "modal").glob("*.html")),
    MODAL_HOST,
    PARTIALS_DIR / "table_sheet.html",
    PARTIALS_DIR / "bulk_confirmation.html",
    PARTIALS_DIR / "bulk_result.html",
    PARTIALS_DIR / "action_unavailable.html",
    PARTIALS_DIR / "action_denied.html",
)
DIALOG_BODIES = tuple(
    path
    for path in DIALOG_TEMPLATES
    if path.name not in ("modal_host.html", "table_sheet.html")
)

RAW_HEX_COLOUR = re.compile(r"#[0-9a-fA-F]{3,8}\b")
RAW_TAILWIND_PALETTE_CLASS = re.compile(
    r"(bg|text|border|ring|fill|stroke)-(slate|gray|zinc|neutral|stone|red|orange"
    r"|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple"
    r"|fuchsia|pink|rose)-\d"
)


class _PlainPanel(Panel):
    title = "Plain"


class _AddThingAction(PanelAction):
    label = "Add thing"
    action_name = "add_thing"
    renders_in_header = True


class _ArchiveAction(PanelAction):
    label = "Archive"
    variant = "secondary"
    action_name = "archive"


class _PanelWithHeaderAndFooterActions(Panel):
    title = "With actions"

    def get_actions(self) -> list[PanelAction]:
        return [_AddThingAction(), _ArchiveAction()]


class _PanelWithTwoRefreshEvents(Panel):
    title = "Refreshing"
    refresh_events = ("a", "b")


class _TabsWithAHiddenOne(TabSet):
    title = "Sections"
    children = {
        "shown": _PlainPanel,
        "also_shown": _PlainPanel,
        "hidden": StubHiddenPanel,
    }


class _TabsWithOneChild(TabSet):
    title = "Sections"
    children = {"only": _PlainPanel}


def _bind(
    panel_class: type[Panel], instance: Model | None = None, name: str = "x"
) -> Panel:
    return panel_class(
        PanelContext(
            request=RequestFactory().get("/p"),
            instance=instance,
            base_url="/p",
            name=name,
            config=SectionConfigBase,
        )
    )


def _render(panel: Panel) -> str:
    return render_to_string(
        panel.template_name, panel.get_context_data(), request=panel.request
    )


@pytest.fixture
def leaf_override(settings: pytest_django.fixtures.SettingsWrapper) -> None:
    """Put a downstream-style override of panels/panel.html ahead of the app's."""
    templates = copy.deepcopy(settings.TEMPLATES)
    templates[0]["DIRS"] = [str(OVERRIDES_DIR), *templates[0]["DIRS"]]
    settings.TEMPLATES = templates


def test_no_panel_framework_template_uses_safe() -> None:
    assert template_rules.files_using_safe(TEMPLATES_DIR) == []


@pytest.mark.usefixtures("leaf_override")
@pytest.mark.django_db
def test_an_override_of_the_leaf_keeps_the_base_markup(mock_site_context: Site) -> None:
    html = _render(_bind(_PlainPanel))

    assert "<p data-override-marker>overridden</p>" in html
    assert ">Plain</h2>" in html
    assert 'data-panel="x"' in html


@pytest.mark.django_db
def test_a_panel_template_extending_the_framework_template_renders_both(
    mock_site_context: Site,
) -> None:
    html = _render(_bind(StubDetailsPanel, make_stub(name="Extended")))

    assert "<p data-stub-details>Extended</p>" in html
    assert ">Details</h2>" in html
    assert '<section data-panel="x"' in html


@pytest.mark.django_db
def test_a_leaf_declaring_refresh_events_refetches_its_own_region(
    mock_site_context: Site,
) -> None:
    panel = _bind(_PanelWithTwoRefreshEvents)

    html = _render(panel)

    assert 'hx-trigger="a from:body delay:10ms, b from:body delay:10ms"' in html
    assert f'hx-target="#{panel.region_id}"' in html
    assert f'id="{panel.region_id}"' in html


def test_a_view_template_with_no_page_header_still_draws_the_navigation_toggle() -> (
    None
):
    """A page that fills in no heading (the bare main base, as the empty path
    renders) keeps the toggle, or a phone has no way into the navigation."""
    html = render_to_string("panel_framework/views/_main_base.html")

    document = lxml.html.fromstring(html)
    (toggle,) = document.cssselect(
        "#main-content button[aria-label='Open navigation panel']"
    )
    assert toggle.get("x-on:click") == "toggle"


@pytest.mark.django_db
def test_a_panel_with_no_actions_renders_no_footer(mock_site_context: Site) -> None:
    html = _render(_bind(_PlainPanel))

    assert "<footer" not in html


@pytest.mark.django_db
def test_an_add_action_renders_in_the_panel_header_and_the_rest_in_the_footer(
    mock_site_context: Site,
) -> None:
    document = lxml.html.fromstring(_render(_bind(_PanelWithHeaderAndFooterActions)))

    (header,) = document.cssselect("header")
    (footer,) = document.cssselect("footer")
    assert "Add thing" in header.text_content()
    assert "Add thing" not in footer.text_content()
    assert "Archive" in footer.text_content()
    assert "Archive" not in header.text_content()


def test_an_add_action_left_in_the_footer_is_reported() -> None:
    class AddInFooter(PanelAction):
        label = "Register for a thing"

    class RowAdd(PanelAction):
        label = "Add note"
        renders_in_footer = False

    assert action_rules.add_actions_not_in_header(
        [AddInFooter, RowAdd, _AddThingAction, _ArchiveAction]
    ) == [
        f"{AddInFooter.__module__}.{AddInFooter.__qualname__} ('Register for a thing')"
    ]


def test_every_framework_add_action_renders_in_the_panel_header() -> None:
    framework_actions = [
        cls
        for cls in action_rules.subclasses_of(PanelAction)
        if cls.__module__.startswith("panel_framework.")
    ]
    assert action_rules.add_actions_not_in_header(framework_actions) == []


@pytest.mark.django_db
def test_a_panels_heading_is_inside_the_card_not_a_sibling_of_it(
    mock_site_context: Site,
) -> None:
    html = _render(_bind(_PlainPanel))

    document = lxml.html.fromstring(html)
    (section,) = document.cssselect('section[data-panel="x"]')
    (card,) = list(section)
    (heading,) = card.cssselect("h2")

    assert heading.getparent() is not section


@pytest.mark.django_db
def test_a_refreshing_panel_replaces_its_older_refresh(
    mock_site_context: Site,
) -> None:
    html = _render(_bind(_PanelWithTwoRefreshEvents))

    (section,) = lxml.html.fromstring(html).cssselect("section[data-panel]")
    assert section.get("hx-sync") == "this:replace"


@pytest.mark.django_db
def test_a_refreshing_panel_keeps_its_sync_off_its_descendants(
    mock_site_context: Site,
) -> None:
    html = _render(_bind(_PanelWithTwoRefreshEvents))

    (section,) = lxml.html.fromstring(html).cssselect("section[data-panel]")
    assert section.get("hx-disinherit") == "hx-sync"


@pytest.mark.django_db
def test_a_panel_with_no_refresh_events_carries_no_sync(
    mock_site_context: Site,
) -> None:
    html = _render(_bind(_PlainPanel))

    assert "hx-sync" not in html
    assert "hx-disinherit" not in html


@pytest.mark.django_db
def test_a_leaf_declaring_no_refresh_events_never_refetches(
    mock_site_context: Site,
) -> None:
    html = _render(_bind(_PlainPanel))

    assert "hx-get" not in html
    assert "hx-trigger" not in html


@pytest.mark.django_db
def test_a_hidden_tab_gets_no_link_in_the_nav(mock_site_context: Site) -> None:
    html = _render(_bind(_TabsWithAHiddenOne, name=""))

    assert "__tabs/shown" in html
    assert "Hidden" not in html
    assert "__tabs/hidden" not in html


@pytest.mark.django_db
def test_tab_set_markup_is_navigation_not_an_aria_tab_widget(
    mock_site_context: Site,
) -> None:
    html = _render(_bind(_TabsWithAHiddenOne, name=""))

    assert '<nav aria-label="Sections"' in html
    assert 'aria-current="page"' in html
    assert 'role="tab' not in html
    assert "aria-selected" not in html
    assert "data-tab-set" in html


@pytest.mark.django_db
def test_a_tab_set_with_one_tab_renders_its_content_without_a_tab_strip(
    mock_site_context: Site,
) -> None:
    html = _render(_bind(_TabsWithOneChild, name=""))

    document = lxml.html.fromstring(html)
    assert not document.cssselect("nav[aria-label]")
    (region,) = document.cssselect("[data-tab-set]")
    assert "Plain" in region.text_content()


def test_forced_colours_rules_live_with_their_components() -> None:
    """Each component's forced-colors rule is proved from its own source,
    not from the built CSS, so a rule added later shows up here too."""
    status_badge = (COMPONENTS_DIR / "panel-status-badge.html").read_text()
    progress_bar = (COMPONENTS_DIR / "panel-progress-bar.html").read_text()

    assert "forced-colors:border" in status_badge
    assert "forced-colors: active" in progress_bar


def test_no_panel_component_uses_raw_colours() -> None:
    """Every panel-* component sources its colour from a role token, never a
    raw hex or a Tailwind default-palette utility, so a theme can recolour
    the whole kit by redefining tokens alone."""
    offenders: list[str] = []

    for path in sorted(COMPONENTS_DIR.glob("panel-*.html")):
        for line in path.read_text().splitlines():
            if "color-mix(" in line:
                continue
            if RAW_HEX_COLOUR.search(line) or RAW_TAILWIND_PALETTE_CLASS.search(line):
                offenders.append(f"{path.name}: {line.strip()}")

    assert offenders == []


def test_an_instance_pages_trail_renders_as_a_back_link_to_its_section() -> None:
    html = render_to_string(
        "panel_framework/partials/breadcrumbs.html",
        {
            "breadcrumbs": [
                {"label": "Cohorts", "url": "/test-panel/cohorts"},
                {"label": "Year 9 Maths"},
            ]
        },
    )

    document = lxml.html.fromstring(html)
    (link,) = document.cssselect("#breadcrumbs a")
    assert link.get("href") == "/test-panel/cohorts"
    assert link.get("hx-get") == "/test-panel/cohorts"
    assert link.get("hx-target") == "#main-content"
    assert link.text_content().strip() == "Cohorts"
    assert link.cssselect("svg")
    assert "Year 9 Maths" not in html


def test_a_list_pages_trail_renders_no_link_at_all() -> None:
    html = render_to_string(
        "panel_framework/partials/breadcrumbs.html",
        {"breadcrumbs": [{"label": "Cohorts"}]},
    )

    document = lxml.html.fromstring(html)
    assert document.get("id") == "breadcrumbs" or document.cssselect("#breadcrumbs")
    assert not document.cssselect("a")
    assert "Cohorts" not in html


def test_the_quick_view_open_full_page_link_shows_the_open_page_icon() -> None:
    html = render_to_string("panel_framework/partials/quick_view_host.html")

    document = lxml.html.fromstring(f"<div>{html}</div>")
    (link,) = document.cssselect("#quick-view-open")
    (icon,) = link.cssselect("svg")
    assert icon.get("data-icon") == "open_page"


@pytest.mark.parametrize(
    "selector",
    [
        ".panel-surface",
        ".panel-canvas",
        ".panel-heading",
        ".panel-table-selection-bar",
        ".panel-data-table-compact",
        ".modal-backdrop-host::backdrop",
    ],
)
def test_the_framework_stylesheet_defines_the_rules_its_templates_use(
    selector: str,
) -> None:
    assert selector in FRAMEWORK_CSS.read_text()


def test_the_framework_stylesheet_scopes_the_select_chevron_to_panel_surfaces() -> None:
    """A select inside a panel surface draws its own chevron without the
    host's global select rule."""
    css = FRAMEWORK_CSS.read_text()
    scoped_rules = re.findall(
        r"\n    :is\(\.panel-surface, \.panel-canvas\) select \{(.*?)\n    \}",
        css,
        re.DOTALL,
    )

    assert len(scoped_rules) == 1
    assert "appearance-none" in scoped_rules[0]
    assert "currentColor" in scoped_rules[0]
    assert "pr-10" in scoped_rules[0]


@pytest.mark.parametrize("host", [MODAL_HOST, SIDE_PANEL_HOST], ids=lambda p: p.name)
def test_the_modal_host_and_the_side_panel_clip_horizontal_overflow(
    host: Path,
) -> None:
    """Nothing inside a dialog or sheet can push it past the viewport edge."""
    text = host.read_text()

    assert "overflow-x: hidden" in text
    assert "max-width: 100vw" in text
    assert "max-width: none" not in text


DIALOG_WIDTHS = ("min(92vw, 32rem)", "100%")


def test_only_a_dialog_declaring_the_wide_size_widens_the_modal_host() -> None:
    """Any width other than the standard dialog's and the sheet's is set
    only by a rule keyed on data-modal-size."""
    css = re.sub(r"/\*.*?\*/", "", MODAL_HOST.read_text(), flags=re.DOTALL)
    selectors = [
        css[: css.rfind("{", 0, match.start())].rsplit("}", 1)[-1]
        for match in re.finditer(r"(?<![-\w])width:\s*([^;]+);", css)
        if match.group(1).strip() not in DIALOG_WIDTHS
    ]

    assert [s for s in selectors if "data-modal-size=" not in s] == []


def test_no_framework_dialog_declares_the_wide_size() -> None:
    declaring = template_rules.dialogs_declaring_the_wide_size(
        DIALOG_TEMPLATES, MODAL_HOST
    )

    assert declaring == set()


def test_every_dialog_ends_in_the_modal_footer_not_a_button_group() -> None:
    """A dialog's buttons sit in <c-modal-footer>, Cancel at the left and the
    actions at the right; <c-panel-button-group> is for buttons outside a dialog."""
    assert len(DIALOG_TEMPLATES) > 5
    offenders = template_rules.dialogs_using_a_button_group(
        DIALOG_TEMPLATES, "panel-button-group"
    )

    assert offenders == []


def test_a_dialog_using_the_stepping_footer_passes_the_footer_and_component_rules(
    tmp_path: Path,
) -> None:
    dialog = tmp_path / "stepping_dialog.html"
    dialog.write_text(
        "<c-modal-header>Title</c-modal-header>\n"
        "<c-modal-body>Body</c-modal-body>\n"
        '<c-modal-footer stepping="true">\n'
        '    <c-slot name="previous"><c-button disabled>Previous</c-button></c-slot>\n'
        '    <c-slot name="next"><c-button>Next</c-button></c-slot>\n'
        "</c-modal-footer>\n"
    )

    assert template_rules.dialog_footer_problems(dialog) == []
    assert (
        template_rules.dialogs_using_a_button_group([dialog], "panel-button-group")
        == []
    )
    assert (
        template_rules.dialogs_matching(
            [dialog],
            template_rules.forbidden_in_dialogs("panel-button")[
                "a hand-written Cancel button"
            ],
        )
        == []
    )


def test_a_dialog_with_a_hand_written_button_group_still_fails(tmp_path: Path) -> None:
    dialog = tmp_path / "grouped_dialog.html"
    dialog.write_text(
        "<c-modal-body>Body</c-modal-body>\n"
        "<c-panel-button-group><c-panel-button>Next</c-panel-button></c-panel-button-group>\n"
    )

    assert template_rules.dialogs_using_a_button_group(
        [dialog], "panel-button-group"
    ) == ["grouped_dialog.html"]


# Dialogs that do not take the header, body and footer parts, each with its reason.
DIALOG_PART_EXEMPTIONS: dict[str, str] = {
    "modal_host.html": "the host holds the parts only inside its discard prompt",
    "table_sheet.html": "the filter sheet is a bottom sheet with its own grouped body",
}


def test_every_dialog_is_a_header_a_body_and_a_footer() -> None:
    """Every dialog is built from the same three sibling parts, so the header
    and footer rules run the full width and the content lines up with the
    title and the buttons."""
    templates = [*DIALOG_TEMPLATES, PARTIALS_DIR / "bulk_run_stopped.html"]

    offenders = template_rules.dialogs_missing_a_part(
        templates, TEMPLATES_DIR, DIALOG_PART_EXEMPTIONS
    )

    assert offenders == []


def test_no_dialog_footer_sits_inside_the_body() -> None:
    """The footer is the body's sibling: inside the body it picks up the
    body's padding, so its rule stops short and its buttons sit out of line."""
    offenders = template_rules.dialogs_with_a_footer_inside_the_body(
        DIALOG_TEMPLATES, TEMPLATES_DIR
    )

    assert offenders == []


def test_no_dialog_pads_its_own_body() -> None:
    """<c-modal-body> owns a dialog body's padding and spacing; a hand-padded
    div is a second, slightly different body."""
    offenders = template_rules.dialogs_padding_their_own_body(
        DIALOG_TEMPLATES, DIALOG_PART_EXEMPTIONS
    )

    assert offenders == []


# Templates whose anchors are allowed the prose style, each with its reason.
PROSE_LINK_TEMPLATES: dict[str, str] = {
    "panel_framework/partials/sidebar_nav.html": "nav links colour the current item with aria-[current]:text-primary",
    "cotton/panel-back-link.html": "the back link primitive owns the one back-link style, text-primary included",
}


def test_no_control_link_is_hand_styled() -> None:
    """Every anchor in these templates is a control, so it takes a component
    or the row-link style (no-underline and its own colour). The prose
    underline, whether hand-typed or left to the base layer by an anchor
    that names no link style, and a hand-typed text-primary are how a
    control used to be styled by hand, page by page."""
    offenders = template_rules.hand_styled_control_links(
        TEMPLATES_DIR, PROSE_LINK_TEMPLATES
    )

    assert offenders == []


def test_no_template_hand_writes_a_table_outside_the_table_components() -> None:
    """A static table is `<c-panel-table>` and a list a user sorts or filters
    is `<c-data-table>`: both give the table its caption, header style and a
    focusable scroll region, so a hand-written `<table>` drifts from them."""
    offenders = template_rules.hand_written_tables(
        TEMPLATES_DIR, {"data-table.html", "panel-table.html"}
    )

    assert offenders == []


def test_every_framework_action_trigger_is_small() -> None:
    """The framework renders every action trigger (page header, panel
    footer, empty state, row) at the small size."""
    for name in ("modal_trigger.html", "action_button.html"):
        assert 'size="small"' in (PARTIALS_DIR / name).read_text(), name


def test_no_button_hand_writes_a_touch_height() -> None:
    """A button looks the same at every width: the shared `.panel-btn` rule gives it
    an invisible 44px hit area below md, so no button carries `min-h-11`
    itself.
    Dropdown menu items are not `.panel-btn`, so they keep theirs."""
    offenders = template_rules.hand_written_touch_heights(
        TEMPLATES_DIR, "panel-button", "panel-btn", "panel-dropdown-menu"
    )

    assert offenders == []


def test_no_panel_button_rule_sets_a_touch_height() -> None:
    """No `.panel-btn` rule in the framework stylesheet sets `min-h-11`: every
    button, a dialog footer's included, is small below md and reaches 44px
    through the invisible hit area every `.panel-btn` gets there."""
    css = FRAMEWORK_CSS.read_text()
    height_rules = re.findall(r"\n    ([^\n{]*\.panel-btn[^\n{]*)\{[^}]*min-h-11", css)

    assert height_rules == []
    assert re.search(r"\.panel-btn::after \{[^}]*height: 2\.75rem", css)


def test_the_filter_sheet_has_a_close_control() -> None:
    """A sheet opens with a header holding the title and a close control,
    as the quick view does, so how to dismiss it is never in doubt."""
    sheet = (PARTIALS_DIR / "table_sheet.html").read_text()

    assert "<c-panel-close-button" in sheet
    assert "bottom-sheet" in sheet


def test_the_quick_view_is_never_modal() -> None:
    """A quick view leaves the page behind it usable at every width, so it
    opens with show() and carries no scrim."""
    host = (PARTIALS_DIR / "quick_view_host.html").read_text()
    script = FRAMEWORK_SCRIPT.read_text()
    quick_view = script[script.index('Alpine.data("quickView"') :]

    assert "modal-backdrop-host" not in host
    assert "showModal" not in quick_view


def test_every_anchor_with_visible_text_carries_its_own_classes() -> None:
    """A bare <a> falls back to the prose style; a control names its look."""
    offenders = template_rules.anchors_without_classes(
        TEMPLATES_DIR, PROSE_LINK_TEMPLATES
    )

    assert offenders == []


def test_every_expand_chevron_turns_when_its_control_opens() -> None:
    """A chevron on a menu button, disclosure or filter chip points down while
    closed and up while open, so each one carries a rotate-180 variant, on
    itself or on the span that wraps it."""
    offenders = template_rules.expand_chevrons_that_do_not_turn(TEMPLATES_DIR)

    assert offenders == []


@pytest.mark.parametrize("path", DIALOG_BODIES, ids=lambda path: path.name)
def test_every_dialog_renders_one_modal_footer_outside_its_body(path: Path) -> None:
    """A dialog template holds one footer per step it renders, or none when
    it extends a template that supplies it; the footer is never inside the
    body, which is the part that scrolls under it."""
    assert template_rules.dialog_footer_problems(path) == []


FORBIDDEN_IN_DIALOGS = template_rules.forbidden_in_dialogs("panel-button")


@pytest.mark.parametrize("rule", sorted(FORBIDDEN_IN_DIALOGS))
def test_no_dialog_template_hand_writes_what_a_component_owns(rule: str) -> None:
    offenders = template_rules.dialogs_matching(
        DIALOG_BODIES, FORBIDDEN_IN_DIALOGS[rule]
    )

    assert offenders == [], (
        f"{rule} in a dialog template: use <c-panel-callout> in a framework "
        "template, the host's own callout in a host template"
    )


def test_no_framework_template_calls_the_host_callout() -> None:
    offenders = [
        str(path.relative_to(TEMPLATES_DIR))
        for path in TEMPLATES_DIR.rglob("*.html")
        if re.search(r"<c-callout(?![\w-])", path.read_text())
    ]

    assert offenders == [], (
        "the panel framework imports nothing from a host project: use "
        "<c-panel-callout>, which a host renders as its own callout"
    )


# The templates that own an alert role, error-coloured text or an error or
# warning tint. Everything else shows an error through one of the first two.
ALERT_OWNERS = frozenset(
    {
        "cotton/panel-callout.html",
        "panel_framework/partials/field_error.html",
        # A destructive control and a count of failures take the error colour.
        "cotton/panel-button.html",
        "cotton/panel-stat-tile.html",
        # The toast region of the framework's own shell.
        "panel_framework/shell/toasts.html",
    }
)
REQUEST_ERROR_PARTIAL = "panel_framework/partials/request_error.html"


def test_only_the_callout_and_the_field_error_draw_an_alert() -> None:
    offenders = template_rules.hand_drawn_alerts(TEMPLATES_DIR, ALERT_OWNERS)

    assert offenders == [], (
        "an error or warning is a callout (<c-panel-callout>, or its -text, "
        "-form or -page kind), and a field's own error is "
        'partials/field_error.html: no template writes role="alert", '
        "text-error or an error or warning tint itself"
    )


def test_every_request_error_holder_is_the_shared_partial() -> None:
    offenders = template_rules.request_error_holders(
        TEMPLATES_DIR, frozenset({REQUEST_ERROR_PARTIAL})
    )

    assert offenders == [], (
        "a failed request shows in partials/request_error.html, an error "
        "callout: include it, never write a [data-request-error] element"
    )


def test_the_request_error_script_builds_no_markup() -> None:
    script = FRAMEWORK_SCRIPT.read_text()
    start = script.index("function showRequestError(")
    body = script[start : script.index("\n}\n", start)]

    assert "createElement" not in body, (
        "showRequestError fills the callout partials/request_error.html "
        "renders; it never builds the message's markup"
    )


def test_every_dialog_loading_text_ends_in_the_ellipsis_character() -> None:
    offenders = template_rules.loading_texts_ending_in_three_dots(
        (*DIALOG_BODIES, INLINE_FORM)
    )

    assert offenders == []


# `find` matches the first element only, so a form with several submit
# buttons names all of them through the modal body instead. The same goes for
# a form holding an element that issues its own request, because that element
# inherits the form's selector and `find` would look inside it.
MULTI_SUBMIT_DIALOGS = {"form.html"}


def test_every_dialog_disables_only_its_own_submit_buttons() -> None:
    offenders = template_rules.dialogs_disabling_more_than_their_submit_buttons(
        DIALOG_BODIES, MULTI_SUBMIT_DIALOGS
    )

    assert offenders == []


def test_no_dialog_form_with_a_find_selector_holds_an_element_that_issues_its_own_request() -> (
    None
):
    """An element inside a form inherits the form's hx-disabled-elt, and `find`
    resolves relative to that element, so a select that issues its own request
    logged "returned no matches" in the console."""
    offenders = template_rules.requesting_elements_inside_a_find_form(DIALOG_BODIES)

    assert offenders == []


COTTON_TAG = re.compile(r"<c-([a-z][a-z0-9-]*)")
COTTON_SYNTAX_TAGS = {"vars", "slot"}


def test_every_cotton_tag_in_a_framework_template_is_a_framework_component() -> None:
    available = {
        path.relative_to(COMPONENTS_DIR).with_suffix("").as_posix().replace("/", ".")
        for path in COMPONENTS_DIR.rglob("*.html")
    }
    used = {
        name
        for path in TEMPLATES_DIR.rglob("*.html")
        for name in COTTON_TAG.findall(path.read_text())
    }

    assert used - available - COTTON_SYNTAX_TAGS == set()


INCLUDE_OR_EXTENDS_PATH = re.compile(r"\{%\s*(?:include|extends)\s+[\"']([^\"']+)[\"']")
ALLOWED_TEMPLATE_PREFIXES = ("panel_framework/", "cotton/", "django/forms/")


def test_no_framework_template_includes_or_extends_a_path_outside_the_framework() -> (
    None
):
    outside = {
        f"{path.relative_to(TEMPLATES_DIR).as_posix()}: {target}"
        for path in TEMPLATES_DIR.rglob("*.html")
        for target in INCLUDE_OR_EXTENDS_PATH.findall(path.read_text())
        if not target.startswith(ALLOWED_TEMPLATE_PREFIXES)
    }

    assert outside == set()


# `_base.html` as a whole file name: the framework's own `_main_base.html` and
# `_panel_base.html` are its own templates.
HOST_ONLY_TEMPLATE_NAMES = re.compile(
    r"(?<![\w])_base\.html|_base_interface\.html|pagination_tags|fls_base_filters"
)


def test_no_framework_template_names_a_host_only_template_or_module() -> None:
    offenders = {
        f"{path.relative_to(TEMPLATES_DIR).as_posix()}: {name}"
        for path in TEMPLATES_DIR.rglob("*.html")
        for name in HOST_ONLY_TEMPLATE_NAMES.findall(path.read_text())
    }

    assert offenders == set()


HOST_BUTTON_CLASS = re.compile(r"""class="[^"]*(?<![\w-])btn(?:-[\w-]+)?(?![\w-])""")


def test_no_framework_template_uses_a_host_button_class() -> None:
    """The framework's stylesheet styles `.panel-btn`; a bare `btn` class is a
    host's, and outside that host the button is unstyled."""
    offenders = [
        str(path.relative_to(TEMPLATES_DIR))
        for path in sorted(TEMPLATES_DIR.rglob("*.html"))
        if HOST_BUTTON_CLASS.search(path.read_text())
    ]

    assert offenders == []


def test_the_data_table_actions_wrapper_carries_its_hook_class() -> None:
    """A host whose button override draws its own classes keeps the labels on
    one line by selecting the wrapper's hook class."""
    source = (COMPONENTS_DIR / "data-table-actions.html").read_text()

    assert re.search(r'<div class="[^"]*\bpanel-data-table-actions\b', source)


def test_every_entry_trigger_names_its_entry() -> None:
    source = (PARTIALS_DIR / "editable_list_entry_triggers.html").read_text()

    triggers = re.findall(r"<c-modal-trigger\b", source)
    named = re.findall(r"\baria_label=", source)

    assert len(triggers) == len(named) != 0


BUTTON_TAGS = ("panel-button", "modal-trigger")


def _write(root: Path, name: str, source: str) -> None:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source)


def test_a_button_passing_its_own_size_is_reported(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "panels/courses.html",
        '<c-panel-button variant="secondary" size="small">Edit</c-panel-button>\n'
        '<c-modal-trigger url="/x" label="Add"\n'
        '                 size="small" />\n',
    )

    assert template_rules.buttons_setting_their_own_size(tmp_path, BUTTON_TAGS) == [
        'panels/courses.html: <c-panel-button variant="secondary" size="small">',
        'panels/courses.html: <c-modal-trigger url="/x" label="Add"\n'
        '                 size="small" />',
    ]


def test_a_button_taking_the_wrapper_for_its_place_passes(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "courses.html",
        '<c-panel-button-table-cell url="/x" label="Edit" />\n'
        '<c-panel-button-footer variant="primary">Add</c-panel-button-footer>\n'
        "<c-panel-button-header>Export</c-panel-button-header>\n"
        '<c-panel-button-dialog type="submit">Save</c-panel-button-dialog>\n'
        "<c-panel-button>Plain</c-panel-button>\n",
    )

    assert template_rules.buttons_setting_their_own_size(tmp_path, BUTTON_TAGS) == []


def test_only_the_named_button_tags_are_checked_for_a_size(tmp_path: Path) -> None:
    """A tag whose name only starts with a button tag's name, and an attribute
    whose name only ends in `size`, are something else."""
    _write(
        tmp_path,
        "courses.html",
        '<c-panel-button-group size="small">Go</c-panel-button-group>\n'
        '<c-panel-chip size="xs">New</c-panel-chip>\n'
        '<c-panel-dropdown-menu trigger_size="small">Menu</c-panel-dropdown-menu>\n'
        '<c-panel-button trigger_size="small">Go</c-panel-button>\n',
    )

    assert template_rules.buttons_setting_their_own_size(tmp_path, BUTTON_TAGS) == []


def test_the_files_that_define_the_button_wrappers_may_set_a_size(
    tmp_path: Path,
) -> None:
    source = '<c-panel-button size="small">{{ slot }}</c-panel-button>\n'
    _write(tmp_path, "cotton/panel-button-footer.html", source)
    _write(tmp_path, "panels/courses.html", source)

    offenders = template_rules.buttons_setting_their_own_size(
        tmp_path, BUTTON_TAGS, exempt=("panel-button-footer.html",)
    )

    assert offenders == [
        'panels/courses.html: <c-panel-button size="small">',
    ]


BUTTON_WRAPPERS = (
    "panel-button-dialog.html",
    "panel-button-footer.html",
    "panel-button-header.html",
    "panel-button-table-cell.html",
)


@pytest.mark.parametrize("name", BUTTON_WRAPPERS)
def test_a_button_wrapper_takes_no_size_of_its_own(name: str) -> None:
    """The place decides the size, so a wrapper has no `size` prop for a
    template to set."""
    (declared,) = re.findall(r"<c-vars(.*?)/>", (COMPONENTS_DIR / name).read_text())

    assert not re.search(r"\bsize=", declared)


INLINE_FORM_INCLUDE = (
    '{% include "panel_framework/partials/inline_record_form.html" %}\n'
)


def test_a_template_including_the_inline_form_itself_is_reported(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "panels/name.html", INLINE_FORM_INCLUDE)
    _write(tmp_path, "panels/nested/password.html", INLINE_FORM_INCLUDE)
    _write(
        tmp_path,
        "panels/picture.html",
        '{% extends "panel_framework/panels/form_panel.html" %}\n'
        "{% block panel_form_before %}<p>Current picture</p>{% endblock %}\n",
    )

    assert template_rules.inline_forms_outside_a_form_panel(tmp_path) == [
        "panels/name.html",
        "panels/nested/password.html",
    ]


def test_the_form_panel_template_is_exempt_by_name(tmp_path: Path) -> None:
    _write(tmp_path, "panels/form_panel.html", INLINE_FORM_INCLUDE)
    _write(tmp_path, "panels/name.html", INLINE_FORM_INCLUDE)

    offenders = template_rules.inline_forms_outside_a_form_panel(
        tmp_path, exempt=("form_panel.html",)
    )

    assert offenders == ["panels/name.html"]


def test_only_the_form_panel_template_includes_the_inline_form() -> None:
    """A framework panel that holds a form is a FormPanel; no other panel
    template lays the form out itself."""
    assert template_rules.inline_forms_outside_a_form_panel(PANELS_DIR) == [
        "form_panel.html"
    ]
    assert (
        template_rules.inline_forms_outside_a_form_panel(
            PANELS_DIR, exempt=("form_panel.html",)
        )
        == []
    )


BARE_SURFACE_CLASS = re.compile(r"""class="[^"]*(?<![\w-])surface(?![\w-])""")


def test_no_template_uses_the_undefined_surface_class() -> None:
    """A popover was marked with a bare `surface` class no stylesheet defines.

    It drew with no border, radius or shadow. A popover is boxed with
    `bg-surface border border-border rounded-md shadow-lg`.
    """
    offenders = [
        str(path.relative_to(TEMPLATES_DIR))
        for path in sorted(TEMPLATES_DIR.rglob("*.html"))
        if BARE_SURFACE_CLASS.search(path.read_text())
    ]
    assert offenders == []


def test_filter_option_check_mark_is_block_level_in_its_slot() -> None:
    """The check icon in a selected filter option sat below its 16px slot.

    The inline svg was baseline-aligned inside the span, so the slot is a
    flex box that centres the icon.
    """
    source = (PARTIALS_DIR / "table_toolbar.html").read_text()
    assert '<span class="flex size-4 shrink-0 items-center justify-center">' in source


def _canonical_navigation_dialog(html: str) -> str:
    (dialog,) = lxml.html.fromstring(html).cssselect("dialog[data-shell-navigation]")
    (column,) = dialog.cssselect(".side-panel-body > div")
    for child in list(column):
        column.remove(child)
    column.text = None
    for element in dialog.iter():
        if isinstance(element.tag, str):
            element.text = (element.text or "").strip() or None
            element.tail = (element.tail or "").strip() or None
            if element.get("class") is not None:
                element.set("class", " ".join(element.get("class").split()))
    return lxml.html.tostring(dialog, encoding="unicode")


@pytest.mark.django_db
def test_the_standalone_navigation_template_matches_the_shell_dialog(
    mock_site_context: Site,
) -> None:
    """shell/navigation.html is shipped for hosts that include the pieces
    themselves, so its fixed markup follows the dialog in shell/base.html.
    The navigation content differs by context, so only the wrappers around
    it are compared."""
    from tests.view_helpers import fetch

    shell = fetch("stubs").content.decode()
    standalone = render_to_string("panel_framework/shell/navigation.html")

    assert _canonical_navigation_dialog(standalone) == _canonical_navigation_dialog(
        shell
    )


GOOD_DIALOG_FORM = (
    '<form method="post" action="/x/" hx-post="/x/">{% csrf_token %}</form>'
)


@pytest.mark.parametrize(
    ("markup", "missing"),
    [
        (
            '<form action="/x/" hx-post="/x/">{% csrf_token %}</form>',
            'method="post"',
        ),
        (
            '<form method="post" hx-post="/x/">{% csrf_token %}</form>',
            "an action",
        ),
        (
            '<form method="post" action="/x/" hx-post="/x/"></form>',
            "{% csrf_token %}",
        ),
    ],
    ids=["no method", "no action", "no csrf token"],
)
def test_a_dialog_form_posting_through_htmx_without_a_plain_post_part_is_reported(
    tmp_path: Path, markup: str, missing: str
) -> None:
    dialog = tmp_path / "dialog.html"
    dialog.write_text(markup)

    assert template_rules.dialog_forms_that_cannot_post_plainly([dialog]) == [
        f"dialog.html: form lacks {missing}"
    ]


def test_a_dialog_form_with_a_method_an_action_and_a_csrf_token_passes(
    tmp_path: Path,
) -> None:
    dialog = tmp_path / "dialog.html"
    dialog.write_text(GOOD_DIALOG_FORM)

    assert template_rules.dialog_forms_that_cannot_post_plainly([dialog]) == []


def test_a_form_that_does_not_post_through_htmx_is_ignored(tmp_path: Path) -> None:
    dialog = tmp_path / "dialog.html"
    dialog.write_text('<form hx-get="/x/"></form><form></form>')

    assert template_rules.dialog_forms_that_cannot_post_plainly([dialog]) == []


def test_every_dialog_form_that_posts_through_htmx_posts_plainly() -> None:
    offenders = template_rules.dialog_forms_that_cannot_post_plainly(
        (*DIALOG_BODIES, INLINE_FORM)
    )

    assert offenders == []


BLOCK_CALLOUTS = ("panel-callout", "panel-callout-form", "panel-callout-page")
CALLOUTS = (*BLOCK_CALLOUTS, "panel-callout-text")
ONE_CALLOUT = "<c-panel-callout>A</c-panel-callout>"
SECOND_CALLOUT = '<c-panel-callout tone="error">B</c-panel-callout>'
SECOND_REPORTED = 'notice.html: <c-panel-callout tone="error">'


@pytest.mark.parametrize(
    "container",
    [
        "td",
        "th",
        "tr",
        "c-panel-list-row",
        "c-panel-definition-row",
        "c-panel-table-card",
        "c-panel-form-field",
    ],
)
def test_a_block_callout_in_a_row_or_field_is_reported(
    tmp_path: Path, container: str
) -> None:
    _write(
        tmp_path,
        "panels/notice.html",
        f"<{container}><div>{ONE_CALLOUT}</div></{container}>",
    )

    offenders = template_rules.block_callouts_in_rows_or_fields(
        tmp_path, BLOCK_CALLOUTS
    )

    assert offenders == ["panels/notice.html: <c-panel-callout>"]


@pytest.mark.parametrize(
    "source",
    [
        f"<c-panel-card>{ONE_CALLOUT}</c-panel-card>",
        f"<table><tr><td></td></tr></table>{ONE_CALLOUT}",
        f'<c-panel-list-row title="A" />{ONE_CALLOUT}',
        "<td><c-panel-callout-text>A</c-panel-callout-text></td>",
        f"{{% comment %}}<td>{ONE_CALLOUT}</td>{{% endcomment %}}",
    ],
    ids=["card", "after-a-table", "after-a-self-closing-row", "text", "comment"],
)
def test_a_callout_outside_rows_and_fields_passes(tmp_path: Path, source: str) -> None:
    _write(tmp_path, "notice.html", source)

    assert (
        template_rules.block_callouts_in_rows_or_fields(tmp_path, BLOCK_CALLOUTS) == []
    )


def test_a_block_callout_in_a_template_named_as_a_row_is_reported(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "courses/cells/state.html", ONE_CALLOUT)
    _write(tmp_path, "courses/panel.html", ONE_CALLOUT)

    offenders = template_rules.block_callouts_in_rows_or_fields(
        tmp_path, BLOCK_CALLOUTS, row_or_field_templates=("**/cells/*.html",)
    )

    assert offenders == ["courses/cells/state.html: <c-panel-callout>"]


def test_an_exempt_file_may_hold_a_block_callout_in_a_row(tmp_path: Path) -> None:
    _write(tmp_path, "cells/notice.html", f"<td>{ONE_CALLOUT}</td>")

    offenders = template_rules.block_callouts_in_rows_or_fields(
        tmp_path,
        BLOCK_CALLOUTS,
        row_or_field_templates=("**/cells/*.html",),
        exempt=("notice.html",),
    )

    assert offenders == []


def test_the_row_rule_checks_the_tags_it_is_given(tmp_path: Path) -> None:
    _write(tmp_path, "notice.html", "<td><c-callout>A</c-callout></td>")

    offenders = template_rules.block_callouts_in_rows_or_fields(tmp_path, ("callout",))

    assert offenders == ["notice.html: <c-callout>"]


@pytest.mark.parametrize(
    "source",
    [
        f"{ONE_CALLOUT}{SECOND_CALLOUT}",
        f"<div>{ONE_CALLOUT}<p>Between</p>{SECOND_CALLOUT}</div>",
        f"{{% if a %}}{ONE_CALLOUT}{{% endif %}}{{% if b %}}{SECOND_CALLOUT}{{% endif %}}",
        f"{{% if a %}}{ONE_CALLOUT}{{% if b %}}{SECOND_CALLOUT}{{% endif %}}{{% endif %}}",
        f"{ONE_CALLOUT}<c-panel-card />{SECOND_CALLOUT}",
        f'{ONE_CALLOUT}<div title="a > b"></div>{SECOND_CALLOUT}',
        f"{ONE_CALLOUT}<br><input>{SECOND_CALLOUT}",
        f"{ONE_CALLOUT}{{% if a %}}<div>{{% else %}}<div>{{% endif %}}</div>"
        f"{SECOND_CALLOUT}",
    ],
    ids=[
        "siblings",
        "same-element",
        "separate-ifs",
        "nested-ifs",
        "self-closing-between",
        "quoted-bracket",
        "void-between",
        "branches-opening-one-element",
    ],
)
def test_a_second_callout_under_one_parent_is_reported(
    tmp_path: Path, source: str
) -> None:
    _write(tmp_path, "notice.html", source)

    assert template_rules.stacked_callouts(tmp_path, BLOCK_CALLOUTS) == [
        SECOND_REPORTED
    ]


@pytest.mark.parametrize(
    "source",
    [
        f"{{% if a %}}{ONE_CALLOUT}{{% else %}}{SECOND_CALLOUT}{{% endif %}}",
        f"{{% if a %}}{ONE_CALLOUT}{{% elif b %}}{SECOND_CALLOUT}{{% endif %}}",
        f"{{% if a %}}{{% if b %}}{ONE_CALLOUT}{{% endif %}}"
        f"{{% else %}}{SECOND_CALLOUT}{{% endif %}}",
        f"<c-panel-callout hidden>A</c-panel-callout>{SECOND_CALLOUT}",
        f'{ONE_CALLOUT}<c-panel-callout tone="error" hidden>B</c-panel-callout>',
        f"{{% for item in items %}}{ONE_CALLOUT}{{% endfor %}}",
        f"<div>{ONE_CALLOUT}</div><div>{SECOND_CALLOUT}</div>",
        f"{ONE_CALLOUT}{{# {SECOND_CALLOUT} #}}",
    ],
    ids=[
        "if-else",
        "if-elif",
        "nested-if-and-else",
        "first-hidden",
        "second-hidden",
        "loop",
        "different-parents",
        "comment",
    ],
)
def test_callouts_that_cannot_stack_pass(tmp_path: Path, source: str) -> None:
    _write(tmp_path, "notice.html", source)

    assert template_rules.stacked_callouts(tmp_path, BLOCK_CALLOUTS) == []


def test_an_exempt_file_may_stack_callouts(tmp_path: Path) -> None:
    _write(tmp_path, "notice.html", f"{ONE_CALLOUT}{SECOND_CALLOUT}")

    offenders = template_rules.stacked_callouts(
        tmp_path, BLOCK_CALLOUTS, exempt=("notice.html",)
    )

    assert offenders == []


def test_the_stacking_rule_checks_the_tags_it_is_given(tmp_path: Path) -> None:
    _write(tmp_path, "notice.html", "<c-callout>A</c-callout><c-callout>B</c-callout>")

    offenders = template_rules.stacked_callouts(tmp_path, ("callout",))

    assert offenders == ["notice.html: <c-callout>"]


@pytest.mark.parametrize(
    "tag",
    [
        '<c-panel-callout class="mt-4">',
        "<c-panel-callout :class=\"'mt-4'\">",
        '<c-panel-callout-text style="margin: 0">',
        '<c-panel-callout-page {% if wide %}class="wide"{% endif %}>',
    ],
    ids=["class", "bound-class", "style", "class-inside-a-tag"],
)
def test_a_callout_styled_by_its_caller_is_reported(tmp_path: Path, tag: str) -> None:
    _write(tmp_path, "notice.html", f"{tag}A")

    offenders = template_rules.callouts_styled_by_the_caller(tmp_path, CALLOUTS)

    assert offenders == [f"notice.html: {tag}"]


@pytest.mark.parametrize(
    "source",
    [
        '<c-panel-callout title="Set class= and style= here">A</c-panel-callout>',
        '<div class="mt-4"><c-panel-callout>A</c-panel-callout></div>',
        '{# <c-panel-callout class="mt-4">A</c-panel-callout> #}',
    ],
    ids=["inside-a-value", "on-the-wrapper", "comment"],
)
def test_a_callout_its_caller_leaves_unstyled_passes(
    tmp_path: Path, source: str
) -> None:
    _write(tmp_path, "notice.html", source)

    assert template_rules.callouts_styled_by_the_caller(tmp_path, CALLOUTS) == []


def test_an_exempt_file_may_style_a_callout(tmp_path: Path) -> None:
    _write(tmp_path, "notice.html", '<c-panel-callout class="mt-4">A')

    offenders = template_rules.callouts_styled_by_the_caller(
        tmp_path, CALLOUTS, exempt=("notice.html",)
    )

    assert offenders == []


def test_the_styling_rule_checks_the_tags_it_is_given(tmp_path: Path) -> None:
    _write(tmp_path, "notice.html", '<c-callout class="mt-4">A</c-callout>')

    offenders = template_rules.callouts_styled_by_the_caller(tmp_path, ("callout",))

    assert offenders == ['notice.html: <c-callout class="mt-4">']


def test_a_reported_callout_tag_is_cut_short(tmp_path: Path) -> None:
    _write(tmp_path, "notice.html", f'<c-panel-callout class="{"a" * 100}">')

    (offender,) = template_rules.callouts_styled_by_the_caller(tmp_path, CALLOUTS)

    assert offender == f'notice.html: <c-panel-callout class="{"a" * 56}'


def test_no_framework_template_puts_a_block_callout_in_a_row_or_field() -> None:
    offenders = template_rules.block_callouts_in_rows_or_fields(
        TEMPLATES_DIR, BLOCK_CALLOUTS
    )

    assert offenders == []


def test_no_framework_template_stacks_callouts() -> None:
    assert template_rules.stacked_callouts(TEMPLATES_DIR, BLOCK_CALLOUTS) == []


def test_no_framework_template_styles_a_callout() -> None:
    assert template_rules.callouts_styled_by_the_caller(TEMPLATES_DIR, CALLOUTS) == []
