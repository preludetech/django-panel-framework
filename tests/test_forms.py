"""Tests for the framework's dialog forms."""

from __future__ import annotations

from typing import cast

import lxml.html
import pytest
from pytest_django import DjangoAssertNumQueries

from django import forms
from django.template.loader import render_to_string
from django.test import RequestFactory

from panel_framework.forms import (
    REASON_LENGTH,
    ReasonForm,
    SwatchField,
    TileChoiceField,
    TileMultipleChoiceField,
    marked_label,
)
from panel_framework.tiles import Tile
from panel_framework.widgets import GridPosition, Swatch, TilePicker
from tests.helpers import make_stub, make_stub_banner
from tests.stub_models import StubBanner, StubModel

CHOICES = [("moved", "Moved away"), ("other", "Other")]
SWATCHES = (Swatch("ink", "Ink", "#1f2937"), Swatch("plum", "Plum", "#7e3f8f"))


def _choice_field(form: ReasonForm) -> forms.ChoiceField:
    return cast(forms.ChoiceField, form.fields["reason_choice"])


def test_a_subclass_can_override_the_label_and_help_text() -> None:
    class StubReasonForm(ReasonForm):
        reason_label = "Why?"
        reason_help_text = "Visible to admins."

    field = StubReasonForm().fields["reason"]

    assert field.label == "Why?"
    assert field.help_text == "Visible to admins."


def test_the_reason_field_is_optional_and_stripped() -> None:
    form = ReasonForm({"reason": "  Moved away  "})

    assert form.is_valid()
    assert form.cleaned_data["reason"] == "Moved away"
    assert ReasonForm({}).is_valid()


def test_a_reason_over_the_limit_is_invalid() -> None:
    assert ReasonForm({"reason": "x" * REASON_LENGTH}).is_valid()
    assert not ReasonForm({"reason": "x" * (REASON_LENGTH + 1)}).is_valid()


def test_a_subclass_can_set_the_longest_reason_it_takes() -> None:
    class ShortReasonForm(ReasonForm):
        reason_max_length = 10

    assert ShortReasonForm({"reason": "x" * 10}).is_valid()
    assert not ShortReasonForm({"reason": "x" * 11}).is_valid()
    assert ShortReasonForm().fields["reason"].widget.attrs["maxlength"] == "10"


def test_a_subclass_can_reword_each_label() -> None:
    class WordedForm(ReasonForm):
        reason_label = "a"
        reason_required_label = "b"
        reason_choice_label = "c"
        reason_choice_placeholder = "d"
        reason_detail_label = "e"
        reason_detail_required_label = "f"

    assert WordedForm().fields["reason"].label == "a"
    assert WordedForm(required=True).fields["reason"].label == "b"
    assert WordedForm(choices=CHOICES).fields["reason"].label == "e"
    assert WordedForm(required=True, choices=CHOICES).fields["reason"].label == "f"
    choice = _choice_field(WordedForm(choices=CHOICES))
    assert choice.label == "c"
    assert next(iter(choice.choices)) == ("", "d")


def test_the_choice_select_starts_with_an_empty_placeholder_option() -> None:
    choice = _choice_field(ReasonForm(choices=CHOICES))

    assert [value for value, _label in choice.choices] == ["", "moved", "other"]


@pytest.mark.parametrize("data", [{"reason": ""}, {"reason": "   "}, {}])
def test_a_required_reason_refuses_empty_whitespace_only_and_missing_text(
    data: dict[str, str],
) -> None:
    form = ReasonForm(data, required=True)

    assert not form.is_valid()
    assert "reason" in form.errors


@pytest.mark.parametrize("value", ["", "unknown"])
def test_an_empty_or_unknown_choice_is_a_field_error(value: str) -> None:
    form = ReasonForm({"reason_choice": value}, choices=CHOICES)

    assert not form.is_valid()
    assert "reason_choice" in form.errors


def test_a_listed_choice_is_cleaned() -> None:
    form = ReasonForm({"reason_choice": "moved"}, choices=CHOICES)

    assert form.is_valid()
    assert form.cleaned_data["reason_choice"] == "moved"


