import lxml.html

from django import forms
from django.template.loader import render_to_string


class _HiddenFirstForm(forms.Form):
    token = forms.CharField(widget=forms.HiddenInput, initial="abc")
    name = forms.CharField()


def _render(template: str, form: forms.Form, **extra: object) -> lxml.html.HtmlElement:
    html = render_to_string(
        template,
        {"form": form, "action_url": "/x", "form_id": "f", **extra},
    )
    return lxml.html.fromstring(f"<div>{html}</div>")


def _wrappers(root: lxml.html.HtmlElement) -> list[lxml.html.HtmlElement]:
    return root.cssselect(".form-field")


def test_a_hidden_field_wrapper_takes_no_space_in_the_stacked_form() -> None:
    """The wrapper of a hidden field used to be drawn empty, and the stack's
    spacing pushed the first visible field down by a gap."""
    root = _render("panel_framework/partials/form.html", _HiddenFirstForm())

    hidden_wrapper, visible_wrapper = _wrappers(root)
    assert hidden_wrapper.get("hidden") is not None
    assert hidden_wrapper.cssselect("input[type=hidden][name=token]")
    assert visible_wrapper.get("hidden") is None


def test_a_hidden_field_with_an_error_is_still_shown() -> None:
    form = _HiddenFirstForm(data={"name": "x"})
    form.is_valid()
    root = _render("panel_framework/partials/form.html", form)

    hidden_wrapper = _wrappers(root)[0]
    assert hidden_wrapper.get("hidden") is None
    assert "This field is required" in hidden_wrapper.text_content()


def test_a_hidden_field_gets_no_show_what_changes_button() -> None:
    root = _render(
        "panel_framework/partials/form.html",
        _HiddenFirstForm(),
        refresh_fields=["token", "name"],
        refresh_name="refresh",
    )

    hidden_wrapper, visible_wrapper = _wrappers(root)
    assert "Show what changes" not in lxml.html.tostring(hidden_wrapper).decode()
    assert "Show what changes" in lxml.html.tostring(visible_wrapper).decode()
