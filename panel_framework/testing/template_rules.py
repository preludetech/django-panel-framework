"""Template rules that hold for any tree of panel templates.

Each function walks the files it is given and returns the offending lines. The
framework's own invariants call them on the framework's templates, and a host
project calls them on its own, so no function names a host path or a host
spelling: a tag, class or directory that differs between the two is an argument.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from pathlib import Path

import lxml.html

__all__ = [
    "anchors_without_classes",
    "block_callouts_in_rows_or_fields",
    "buttons_setting_their_own_size",
    "callouts_styled_by_the_caller",
    "dialog_footer_problems",
    "dialog_forms_that_cannot_post_plainly",
    "dialog_parts_source",
    "dialogs_declaring_the_wide_size",
    "dialogs_disabling_more_than_their_submit_buttons",
    "dialogs_matching",
    "dialogs_missing_a_part",
    "dialogs_padding_their_own_body",
    "dialogs_using_a_button_group",
    "dialogs_with_a_footer_inside_the_body",
    "expand_chevrons_that_do_not_turn",
    "files_using_safe",
    "forbidden_in_dialogs",
    "hand_drawn_alerts",
    "hand_styled_control_links",
    "hand_written_tables",
    "hand_written_touch_heights",
    "inline_forms_outside_a_form_panel",
    "loading_texts_ending_in_three_dots",
    "python_files_setting_the_modal_trigger_by_hand",
    "request_error_holders",
    "requesting_elements_inside_a_find_form",
    "stacked_callouts",
]

CONTROL_TAG = re.compile(r"<(a|button)\b([^>]*)>", re.DOTALL)
CLASS_ATTR = re.compile(r'class="([^"]*)"', re.DOTALL)
MODAL_BODY_BLOCK = re.compile(r"<c-modal-body\b.*?</c-modal-body>", re.DOTALL)
HAND_PADDED_BODY = re.compile(r'<div class="[^"]*\bpx-6\b[^"]*"')
EXTENDS_FRAMEWORK_DIALOG = re.compile(
    r'\{% extends "(panel_framework/modal/[a-z_]+\.html)" %\}'
)
FOOTER_PARTIAL_INCLUDE = re.compile(
    r'\{% include "([\w/]+/partials/[a-z_]*footer\.html)" %\}'
)
STEP_BRANCH = re.compile(r"\bstep == ")
DROPDOWN_CHEVRON = re.compile(r'<c-(?:panel-)?icon name="dropdown"[^>]*>')
LOADING_TEXT = re.compile(r'loading_text="[^"]*"')
DISABLED_ELT = re.compile(r'hx-disabled-elt="[^"]*"')
OWN_SUBMIT_ONLY = "hx-disabled-elt=\"find button[type='submit']\""
TRIGGER_TEMPLATE_BY_HAND = re.compile(
    r'trigger_template_name\s*=\s*"panel_framework/partials/modal_trigger.html"'
)


def _html_files(root: Path) -> list[Path]:
    return sorted(root.rglob("*.html"))


def _relative(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def files_using_safe(root: Path) -> list[str]:
    """Each template under `root` that uses the `|safe` filter."""
    return [
        _relative(path, root)
        for path in _html_files(root)
        if "|safe" in path.read_text()
    ]


def hand_styled_control_links(root: Path, prose_exempt: Collection[str]) -> list[str]:
    """Each `<a>` or `<button>` under `root` styled by hand: the prose underline,
    a hand-typed `text-primary`, or an anchor that names no link style."""
    offenders: list[str] = []
    for path in _html_files(root):
        relative = _relative(path, root)
        if relative in prose_exempt:
            continue
        for match in CONTROL_TAG.finditer(path.read_text()):
            tag = match.group(0)
            classes = CLASS_ATTR.search(tag)
            tokens = set(classes.group(1).split()) if classes else set()
            if "underline" in tokens or "text-primary" in tokens:
                offenders.append(f"{relative}: {tag[:80]}")
            elif tag.startswith("<a") and "{{ attrs }}" not in tag:
                styled = "no-underline" in tokens or any(
                    token.startswith(("btn", "panel-btn")) for token in tokens
                )
                if not styled:
                    offenders.append(f"{relative}: {tag[:80]}")
    return offenders


def hand_written_tables(root: Path, table_components: Collection[str]) -> list[str]:
    """Each template under `root`, other than the table components themselves
    (named by file), that writes a `<table>` outside a comment."""
    offenders: list[str] = []
    for path in _html_files(root):
        if path.name in table_components:
            continue
        source = re.sub(
            r"{% comment %}.*?{% endcomment %}", "", path.read_text(), flags=re.S
        )
        if re.search(r"<table\b", source):
            offenders.append(_relative(path, root))
    return offenders


def anchors_without_classes(root: Path, prose_exempt: Collection[str]) -> list[str]:
    """Each `<a>` with visible text that carries no `class` and no `{{ attrs }}`,
    so it falls back to the prose style."""
    offenders: list[str] = []
    for path in _html_files(root):
        relative = _relative(path, root)
        if relative in prose_exempt:
            continue
        for match in re.finditer(r"<a\b([^>]*)>(.*?)</a>", path.read_text(), re.DOTALL):
            attributes, content = match.group(1), match.group(2)
            if "class=" in attributes or "{{ attrs }}" in attributes:
                continue
            if re.search(r"<c-(?:panel-)?icon\b", content) and not re.sub(
                r"<[^>]+>|\s", "", content
            ):
                continue
            offenders.append(f"{relative}: {match.group(0)[:80]}")
    return offenders


def hand_written_touch_heights(
    root: Path, button_tag: str, button_class: str, dropdown_tag: str
) -> list[str]:
    """Each button under `root` that carries `min-h-11` itself.

    `button_tag` and `dropdown_tag` are cotton tag names without the `c-`
    prefix, and `button_class` is the button's CSS class. A dropdown menu's own
    items keep `min-h-11`, so only a dropdown trigger variant is checked.
    """
    tag = re.escape(button_tag)
    css_class = re.escape(button_class)
    offenders: list[str] = []
    for path in _html_files(root):
        source = path.read_text()
        for found in re.findall(rf"<c-{tag}\b[^>]*>", source):
            if "min-h-11" in found and "dropdown=" not in found:
                offenders.append(f"{path.name}: {found[:80]}")
        for classes in re.findall(rf'class="({css_class} [^"]*)"', source):
            if "min-h-11" in classes:
                offenders.append(f"{path.name}: {classes}")
        for trigger in re.findall(rf'trigger_class="{css_class}[^"]*"', source):
            if "min-h-11" in trigger:
                offenders.append(f"{path.name}: {trigger}")
        for menu in re.findall(rf"<c-{re.escape(dropdown_tag)}\b[^>]*>", source):
            if "trigger_variant=" in menu and "min-h-11" in menu:
                offenders.append(f"{path.name}: {menu[:80]}")
    return offenders


def buttons_setting_their_own_size(
    root: Path, button_tags: Collection[str], exempt: Collection[str] = ()
) -> list[str]:
    """Each button under `root` that passes `size` itself.

    A button's size follows from where it sits, so a template takes the
    wrapper for the place (`panel-button-table-cell`, `panel-button-footer`,
    `panel-button-header`, `panel-button-dialog`) and never sets it.
    `button_tags` are the cotton tag names, without the `c-` prefix, that
    accept a size. `exempt` names the files that define those wrappers.
    """
    tags = "|".join(re.escape(tag) for tag in button_tags)
    offenders: list[str] = []
    for path in _html_files(root):
        if path.name in exempt:
            continue
        for found in re.findall(rf"<c-(?:{tags})(?=[\s/>])[^>]*>", path.read_text()):
            if re.search(r'\bsize="', found):
                offenders.append(f"{_relative(path, root)}: {found[:80]}")
    return offenders


INLINE_FORM_INCLUDE = "panel_framework/partials/inline_record_form.html"


def inline_forms_outside_a_form_panel(
    root: Path, exempt: Collection[str] = ()
) -> list[str]:
    """Each template under `root` that includes the inline form partial itself.

    A form in a panel is a `FormPanel`, whose template lays the form out; a
    panel adds content around it through `panel_form_before` and
    `panel_form_after`.
    """
    return [
        _relative(path, root)
        for path in _html_files(root)
        if path.name not in exempt and INLINE_FORM_INCLUDE in path.read_text()
    ]


def expand_chevrons_that_do_not_turn(root: Path) -> list[str]:
    """Each dropdown chevron under `root` with no `rotate-180` variant on itself
    or on the tag that wraps it."""
    offenders: list[str] = []
    for path in _html_files(root):
        text = path.read_text()
        for match in DROPDOWN_CHEVRON.finditer(text):
            wrapper = text[max(0, match.start() - 200) : match.start()]
            last_tag = wrapper[wrapper.rfind("<") :]
            if "rotate-180" not in match.group(0) and "rotate-180" not in last_tag:
                offenders.append(f"{_relative(path, root)}: {match.group(0)}")
    return offenders


def dialog_parts_source(path: Path, framework_templates: Path) -> str:
    """The template's text, with the parts of the framework dialog it extends
    (message.html, confirm.html) and the footer partials it includes counted
    for it."""
    text = path.read_text()
    templates_root = next(
        (parent for parent in path.parents if parent.name == "templates"), None
    )
    if templates_root is not None:
        for partial in FOOTER_PARTIAL_INCLUDE.findall(text):
            text += (templates_root / partial).read_text()
    parent = EXTENDS_FRAMEWORK_DIALOG.search(text)
    if parent:
        text += dialog_parts_source(
            framework_templates / parent.group(1), framework_templates
        )
    return text


def dialogs_using_a_button_group(paths: Iterable[Path], group_tag: str) -> list[str]:
    """Each dialog that holds a button group, where its buttons belong in the
    modal footer. `group_tag` is the cotton tag name without the `c-` prefix."""
    pattern = re.compile(rf"<c-{re.escape(group_tag)}")
    return [path.name for path in paths if pattern.search(path.read_text())]


def dialogs_missing_a_part(
    paths: Iterable[Path], framework_templates: Path, exempt: Collection[str]
) -> list[str]:
    """Each dialog template missing its modal header, body or footer."""
    offenders: list[str] = []
    for path in paths:
        if path.name in exempt:
            continue
        text = dialog_parts_source(path, framework_templates)
        if "<c-modal-header" not in text and "{% include" in text:
            continue
        offenders.extend(
            f"{path.name}: no {part}>"
            for part in ("<c-modal-header", "<c-modal-body", "<c-modal-footer")
            if part not in text
        )
    return offenders


def dialogs_with_a_footer_inside_the_body(
    paths: Iterable[Path], framework_templates: Path
) -> list[str]:
    """Each dialog that puts `<c-modal-footer>` inside `<c-modal-body>`."""
    return [
        path.name
        for path in paths
        if any(
            "<c-modal-footer" in block
            for block in MODAL_BODY_BLOCK.findall(
                dialog_parts_source(path, framework_templates)
            )
        )
    ]


def dialogs_padding_their_own_body(
    paths: Iterable[Path], exempt: Collection[str]
) -> list[str]:
    """Each dialog that hand-pads a div where `<c-modal-body>` owns the padding."""
    return [
        path.name
        for path in paths
        if path.name not in exempt and HAND_PADDED_BODY.search(path.read_text())
    ]


def dialog_footer_problems(path: Path) -> list[str]:
    """A dialog holds one footer per step it renders, or none when it extends a
    template that supplies it, and the footer is never inside the body."""
    text = path.read_text()
    steps = max(1, len(STEP_BRANCH.findall(text)))
    footers = [m.start() for m in re.finditer(r"<c-modal-footer\b", text)]
    spans = list(MODAL_BODY_BLOCK.finditer(text))
    problems = [
        f"{path.name}: footer inside the body"
        for start in footers
        for span in spans
        if span.start() < start < span.end()
    ]
    if len(footers) > steps:
        problems.append(f"{path.name}: {len(footers)} footers for {steps} steps")
    if "{% extends" in text and footers:
        problems.append(f"{path.name}: a footer in a template that extends")
    return problems


def forbidden_in_dialogs(button_tag: str) -> dict[str, re.Pattern[str]]:
    """What a dialog must not write by hand because a component owns it, by
    description. The tag is a cotton tag name without the `c-` prefix."""
    return {
        "a hand-written Cancel button": re.compile(
            rf">\s*Cancel\s*</(?:c-{re.escape(button_tag)}|button)>"
        ),
        "text-sm": re.compile(r"(?<![\w-])text-sm\b"),
        "px-6 py-4": re.compile(r"px-6 py-4"),
        "a bg-error/10 box": re.compile(r"bg-error/10"),
    }


def dialogs_matching(paths: Iterable[Path], pattern: re.Pattern[str]) -> list[str]:
    """Each dialog whose source matches `pattern`."""
    return [path.name for path in paths if pattern.search(path.read_text())]


def loading_texts_ending_in_three_dots(paths: Iterable[Path]) -> list[str]:
    """Each `loading_text` written with three dots, not the ellipsis character."""
    return [
        f"{path.name}: {match}"
        for path in paths
        for match in LOADING_TEXT.findall(path.read_text())
        if "..." in match
    ]


def dialogs_disabling_more_than_their_submit_buttons(
    paths: Iterable[Path], exempt: Collection[str]
) -> list[str]:
    """Each `hx-disabled-elt` other than the one that finds the form's own
    submit buttons."""
    return [
        f"{path.name}: {match}"
        for path in paths
        if path.name not in exempt
        for match in DISABLED_ELT.findall(path.read_text())
        if match != OWN_SUBMIT_ONLY
    ]


def requesting_elements_inside_a_find_form(paths: Iterable[Path]) -> list[str]:
    """Each element inside a form that disables with a `find` selector and issues
    its own request, which inherits the selector and resolves it inside itself."""
    offenders: list[str] = []
    for path in paths:
        for form in lxml.html.fragment_fromstring(
            path.read_text(), create_parent="div"
        ).iter("form"):
            if not (form.get("hx-disabled-elt") or "").startswith("find "):
                continue
            offenders.extend(
                f"{path.name}: <{child.tag} id={child.get('id')}>"
                for child in form.iterdescendants()
                if child.get("hx-get") or child.get("hx-post")
            )
    return offenders


def dialog_forms_that_cannot_post_plainly(paths: Iterable[Path]) -> list[str]:
    """Dialog forms a browser cannot submit without JavaScript: each one that
    posts through htmx must also carry a method, an action and a CSRF token."""
    offenders: list[str] = []
    for path in paths:
        markup = _markup(path)
        for opening in HTMX_FORM_OPENING.finditer(markup):
            tag = opening.group(0)
            end = markup.find("</form>", opening.end())
            body = markup[opening.end() : end if end != -1 else len(markup)]
            missing = [
                name
                for name, present in (
                    ('method="post"', FORM_METHOD_POST.search(tag)),
                    ("an action", FORM_ACTION.search(tag)),
                    ("{% csrf_token %}", CSRF_TOKEN.search(body)),
                )
                if not present
            ]
            if missing:
                offenders.append(f"{path.name}: form lacks {', '.join(missing)}")
    return offenders


def dialogs_declaring_the_wide_size(
    paths: Iterable[Path], modal_host: Path
) -> set[str]:
    """The names of the dialogs, other than the host itself, that declare
    `data-modal-size="wide"` or `"full"`."""
    return {
        path.name
        for path in paths
        if re.search(r'data-modal-size="(?:wide|full)"', path.read_text())
        and path != modal_host
    }


def python_files_setting_the_modal_trigger_by_hand(paths: Iterable[Path]) -> list[str]:
    """Each Python file that names the modal trigger template itself, where the
    framework's modal action classes own it."""
    return [
        path.name for path in paths if TRIGGER_TEMPLATE_BY_HAND.search(path.read_text())
    ]


