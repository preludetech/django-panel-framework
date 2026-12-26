"""Tests for the framework's widgets: what the file widget prints for the current
file and keeps apart from the file input, which choices a segmented control and a
position picker draw, what a cleared position picker stores, and which colour a
swatch picker shows and submits."""

from __future__ import annotations

import lxml.html
import pytest
from lxml.html import HtmlElement

from django import forms

from panel_framework.widgets import (
    CountedTextarea,
    CountedTextInput,
    GridPosition,
    PanelClearableFileInput,
    PositionPicker,
    SegmentedControl,
    SliderInput,
    Swatch,
    SwatchPicker,
)
from tests.stub_models import StubBanner
from tests.stub_panels import _stub_widgets_form_class


class _StoredFile:
    """A stored file whose `url` raises, as a private or URL-less storage does."""

    def __init__(self, name: str) -> None:
        self.name = name

    @property
    def url(self) -> str:
        raise ValueError("this storage has no URL")

    def __str__(self) -> str:
        return self.name


def _render(
    value: object,
    *,
    required: bool = False,
    attrs: dict[str, object] | None = None,
    data: dict[str, str] | None = None,
) -> tuple[str, HtmlElement]:
    widget = PanelClearableFileInput(attrs=attrs)
    widget.is_required = required
    if data is not None:
        widget.value_from_datadict(data, {}, "attachment")
    html = widget.render("attachment", value, attrs=attrs)
    return html, lxml.html.fromstring(f"<div>{html}</div>")


def _file_input(root: HtmlElement) -> HtmlElement:
    (file_input,) = root.xpath("//input[@type='file']")
    return file_input


def _checkboxes(root: HtmlElement) -> list[HtmlElement]:
    return list(root.xpath("//input[@type='checkbox']"))


def test_current_file_shows_its_basename_with_the_full_name_in_title() -> None:
    html, root = _render(_StoredFile("stub_files/2026/notes.txt"))

    (name_span,) = root.xpath("//span[@title]")
    assert name_span.text == "notes.txt"
    assert name_span.get("title") == "notes.txt"
    assert "stub_files" not in html


def test_current_file_is_not_a_link() -> None:
    _, root = _render(_StoredFile("stub_files/notes.txt"))

    assert root.xpath("//a") == []


def test_a_file_whose_url_raises_still_renders() -> None:
    _, root = _render(_StoredFile("stub_files/notes.txt"))

    assert len(root.xpath("//input[@type='file']")) == 1


def test_a_hostile_file_name_is_escaped() -> None:
    html, root = _render(_StoredFile('dir/<script>"x.png'))

    assert "<script>" not in html
    assert root.xpath("//script") == []
    assert root.xpath("//span[@title]")[0].text == '<script>"x.png'


def test_an_optional_field_offers_a_remove_checkbox_named_for_the_basename() -> None:
    _, root = _render(_StoredFile("stub_files/notes.txt"), required=False)

    (checkbox,) = _checkboxes(root)
    (label,) = root.xpath(f"//label[@for='{checkbox.get('id')}']")
    assert checkbox.get("name") == "attachment-clear"
    assert "notes.txt" in label.text_content().split()
    assert label.xpath(".//span[contains(@class, 'sr-only')]")[0].text == " notes.txt"


def test_a_required_field_offers_no_remove_checkbox() -> None:
    _, root = _render(_StoredFile("stub_files/notes.txt"), required=True)

    assert _checkboxes(root) == []
    assert root.xpath("//label") == []


@pytest.mark.parametrize("value", [None, "", _StoredFile("")])
def test_no_current_file_leaves_only_the_file_input(value: object) -> None:
    _, root = _render(value, required=False)

    assert _checkboxes(root) == []
    assert root.xpath("//p") == []
    assert _file_input(root).get("name") == "attachment"


def test_a_ticked_remove_renders_the_checkbox_ticked_not_the_file_input() -> None:
    _, root = _render(
        _StoredFile("stub_files/notes.txt"), data={"attachment-clear": "on"}
    )

    (checkbox,) = _checkboxes(root)
    assert checkbox.get("checked") is not None
    assert _file_input(root).get("checked") is None


def test_an_unticked_remove_renders_the_checkbox_unticked() -> None:
    _, root = _render(_StoredFile("stub_files/notes.txt"), data={})

    (checkbox,) = _checkboxes(root)
    assert checkbox.get("checked") is None


def test_the_file_input_keeps_the_field_attributes_and_the_checkbox_has_none() -> None:
    _, root = _render(
        _StoredFile("stub_files/notes.txt"),
        attrs={
            "id": "id_attachment",
            "aria-describedby": "id_attachment_error",
            "aria-invalid": "true",
        },
    )

    file_input = _file_input(root)
    (checkbox,) = _checkboxes(root)
    assert file_input.get("id") == "id_attachment"
    assert file_input.get("aria-describedby") == "id_attachment_error"
    assert file_input.get("aria-invalid") == "true"
    assert checkbox.get("id") == "id_attachment_clear"
    assert checkbox.get("aria-describedby") is None
    assert checkbox.get("aria-invalid") is None


