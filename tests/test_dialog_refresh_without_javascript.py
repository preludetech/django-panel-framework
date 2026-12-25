"""A field that refreshes its dialog offers a submit that does the same with
JavaScript off, and pressing it never runs the action."""

from __future__ import annotations

from typing import cast

import lxml.html
import pytest

from django import forms
from django.contrib.sites.models import Site
from django.db.models import Model, QuerySet
from django.http import HttpRequest, HttpResponse

from panel_framework.actions import (
    REFRESH_SUBMIT_NAME,
    ConfirmAction,
    FormPanelAction,
    PanelAction,
    ReasonMixin,
    changed_response,
)
from panel_framework.context import PanelContext
from panel_framework.views import ListViewConfig, NavGroup
from tests.helpers import make_stub
from tests.stub_models import StubModel
from tests.stub_panels import RecordingCapabilityConfig, StubDataTable
from tests.view_helpers import call_view, make_request

pytestmark = pytest.mark.django_db

PAGE_URL = "/test-panel/framework/refresh-stubs"
RETURN_URL = PAGE_URL + "?refresh_stubs-kind=a"
ORDER_PATH = "refresh-stubs/__actions/order"
PLAIN_PATH = "refresh-stubs/__actions/plain"
RETIRE_PATH = "refresh-stubs/__actions/retire"

SIZES = {"shirt": [("s", "Small"), ("m", "Medium")], "hat": [("one", "One size")]}


class _OrderForm(forms.Form):
    item = forms.ChoiceField(choices=[("shirt", "Shirt"), ("hat", "Hat")])
    size = forms.ChoiceField(choices=[])
    note = forms.CharField()

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        chosen = self.data.get("item", "shirt") if self.is_bound else "shirt"
        self.fields["size"].choices = SIZES[chosen]


class _OrderAction(FormPanelAction):
    label = "Order"
    action_name = "order"
    form_class = _OrderForm
    form_title = "Place an order"
    refresh_on_change = ("item",)
    placed: list[str] = []

    def has_permission(self, ctx: PanelContext) -> bool:
        return True

    def form_valid(self, ctx: PanelContext, form: forms.BaseForm) -> HttpResponse:
        self.placed.append(form.cleaned_data["note"])
        return changed_response({})


class _PlainForm(forms.Form):
    note = forms.CharField()


class _PlainAction(FormPanelAction):
    label = "Plain"
    action_name = "plain"
    form_class = _PlainForm

    def has_permission(self, ctx: PanelContext) -> bool:
        return True

    def form_valid(self, ctx: PanelContext, form: forms.BaseForm) -> HttpResponse:
        return changed_response({})


class _RetireAction(ReasonMixin, ConfirmAction):
    label = "Retire"
    action_name = "retire"
    row_param = "row"
    template_name = "panel_framework/test_reason_dialog.html"
    reason_required = True
    retired: list[int] = []

    def has_permission(self, ctx: PanelContext) -> bool:
        return True

    def get_row_queryset(self, ctx: PanelContext) -> QuerySet[Model]:
        return cast(QuerySet[Model], StubModel.objects.all())

    def handle_confirmed_submit(self, ctx: PanelContext) -> HttpResponse:
        self.retired.append(1)
        return changed_response({})


class _RefreshStubsConfig(RecordingCapabilityConfig, ListViewConfig):
    url_name = "refresh-stubs"
    menu_label = "Refresh stubs"
    model = StubModel
    list_view = StubDataTable
    table_key = "refresh_stubs"
    instance_view = None

    @classmethod
    def get_actions(cls, request: HttpRequest) -> list[PanelAction]:
        return [_OrderAction(), _PlainAction(), _RetireAction()]


CONFIG = [NavGroup("Refresh", [_RefreshStubsConfig])]


@pytest.fixture(autouse=True)
def _reset_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_OrderAction, "placed", [])
    monkeypatch.setattr(_RetireAction, "retired", [])


def _post(
    path: str, data: dict[str, str], *, htmx: bool = False
) -> tuple[HttpResponse, lxml.html.HtmlElement]:
    response = call_view(
        make_request(path, method="post", data={"next": RETURN_URL, **data}, htmx=htmx),
        path,
        config=CONFIG,
    )
    assert isinstance(response, HttpResponse)
    html = response.content.decode() or "<div></div>"
    if htmx:
        return response, lxml.html.fragment_fromstring(html, create_parent="div")
    return response, lxml.html.fromstring(html)


def _refresh(
    item: str = "hat", **kw: object
) -> tuple[HttpResponse, lxml.html.HtmlElement]:
    return _post(
        ORDER_PATH, {"item": item, "size": "s", REFRESH_SUBMIT_NAME: "1"}, **kw
    )


def test_a_plain_refresh_post_rerenders_the_page_with_the_dialog_open(
    mock_site_context: Site,
) -> None:
    response, document = _refresh()

    assert response.status_code == 200
    assert document.cssselect("#main-content")
    assert document.cssselect("#app-modal[open][data-server-open] form")


def test_a_refresh_post_shows_the_dependent_field_for_the_new_choice(
    mock_site_context: Site,
) -> None:
    _, document = _refresh("hat")

    options = document.cssselect("#app-modal select[name='size'] option")
    assert [option.get("value") for option in options] == ["one"]


def test_a_refresh_post_keeps_the_choice_made(mock_site_context: Site) -> None:
    _, document = _refresh("hat")

    selected = document.cssselect("#app-modal select[name='item'] option[selected]")
    assert [option.get("value") for option in selected] == ["hat"]