def test_no_field_renders_the_required_attribute_and_required_ones_are_aria_required() -> (
    None
):
    html = str(ReasonForm(required=True, choices=CHOICES))

    assert " required" not in html
    assert html.count('aria-required="true"') == 2
    assert "aria-required" not in str(ReasonForm())


class _TwoFieldForm(forms.Form):
    name = forms.CharField()
    nickname = forms.CharField()


class _HeadedForm(_TwoFieldForm):
    field_headings = {"nickname": "Extras"}


def _render_default_form(form: forms.Form) -> lxml.html.HtmlElement:
    html = render_to_string("panel_framework/partials/form.html", {"form": form})
    return lxml.html.fragment_fromstring(html, create_parent="div")


def test_the_default_form_renders_a_heading_before_the_named_field() -> None:
    document = _render_default_form(_HeadedForm())

    (heading,) = document.cssselect("[data-testid='form-heading']")
    next_input = heading.getnext().cssselect("input")[0]
    assert heading.tag == "h3"
    assert heading.text_content() == "Extras"
    assert next_input.get("name") == "nickname"


def test_the_default_form_renders_no_heading_without_field_headings() -> None:
    document = _render_default_form(_TwoFieldForm())

    assert document.cssselect("[data-testid='form-heading']") == []


class _MarkedForm(forms.Form):
    no_optional_marker = ("needed_later",)

    nickname = forms.CharField(label="Nickname", required=False)
    name = forms.CharField(label="Name")
    agreed = forms.BooleanField(label="Agreed", required=False)
    code = forms.CharField(label="Code", required=False, disabled=True)
    token = forms.CharField(label="Token", required=False, widget=forms.HiddenInput)
    needed_later = forms.CharField(label="Needed later", required=False)


def test_an_optional_field_is_marked_as_optional() -> None:
    assert marked_label(_MarkedForm()["nickname"]) == "Nickname (optional)"


@pytest.mark.parametrize("name", ["name", "agreed", "code", "token", "needed_later"])
def test_a_field_that_cannot_simply_stay_blank_keeps_its_bare_label(
    name: str,
) -> None:
    field = _MarkedForm()[name]

    assert marked_label(field) == field.label


def test_a_form_instance_can_name_the_fields_that_take_no_marker() -> None:
    form = _MarkedForm()
    form.no_optional_marker = ("nickname",)

    assert marked_label(form["nickname"]) == "Nickname"


def _label_texts(template_name: str, context: dict[str, object]) -> dict[str, str]:
    """The text of each `<label>` in the rendered template, by its `for`."""
    # `request` goes in the context, not to the renderer, so no context
    # processor runs and no query is made.
    html = render_to_string(
        template_name, {**context, "request": RequestFactory().get("/")}
    )
    return {
        label.get("for", ""): " ".join(label.text_content().split())
        for label in lxml.html.fromstring(html).iter("label")
    }


def test_a_form_field_marks_its_label_before_the_suffix() -> None:
    form = _MarkedForm()

    labels = _label_texts("panel_framework/partials/form.html", {"form": form})

    assert labels["id_nickname"] == f"Nickname (optional){form.label_suffix}"
    assert labels["id_name"] == f"Name{form.label_suffix}"
    assert labels["id_agreed"] == "Agreed"


def test_the_bulk_picker_marks_an_optional_field_in_its_label() -> None:
    labels = _label_texts(
        "panel_framework/partials/bulk_picker.html",
        {"form": _MarkedForm(), "action_url": "/run", "selection": None},
    )

    assert labels["id_nickname"] == "Nickname (optional)"
    assert labels["id_name"] == "Name"


@pytest.mark.parametrize(
    ("value", "allow_custom", "cleaned"),
    [("plum", False, "plum"), ("#A1B2C3", True, "#a1b2c3")],
)
def test_a_swatch_field_takes_a_key_or_an_allowed_hex(
    value: str, allow_custom: bool, cleaned: str
) -> None:
    field = SwatchField(SWATCHES, allow_custom=allow_custom)

    assert field.clean(value) == cleaned


