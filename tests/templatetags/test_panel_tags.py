"""Tests for the panel_tags template tags."""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import lxml.html
import pytest

from django.template import Context, RequestContext, Template
from django.test import RequestFactory

from panel_framework.actions import PanelAction
from panel_framework.context import PanelContext
from panel_framework.templatetags.panel_tags import (
    avatar_slot,
    clamp_percentage,
    flag,
    heading_level,
    times,
    tone,
)
from panel_framework.views import SectionConfigBase
from tests.helpers import make_stub
from tests.stub_panels import StubDetailsPanel


class _LinkAction(PanelAction):
    """Renders through a test template that prints the action URL."""

    action_name = "go"
    trigger_template_name = "panel_framework/test_action_url.html"


class _IdentifiedAction(PanelAction):
    """Gives its button an id of its own."""

    label = "Go"
    action_name = "go"
    trigger_id = "own-id"


@pytest.mark.django_db
def test_resolve_url_path_template_builds_url_from_object_attrs(
    mock_site_context: None,
) -> None:
    """Placeholders in the path template are substituted from object attributes."""
    request = RequestFactory().get("/whatever")
    obj = SimpleNamespace(pk=42)
    template = Template(
        "{% load panel_tags %}"
        "{% resolve_url_path_template obj 'panel_framework_test:interface' 'cohorts/{pk}' %}"
    )
    result = template.render(RequestContext(request, {"obj": obj}))
    assert result.strip() == "/test-panel/cohorts/42"


@pytest.mark.django_db
def test_resolve_url_path_template_merges_panel_url_kwargs(
    mock_site_context: None,
) -> None:
    """request.panel_url_kwargs reaches this tag's reverse() call, same as the sidebar/breadcrumb builders."""
    request = RequestFactory().get("/whatever")
    request.panel_url_kwargs = {"extra": "acme"}
    obj = SimpleNamespace(pk=42)
    template = Template(
        "{% load panel_tags %}"
        "{% resolve_url_path_template obj 'panel_framework_test:scoped_interface' 'cohorts/{pk}' %}"
    )
    result = template.render(RequestContext(request, {"obj": obj}))
    assert result.strip() == "/test-panel/scoped/acme/cohorts/42"


@pytest.mark.django_db
def test_resolve_url_path_template_without_a_request_in_the_context(
    mock_site_context: None,
) -> None:
    """Rendered outside a request, the tag falls back to no extra kwargs
    rather than raising on the missing 'request' context variable."""
    obj = SimpleNamespace(pk=42)
    template = Template(
        "{% load panel_tags %}"
        "{% resolve_url_path_template obj 'panel_framework_test:interface' 'cohorts/{pk}' %}"
    )
    result = template.render(Context({"obj": obj}))
    assert result.strip() == "/test-panel/cohorts/42"


@pytest.mark.django_db
def test_render_panel_renders_the_panels_template_with_its_context(
    mock_site_context: None,
) -> None:
    stub = make_stub(name="Tagged Stub")
    panel = StubDetailsPanel(
        PanelContext(
            request=RequestFactory().get("/"),
            instance=stub,
            base_url="/stubs/1",
            name="details",
            config=SectionConfigBase,
        )
    )
    template = Template("{% load panel_tags %}{% render_panel panel %}")

    result = template.render(Context({"panel": panel}))

    document = lxml.html.fromstring(result)
    (section,) = document.cssselect('section[data-panel="details"]')
    (details,) = section.cssselect("[data-stub-details]")
    assert details.text_content() == "Tagged Stub"


