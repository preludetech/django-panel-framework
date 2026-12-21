"""The stacked dialog: which host a response lands in, and that its fragments
carry ids of their own, so two open dialogs never share one."""

from __future__ import annotations

from collections import Counter

import lxml.html
import pytest

from django.contrib.sites.models import Site
from django.db.models import Model
from django.http import HttpRequest, HttpResponse
from django.test import RequestFactory

from panel_framework.actions import (
    AFTER_FIELDS_ID,
    PanelAction,
    after_fields_id,
    denied_response,
)
from panel_framework.context import PanelContext
from panel_framework.modal_host import (
    APP_MODAL_ID,
    STACKED_MODAL_ID,
    modal_host_id,
)
from tests.cotton_helpers import render_cotton
from tests.helpers import make_staff_user, make_stub
from tests.stub_panels import (
    RecordingCapabilityConfig,
    StubConfirmReasonAction,
    StubNotesAction,
    StubReadOnlyAction,
    StubRenameAction,
    StubRequiredReasonAction,
)
from tests.view_helpers import fetch

pytestmark = pytest.mark.django_db


class GatedAction(StubReadOnlyAction):
    capability = "view_info"


STACKED_BODY = f"{STACKED_MODAL_ID}-body"
APP_BODY = f"{APP_MODAL_ID}-body"


def _request(
    hx_target: str | None, method: str = "get", data: dict[str, str] | None = None
) -> HttpRequest:
    headers = {"HTTP_HX_REQUEST": "true"}
    if hx_target is not None:
        headers["HTTP_HX_TARGET"] = hx_target
    request: HttpRequest = getattr(RequestFactory(), method)("/", data or {}, **headers)
    request.user = make_staff_user()
    return request


def _ctx(request: HttpRequest, instance: Model | None = None) -> PanelContext:
    return PanelContext(
        request=request,
        instance=instance,
        base_url="/test-panel/framework/stacked-stubs",
        name="",
        config=RecordingCapabilityConfig,
    )


def _ids(html: str) -> list[str]:
    document = lxml.html.fromstring(f"<div>{html}</div>")
    return [element.get("id") for element in document.iter() if element.get("id")]


def _assert_ids_are_unique(html: str) -> None:
    repeated = [name for name, count in Counter(_ids(html)).items() if count > 1]
    assert repeated == []


@pytest.mark.parametrize(
    ("hx_target", "expected"),
    [
        (APP_BODY, APP_MODAL_ID),
        (STACKED_BODY, STACKED_MODAL_ID),
        (f"{STACKED_MODAL_ID}-after-fields", STACKED_MODAL_ID),
        (f"{APP_MODAL_ID}-after-fields", APP_MODAL_ID),
        ("main-content", APP_MODAL_ID),
        ("", APP_MODAL_ID),
        ("app-modal-stackedx", APP_MODAL_ID),
    ],
)
def test_the_host_comes_from_the_element_htmx_will_swap(
    hx_target: str, expected: str
) -> None:
    request = RequestFactory().get("/", HTTP_HX_TARGET=hx_target)

    assert modal_host_id(request) == expected


def test_a_request_with_no_header_lands_in_the_app_modal() -> None:
    assert modal_host_id(RequestFactory().get("/")) == APP_MODAL_ID
    assert modal_host_id(None) == APP_MODAL_ID


def test_the_after_fields_id_follows_the_host() -> None:
    assert after_fields_id(_request(APP_BODY)) == AFTER_FIELDS_ID
    assert after_fields_id(_request(STACKED_BODY)) == "app-modal-stacked-after-fields"


def test_a_trigger_targets_the_app_modal_unless_it_is_stacked() -> None:
    plain = lxml.html.fromstring(
        render_cotton('<c-modal-trigger url="/x/" label="Go" />')
    )
    stacked = lxml.html.fromstring(
        render_cotton('<c-modal-trigger url="/x/" label="Go" stacked="true" />')
    )

    assert plain.get("hx-target") == f"#{APP_BODY}"
    assert stacked.get("hx-target") == f"#{STACKED_BODY}"


def test_the_button_wrappers_forward_stacked() -> None:
    for wrapper in (
        "panel-button-table-cell",
        "panel-button-header",
        "panel-button-footer",
        "panel-button-dialog",
    ):
        button = lxml.html.fromstring(
            render_cotton(f'<c-{wrapper} url="/x/" label="Go" stacked="true" />')
        )

        assert button.get("hx-target") == f"#{STACKED_BODY}", wrapper


