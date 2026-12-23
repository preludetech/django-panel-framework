"""The compiled stylesheet in the package is the one its sources build."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
TAILWIND = REPO_ROOT / "node_modules" / ".bin" / "tailwindcss"
SOURCE = REPO_ROOT / "panel_framework" / "css" / "standalone.css"
TAILWIND_PACKAGE = REPO_ROOT / "node_modules" / "tailwindcss"
CSS_DIR = REPO_ROOT / "panel_framework" / "css"
COMPILED = (
    REPO_ROOT
    / "panel_framework"
    / "static"
    / "panel_framework"
    / "css"
    / "panel_framework.css"
)


def test_the_committed_stylesheet_is_what_the_sources_build(tmp_path: Path) -> None:
    """A host installs the stylesheet as committed, with no build of its own.

    A template that gains a utility class, or a rule that changes, has no
    effect on an installed page until the stylesheet is rebuilt.
    """
    assert TAILWIND.exists(), "Tailwind is not installed: run `npm ci`"
    built = tmp_path / "panel_framework.css"

    subprocess.run(  # noqa: S603
        [str(TAILWIND), "--minify", "-i", str(SOURCE), "-o", str(built)],
        check=True,
        cwd=REPO_ROOT,
        capture_output=True,
    )

    assert built.read_text() == COMPILED.read_text(), (
        "Run `npm run panel_framework_css` and commit the result"
    )


def _brace_depth_at(css: str, index: int) -> int:
    return css[:index].count("{") - css[:index].count("}")


def test_the_standalone_build_keeps_side_panel_rules_in_their_layers() -> None:
    """Layout rules sit in `components`; the scripting-off rules sit outside any layer.

    The scripting-off rules have to beat the components layer and the
    utilities on the elements, which only unlayered rules do.
    """
    css = COMPILED.read_text()

    components = css.index("@layer components{")
    grid_rule = css.index(".side-panel-grid{", components)
    scripting = css.index("@media (scripting:none){.side-panel-grid")
    assert _brace_depth_at(css, grid_rule) == _brace_depth_at(css, components) + 1
    assert _brace_depth_at(css, scripting) == 0


def test_the_standalone_build_shows_row_details_with_scripting_off() -> None:
    """A row detail ships `hidden` and only script opens it.

    The reset hides `[hidden]` with `!important` from the base layer, and among
    important declarations only one in that layer or an earlier one can beat
    it, so the rules that show the detail sit there.
    """
    css = COMPILED.read_text()

    rules = css.index("@media (scripting:none){tr[data-row-detail][hidden]")
    base = css.rindex("@layer base{", 0, rules)
    assert _brace_depth_at(css, rules) == _brace_depth_at(css, base) + 1
    # The build merges rules that share a declaration into one selector list.
    assert re.search(
        r"div\[data-row-detail\]\[hidden\][^{}]*\{display:block!important\}", css
    )


def test_a_build_from_the_generated_imports_carries_the_layout_without_element_rules(
    tmp_path: Path,
) -> None:
    """A host's own build gets the side-panel layout but not the shell's element styling."""
    assert TAILWIND.exists(), "Tailwind is not installed: run `npm ci`"
    entry = tmp_path / "entry.css"
    entry.write_text(
        f'@import "{(TAILWIND_PACKAGE / "index.css").as_posix()}" source(none);\n'
        f'@import "{(CSS_DIR / "default_theme.css").as_posix()}";\n'
        f'@import "{(CSS_DIR / "side_panel.css").as_posix()}";\n'
    )
    built = tmp_path / "built.css"

    subprocess.run(  # noqa: S603
        [str(TAILWIND), "-i", str(entry), "-o", str(built)],
        check=True,
        cwd=REPO_ROOT,
        capture_output=True,
    )

    output = built.read_text()
    assert ".side-panel-grid" in output
    assert "on-surface" not in output


def test_side_panel_stylesheet_has_no_base_layer() -> None:
    assert "@layer base" not in (CSS_DIR / "side_panel.css").read_text()


def test_docked_sidebar_height_is_capped_by_its_grid_row() -> None:
    """A short page's grid row can shrink below the viewport height.

    The docked sidebar is a sticky grid item as tall as the viewport, which
    held the row at that height and pushed the footer below the fold. Capping
    it at its row's height lets the row shrink.
    """
    css = (CSS_DIR / "side_panel.css").read_text()
    uncapped = "height: calc(100vh - var(--sidebar-top, 0px));"
    capped = (
        "height: min(calc(100vh - var(--sidebar-top, 0px)"
        " - var(--sidebar-bottom-gap, 0px)), 100%);"
    )
    assert uncapped not in css
    assert capped in css
    assert "height: min(100vh, 100%);" in css
