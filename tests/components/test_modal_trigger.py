"""Tests for the <c-modal-trigger /> cotton component."""

import lxml.html
from django_cotton.compiler_regex import CottonCompiler

from django.http import HttpRequest
from django.template import Context, Template
from django.test import RequestFactory

from tests.cotton_helpers import render_cotton

_compiler = CottonCompiler()


class TestModalTriggerSize:
    """<c-modal-trigger /> passes size and class through to its button."""

    def test_size_small_and_class_reach_the_button(self) -> None:
        result = render_cotton(
            '<c-modal-trigger url="/x" label="Go" size="small" class="extra" />'
        )
        assert "panel-btn-sm" in result
        assert "extra" in result

    def test_without_a_size_the_button_is_full_size(self) -> None:
        result = render_cotton('<c-modal-trigger url="/x" label="Go" />')
        assert "panel-btn-sm" not in result


class TestModalTriggerAttributes:
    """<c-modal-trigger /> forwards attributes it has no prop for."""

    def test_a_data_attribute_reaches_the_button(self) -> None:
        result = render_cotton(
            '<c-modal-trigger url="/x" label="Go" data-entry-pk="7" />'
        )
        assert 'data-entry-pk="7"' in result


def _render_with_request(source: str, request: HttpRequest, **context: object) -> str:
    return Template(_compiler.process(source)).render(
        Context({"request": request, **context})
    )


class TestModalTriggerReturnUrl:
    """<c-modal-trigger /> is a link carrying the page it was rendered on."""

    def _trigger(self, url: str = "/x/__actions/go") -> lxml.html.HtmlElement:
        request = RequestFactory().get("/framework/stubs", {"stubs-sort": "name"})
        html = _render_with_request(
            f'<c-modal-trigger url="{url}" label="Go" />', request
        )
        return lxml.html.fragment_fromstring(html.strip())

    def test_the_href_and_hx_get_both_carry_the_page_as_next(self) -> None:
        trigger = self._trigger()
        expected = "/x/__actions/go?next=%2Fframework%2Fstubs%3Fstubs-sort%3Dname"

        assert (trigger.tag, trigger.get("href"), trigger.get("hx-get")) == (
            "a",
            expected,
            expected,
        )

    def test_the_link_has_no_role(self) -> None:
        assert self._trigger().get("role") is None

    def test_next_joins_a_url_that_already_has_a_query_with_an_ampersand(self) -> None:
        trigger = self._trigger("/x/__actions/go?row=4")

        assert trigger.get("href").startswith("/x/__actions/go?row=4&next=")

    def test_a_disabled_trigger_has_no_href_and_no_hx_attributes(self) -> None:
        html = render_cotton('<c-modal-trigger url="/x" label="Go" disabled="true" />')
        trigger = lxml.html.fragment_fromstring(html.strip())

        assert (
            trigger.tag,
            trigger.get("disabled"),
            trigger.get("href"),
            [name for name in trigger.attrib if name.startswith("hx-")],
        ) == ("button", "disabled", None, [])

    def test_a_url_with_several_parameters_keeps_them_apart_from_next(self) -> None:
        request = RequestFactory().get("/framework/stubs")
        html = _render_with_request(
            '<c-modal-trigger url="{{ url }}" label="Go" />',
            request,
            url="/x/__actions/go?item=1&page=2",
        )
        trigger = lxml.html.fragment_fromstring(html.strip())

        assert trigger.get("href") == (
            "/x/__actions/go?item=1&page=2&next=%2Fframework%2Fstubs"
        )