def test_a_modal_action_passes_stacked_to_its_trigger() -> None:
    class Stacked(StubNotesAction):
        stacked = True

    ctx = _ctx(_request(None))

    assert Stacked().get_trigger_context(ctx)["stacked"] is True
    assert StubNotesAction().get_trigger_context(ctx)["stacked"] is False


def _title_id(html: str) -> str:
    return lxml.html.fromstring(f"<div>{html}</div>").cssselect("h2")[0].get("id")


@pytest.mark.parametrize(
    ("hx_target", "host"),
    [(APP_BODY, APP_MODAL_ID), (STACKED_BODY, STACKED_MODAL_ID)],
)
def test_a_form_fragment_names_its_ids_and_swap_target_for_its_host(
    mock_site_context: Site, hx_target: str, host: str
) -> None:
    stub = make_stub()
    request = _request(hx_target, data={"item": str(stub.pk)})

    response = StubNotesAction().render_fragment(_ctx(request))

    html = response.content.decode()
    form = lxml.html.fromstring(f"<div>{html}</div>").cssselect("form")[0]
    assert _title_id(html) == f"{host}-title"
    assert form.get("hx-target") == f"#{host}-body"
    assert f"{host}-after-fields" in _ids(html)
    _assert_ids_are_unique(html)


@pytest.mark.parametrize(
    ("hx_target", "host"),
    [(APP_BODY, APP_MODAL_ID), (STACKED_BODY, STACKED_MODAL_ID)],
)
def test_a_422_re_render_names_its_ids_for_its_host(
    mock_site_context: Site, hx_target: str, host: str
) -> None:
    stub = make_stub(name="taken")
    request = _request(hx_target, "post", {"item": str(stub.pk), "name": "taken"})

    response = StubRenameAction().handle_submit(_ctx(request))

    assert response.status_code == 422
    html = response.content.decode()
    assert _title_id(html) == f"{host}-title"
    assert (
        lxml.html.fromstring(f"<div>{html}</div>").cssselect("form")[0].get("hx-target")
        == f"#{host}-body"
    )
    _assert_ids_are_unique(html)


@pytest.mark.parametrize(
    ("hx_target", "host"),
    [(APP_BODY, APP_MODAL_ID), (STACKED_BODY, STACKED_MODAL_ID)],
)
def test_a_confirm_fragment_names_its_ids_and_swap_target_for_its_host(
    mock_site_context: Site, hx_target: str, host: str
) -> None:
    stub = make_stub()
    action: PanelAction = StubConfirmReasonAction()

    response = action.render_fragment(_ctx(_request(hx_target), stub))

    html = response.content.decode()
    assert _title_id(html) == f"{host}-title"
    assert (
        lxml.html.fromstring(f"<div>{html}</div>").cssselect("form")[0].get("hx-target")
        == f"#{host}-body"
    )
    _assert_ids_are_unique(html)


def test_a_refused_confirm_in_the_stacked_dialog_keeps_the_stacked_ids(
    mock_site_context: Site,
) -> None:
    stub = make_stub()
    request = _request(STACKED_BODY, "post", {"reason": ""})

    response = StubRequiredReasonAction().handle_submit(_ctx(request, stub))

    assert response.status_code == 422
    assert _title_id(response.content.decode()) == f"{STACKED_MODAL_ID}-title"


@pytest.mark.parametrize(
    ("hx_target", "host"),
    [(APP_BODY, APP_MODAL_ID), (STACKED_BODY, STACKED_MODAL_ID)],
)
def test_a_denied_fragment_names_its_title_for_its_host(
    mock_site_context: Site, hx_target: str, host: str
) -> None:
    RecordingCapabilityConfig.reset(answer=False, scope=make_stub())
    request = _request(hx_target)

    html = denied_response(_ctx(request), GatedAction()).content.decode()
    assert _title_id(html) == f"{host}-title"


@pytest.mark.parametrize("hx_target", [APP_BODY, STACKED_BODY])
def test_either_hosts_body_is_a_fragment_request_not_a_page(
    mock_site_context: Site, hx_target: str
) -> None:
    stub = make_stub()
    response = fetch(
        "stacked-stubs/__actions/notes",
        data={"item": str(stub.pk)},
        htmx=True,
        hx_target=hx_target,
    )

    assert isinstance(response, HttpResponse)
    assert "<html" not in response.content.decode()