TEMPLATE_COMMENT = re.compile(
    r"{%\s*comment\s*%}.*?{%\s*endcomment\s*%}|{#.*?#}", re.DOTALL
)
ICON_TAG = re.compile(r"<c-(?:panel-)?icon\b[^>]*>")
HAND_DRAWN_ALERT = re.compile(r'role="alert"|\btext-error\b|\bbg-error/|\bbg-warning/')
REQUEST_ERROR_HOLDER = re.compile(r"data-request-error(?![\w-])")
# Attribute values are matched whole, so a `>` inside one does not end the tag.
CALLOUT_OPENING = re.compile(
    r"""<c-panel-callout(?:-(?:form|page|text))?(?![\w-])(?:"[^"]*"|'[^']*'|[^"'>])*>"""
)


HTMX_FORM_OPENING = re.compile(r"<form\b(?=[^>]*\shx-post=)[^>]*>", re.DOTALL)
FORM_METHOD_POST = re.compile(r'\smethod="post"', re.IGNORECASE)
FORM_ACTION = re.compile(r'\saction="[^"]+"')
CSRF_TOKEN = re.compile(r"{%\s*csrf_token\s*%}")


def _markup(path: Path) -> str:
    """A template's text with its comments removed."""
    return TEMPLATE_COMMENT.sub("", path.read_text())


