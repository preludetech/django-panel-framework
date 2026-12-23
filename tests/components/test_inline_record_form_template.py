import lxml.html

from django import forms
from django.template.loader import render_to_string


class _TextFieldsForm(forms.Form):
    name = forms.CharField()
    note = forms.CharField()


class _FileFieldForm(forms.Form):
    name = forms.CharField()
    attachment = forms.FileField()


class _HelpTextForm(forms.Form):
    name = forms.CharField(help_text="As it appears on your certificate.")
    note = forms.CharField(required=False)


class _RefusingForm(forms.Form):
    name = forms.CharField()

    def clean(self) -> dict[str, object]:
        raise forms.ValidationError("That name is taken.")


def _render(form: forms.Form, live: bool = False) -> str:
    return render_to_string(
        "panel_framework/partials/inline_record_form.html",
        {"form": form, "action_url": "/x", "form_id": "stub-form", "live": live},
    )


def test_a_form_without_a_file_field_carries_no_encoding_attributes() -> None:
    root = lxml.html.fromstring(_render(_TextFieldsForm()))

    assert root.get("hx-encoding") is None
    assert root.get("enctype") is None


def test_a_form_with_a_file_field_posts_multipart() -> None:
    root = lxml.html.fromstring(_render(_FileFieldForm()))

    assert root.get("hx-encoding") == "multipart/form-data"
    assert root.get("enctype") == "multipart/form-data"


def test_the_request_error_holder_is_empty_and_inside_the_form() -> None:
    root = lxml.html.fromstring(_render(_TextFieldsForm()))

    (holder,) = root.cssselect("[data-request-error]")
    assert holder.get("tabindex") == "-1"
    assert holder.get("hidden") is not None
    assert holder.text_content().strip() == ""
    assert holder.get("role") == "alert"
    assert holder.cssselect("[data-request-error-text]")


def test_the_request_error_holder_comes_before_the_summary_and_the_fields() -> None:
    root = lxml.html.fromstring(_render(_RefusingForm({"name": "x"})))

    (holder,) = root.cssselect("[data-request-error]")
    (summary,) = root.cssselect("[data-error-summary]")
    (fields,) = root.cssselect("[data-form-fields]")
    assert root.index(holder) < root.index(summary) < root.index(fields)


def test_the_error_summary_is_a_form_callout() -> None:
    root = lxml.html.fromstring(_render(_RefusingForm({"name": "x"})))

    (summary,) = root.cssselect("[data-error-summary]")
    assert summary.get("data-panel-callout-form") is not None
    assert summary.get("tabindex") == "-1"
    assert summary.text_content().strip() == "That name is taken."


def test_a_live_form_has_no_request_error_holder() -> None:
    root = lxml.html.fromstring(_render(_TextFieldsForm(), live=True))

    assert root.cssselect("[data-request-error]") == []


def test_the_form_holds_no_submit_button() -> None:
    root = lxml.html.fromstring(_render(_TextFieldsForm()))

    assert root.cssselect("button") == []


def test_the_fields_stack_in_one_column_with_a_capped_width() -> None:
    root = lxml.html.fromstring(_render(_TextFieldsForm()))

    (fields,) = root.cssselect("[data-form-fields]")
    classes = fields.get("class").split()
    assert "flex-col" in classes
    assert "max-w-md" in classes
    assert "flex-wrap" not in classes
    assert [
        [control.get("name") for control in field.cssselect("input")]
        for field in fields.cssselect(".form-field")
    ] == [["name"], ["note"]]


def test_help_text_renders_under_its_field_with_the_id_the_input_names() -> None:
    root = lxml.html.fromstring(_render(_HelpTextForm()))

    name_field, note_field = root.cssselect("[data-form-fields] .form-field")
    (help_text,) = name_field.cssselect("#id_name_helptext")
    assert help_text.text_content() == "As it appears on your certificate."
    (control,) = name_field.cssselect("input")
    assert "id_name_helptext" in control.get("aria-describedby").split()
    assert name_field.index(help_text) > name_field.index(control)
    assert note_field.cssselect("p") == []


