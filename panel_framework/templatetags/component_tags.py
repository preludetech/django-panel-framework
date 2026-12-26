"""Tags that draw framework components in a template cotton does not compile,
such as a form widget's."""

from django_cotton.compiler_regex import CottonCompiler

from django import template
from django.template import Context, Template
from django.utils.safestring import SafeString

register = template.Library()


@register.simple_tag
def panel_icon(name: str, css_class: str = "size-5") -> SafeString:
    """c-panel-icon for `name`, rendered: the framework's own or the host's
    override.

    The arguments go into template source, so pass literals only."""
    source = CottonCompiler().process(
        f'<c-panel-icon name="{name}" class="{css_class}" />'
    )
    return Template(source).render(Context())