def _without_callout_roles(markup: str) -> str:
    """`markup` with the alert role taken off callout tags, where it is a
    documented attribute and not a hand-drawn alert."""
    return CALLOUT_OPENING.sub(
        lambda tag: tag.group(0).replace('role="alert"', ""), markup
    )


def hand_drawn_alerts(root: Path, allowed: frozenset[str]) -> list[str]:
    """Templates under `root` that draw an error or warning themselves.

    An alert role, error-coloured text or an error or warning tint belongs to
    the callout and the field-error partial. An icon may take the error
    colour, so icon tags are left out. A role passed to a callout tag is
    allowed. `allowed` names, relative to `root`, the components that own one
    of these.
    """
    return [
        _relative(path, root)
        for path in _html_files(root)
        if _relative(path, root) not in allowed
        and HAND_DRAWN_ALERT.search(
            _without_callout_roles(ICON_TAG.sub("", _markup(path)))
        )
    ]


def request_error_holders(root: Path, allowed: frozenset[str]) -> list[str]:
    """Templates under `root` that write a request-error holder themselves."""
    return [
        _relative(path, root)
        for path in _html_files(root)
        if _relative(path, root) not in allowed
        and REQUEST_ERROR_HOLDER.search(_markup(path))
    ]


# One token at a time: an `{% if %}` family tag, or an opening or closing tag
# of an element. A tag's attributes are matched value by value, so a `>` inside
# a quoted value or a template tag does not end it.
MARKUP_TOKEN = re.compile(
    r"""\{%-?\s*(?P<branch>if|elif|else|endif)\b.*?%\}
    |<(?P<closing>/?)(?P<name>[A-Za-z][\w:.-]*)
    (?P<attributes>(?:"[^"]*"|'[^']*'|\{%.*?%\}|\{\{.*?\}\}|[^>"'{]|\{(?![%{]))*?)
    (?P<self_closing>/?)>""",
    re.DOTALL | re.VERBOSE,
)
VALUE_OR_TEMPLATE_TAG = re.compile(
    r"""\{%.*?%\}|\{\{.*?\}\}|"[^"]*"|'[^']*'""", re.DOTALL
)
VOID_ELEMENTS = frozenset(
    {"area", "base", "br", "col", "embed", "hr", "img", "input"}
    | {"link", "meta", "source", "track", "wbr"}
)
#: Each draws one row, or one field of a form.
ROW_OR_FIELD_ELEMENTS = frozenset(
    {
        "td",
        "th",
        "tr",
        "c-panel-list-row",
        "c-panel-definition-row",
        "c-panel-table-card",
        "c-panel-form-field",
    }
)
HIDDEN_ATTR = re.compile(r"(?<![\w:.-])hidden(?![\w:.-])")
CALLER_STYLE_ATTR = re.compile(r"(?<![\w:.-])(?::?class|style)(?![\w:.-])")