@pytest.mark.parametrize(
    ("value", "allow_custom"),
    [("teal", True), ("#a1b2c", True), ("#a1b2c3", False)],
)
def test_a_swatch_field_refuses_any_other_value(value: str, allow_custom: bool) -> None:
    field = SwatchField(SWATCHES, allow_custom=allow_custom)

    with pytest.raises(forms.ValidationError) as refused:
        field.clean(value)

    assert refused.value.code == "invalid_choice"


def test_an_optional_swatch_field_cleans_nothing_picked_to_empty() -> None:
    assert SwatchField(SWATCHES, required=False).clean(None) == ""


def test_a_required_swatch_field_reports_nothing_picked() -> None:
    with pytest.raises(forms.ValidationError) as refused:
        SwatchField(SWATCHES).clean(None)

    assert [error.code for error in refused.value.error_list] == ["required"]


class _SwatchForm(forms.Form):
    colour = SwatchField(SWATCHES)


def test_swatches_set_on_one_form_leave_another_alone() -> None:
    narrowed, other = _SwatchForm(), _SwatchForm()

    cast(SwatchField, narrowed.fields["colour"]).swatches = SWATCHES[:1]

    assert [radio.data["value"] for radio in narrowed["colour"]] == ["ink"]
    assert [radio.data["value"] for radio in other["colour"]] == ["ink", "plum"]


@pytest.mark.parametrize("stored", ["teal", "#a1b2c3"])
def test_a_stored_colour_no_longer_offered_is_drawn_picked_and_saved_again(
    stored: str,
) -> None:
    """Nothing was drawn picked, so the next save of any field wiped the colour."""
    drawn = lxml.html.fromstring(str(_SwatchForm(initial={"colour": stored})["colour"]))

    picked = drawn.xpath("//input[@checked]/@value")
    assert picked == [stored]
    saved = _SwatchForm({"colour": picked[0]}, initial={"colour": stored})
    assert saved.is_valid()
    assert saved.cleaned_data["colour"] == stored


def test_a_colour_no_longer_offered_stays_on_show_when_another_is_picked() -> None:
    form = _SwatchForm({"colour": "ink"}, initial={"colour": "teal"})

    root = lxml.html.fromstring(str(form["colour"]))

    assert root.xpath("//input/@value") == ["ink", "plum", "teal"]
    assert root.xpath("//input[@checked]/@value") == ["ink"]


def test_a_colour_no_longer_offered_is_refused_where_it_is_not_stored() -> None:
    form = _SwatchForm({"colour": "teal"}, initial={"colour": "ink"})

    assert form.has_error("colour", "invalid_choice")
    assert lxml.html.fromstring(str(form["colour"])).xpath("//input/@value") == [
        "ink",
        "plum",
    ]


@pytest.mark.parametrize("required", [True, False])
def test_a_swatch_picker_follows_the_required_a_form_sets(required: bool) -> None:
    form = _SwatchForm()
    form.fields["colour"].required = required

    root = lxml.html.fromstring(str(form["colour"]))

    assert (root.get("data-required") is not None) is required
    assert root.xpath("//input[@required]") == []


class _StubTile:
    def get_tile(self, obj: StubModel) -> Tile:
        return Tile("/beta.png" if obj.kind == "b" else "", meta=obj.kind)


class _StubTileField(_StubTile, TileChoiceField):
    pass


class _StubTilesField(_StubTile, TileMultipleChoiceField):
    pass


_TILE_FIELDS = [_StubTileField, _StubTilesField]


def _tile_form(
    field_class: type[_StubTileField] | type[_StubTilesField], **kwargs: object
) -> forms.Form:
    class _TileForm(forms.Form):
        picture = field_class(StubModel.objects.order_by("pk"), **kwargs)

    return _TileForm()


def _drawn(form: forms.Form) -> lxml.html.HtmlElement:
    return lxml.html.fromstring(str(form["picture"]))


@pytest.mark.django_db
def test_a_tile_field_refuses_a_row_outside_its_queryset() -> None:
    outside = make_stub()

    with pytest.raises(forms.ValidationError) as refused:
        _StubTileField(StubModel.objects.none()).clean(str(outside.pk))

    assert refused.value.code == "invalid_choice"


