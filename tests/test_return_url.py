"""The return URL: the page a dialog's links lead back to when JavaScript is
off, how it is validated, and the template tags that carry it."""

from __future__ import annotations

import pytest

from django.template import Context, Template
from django.test import RequestFactory

from panel_framework.return_url import current_return_url, validated_return_url

pytestmark = pytest.mark.django_db

PAGE_URL = "/framework/stubs"


def _request_with(next_value: str | None, *, method: str = "get") -> object:
    data = {} if next_value is None else {"next": next_value}
    return getattr(RequestFactory(), method)("/framework/stubs/__actions/x", data)


@pytest.mark.parametrize(
    "next_value",
    [
        "//evil.example/x",
        "https://evil.example/stubs",
        "/\\evil.example",
        "javascript:alert(1)",
        "/framework/other",
        "/framework/stubs/../x",
        "/framework/stubs/%2e%2e/x",
        "/framework/stubs/%2E%2E/x",
        "/framework/stubs/__actions/delete",
        "/framework/stubs/__runs/4",
        "/framework/stubs/__quick-view/4",
        None,
    ],
)
def test_an_unusable_return_url_falls_back_to_the_page(next_value: str | None) -> None:
    request = _request_with(next_value)

    assert validated_return_url(request, PAGE_URL) == PAGE_URL


def test_a_return_url_under_the_page_keeps_its_query() -> None:
    request = _request_with("/framework/stubs?filter=a&page=2")

    assert validated_return_url(request, PAGE_URL) == "/framework/stubs?filter=a&page=2"


def test_a_posted_return_url_wins_over_a_query_one() -> None:
    request = RequestFactory().post(
        "/framework/stubs/__actions/x?next=/framework/stubs?from=get",
        {"next": "/framework/stubs?from=post"},
    )

    assert validated_return_url(request, PAGE_URL) == "/framework/stubs?from=post"


def test_the_current_return_url_of_a_plain_action_request_is_the_validated_value() -> (
    None
):
    request = _request_with("/framework/stubs?page=2")
    request.panel_return_url = validated_return_url(request, PAGE_URL)

    assert current_return_url(request) == "/framework/stubs?page=2"


def test_the_current_return_url_of_an_htmx_request_is_the_address_bar() -> None:
    request = RequestFactory().get(
        "/framework/stubs",
        HTTP_HX_REQUEST="true",
        HTTP_HX_CURRENT_URL="https://other.example/framework/stubs?page=3",
    )

    assert current_return_url(request) == "/framework/stubs?page=3"


def test_the_current_return_url_of_any_other_request_is_its_own_path_and_query() -> (
    None
):
    request = RequestFactory().get("/framework/stubs", {"page": "2"})

    assert current_return_url(request) == "/framework/stubs?page=2"


def _render(source: str, **context: object) -> str:
    return Template("{% load return_url_tags %}" + source).render(Context(context))


def test_url_with_return_url_appends_the_page_as_next() -> None:
    request = RequestFactory().get("/framework/stubs", {"page": "2"})

    html = _render(
        "{% url_with_return_url '/x/__actions/a' as u %}{{ u|safe }}", request=request
    )

    assert html == "/x/__actions/a?next=%2Fframework%2Fstubs%3Fpage%3D2"


def test_url_with_return_url_joins_with_an_ampersand_when_the_url_has_a_query() -> None:
    request = RequestFactory().get("/framework/stubs")

    html = _render(
        "{% url_with_return_url '/x/__actions/a?row=4' as u %}{{ u|safe }}",
        request=request,
    )

    assert html == "/x/__actions/a?row=4&next=%2Fframework%2Fstubs"


def test_url_with_return_url_without_a_request_returns_the_url() -> None:
    html = _render("{% url_with_return_url '/x/__actions/a' as u %}{{ u|safe }}")

    assert html == "/x/__actions/a"


def test_panel_return_url_is_empty_without_one_on_the_request() -> None:
    request = RequestFactory().get("/framework/stubs")

    assert _render("{% panel_return_url as r %}[{{ r }}]", request=request) == "[]"


def test_panel_return_url_is_the_one_set_on_the_request() -> None:
    request = RequestFactory().get("/framework/stubs")
    request.panel_return_url = "/framework/stubs?page=2"

    html = _render("{% panel_return_url as r %}{{ r|safe }}", request=request)

    assert html == "/framework/stubs?page=2"


def test_url_with_return_url_leaves_the_url_alone_when_the_request_names_no_page() -> (
    None
):
    request = RequestFactory().get("/framework/stubs", HTTP_HX_REQUEST="true")

    html = _render(
        "{% url_with_return_url '/x/__actions/a' as u %}{{ u }}", request=request
    )

    assert html == "/x/__actions/a"