@dataclass(frozen=True)
class _CalloutTag:
    text: str  # the opening tag
    attributes: str  # with quoted values and template tags removed
    ancestors: tuple[tuple[int, str], ...]  # (element number, name), outermost first
    branches: tuple[tuple[int, int], ...]  # (if number, branch number)


def _callout_tags(markup: str, names: Collection[str]) -> list[_CalloutTag]:
    """Each opening tag in `markup` of the cotton components `names`, with the
    elements and `{% if %}` branches it sits in.

    Not an HTML parser: lxml ignores the self-closing form of a cotton tag and
    drops a `<td>` outside a table.
    """
    wanted = {f"c-{name}" for name in names}
    found: list[_CalloutTag] = []
    elements: list[tuple[int, str]] = []
    # (if number, branch number, elements open at the `if`) per open `if`.
    ifs: list[tuple[int, int, tuple[tuple[int, str], ...]]] = []
    element_count = if_count = 0
    for token in MARKUP_TOKEN.finditer(markup):
        branch, name = token["branch"], token["name"]
        if branch == "if":
            if_count += 1
            ifs.append((if_count, 0, tuple(elements)))
        elif branch == "endif":
            del ifs[-1:]
        elif branch:
            if ifs:
                number, current, at_if = ifs[-1]
                ifs[-1] = (number, current + 1, at_if)
                # Branches that each open an element open it once between them.
                elements = list(at_if)
        elif token["closing"]:
            for depth in reversed(range(len(elements))):
                if elements[depth][1] == name:
                    del elements[depth:]
                    break
        else:
            element_count += 1
            if name in wanted:
                found.append(
                    _CalloutTag(
                        text=token[0],
                        attributes=VALUE_OR_TEMPLATE_TAG.sub("", token["attributes"]),
                        ancestors=tuple(elements),
                        branches=tuple((number, current) for number, current, _ in ifs),
                    )
                )
            if not token["self_closing"] and name not in VOID_ELEMENTS:
                elements.append((element_count, name))
    return found