def test_without_an_id_the_checkbox_keeps_django_s_id() -> None:
    _, root = _render(_StoredFile("stub_files/notes.txt"))

    (checkbox,) = _checkboxes(root)
    (label,) = root.xpath("//label")
    assert checkbox.get("id") == "attachment-clear_id"
    assert label.get("for") == "attachment-clear_id"


def test_two_forms_with_the_same_file_field_get_different_checkbox_ids() -> None:
    class _Form(forms.Form):
        attachment = forms.FileField(required=False, widget=PanelClearableFileInput)

    initial = {"attachment": _StoredFile("stub_files/notes.txt")}
    ids = []
    for prefix in ("inline", "dialog"):
        html = str(_Form(initial=initial, prefix=prefix)["attachment"])
        root = lxml.html.fromstring(f"<div>{html}</div>")
        (checkbox,) = _checkboxes(root)
        (label,) = root.xpath("//label")
        assert label.get("for") == checkbox.get("id")
        ids.append(checkbox.get("id"))

    assert ids == ["id_inline-attachment_clear", "id_dialog-attachment_clear"]


def _segments(choices: list[tuple[str, str]]) -> HtmlElement:
    class _Form(forms.Form):
        shadow = forms.ChoiceField(choices=choices, widget=SegmentedControl)

    return lxml.html.fromstring(f"<div>{_Form()['shadow']}</div>")


@pytest.mark.parametrize(
    ("empty_label", "drawn"),
    [("---------", ["soft"]), ("No shadow", ["", "soft"])],
)
def test_a_segmented_control_drops_only_djangos_own_empty_choice(
    empty_label: str, drawn: list[str]
) -> None:
    root = _segments([("", empty_label), ("soft", "Soft")])

    radios = root.xpath("//input[@type='radio']")
    assert [radio.get("value") for radio in radios] == drawn


def test_a_required_segmented_control_draws_no_required_input() -> None:
    """htmx would not post a live form holding an unpicked required radio."""
    root = _segments([("soft", "Soft"), ("strong", "Strong")])

    assert root.xpath("//input[@required]") == []


def _picker(*, required: bool) -> HtmlElement:
    class _Form(forms.Form):
        corner = forms.ChoiceField(
            choices=[("", "---------"), ("", "Nowhere"), *GridPosition.choices],
            required=required,
            widget=PositionPicker,
        )

    return lxml.html.fromstring(f"<div>{_Form()['corner']}</div>")


def test_a_position_picker_without_a_value_draws_the_places_with_none_checked() -> None:
    root = _picker(required=False)

    radios = root.xpath("//input[@type='radio']")
    assert [radio.get("value") for radio in radios] == GridPosition.values
    assert root.xpath("//input[@checked]") == []


@pytest.mark.parametrize("required", [True, False])
def test_only_a_required_position_picker_is_marked_required_on_its_wrapper(
    required: bool,
) -> None:
    """The mark keeps a press on the picked cell from clearing it. The radios
    are never required: htmx would not post an unpicked one."""
    root = _picker(required=required)

    assert bool(root.xpath("//*[@data-required]")) is required
    assert root.xpath("//input[@required]") == []


@pytest.mark.django_db
def test_a_cleared_position_picker_stores_empty_over_the_model_default() -> None:
    """A cleared picker posts no value, which Django would otherwise read as
    leave to keep the model's default."""
    form_class = forms.modelform_factory(
        StubBanner,
        fields=["badge_position"],
        widgets={"badge_position": PositionPicker},
    )
    form = form_class(data={}, instance=StubBanner(label="Banner"))

    banner = form.save()

    banner.refresh_from_db()
    assert banner.badge_position == ""


def _slider(unit: str, value: int | None) -> HtmlElement:
    class _Form(forms.Form):
        size = forms.IntegerField(
            min_value=24,
            max_value=96,
            step_size=4,
            initial=value,
            widget=SliderInput(unit=unit),
        )

    root = lxml.html.fromstring(f"<div>{_Form()['size']}</div>")
    return root.xpath("//input[@type='range']")[0]


@pytest.mark.parametrize(("unit", "value_text"), [("px", "56 px"), ("", "56")])
def test_a_slider_is_first_drawn_with_its_value_in_words(
    unit: str, value_text: str
) -> None:
    slider = _slider(unit, 56)

    assert slider.get("value") == "56"
    assert slider.get("aria-valuetext") == value_text
    assert (slider.get("min"), slider.get("max"), slider.get("step")) == (
        "24",
        "96",
        "4",
    )


def test_a_slider_without_a_value_claims_none() -> None:
    assert _slider("px", None).get("aria-valuetext") is None


