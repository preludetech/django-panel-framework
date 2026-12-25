"""Tests for SearchChoiceField: the options a search answers, the dialog's
validation of a picked value and how a chosen value survives a re-render."""

from __future__ import annotations

from functools import partial
from typing import cast

import lxml.html
import pytest

from django import forms
from django.contrib.sites.models import Site
from django.core.exceptions import PermissionDenied
from django.db.models import Model, QuerySet
from django.http import Http404, HttpRequest, HttpResponse
from django.test import RequestFactory

from panel_framework.actions import EditAction, FormPanelAction
from panel_framework.context import PanelContext
from panel_framework.forms import SearchChoiceField
from panel_framework.views import _handle_action, _ResolvedAction
from tests.helpers import make_staff_user, make_stub
from tests.stub_models import StubModel
from tests.stub_panels import RecordingCapabilityConfig


def _search_by_name(queryset: QuerySet[StubModel], term: str) -> QuerySet[StubModel]:
    return queryset.filter(name__icontains=term).order_by("name")


class _PickForm(forms.Form):
    parent = SearchChoiceField(
        StubModel.objects.all(),
        search=_search_by_name,
        max_results=3,
        no_results_message="Nothing here.",
    )


class _ScopedPickForm(forms.Form):
    parent = SearchChoiceField(StubModel.objects.all(), search=_search_by_name)

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        self.fields["parent"].queryset = StubModel.objects.filter(is_active=True)


class _NameAndPickForm(_PickForm):
    name = forms.CharField()


class _PickAction(FormPanelAction):
    label = "Pick"
    action_name = "pick"
    form_class = _PickForm
    form_title = "Pick one"

    def form_valid(self, ctx: PanelContext, form: forms.BaseForm) -> HttpResponse:
        return HttpResponse("saved")


class _ScopedPickAction(_PickAction):
    form_class = _ScopedPickForm


class _NonSearchAction(_PickAction):
    form_class = _NameAndPickForm


class _GuardedPickAction(_PickAction):
    capability = "stub.pick"


class _RowPickAction(_PickAction):
    row_param = "item"

    def get_row_queryset(self, ctx: PanelContext) -> QuerySet[Model]:
        return cast(QuerySet[Model], StubModel.objects.filter(is_active=True))


def _ctx(request: HttpRequest) -> PanelContext:
    return PanelContext(
        request=request,
        instance=None,
        base_url="/test",
        name="",
        config=RecordingCapabilityConfig,
    )


def _get(action: FormPanelAction, query: dict[str, str]) -> HttpResponse:
    request = RequestFactory().get("/", query)
    request.user = make_staff_user()
    return action.render_fragment(_ctx(request))


def _post(action: FormPanelAction, data: dict[str, str]) -> HttpResponse:
    request = RequestFactory().post("/", data)
    request.user = make_staff_user()
    return action.handle_submit(_ctx(request))


def _root(response: HttpResponse) -> lxml.html.HtmlElement:
    return lxml.html.fromstring(f"<div>{response.content.decode()}</div>")


def _option_labels(response: HttpResponse) -> list[str]:
    return _root(response).xpath("//button[@data-value]/@data-label")


def _hint_lines(response: HttpResponse) -> list[str]:
    return [p.text_content() for p in _root(response).xpath("//p")]


@pytest.mark.django_db
def test_a_search_answers_the_options_whose_names_match(
    mock_site_context: Site,
) -> None:
    make_stub("Ada Lovelace")
    make_stub("Grace Hopper")

    response = _get(_PickAction(), {"parent__search": "ada"})

    assert _option_labels(response) == ["Ada Lovelace"]


@pytest.mark.django_db
def test_a_search_option_carries_the_pk_it_picks(mock_site_context: Site) -> None:
    row = make_stub("Ada Lovelace")

    response = _get(_PickAction(), {"parent__search": "ada"})

    assert _root(response).xpath("//button/@data-value") == [str(row.pk)]


@pytest.mark.django_db
def test_a_search_with_more_matches_than_the_cap_answers_the_cap_and_a_more_matches_line(
    mock_site_context: Site,
) -> None:
    for number in range(4):
        make_stub(f"match-{number}")

    response = _get(_PickAction(), {"parent__search": "match"})

    assert len(_option_labels(response)) == 3
    (hint,) = _root(response).xpath("//p")
    assert hint.get("data-testid") == "search-more"