def _offender(path: Path, root: Path, tag: _CalloutTag) -> str:
    return f"{_relative(path, root)}: {tag.text[:80]}"


def block_callouts_in_rows_or_fields(
    root: Path,
    callout_tags: Collection[str],
    row_or_field_templates: Collection[str] = (),
    exempt: Collection[str] = (),
) -> list[str]:
    """Each block callout under `root` inside a table cell or row, a list,
    definition or table-card row, or a form field.

    `callout_tags` are the block callouts' cotton tag names, without the `c-`
    prefix. A cell or a field notice template is named in Python, so nothing in
    the file says where it renders: `row_or_field_templates` are globs under
    `root` for those, and every block callout in a matching file is reported.
    `exempt` names files to leave out.
    """
    in_a_row = {
        path for pattern in row_or_field_templates for path in root.glob(pattern)
    }
    return [
        _offender(path, root, tag)
        for path in _html_files(root)
        if path.name not in exempt
        for tag in _callout_tags(_markup(path), callout_tags)
        if path in in_a_row
        or any(name in ROW_OR_FIELD_ELEMENTS for _, name in tag.ancestors)
    ]


def _can_show_together(first: _CalloutTag, second: _CalloutTag) -> bool:
    if any(HIDDEN_ATTR.search(tag.attributes) for tag in (first, second)):
        return False
    other_branches = dict(second.branches)
    return all(
        other_branches.get(number, branch) == branch
        for number, branch in first.branches
    )


