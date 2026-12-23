import lxml.html

from django import forms
from django.template.loader import render_to_string


class _TextFieldsForm(forms.Form):
    name = forms.CharField()
    note = forms.CharField()


class _FileFieldForm(forms.Form):
    name = forms.CharField()
    attachment = forms.FileField(required=False)


class _FixedCohortForm(forms.Form):
    entries = forms.CharField()
    cohort = forms.CharField(widget=forms.HiddenInput(), initial="7")


def test_hidden_field_renders_input_without_label() -> None:
    """A hidden field used to leave a bare label behind in the modal form."""
    html = render_to_string(
        "panel_framework/modal/form.html",
        {
            "form": _FixedCohortForm(),
            "form_title": "Add",
            "action_url": "/x",
            "submit_buttons": [],
        },
    )

    assert '<input type="hidden" name="cohort" value="7"' in html
    assert 'for="id_cohort"' not in html
    assert 'for="id_entries"' in html


def _render(**extra: object) -> lxml.html.HtmlElement:
    context: dict[str, object] = {
        "form": _FixedCohortForm(),
        "form_title": "Add",
        "action_url": "/x",
        "submit_buttons": [],
    }
    context.update(extra)
    return lxml.html.fromstring(
        render_to_string("panel_framework/modal/form.html", context)
    )


def test_the_error_summary_keeps_its_focus_hooks_and_field_count() -> None:
    form = _FixedCohortForm(data={"cohort": "7"})
    form.is_valid()

    document = _render(form=form, field_error_count=1)

    (summary,) = document.cssselect("[data-error-summary]")
    assert summary.get("tabindex") == "-1"
    assert summary.get("role") == "alert"
    assert "1 field to fix." in summary.text_content()


def test_a_status_message_is_announced_as_a_status() -> None:
    document = _render(status_message="Added Ada.")

    (notice,) = document.cssselect("[data-status-message]")
    assert notice.get("role") == "status"
    assert "Added Ada." in notice.text_content()


def test_an_empty_message_renders_with_a_focused_close() -> None:
    document = _render(empty_message="Nothing to add.")

    assert "Nothing to add." in document.text_content()
    assert document.cssselect("form") == []
    (close,) = [
        el for el in document.iter("button") if el.text_content().strip() == "Close"
    ]
    assert close.get("autofocus") is not None


def test_a_form_with_a_file_field_posts_multipart() -> None:
    document = _render(form=_FileFieldForm())

    (form,) = document.cssselect("form")
    assert form.get("hx-encoding") == "multipart/form-data"
    assert form.get("enctype") == "multipart/form-data"


def test_a_form_without_a_file_field_declares_no_encoding() -> None:
    document = _render(form=_TextFieldsForm())

    (form,) = document.cssselect("form")
    assert form.get("hx-encoding") is None
    assert form.get("enctype") is None


class _ClashingForm(forms.Form):
    name = forms.CharField()

    def clean(self) -> None:
        raise forms.ValidationError("These clash.")


def _visible_form_callouts(
    document: lxml.html.HtmlElement,
) -> list[lxml.html.HtmlElement]:
    return document.cssselect("[data-panel-callout-form]:not([hidden])")


def test_errors_replace_the_status_message() -> None:
    form = _FixedCohortForm(data={"cohort": "7"})
    form.is_valid()

    document = _render(form=form, field_error_count=1, status_message="Added Ada.")

    (shown,) = _visible_form_callouts(document)
    assert shown.get("data-error-summary") is not None
    assert document.cssselect("[data-status-message]") == []


def test_a_status_message_alone_is_the_one_form_callout() -> None:
    document = _render(status_message="Added Ada.")

    (shown,) = _visible_form_callouts(document)
    assert shown.get("data-status-message") is not None


def test_the_request_error_holder_waits_hidden() -> None:
    (holder,) = _render().cssselect("[data-request-error]")

    assert holder.get("hidden") is not None
    assert holder.get("data-panel-callout-form") is not None


def test_non_field_errors_come_before_the_first_field() -> None:
    form = _ClashingForm(data={"name": "Ada"})
    form.is_valid()

    document = lxml.html.fromstring(
        render_to_string("panel_framework/partials/form.html", {"form": form})
    )

    (first, *_) = document.xpath(".//*[@data-panel-callout-form] | .//input")
    assert first.get("data-panel-callout-form") is not None
    assert first.text_content().strip() == "These clash."
