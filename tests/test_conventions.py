"""The rules that list where a project breaks the row and header conventions.

Classes and templates are written to `tmp_path`, so a reported line is a line
of the source shown here.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from textwrap import dedent
from types import ModuleType

import pytest

from panel_framework import conventions
from panel_framework.actions import PanelAction
from panel_framework.conventions.source import host_classes

type LoadModule = Callable[[str, str], ModuleType]

# The session-wide stub-table fixture needs a test database, and pytest-django
# only builds one when a collected test asks for it.
pytestmark = pytest.mark.django_db


@pytest.fixture
def load_module(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> LoadModule:
    """Writes `source` to `relative_path` under `tmp_path` and imports it."""

    def load(relative_path: str, source: str) -> ModuleType:
        path = tmp_path / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(dedent(source))
        name = "conventions_stub_" + "_".join(Path(relative_path).with_suffix("").parts)
        spec = spec_from_file_location(name, path)
        assert spec is not None
        assert spec.loader is not None
        module = module_from_spec(spec)
        monkeypatch.setitem(sys.modules, name, module)
        spec.loader.exec_module(module)
        return module

    return load


def write_template(tmp_path: Path, relative_path: str, source: str) -> Path:
    path = tmp_path / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dedent(source))
    return path


def test_cell_that_can_show_three_buttons_is_reported_at_the_first(
    tmp_path: Path,
) -> None:
    template = write_template(
        tmp_path,
        "cell.html",
        """\
        {% comment %}
        <c-panel-button-table-cell label="Commented out" />
        {% endcomment %}
        <noscript>
          <button>Without JavaScript</button>
        </noscript>
        <c-data-table-actions>
          {% if object.is_new %}
            <c-panel-button-table-cell label="Approve" />
          {% elif object.is_old %}
            <c-panel-button label="Restore" />
            <button type="button" data-count="{{ object.count|add:1 }}">Check</button>
          {% else %}
            <c-modal-trigger url="{{ url }}" label="Reopen" />
          {% endif %}
          <c-panel-button-table-cell label="Edit" />
        </c-data-table-actions>
        """,
    )

    problems = conventions.crowded_cells([template])

    assert [(problem.path, problem.line) for problem in problems] == [(template, 9)]
    assert "3 buttons" in problems[0].message


def test_cell_with_two_buttons_on_either_side_of_an_if_is_not_reported(
    tmp_path: Path,
) -> None:
    template = write_template(
        tmp_path,
        "cell.html",
        """\
        <c-data-table-actions>
          {% if object.is_active %}
            <c-panel-button-table-cell label="Edit" />
            <c-panel-button-table-cell label="Deactivate" />
          {% else %}
            <c-panel-button-table-cell label="Edit" />
            <c-panel-button-table-cell label="Reactivate" />
          {% endif %}
          <c-panel-dropdown-menu aria_label="More">
            <c-modal-trigger dropdown="true" label="One" />
            <c-panel-dropdown-menu-separator />
            <c-modal-trigger dropdown="true" label="Two" />
          </c-panel-dropdown-menu>
          <c-panel-action-menu menu_key="row" :items="items" />
        </c-data-table-actions>
        """,
    )

    assert conventions.crowded_cells([template]) == []


@pytest.mark.parametrize(
    "attribute",
    [
        'aria-label="{% trans "Don\'t send" %}"',
        "aria-label='{{ label|default:'Say \"no' }}'",
    ],
)
def test_quotes_in_template_code_do_not_end_the_attribute_value(
    attribute: str,
) -> None:
    """An apostrophe in a translated label used to hide the button after it."""
    cell = conventions.read_cell(
        f"""\
        <c-data-table-actions>
          <c-panel-button {attribute} />
          <c-panel-button label="Edit" />
          <c-panel-button label="Copy" />
        </c-data-table-actions>
        """
    )

    assert cell is not None
    assert cell.most_shown == 3


ROW_ACTIONS = """\
    from panel_framework.actions import ConfirmAction, PanelAction


    class Remove(PanelAction):
        action_name = "remove"
        destructive = True


    class Purge(ConfirmAction):
        action_name = "purge"
        confirm_variant = "error"


    class Retry(ConfirmAction):
        action_name = "retry"
        confirm_variant = "error"
        destructive = False
    """


def test_visible_destructive_button_is_reported_however_the_cell_names_it(
    tmp_path: Path, load_module: LoadModule
) -> None:
    actions = load_module("shop/actions.py", ROW_ACTIONS)
    template = write_template(
        tmp_path,
        "shop/templates/cell.html",
        """\
        <c-data-table-actions>
          <c-panel-button-table-cell url="{{ row_action_urls.remove }}?pk=1" />
          {% row_action_url row_action_urls "purge" object "row" as purge_url %}
          <c-panel-button-table-cell url="{{ purge_url }}" />
          {% with remove_url=row_action_urls.remove %}
            <c-modal-trigger :url="remove_url" />
          {% endwith %}
          <c-panel-button-table-cell url="{{ row_action_urls.retry }}" />
          <c-panel-dropdown-menu>
            <c-modal-trigger url="{{ row_action_urls.remove }}" dropdown="true" />
          </c-panel-dropdown-menu>
        </c-data-table-actions>
        """,
    )

    problems = conventions.visible_destructive_buttons(
        [template],
        [actions.Remove, actions.Purge, actions.Retry],
        [tmp_path / "shop"],
    )

    assert [problem.line for problem in problems] == [2, 4, 6]


@pytest.mark.parametrize(
    ("app", "reported"),
    [
        # The app's own `remove` removes nothing.
        ("blog", False),
        # An app with no `remove` means any app's.
        ("news", True),
    ],
)
def test_button_name_is_matched_in_the_templates_own_app_first(
    tmp_path: Path, load_module: LoadModule, app: str, reported: bool
) -> None:
    shop = load_module("shop/actions.py", ROW_ACTIONS)
    blog = load_module(
        "blog/actions.py",
        """\
        from panel_framework.actions import PanelAction


        class Remove(PanelAction):
            action_name = "remove"
        """,
    )
    template = write_template(
        tmp_path,
        f"{app}/templates/cell.html",
        '<c-panel-button-table-cell url="{{ row_action_urls.remove }}" />\n',
    )

    problems = conventions.visible_destructive_buttons(
        [template],
        [shop.Remove, blog.Remove],
        [tmp_path / "shop", tmp_path / "blog", tmp_path / "news"],
    )

    assert bool(problems) is reported


HEADERS = """\
    from __future__ import annotations

    from django.http import HttpRequest

    from panel_framework.actions import ConfirmAction, PanelAction
    from panel_framework.panels import Panel
    from panel_framework.views import InstanceView, ListTab, ListViewConfig


    class New(PanelAction):
        renders_in_header = True
        variant = "primary"


    class Import(PanelAction):
        renders_in_header = True
        variant = "primary"


    class History(PanelAction):
        variant = "primary"


    class Export(PanelAction):
        show = "menu"
        variant = "primary"


    class Wipe(ConfirmAction):
        destructive = True
        variant = "primary"


    class Row(PanelAction):
        renders_in_footer = False
        variant = "primary"


    TAB_ACTIONS = (New, Import)


    class CrowdedConfig(ListViewConfig):
        @classmethod
        def get_actions(cls, request: HttpRequest) -> list[PanelAction]:
            return [New(), History()]

        @classmethod
        def get_tabs(cls, request: HttpRequest) -> list[ListTab]:
            def actions(request: HttpRequest) -> list[PanelAction]:
                return [action() for action in TAB_ACTIONS]

            return [ListTab("one", "One", None, "one", actions=actions)]


    class CalmConfig(ListViewConfig):
        @classmethod
        def get_actions(cls, request: HttpRequest) -> list[PanelAction]:
            return [New(), Export(), Wipe(), Row()]

        @classmethod
        def get_tabs(cls, request: HttpRequest) -> list[ListTab]:
            return [
                ListTab(
                    "two",
                    "Two",
                    None,
                    "two",
                    actions=lambda request: [New(), Export()],
                )
            ]


    class CrowdedView(InstanceView):
        def get_actions(self) -> list[PanelAction]:
            return [New(), History()]


    class CalmView(InstanceView):
        def get_actions(self) -> list[PanelAction]:
            return [New(), History()]

        def get_header_actions(self) -> list[PanelAction]:
            return [New()]


    class CrowdedPanel(Panel):
        def get_actions(self) -> list[PanelAction]:
            found: list[PanelAction] = [New(), Import()]
            return found


    class CalmPanel(Panel):
        def get_actions(self) -> list[PanelAction]:
            return [New(), History()]
    """


def test_header_with_two_primary_actions_is_reported_at_its_function(
    load_module: LoadModule,
) -> None:
    pages = load_module("headers.py", HEADERS)

    problems = conventions.crowded_headers(
        [
            pages.CrowdedConfig,
            pages.CalmConfig,
            pages.CrowdedView,
            pages.CalmView,
            pages.CrowdedPanel,
            pages.CalmPanel,
        ]
    )

    lines = dedent(HEADERS).splitlines()
    assert [lines[problem.line - 1].strip() for problem in problems] == [
        "def get_actions(cls, request: HttpRequest) -> list[PanelAction]:",
        "def actions(request: HttpRequest) -> list[PanelAction]:",
        "def get_actions(self) -> list[PanelAction]:",
        "def get_actions(self) -> list[PanelAction]:",
    ]
    assert [problem.line for problem in problems] == sorted(
        problem.line for problem in problems
    )
    assert "History, New" in problems[0].message
    assert "Import, New" in problems[1].message
    assert "History, New" in problems[2].message
    assert "Import, New" in problems[3].message


def test_view_whose_header_method_filters_its_actions_is_judged_by_them(
    load_module: LoadModule,
) -> None:
    """A `get_header_actions` that only filtered `get_actions` hid both."""
    pages = load_module(
        "filtered.py",
        """\
        from panel_framework.actions import PanelAction
        from panel_framework.views import InstanceView


        class New(PanelAction):
            variant = "primary"


        class Import(PanelAction):
            variant = "primary"


        class FilteringView(InstanceView):
            def get_actions(self) -> list[PanelAction]:
                return [New(), Import()]

            def get_header_actions(self) -> list[PanelAction]:
                return [a for a in self.get_actions() if a.renders_in_header]


        class BareHeaderView(FilteringView):
            def get_header_actions(self) -> list[PanelAction]:
                return []
        """,
    )

    problems = conventions.crowded_headers([pages.FilteringView])

    assert len(problems) == 1
    assert "Import, New" in problems[0].message
    # A header that draws nothing is not judged by what it leaves out.
    assert conventions.crowded_headers([pages.BareHeaderView]) == []


def test_actions_member_that_is_not_a_plain_function_does_not_crash(
    load_module: LoadModule,
) -> None:
    """A `partialmethod` ended the whole command with an AttributeError."""
    pages = load_module(
        "wrapped.py",
        """\
        from functools import partial, partialmethod

        from panel_framework.actions import PanelAction
        from panel_framework.panels import Panel


        class New(PanelAction):
            renders_in_header = True
            variant = "primary"


        class Import(PanelAction):
            renders_in_header = True
            variant = "primary"


        def build(panel: Panel, extra: bool) -> list[PanelAction]:
            return [New(), Import()]


        class WrappingPanel(Panel):
            get_actions = partialmethod(build, extra=True)


        class OpaquePanel(Panel):
            get_actions = partial(list)
        """,
    )

    problems = conventions.crowded_headers([pages.WrappingPanel, pages.OpaquePanel])

    assert [problem.message.split()[0] for problem in problems] == ["build"]


def test_error_confirm_that_never_declares_destructive_is_reported(
    load_module: LoadModule,
) -> None:
    actions = load_module("shop/actions.py", ROW_ACTIONS)

    problems = conventions.undeclared_destructive_actions(
        [actions.Remove, actions.Purge, actions.Retry]
    )

    assert [(problem.path.name, problem.line) for problem in problems] == [
        ("actions.py", 9)
    ]


def test_host_classes_leave_out_installed_packages(load_module: LoadModule) -> None:
    source = """\
    from panel_framework.actions import PanelAction


    class Shipped(PanelAction):
        pass
    """
    own = load_module("app/actions.py", source)
    installed = load_module("site-packages/vendor/actions.py", source)

    found = host_classes(PanelAction)

    assert own.Shipped in found
    assert installed.Shipped not in found