@pytest.mark.django_db
def test_a_search_with_exactly_the_cap_of_matches_has_no_more_matches_line(
    mock_site_context: Site,
) -> None:
    for number in range(3):
        make_stub(f"match-{number}")

    response = _get(_PickAction(), {"parent__search": "match"})

    assert len(_option_labels(response)) == 3
    assert _hint_lines(response) == []


@pytest.mark.django_db
def test_a_term_shorter_than_the_minimum_answers_no_options(
    mock_site_context: Site,
) -> None:
    make_stub("Ada Lovelace")

    response = _get(_PickAction(), {"parent__search": "a"})

    assert _option_labels(response) == []
    assert _hint_lines(response) == []


@pytest.mark.django_db
def test_a_search_ignores_spaces_around_the_term(mock_site_context: Site) -> None:
    make_stub("Ada Lovelace")

    response = _get(_PickAction(), {"parent__search": " Lovelace "})

    assert _option_labels(response) == ["Ada Lovelace"]


@pytest.mark.django_db
def test_spaces_do_not_count_toward_the_minimum_term_length(
    mock_site_context: Site,
) -> None:
    make_stub("Ada Lovelace")

    response = _get(_PickAction(), {"parent__search": " a "})

    assert _option_labels(response) == []
    assert _hint_lines(response) == []


@pytest.mark.django_db
def test_a_search_with_no_match_answers_the_no_results_message(
    mock_site_context: Site,
) -> None:
    response = _get(_PickAction(), {"parent__search": "zzz"})

    assert _option_labels(response) == []
    assert _hint_lines(response) == ["Nothing here."]


@pytest.mark.django_db
def test_a_search_never_offers_a_row_outside_the_forms_scoped_queryset(
    mock_site_context: Site,
) -> None:
    make_stub("Active one")
    make_stub("Active two", is_active=False)

    response = _get(_ScopedPickAction(), {"parent__search": "active"})

    assert _option_labels(response) == ["Active one"]


@pytest.mark.django_db
def test_a_search_answers_into_the_listbox_the_widget_renders(
    mock_site_context: Site,
) -> None:
    dialog = _root(_get(_PickAction(), {}))
    search = _root(_get(_PickAction(), {"parent__search": "ada"}))

    (target,) = dialog.xpath("//input[@name='parent__search']/@hx-target")
    (listbox_id,) = dialog.xpath("//div[@role='listbox']/@id")
    assert target == f"#{listbox_id}"
    assert not search.xpath("//div[@id]")


@pytest.mark.django_db
def test_the_search_text_box_carries_the_combobox_attributes(
    mock_site_context: Site,
) -> None:
    make_stub("Ada Lovelace")
    dialog = _root(_get(_PickAction(), {}))

    (text_box,) = dialog.xpath("//input[@name='parent__search']")
    (listbox,) = dialog.xpath("//div[@role='listbox']")
    assert text_box.get("role") == "combobox"
    assert text_box.get("aria-autocomplete") == "list"
    assert text_box.get("aria-expanded") == "false"
    assert text_box.get("aria-controls") == listbox.get("id")
    assert dialog.xpath("//*[@role='status']")


@pytest.mark.django_db
def test_each_search_option_is_a_listbox_option_with_its_own_id(
    mock_site_context: Site,
) -> None:
    make_stub("Ada Lovelace")
    make_stub("Ada King")

    options = _root(_get(_PickAction(), {"parent__search": "ada"})).xpath(
        "//button[@role='option']"
    )

    assert len(options) == 2
    assert len({option.get("id") for option in options}) == 2


@pytest.mark.django_db
def test_the_widget_carries_the_fields_minimum_term_length(
    mock_site_context: Site,
) -> None:
    dialog = _root(_get(_PickAction(), {}))

    assert dialog.xpath("//*[@data-min-term-length]/@data-min-term-length") == ["2"]


