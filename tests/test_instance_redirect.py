"""A request for an instance that is gone can be sent to the one that replaced
it, through `ListViewConfig.get_instance_redirect`."""

from __future__ import annotations

from typing import cast

import pytest

from django.contrib.auth.models import AnonymousUser
from django.http import Http404, HttpRequest, HttpResponse
from django.urls import reverse

from panel_framework.views import NavGroup
from tests.helpers import make_stub
from tests.stub_models import StubModel
from tests.stub_panels import StubListConfig
from tests.urls import SCOPED_URL_NAME
from tests.view_helpers import URL_NAME, call_view, make_request

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("mock_site_context")]


class MovedStubListConfig(StubListConfig):
    """A stub named `replaces <pk>` stands in for the stub that had that pk."""

    url_name = "moved-stubs"

    @classmethod
    def get_instance_redirect(cls, request: HttpRequest, pk: str) -> str | None:
        replacement = StubModel.objects.filter(name=f"replaces {pk}").first()
        return None if replacement is None else str(replacement.pk)


CONFIG = [NavGroup("Moved", [MovedStubListConfig])]

GONE_PK = 9999


@pytest.fixture
def replacement() -> StubModel:
    return make_stub(name=f"replaces {GONE_PK}")


def url_of(path_string: str) -> str:
    return reverse(URL_NAME, kwargs={"path_string": path_string})


def get(path_string: str, **request_kwargs: object) -> HttpResponse:
    request = make_request(path_string, **request_kwargs)
    return cast(HttpResponse, call_view(request, path_string, CONFIG))


@pytest.mark.parametrize("method", ["get", "head"])
def test_gone_instance_page_redirects_to_its_replacement(
    replacement: StubModel, method: str
) -> None:
    response = get(f"moved-stubs/{GONE_PK}", method=method)

    assert response.status_code == 302
    assert response["Location"] == url_of(f"moved-stubs/{replacement.pk}")


def test_redirect_keeps_the_rest_of_the_path_and_the_query(
    replacement: StubModel,
) -> None:
    path = f"moved-stubs/{GONE_PK}/__tabs/details"

    response = get(path, data={"page": "2"})

    assert response["Location"] == (
        url_of(f"moved-stubs/{replacement.pk}/__tabs/details") + "?page=2"
    )


def test_htmx_request_is_sent_to_the_replacement_instance_page(
    replacement: StubModel,
) -> None:
    response = get(f"moved-stubs/{GONE_PK}/__tabs/details", htmx=True)

    assert response.status_code == 204
    assert response["HX-Redirect"] == url_of(f"moved-stubs/{replacement.pk}")


def test_history_restore_is_redirected_as_a_page_request(
    replacement: StubModel,
) -> None:
    """htmx ignores HX-Redirect while restoring history, so it needs a 302."""
    response = get(f"moved-stubs/{GONE_PK}", htmx=True, restore=True)

    assert response.status_code == 302
    assert response["Location"] == url_of(f"moved-stubs/{replacement.pk}")


def test_redirect_keeps_the_hosting_views_url_kwargs(replacement: StubModel) -> None:
    path = f"moved-stubs/{GONE_PK}"
    request = make_request(path)
    request.panel_url_kwargs = {"workspace_slug": "north"}

    response = call_view(request, path, CONFIG, url_name=SCOPED_URL_NAME)

    assert response["Location"] == reverse(
        SCOPED_URL_NAME,
        kwargs={
            "workspace_slug": "north",
            "path_string": f"moved-stubs/{replacement.pk}",
        },
    )


def test_post_to_a_gone_instance_is_a_404(replacement: StubModel) -> None:
    with pytest.raises(Http404):
        get(f"moved-stubs/{GONE_PK}/__actions/rename", method="post")


def test_gone_instance_with_no_replacement_is_a_404() -> None:
    with pytest.raises(Http404):
        get(f"moved-stubs/{GONE_PK}")


def test_unauthenticated_request_is_not_redirected(replacement: StubModel) -> None:
    path = f"moved-stubs/{GONE_PK}"
    request = make_request(path)
    request.user = AnonymousUser()

    with pytest.raises(Http404):
        call_view(request, path, CONFIG)


def test_unknown_path_on_an_existing_instance_is_a_404() -> None:
    stub = make_stub()
    make_stub(name=f"replaces {stub.pk}")

    with pytest.raises(Http404):
        get(f"moved-stubs/{stub.pk}/__tabs/nowhere")
