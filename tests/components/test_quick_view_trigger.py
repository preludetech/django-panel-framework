"""Tests for the <c-quick-view-trigger /> cotton component."""

from tests.cotton_helpers import render_cotton


class TestQuickViewTrigger:
    """<c-quick-view-trigger /> is a link that loads its url into the quick view."""

    def test_anchor_links_to_the_full_page(self) -> None:
        result = render_cotton(
            '<c-quick-view-trigger href="/full/" url="/frame/">Ada</c-quick-view-trigger>'
        )
        assert 'href="/full/"' in result
        assert "Ada" in result

    def test_anchor_loads_the_url_into_the_quick_view_body(self) -> None:
        result = render_cotton(
            '<c-quick-view-trigger href="/full/" url="/frame/">Ada</c-quick-view-trigger>'
        )
        assert 'hx-get="/frame/"' in result
        assert 'hx-target="#quick-view-body"' in result

    def test_a_trigger_given_an_href_does_not_say_it_has_no_full_page(self) -> None:
        result = render_cotton(
            '<c-quick-view-trigger href="/full/" url="/frame/">Ada</c-quick-view-trigger>'
        )
        assert "data-no-full-page" not in result

    def test_a_trigger_with_no_href_says_it_has_no_full_page(self) -> None:
        """A row with no page of its own used to fall back to the drawer's URL
        as its "full page", which only redirected to the list. The trigger now
        marks itself so the drawer can drop its "Open full page" link."""
        result = render_cotton(
            '<c-quick-view-trigger url="/frame/">Ada</c-quick-view-trigger>'
        )
        assert "data-no-full-page" in result