@pytest.mark.django_db
def test_a_search_get_to_an_action_the_user_may_not_use_is_refused_like_the_dialog(
    mock_site_context: Site,
) -> None:
    RecordingCapabilityConfig.reset(answer=False, scope=make_stub())
    request = RequestFactory().get("/", {"parent__search": "ada"})
    request.user = make_staff_user()

    with pytest.raises(PermissionDenied):
        _handle_action(request, _ResolvedAction(_GuardedPickAction(), _ctx(request)))


@pytest.mark.django_db
@pytest.mark.parametrize("item", ["", "999999", "not-a-number"])
def test_a_search_get_to_a_row_action_with_a_missing_row_is_a_404(
    mock_site_context: Site, item: str
) -> None:
    with pytest.raises(Http404):
        _get(_RowPickAction(), {"parent__search": "ada", "item": item})


@pytest.mark.django_db
def test_a_search_get_to_a_row_action_with_an_out_of_scope_row_is_a_404(
    mock_site_context: Site,
) -> None:
    row = make_stub(is_active=False)

    with pytest.raises(Http404):
        _get(_RowPickAction(), {"parent__search": "ada", "item": str(row.pk)})


@pytest.mark.django_db
def test_a_search_get_to_a_row_action_with_an_in_scope_row_answers_options(
    mock_site_context: Site,
) -> None:
    row = make_stub("Ada Lovelace")

    response = _get(_RowPickAction(), {"parent__search": "ada", "item": str(row.pk)})

    assert _option_labels(response) == ["Ada Lovelace"]


class _ComputedRowPickAction(_PickAction):
    """A row action whose row is computed rather than read from a queryset."""

    row_param = "item"
    renders_in_footer = False

    def find_row(self, ctx: PanelContext, key: str) -> object:
        if key != "1-2":
            raise Http404
        return object()


@pytest.mark.django_db
def test_a_search_get_to_a_row_action_over_computed_rows_answers_options(
    mock_site_context: Site,
) -> None:
    make_stub("Ada Lovelace")

    response = _get(_ComputedRowPickAction(), {"parent__search": "ada", "item": "1-2"})

    assert _option_labels(response) == ["Ada Lovelace"]


@pytest.mark.django_db
def test_a_get_without_a_search_term_renders_the_dialog(
    mock_site_context: Site,
) -> None:
    response = _get(_PickAction(), {})

    assert "Pick one" in response.content.decode()


@pytest.mark.django_db
def test_a_get_whose_search_names_a_plain_field_renders_the_dialog(
    mock_site_context: Site,
) -> None:
    response = _get(_NonSearchAction(), {"name__search": "ada"})

    assert "Pick one" in response.content.decode()


@pytest.mark.django_db
def test_a_post_of_a_pk_outside_the_queryset_is_a_field_error(
    mock_site_context: Site,
) -> None:
    row = make_stub(is_active=False)

    response = _post(_ScopedPickAction(), {"parent": str(row.pk)})

    assert response.status_code == 422
    document = lxml.html.fromstring(response.content.decode())
    (error,) = document.cssselect("#id_parent_error")
    assert error.text_content().strip()


@pytest.mark.django_db
def test_a_post_of_a_pk_inside_the_queryset_is_accepted(
    mock_site_context: Site,
) -> None:
    row = make_stub()

    response = _post(_PickAction(), {"parent": str(row.pk)})

    assert response.content == b"saved"


@pytest.mark.django_db
def test_a_chosen_value_survives_a_422_rerender_with_its_label(
    mock_site_context: Site,
) -> None:
    row = make_stub("Ada Lovelace")

    response = _post(_NonSearchAction(), {"parent": str(row.pk), "name": ""})

    assert response.status_code == 422
    root = _root(response)
    assert root.xpath("//input[@type='hidden'][@name='parent']/@value") == [str(row.pk)]
    assert root.xpath("//input[@name='parent__search']/@value") == ["Ada Lovelace"]


@pytest.mark.django_db
def test_a_scoped_queryset_set_in_init_labels_the_chosen_value(
    mock_site_context: Site,
) -> None:
    row = make_stub("Ada Lovelace")
    form = _ScopedPickForm({"parent": str(row.pk)})

    html = str(form["parent"])

    assert 'value="Ada Lovelace"' in html