@pytest.mark.django_db
def test_render_action_builds_the_action_url_from_the_context(
    mock_site_context: None,
) -> None:
    ctx = PanelContext(
        request=RequestFactory().get("/"),
        instance=None,
        base_url="/a/b",
        name="",
        config=SectionConfigBase,
    )
    template = Template("{% load panel_tags %}{% render_action action ctx %}")

    result = template.render(Context({"action": _LinkAction(), "ctx": ctx}))

    assert 'data-url="/a/b/__actions/go"' in result


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("argument", "button_id"),
    [("", "own-id"), (' trigger_id="given-id"', "given-id")],
    ids=["its-own", "the-argument-wins"],
)
def test_render_action_gives_the_button_an_id(
    mock_site_context: None, argument: str, button_id: str
) -> None:
    ctx = PanelContext(
        request=RequestFactory().get("/"),
        instance=None,
        base_url="/a/b",
        name="",
        config=SectionConfigBase,
    )
    template = Template(
        f"{{% load panel_tags %}}{{% render_action action ctx{argument} %}}"
    )

    result = template.render(Context({"action": _IdentifiedAction(), "ctx": ctx}))

    (button,) = lxml.html.fromstring(result).xpath("//button")
    assert button.get("id") == button_id


@pytest.mark.parametrize("value", ["success"])
def test_tone_passes_through_a_known_tone(value: str) -> None:
    assert tone(value) == value


@pytest.mark.parametrize("value", ["primary", ""])
def test_tone_falls_back_to_muted_for_anything_else(value: str) -> None:
    assert tone(value) == "muted"


@pytest.mark.parametrize("value", ["1", "6"])
def test_heading_level_passes_through_a_known_level(value: str) -> None:
    assert heading_level(value, "1") == value


@pytest.mark.parametrize("value", ["0", "7", "abc"])
def test_heading_level_falls_back_to_the_default_for_anything_else(
    value: str,
) -> None:
    assert heading_level(value, "2") == "2"


@pytest.mark.parametrize(
    ("value", "expected"),
    [(-5, 0), (150, 100), ("72", 72), (72.6, 72)],
)
def test_clamp_percentage_clamps_to_0_100(
    value: int | float | str, expected: int
) -> None:
    assert clamp_percentage(value) == expected


def test_avatar_slot_is_within_1_to_6() -> None:
    for value in range(20):
        assert 1 <= avatar_slot(value) <= 6


def test_avatar_slot_is_the_same_for_an_int_and_its_string() -> None:
    assert avatar_slot(42) == avatar_slot("42")


def test_avatar_slot_is_stable_across_repeated_calls() -> None:
    assert avatar_slot(42) == avatar_slot(42)


def test_avatar_slot_is_stable_for_a_uuid() -> None:
    value = uuid.uuid4()

    assert avatar_slot(value) == avatar_slot(value)


def test_avatar_slot_spreads_across_more_than_one_slot() -> None:
    slots = {avatar_slot(user_id) for user_id in range(20)}

    assert len(slots) > 1


def test_times_yields_that_many_items() -> None:
    assert list(times("3")) == [0, 1, 2]


@pytest.mark.parametrize("value", [None, "abc", "nan"])
def test_clamp_percentage_falls_back_to_0_for_a_non_number(
    value: float | str | None,
) -> None:
    assert clamp_percentage(value) == 0


def test_clamp_percentage_clamps_infinity_to_100() -> None:
    assert clamp_percentage("inf") == 100


@pytest.mark.parametrize("value", [None, "abc"])
def test_times_yields_nothing_for_a_non_number(value: str | None) -> None:
    assert list(times(value)) == []


@pytest.mark.parametrize("value", [True, 1, "true"])
def test_flag_is_true_for_an_on_value(value: bool | int | str) -> None:
    assert flag(value) is True


@pytest.mark.parametrize("value", [None, False, 0, "", " FALSE ", "0", "None"])
def test_flag_is_false_for_an_off_value(value: bool | int | str | None) -> None:
    assert flag(value) is False


@pytest.mark.django_db
def test_row_key_filter_writes_the_key_of_a_row(mock_site_context: None) -> None:
    stub = make_stub()
    template = Template("{% load panel_tags %}{{ obj|row_key }}")

    result = template.render(Context({"obj": stub}))

    assert result == f"panel_framework.stubmodel:{stub.pk}"