@pytest.mark.django_db
def test_a_multiple_tile_field_refuses_one_row_outside_its_queryset() -> None:
    inside, outside = make_stub(), make_stub()
    field = _StubTilesField(StubModel.objects.filter(pk=inside.pk))

    with pytest.raises(forms.ValidationError) as refused:
        field.clean([str(inside.pk), str(outside.pk)])

    assert refused.value.code == "invalid_choice"


@pytest.mark.django_db
@pytest.mark.parametrize("field_class", _TILE_FIELDS)
@pytest.mark.parametrize("required", [True, False])
def test_a_tile_picker_follows_the_required_a_form_sets(
    field_class: type[_StubTileField] | type[_StubTilesField], required: bool
) -> None:
    make_stub()
    form = _tile_form(field_class)
    form.fields["picture"].required = required

    root = _drawn(form)

    assert (root.get("data-required") is not None) is required
    assert root.xpath("//input[@required]") == []


@pytest.mark.django_db
def test_a_tile_picker_with_nothing_picked_clears_a_field_with_a_default() -> None:
    class _BadgeForm(forms.ModelForm):
        class Meta:
            model = StubBanner
            fields = ["badge_position"]
            widgets = {"badge_position": TilePicker}

    form = _BadgeForm({}, instance=make_stub_banner(position="top_left"))

    assert form.is_valid()
    assert form.instance.badge_position == ""


def test_a_tile_picker_leaves_out_the_blank_choice_of_a_model_field() -> None:
    tiles = {value: Tile(f"/{value}.png") for value in GridPosition.values}

    class _PositionForm(forms.ModelForm):
        class Meta:
            model = StubBanner
            fields = ["position"]
            widgets = {"position": TilePicker(get_tile=tiles.__getitem__)}

    root = lxml.html.fromstring(str(_PositionForm()["position"]))

    assert [box.get("value") for box in root.xpath("//input")] == GridPosition.values


@pytest.mark.django_db
@pytest.mark.parametrize("field_class", _TILE_FIELDS)
def test_a_tile_picker_draws_its_rows_with_one_query(
    field_class: type[_StubTileField] | type[_StubTilesField],
    django_assert_max_num_queries: DjangoAssertNumQueries,
) -> None:
    plain, pictured = make_stub(), make_stub(kind="b")
    form = _tile_form(field_class)

    with django_assert_max_num_queries(1):
        root = _drawn(form)

    assert [box.get("value") for box in root.xpath("//input")] == [
        str(plain.pk),
        str(pictured.pk),
    ]
    assert [box.get("aria-label") for box in root.xpath("//input")] == [
        plain.name,
        pictured.name,
    ]
    # A tile with no picture draws no <img>.
    assert [image.get("src") for image in root.xpath("//img")] == ["/beta.png"]


@pytest.mark.django_db
@pytest.mark.parametrize("field_class", _TILE_FIELDS)
def test_a_tile_picker_with_no_rows_shows_its_message_escaped(
    field_class: type[_StubTileField] | type[_StubTilesField],
) -> None:
    form = _tile_form(field_class, empty_message="Add <one> first {{ here }}")

    root = _drawn(form)

    assert "Add <one> first {{ here }}" in root.text_content()
    assert root.xpath("//one | //button | //input") == []


@pytest.mark.django_db
def test_a_disabled_tile_field_draws_disabled_buttons() -> None:
    make_stub()

    root = _drawn(_tile_form(_StubTileField, disabled=True))

    assert len(root.xpath("//button")) == len(root.xpath("//button[@disabled]")) == 1


@pytest.mark.django_db
def test_a_tile_pickers_autofocus_goes_to_its_first_button() -> None:
    make_stub()
    make_stub()
    form = _tile_form(_StubTileField)
    form.fields["picture"].widget.attrs["autofocus"] = True

    root = _drawn(form)

    assert root.xpath("//*[@autofocus]") == root.xpath("//button")[:1]