@pytest.mark.django_db
def test_a_value_outside_the_scoped_queryset_shows_no_label(
    mock_site_context: Site,
) -> None:
    row = make_stub("Ada Lovelace", is_active=False)
    form = _ScopedPickForm({"parent": str(row.pk)})

    root = _root(HttpResponse(str(form["parent"])))

    assert root.xpath("//input[@name='parent__search']/@value") == [""]
    assert root.xpath("//input[@type='hidden']/@value") == [str(row.pk)]


@pytest.mark.django_db
def test_a_field_outside_an_action_is_a_text_box_and_a_pk_field(
    mock_site_context: Site,
) -> None:
    root = _root(HttpResponse(str(_PickForm()["parent"])))

    assert root.xpath("//input[@type='hidden'][@name='parent']")
    assert root.xpath("//input[@name='parent__search']")
    assert root.xpath("//input/@hx-get") == []


@pytest.mark.django_db
def test_an_action_points_the_text_box_at_its_own_url_with_the_row(
    mock_site_context: Site,
) -> None:
    request = RequestFactory().get("/", {"item": str(make_stub().pk)})
    request.user = make_staff_user()

    form = _RowPickAction().get_form(_ctx(request))
    (text_box,) = _root(HttpResponse(str(form["parent"]))).xpath(
        "//input[@name='parent__search']"
    )

    assert text_box.get("hx-get") == "/test/__actions/pick"
    assert text_box.get("hx-trigger") == "input changed delay:300ms"
    assert text_box.get("hx-include") == "#app-modal-body [name='item']"
    assert text_box.get("hx-swap") == "innerHTML"


class _RefreshingPickAction(_PickAction):
    refresh_on_change = ("parent",)


@pytest.mark.django_db
def test_a_refresh_on_change_search_field_refreshes_from_the_picked_value(
    mock_site_context: Site,
) -> None:
    dialog = _root(_get(_RefreshingPickAction(), {}))

    (value,) = dialog.xpath("//input[@name='parent']")
    (text_box,) = dialog.xpath("//input[@name='parent__search']")
    assert value.get("hx-trigger") == "change"
    assert value.get("hx-target") == "#app-modal-body"
    assert text_box.get("hx-trigger") == "input changed delay:300ms"
    assert text_box.get("data-refresh-field") is None


@pytest.mark.django_db
def test_a_refresh_leaves_the_typed_search_term_off_its_query(
    mock_site_context: Site,
) -> None:
    """A GET carrying a search term is answered with options, not the dialog."""
    dialog = _root(_get(_RefreshingPickAction(), {}))

    (value,) = dialog.xpath("//input[@name='parent']")
    assert value.get("hx-params") == "not csrfmiddlewaretoken,parent__search"


def _search_by_name_and_kind(
    queryset: QuerySet[StubModel], term: str, kind: str = ""
) -> QuerySet[StubModel]:
    return queryset.filter(name__icontains=term, kind=kind).order_by("name")


class _NarrowedPickForm(forms.Form):
    """The pick is narrowed by `kind`, which `__init__` reads from the form."""

    kind = forms.ChoiceField(choices=[("a", "Alpha"), ("b", "Beta")])
    name = forms.CharField()
    parent = SearchChoiceField(
        StubModel.objects.all(),
        search=_search_by_name_and_kind,
        search_with=("kind", "name"),
    )

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        field = cast(SearchChoiceField, self.fields["parent"])
        field.search = partial(
            _search_by_name_and_kind, kind=self["kind"].value() or ""
        )


class _NarrowedPickAction(_PickAction):
    form_class = _NarrowedPickForm


class _PrefixedNarrowedPickForm(_NarrowedPickForm):
    prefix = "p"


class _PrefixedNarrowedPickAction(_PickAction):
    form_class = _PrefixedNarrowedPickForm


class _InlineNarrowedPickAction(_NarrowedPickAction):
    renders_in_footer = False
    inline_form_id = "pick-form"


class _RowNarrowedPickAction(_NarrowedPickAction):
    row_param = "item"

    def get_row_queryset(self, ctx: PanelContext) -> QuerySet[Model]:
        return cast(QuerySet[Model], StubModel.objects.all())