def test_a_refresh_post_shows_no_error_for_a_field_not_yet_filled_in(
    mock_site_context: Site,
) -> None:
    _, document = _refresh()

    assert not document.cssselect("#app-modal [data-error-summary]")
    assert not document.cssselect("#app-modal [aria-invalid='true']")


def test_a_refresh_post_does_not_run_the_action(mock_site_context: Site) -> None:
    _post(
        ORDER_PATH,
        {"item": "hat", "size": "one", "note": "Hi", REFRESH_SUBMIT_NAME: "1"},
    )

    assert _OrderAction.placed == []


def test_the_same_refresh_post_over_htmx_returns_the_fragment_at_200(
    mock_site_context: Site,
) -> None:
    response, fragment = _refresh(
        htmx=True,
    )

    assert response.status_code == 200
    assert not fragment.cssselect("#main-content")
    assert [
        option.get("value")
        for option in fragment.cssselect("select[name='size'] option")
    ] == ["one"]
    assert _OrderAction.placed == []


def test_a_post_without_the_refresh_name_still_runs_the_action(
    mock_site_context: Site,
) -> None:
    _post(ORDER_PATH, {"item": "hat", "size": "one", "note": "Hi"})

    assert _OrderAction.placed == ["Hi"]


def test_a_reason_dialog_refresh_post_does_not_run_the_action(
    mock_site_context: Site,
) -> None:
    row = make_stub(name="Alpha", kind="a")

    response, document = _post(
        RETIRE_PATH, {"row": str(row.pk), REFRESH_SUBMIT_NAME: "1"}
    )

    assert response.status_code == 200
    assert _RetireAction.retired == []
    assert document.cssselect("#app-modal[open][data-server-open]")
    assert not document.cssselect("#app-modal [data-error-summary]")


def test_the_noscript_submit_appears_once_for_each_refresh_field(
    mock_site_context: Site,
) -> None:
    _, document = _post(ORDER_PATH, {"item": "shirt", REFRESH_SUBMIT_NAME: "1"})

    submits = document.cssselect(
        f"#app-modal noscript button[name='{REFRESH_SUBMIT_NAME}']"
    )
    assert len(submits) == 1
    assert submits[0].text_content().strip()


def test_the_noscript_submit_says_what_the_action_names_it(
    mock_site_context: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_OrderAction, "refresh_labels", {"item": "Show the sizes"})

    _, document = _post(ORDER_PATH, {"item": "shirt", REFRESH_SUBMIT_NAME: "1"})

    (submit,) = document.cssselect(
        f"#app-modal noscript button[name='{REFRESH_SUBMIT_NAME}']"
    )
    assert submit.text_content().strip() == "Show the sizes"


def test_the_noscript_submit_follows_its_field(mock_site_context: Site) -> None:
    html = _post(ORDER_PATH, {REFRESH_SUBMIT_NAME: "1"})[1]
    form_html = lxml.html.tostring(html.cssselect("#app-modal form")[0]).decode()

    assert form_html.index('name="item"') < form_html.index(REFRESH_SUBMIT_NAME)
    assert form_html.index(REFRESH_SUBMIT_NAME) < form_html.index('name="size"')


def test_the_first_submit_button_in_the_form_is_the_hidden_enter_default(
    mock_site_context: Site,
) -> None:
    """A dialog loaded over htmx parses its `<noscript>` content as live
    elements, so the refresh submit in front of the footer became the button Enter
    triggered and Enter never submitted the form."""
    _, fragment = _post(ORDER_PATH, {REFRESH_SUBMIT_NAME: "1"}, htmx=True)

    first = fragment.cssselect("form button[type='submit']")[0]
    assert first.get("hidden") is not None
    assert first.get("name") is None


def test_a_refresh_field_does_not_inherit_the_forms_disabling_of_its_submit_buttons(
    mock_site_context: Site,
) -> None:
    """The form disables its submit buttons while it posts. A refresh field inherited
    that, so the buttons were disabled by the time Enter looked for the default
    button and Enter submitted nothing."""
    _, fragment = _post(ORDER_PATH, {REFRESH_SUBMIT_NAME: "1"}, htmx=True)

    (field,) = fragment.cssselect("form select[name='item']")
    assert field.get("hx-disabled-elt") == "unset"


def test_a_form_without_refresh_fields_has_no_noscript_submit(
    mock_site_context: Site,
) -> None:
    _, document = _post(PLAIN_PATH, {"note": ""})

    assert not document.cssselect(f"[name='{REFRESH_SUBMIT_NAME}']")


def test_a_reason_dialog_has_no_noscript_submit(mock_site_context: Site) -> None:
    row = make_stub(name="Alpha", kind="a")

    _, document = _post(RETIRE_PATH, {"row": str(row.pk), REFRESH_SUBMIT_NAME: "1"})

    assert not document.cssselect(f"[name='{REFRESH_SUBMIT_NAME}']")


def test_a_refreshing_fields_get_leaves_the_csrf_token_out_of_its_url(
    mock_site_context: Site,
) -> None:
    """The field's hx-get includes its form, which holds the CSRF token for
    the plain POST; a token in a GET query lands in access logs."""
    response = call_view(make_request(ORDER_PATH, htmx=True), ORDER_PATH, config=CONFIG)

    assert isinstance(response, HttpResponse)
    fragment = lxml.html.fragment_fromstring(
        response.content.decode(), create_parent="div"
    )
    (item,) = fragment.cssselect("select[name='item'][hx-get]")
    assert item.get("hx-include") == "closest form"
    assert item.get("hx-params") == "not csrfmiddlewaretoken"