class _CountedForm(forms.Form):
    title = forms.CharField(
        required=False, help_text="Shown large.", widget=CountedTextInput(limit=5)
    )
    body = forms.CharField(required=False, widget=CountedTextarea(limit=5))

    def __init__(self, *args: object, limit: int = 5, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        self.fields["title"].widget.limit = limit

    def clean_title(self) -> str:
        if self.cleaned_data["title"] == "taken":
            raise forms.ValidationError("Already used.")
        return self.cleaned_data["title"]


def _counted(form: forms.Form, name: str) -> HtmlElement:
    return lxml.html.fragment_fromstring(str(form[name]), create_parent="div")


def _count_line(root: HtmlElement) -> tuple[str, bool]:
    (line,) = root.cssselect("[data-count]")
    return line.text_content().strip(), "data-over" in line.attrib


@pytest.mark.parametrize(
    ("value", "text", "over"),
    [
        ("", "0 of 5 characters", False),
        ("abcde", "5 of 5 characters", False),
        ("abcdef", "1 character over the limit of 5", True),
        ("abcdefg", "2 characters over the limit of 5", True),
        ("ab\r\ncd", "5 of 5 characters", False),
        ("  \n abcde \u3000 ", "5 of 5 characters", False),
    ],
    ids=["empty", "at", "one-over", "two-over", "crlf", "outer-space"],
)
def test_counted_text_counts_what_is_saved(value: str, text: str, over: bool) -> None:
    form = _CountedForm(data={"body": value})

    assert _count_line(_counted(form, "body")) == (text, over)


def test_counted_text_hands_on_a_line_break_as_one_character() -> None:
    form = _CountedForm(data={"title": "", "body": "ab\r\ncd"})

    assert form.is_valid()
    assert form.cleaned_data["body"] == "ab\ncd"


@pytest.mark.parametrize(
    ("name", "tag", "help_and_error"),
    [
        ("title", "input", ["id_title_helptext", "id_title_error"]),
        ("body", "textarea", []),
    ],
)
def test_counted_text_describes_its_control_and_never_caps_it(
    name: str, tag: str, help_and_error: list[str]
) -> None:
    form = _CountedForm(data={"title": "taken"})
    form.is_valid()

    root = _counted(form, name)

    (control,) = root.cssselect(tag)
    described = control.get("aria-describedby", "").split()
    assert described == [*help_and_error, f"id_{name}_limit"]
    assert "5" in root.cssselect(f"#id_{name}_limit")[0].text_content()
    assert "maxlength" not in control.attrib
    assert root.cssselect('[role="status"]')[0].text_content() == ""


def test_counted_text_without_an_id_adds_no_description() -> None:
    root = _counted(_CountedForm(auto_id=False), "body")

    assert root.cssselect("[aria-describedby], [id]") == []


def test_counted_text_takes_a_limit_set_on_the_form_instance() -> None:
    narrowed = _CountedForm(data={"title": "abc"}, limit=2)

    assert _count_line(_counted(narrowed, "title")) == (
        "1 character over the limit of 2",
        True,
    )
    assert _count_line(_counted(_CountedForm(), "title"))[0] == "0 of 5 characters"


def test_text_over_its_limit_is_saved_unchanged() -> None:
    title, body = "t" * 61, "b" * 201
    form = _stub_widgets_form_class()(
        data={
            "label": "Banner",
            "title": title,
            "body": body,
            "position": "top_left",
            "text_colour": "ink",
            "alignment": "left",
            "text_size": "56",
        },
        instance=StubBanner(),
    )

    assert form.is_valid(), form.errors
    assert (form.instance.title, form.instance.body) == (title, body)


@pytest.mark.parametrize(
    ("key", "colour"),
    [
        ("", "#1f2937"),
        ("#ink", "#1f2937"),
        ("ink", "#1f293"),
        ("ink", "#1f2937;color:red"),
    ],
)
def test_a_swatch_refuses_a_bad_key_or_colour(key: str, colour: str) -> None:
    with pytest.raises(ValueError, match="A swatch"):
        Swatch(key, "Ink", colour)


SWATCHES = (Swatch("ink", "Ink", "#1f2937"),)


@pytest.mark.parametrize(
    ("picked", "submitted"), [("ink", "ink"), ("#custom", "#a1b2c3")]
)
def test_a_swatch_picker_reads_the_colour_input_only_when_custom_is_picked(
    picked: str, submitted: str
) -> None:
    widget = SwatchPicker(SWATCHES, allow_custom=True)
    data = {"colour": picked, "colour__custom": "#a1b2c3"}

    assert widget.value_from_datadict(data, {}, "colour") == submitted


@pytest.mark.parametrize(
    ("value", "allow_custom", "checked", "colour_inputs"),
    [
        ("#a1b2c3", True, ["#custom"], ["#a1b2c3"]),
        ('#"><b>', True, ["#custom"], ["#000000"]),
        ("teal", True, [], ["#000000"]),
        ("#a1b2c3", False, [], []),
    ],
)
def test_a_swatch_picker_shows_a_stored_hex_as_custom(
    value: str, allow_custom: bool, checked: list[str], colour_inputs: list[str]
) -> None:
    widget = SwatchPicker(SWATCHES, allow_custom=allow_custom)

    root = lxml.html.fromstring(widget.render("colour", value, {"id": "id_colour"}))

    assert [radio.get("value") for radio in root.xpath("//input[@checked]")] == checked
    assert [
        field.get("value") for field in root.xpath("//input[@type='color']")
    ] == colour_inputs