def test_each_fields_error_renders_inside_its_own_field() -> None:
    root = lxml.html.fromstring(_render(_HelpTextForm({"name": "", "note": "x"})))

    name_field, note_field = root.cssselect("[data-form-fields] .form-field")
    (error,) = root.cssselect("[role='alert']:not([data-request-error])")
    assert error.getparent() is name_field
    assert error.get("id") == "id_name_error"
    assert error.text_content().strip() == "This field is required."
    # The error is the field's last line, under its help text.
    assert name_field.index(error) == len(name_field) - 1
    assert note_field.cssselect("[role='alert']") == []


def _render_submit(**extra: str) -> lxml.html.HtmlElement:
    html = render_to_string(
        "panel_framework/partials/inline_record_form_submit.html",
        {"form_id": "stub-form", **extra},
    )
    return lxml.html.fromstring(html)


def test_the_footer_submit_names_its_form_and_carries_the_id_the_form_points_at() -> (
    None
):
    button = _render_submit()

    assert button.tag == "button"
    assert button.get("type") == "submit"
    assert button.get("form") == "stub-form"
    assert button.get("id") == "stub-form-submit"
    assert "Save" in button.text_content()
    assert button.cssselect("[data-loading-label='Saving…']")


def test_the_footer_submit_takes_its_own_label() -> None:
    button = _render_submit(label="Save picture")

    assert "Save picture" in button.text_content()


def test_a_form_that_is_not_live_disables_its_submit_while_it_saves() -> None:
    root = lxml.html.fromstring(_render(_TextFieldsForm()))

    assert root.get("hx-disabled-elt") == "#stub-form-submit"
    assert root.get("hx-indicator") == "#stub-form-submit"


def test_a_form_that_is_not_live_refocuses_after_its_request() -> None:
    root = lxml.html.fromstring(_render(_TextFieldsForm()))

    assert root.get("x-data") == "refocusAfterRequest"


def test_a_form_that_is_not_live_carries_no_live_save_wiring() -> None:
    root = lxml.html.fromstring(_render(_TextFieldsForm()))

    assert root.get("hx-trigger") is None
    assert root.get("hx-sync") is None
    assert root.get("data-live-form") is None
    assert root.cssselect("input[name='live']") == []


def test_a_live_form_posts_on_its_save_event() -> None:
    root = lxml.html.fromstring(_render(_TextFieldsForm(), live=True))

    assert root.get("data-live-form") is not None
    assert root.get("hx-trigger") == "liveSave"
    assert root.get("hx-post") == "/x"
    assert root.get("hx-target") == "#stub-form"
    assert root.get("hx-swap") == "outerHTML"


def test_a_live_form_queues_its_saves() -> None:
    root = lxml.html.fromstring(_render(_TextFieldsForm(), live=True))

    assert root.get("hx-sync") == "this:queue last"


def test_a_live_form_times_out_after_ten_seconds() -> None:
    root = lxml.html.fromstring(_render(_TextFieldsForm(), live=True))

    assert root.get("hx-request") == '{"timeout": 10000}'


def test_a_live_form_disables_nothing() -> None:
    root = lxml.html.fromstring(_render(_TextFieldsForm(), live=True))

    assert root.get("hx-disabled-elt") is None
    assert root.get("hx-indicator") is None


def test_a_live_form_refocuses_nothing() -> None:
    root = lxml.html.fromstring(_render(_TextFieldsForm(), live=True))

    assert root.get("x-data") is None
    assert root.get("data-refocus-id") is None
    assert root.get("x-on:htmx:after-request") is None


def test_a_live_form_tells_the_action_it_is_live() -> None:
    root = lxml.html.fromstring(_render(_TextFieldsForm(), live=True))

    (marker,) = root.cssselect("input[name='live']")
    assert marker.get("type") == "hidden"
    assert marker.get("value") == "1"


def test_a_live_multipart_form_keeps_its_encoding() -> None:
    root = lxml.html.fromstring(_render(_FileFieldForm(), live=True))

    assert root.get("hx-encoding") == "multipart/form-data"
    assert root.get("enctype") == "multipart/form-data"