def stacked_callouts(
    root: Path, callout_tags: Collection[str], exempt: Collection[str] = ()
) -> list[str]:
    """Each block callout under `root` that can show beside an earlier one
    under the same parent element.

    Callouts in different branches of one `{% if %}` pass, as does a pair where
    either is `hidden`. It does not see through `{% include %}`, so a callout an
    included template draws is not counted. `callout_tags` are cotton tag
    names, without the `c-` prefix, and `exempt` names files to leave out.
    """
    offenders: list[str] = []
    for path in _html_files(root):
        if path.name in exempt:
            continue
        # By parent element number; 0 is the file itself.
        siblings: dict[int, list[_CalloutTag]] = {}
        for tag in _callout_tags(_markup(path), callout_tags):
            parent = tag.ancestors[-1][0] if tag.ancestors else 0
            earlier = siblings.setdefault(parent, [])
            if any(_can_show_together(other, tag) for other in earlier):
                offenders.append(_offender(path, root, tag))
            earlier.append(tag)
    return offenders


def callouts_styled_by_the_caller(
    root: Path, callout_tags: Collection[str], exempt: Collection[str] = ()
) -> list[str]:
    """Each callout under `root` that is passed `class`, `:class` or `style`.

    A callout's look follows from its kind, so a caller that needs space around
    it wraps it. `callout_tags` are cotton tag names, without the `c-` prefix,
    and `exempt` names files to leave out.
    """
    return [
        _offender(path, root, tag)
        for path in _html_files(root)
        if path.name not in exempt
        for tag in _callout_tags(_markup(path), callout_tags)
        if CALLER_STYLE_ATTR.search(tag.attributes)
    ]