class _NarrowedEditForm(forms.ModelForm):
    parent = SearchChoiceField(
        StubModel.objects.all(),
        search=_search_by_name_and_kind,
        search_with=("kind",),
        required=False,
    )

    class Meta:
        model = StubModel
        fields = ["name", "kind"]

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        field = cast(SearchChoiceField, self.fields["parent"])
        field.search = partial(
            _search_by_name_and_kind, kind=self["kind"].value() or ""
        )


class _NarrowedEditAction(EditAction):
    refresh_on_change = ("kind",)


class _DataReadingForm(forms.Form):
    """Offers no rows once it is bound."""

    parent = SearchChoiceField(StubModel.objects.all(), search=_search_by_name)

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        if self.is_bound:
            field = cast(SearchChoiceField, self.fields["parent"])
            field.queryset = StubModel.objects.none()


class _DataReadingPickAction(_PickAction):
    form_class = _DataReadingForm


def _search_include(action: FormPanelAction, field_name: str = "parent") -> str:
    request = RequestFactory().get("/", {"item": str(make_stub().pk)})
    request.user = make_staff_user()
    form = action.get_form(_ctx(request))
    (text_box,) = _root(HttpResponse(str(form["parent"]))).xpath(
        f"//input[@name='{form.add_prefix(field_name)}__search']"
    )
    return str(text_box.get("hx-include"))


@pytest.mark.django_db
def test_the_search_text_box_includes_the_named_fields_of_the_dialog(
    mock_site_context: Site,
) -> None:
    assert _search_include(_NarrowedPickAction()) == (
        "#app-modal-body [name='kind'], #app-modal-body [name='name']"
    )


@pytest.mark.django_db
def test_the_named_fields_are_included_by_their_prefixed_names(
    mock_site_context: Site,
) -> None:
    assert _search_include(_PrefixedNarrowedPickAction()) == (
        "#app-modal-body [name='p-kind'], #app-modal-body [name='p-name']"
    )


@pytest.mark.django_db
def test_an_inline_form_includes_the_named_fields_from_its_own_form(
    mock_site_context: Site,
) -> None:
    assert _search_include(_InlineNarrowedPickAction()) == (
        "#pick-form [name='kind'], #pick-form [name='name']"
    )


@pytest.mark.django_db
def test_a_row_action_includes_its_row_with_the_named_fields(
    mock_site_context: Site,
) -> None:
    assert _search_include(_RowNarrowedPickAction()) == (
        "#app-modal-body [name='item'], "
        "#app-modal-body [name='kind'], #app-modal-body [name='name']"
    )


@pytest.mark.django_db
def test_a_search_reads_the_other_fields_value_without_a_complete_form(
    mock_site_context: Site,
) -> None:
    make_stub("Ada Alpha", kind="a")
    make_stub("Ada Beta", kind="b")

    response = _get(_NarrowedPickAction(), {"parent__search": "ada", "kind": "b"})

    assert _option_labels(response) == ["Ada Beta"]


@pytest.mark.django_db
def test_a_search_reads_the_other_fields_prefixed_value(
    mock_site_context: Site,
) -> None:
    make_stub("Ada Alpha", kind="a")
    make_stub("Ada Beta", kind="b")

    response = _get(
        _PrefixedNarrowedPickAction(), {"p-parent__search": "ada", "p-kind": "b"}
    )

    assert _option_labels(response) == ["Ada Beta"]


@pytest.mark.django_db
def test_an_edit_dialog_search_reads_the_chosen_value_over_the_saved_one(
    mock_site_context: Site,
) -> None:
    saved = make_stub("Ada Alpha", kind="a")
    make_stub("Ada Beta", kind="b")
    action = _NarrowedEditAction(_NarrowedEditForm, "Edit", saved)

    response = _get(action, {"parent__search": "ada", "kind": "b"})

    assert _option_labels(response) == ["Ada Beta"]


@pytest.mark.django_db
def test_a_search_field_without_search_with_is_answered_from_an_unbound_form(
    mock_site_context: Site,
) -> None:
    make_stub("Ada Lovelace")

    response = _get(_DataReadingPickAction(), {"parent__search": "ada"})

    assert _option_labels(response) == ["Ada Lovelace"]
