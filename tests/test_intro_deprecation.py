"""A section or tab that sets an intro is told it is deprecated, at its own line."""

from __future__ import annotations

import warnings

from django.http import HttpRequest

from panel_framework.deprecation import PanelFrameworkDeprecationWarning
from panel_framework.tables import DataTable
from panel_framework.views import ListTab, ListViewConfig


def _deprecations(
    caught: list[warnings.WarningMessage],
) -> list[warnings.WarningMessage]:
    return [
        warning
        for warning in caught
        if issubclass(warning.category, PanelFrameworkDeprecationWarning)
    ]


def test_a_section_with_an_intro_template_warns_at_its_class() -> None:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")

        class TemplateIntroConfig(ListViewConfig):
            intro_template_name = "panel_framework/test_intro.html"

    (warning,) = _deprecations(caught)
    assert warning.filename == __file__
    assert "TemplateIntroConfig" in str(warning.message)


def test_a_section_with_intro_context_warns_at_its_class() -> None:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")

        class ContextIntroConfig(ListViewConfig):
            @classmethod
            def get_intro_context(cls, request: HttpRequest) -> dict[str, object]:
                return {}

    (warning,) = _deprecations(caught)
    assert warning.filename == __file__
    assert "ContextIntroConfig" in str(warning.message)


def test_a_tab_with_an_intro_template_warns_at_the_call() -> None:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")

        ListTab(
            name="introduced",
            label="Introduced",
            list_view=DataTable,
            table_key="introduced",
            intro_template_name="panel_framework/test_tab_intro.html",
        )

    (warning,) = _deprecations(caught)
    assert warning.filename == __file__
    assert "introduced" in str(warning.message)


def test_a_section_without_an_intro_does_not_warn() -> None:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")

        class PlainConfig(ListViewConfig):
            intro_template_name = None

    assert not _deprecations(caught)


def test_a_tab_without_an_intro_does_not_warn() -> None:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")

        ListTab(name="plain", label="Plain", list_view=DataTable, table_key="plain")

    assert not _deprecations(caught)


def test_a_subclass_of_a_warned_section_does_not_warn_again() -> None:
    with warnings.catch_warnings(record=True):
        warnings.simplefilter("always")

        class ParentIntroConfig(ListViewConfig):
            intro_template_name = "panel_framework/test_intro.html"

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")

        class ChildConfig(ParentIntroConfig):
            pass

    assert not _deprecations(caught)
