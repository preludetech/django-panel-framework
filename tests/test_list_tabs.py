"""Tests for a list section with tabs: the tab strip, per-tab URLs, per-tab
query parameters and per-tab actions, and that an untabbed section is
unchanged."""

from __future__ import annotations

import json

import lxml.html
import pytest

from django.contrib.sites.models import Site
from django.core.exceptions import ImproperlyConfigured
from django.http import HttpResponse
from django.test import Client
from django.urls import reverse

from tests.helpers import make_staff_user, make_stub

pytestmark = pytest.mark.django_db

TABBED = "panel_framework_test:tabbed"
SECTION_URL = "/test-panel/tabbed/tabbed"
ACTIVE_TAB_URL = f"{SECTION_URL}/__tab/active"


def _get(
    path_string: str, params: dict[str, str] | None = None, **headers: str
) -> HttpResponse:
    client = Client()
    client.force_login(make_staff_user())
    url = reverse(TABBED, kwargs={"path_string": path_string})
    return client.get(url, params or {}, **headers)


def _post(path_string: str) -> HttpResponse:
    client = Client()
    client.force_login(make_staff_user())
    url = reverse(TABBED, kwargs={"path_string": path_string})
    return client.post(url, HTTP_HX_REQUEST="true")


def _tab_links(response: HttpResponse) -> list[lxml.html.HtmlElement]:
    page = lxml.html.fromstring(response.content.decode())
    return page.cssselect("#main-content nav a")


def _active_tab_label(response: HttpResponse) -> str:
    active = [
        link for link in _tab_links(response) if link.get("aria-current") == "page"
    ]
    return " ".join(active[0].text_content().split())


class TestTabStrip:
    def test_section_url_shows_the_first_tab_active(
        self, mock_site_context: Site
    ) -> None:
        response = _get("tabbed")

        assert _active_tab_label(response) == "All items"

    def test_second_tab_has_its_own_url_and_is_active_there(
        self, mock_site_context: Site
    ) -> None:
        response = _get("tabbed/__tab/active")

        assert _active_tab_label(response) == "Active items"

    def test_strip_links_the_first_tab_to_the_section_and_the_others_to_their_own_url(
        self, mock_site_context: Site
    ) -> None:
        response = _get("tabbed")

        assert [link.get("href") for link in _tab_links(response)] == [
            SECTION_URL,
            ACTIVE_TAB_URL,
        ]

    def test_tab_links_swap_the_main_content(self, mock_site_context: Site) -> None:
        response = _get("tabbed")

        link = _tab_links(response)[1]

        assert link.get("hx-target") == "#main-content"

    def test_each_tab_renders_its_own_table(self, mock_site_context: Site) -> None:
        make_stub(name="Dormant", is_active=False)
        make_stub(name="Working", is_active=True)

        first = _get("tabbed").content.decode()
        second = _get("tabbed/__tab/active").content.decode()

        assert "Dormant" in first
        assert "Dormant" not in second
        assert "Working" in second

    def test_unknown_tab_is_a_404(self, mock_site_context: Site) -> None:
        response = _get("tabbed/__tab/nothing")

        assert response.status_code == 404

    def test_tab_segment_without_a_name_is_a_404(self, mock_site_context: Site) -> None:
        response = _get("tabbed/__tab")

        assert response.status_code == 404


class TestTabQueryParameters:
    def test_a_tabs_search_form_uses_its_own_table_key(
        self, mock_site_context: Site
    ) -> None:
        page = lxml.html.fromstring(_get("tabbed/__tab/active").content.decode())

        assert len(page.cssselect("form#active_items-search")) == 1
        assert page.cssselect("form#all_items-search") == []

    def test_a_tabs_search_filters_only_its_own_table(
        self, mock_site_context: Site
    ) -> None:
        make_stub(name="Quartz", is_active=True)
        make_stub(name="Basalt", is_active=True)

        html = _get(
            "tabbed/__tab/active", {"active_items-q": "Quartz"}
        ).content.decode()

        assert "Quartz" in html
        assert "Basalt" not in html

    def test_another_tabs_parameters_are_ignored(self, mock_site_context: Site) -> None:
        make_stub(name="Quartz", is_active=True)
        make_stub(name="Basalt", is_active=True)

        html = _get("tabbed/__tab/active", {"all_items-q": "Quartz"}).content.decode()

        assert "Basalt" in html


class TestTabRefreshEvents:
    def test_each_tab_refreshes_on_its_own_events(
        self, mock_site_context: Site
    ) -> None:
        first = _get("tabbed").content.decode()
        second = _get("tabbed/__tab/active").content.decode()

        assert 'data-refresh-events="allChanged"' in first
        assert 'data-refresh-events="activeChanged"' in second

    def test_the_refresh_fetches_the_tabs_own_url(
        self, mock_site_context: Site
    ) -> None:
        html = _get("tabbed/__tab/active").content.decode()

        assert f'data-url="{ACTIVE_TAB_URL}"' in html


class TestTabActions:
    def test_header_action_shows_only_on_its_own_tab(
        self, mock_site_context: Site
    ) -> None:
        first = _get("tabbed").content.decode()
        second = _get("tabbed/__tab/active").content.decode()

        assert f'data-url="{SECTION_URL}/__actions/note"' in first
        assert "/__actions/note" not in second

    def test_the_same_action_class_runs_with_each_tabs_configuration(
        self, mock_site_context: Site
    ) -> None:
        first = _post("tabbed/__actions/row_note")
        second = _post("tabbed/__tab/active/__actions/row_note")

        assert first.content == b"row note for all"
        assert second.content == b"row note for active"

    def test_a_header_action_resolves_on_its_own_tab(
        self, mock_site_context: Site
    ) -> None:
        response = _post("tabbed/__actions/note")

        assert response.content == b"note for all"

    def test_a_header_action_of_another_tab_is_a_404(
        self, mock_site_context: Site
    ) -> None:
        response = _post("tabbed/__tab/active/__actions/note")

        assert response.status_code == 404

    def test_row_action_urls_carry_the_tab_segment(
        self, mock_site_context: Site
    ) -> None:
        response = _get("tabbed/__tab/active")

        assert response.context["panel"].get_context_data()["row_action_urls"] == {
            "row_note": f"{ACTIVE_TAB_URL}/__actions/row_note"
        }


class TestUntabbedSectionUnchanged:
    def test_untabbed_section_has_no_tab_strip(self, mock_site_context: Site) -> None:
        client = Client()
        client.force_login(make_staff_user())
        url = reverse("panel_framework_test:framework", kwargs={"path_string": "stubs"})

        response = client.get(url)

        page = lxml.html.fromstring(response.content.decode())
        assert page.cssselect("#main-content nav") == []

    def test_untabbed_section_rejects_a_tab_segment(
        self, mock_site_context: Site
    ) -> None:
        client = Client()
        client.force_login(make_staff_user())
        url = reverse(
            "panel_framework_test:framework",
            kwargs={"path_string": "stubs/__tab/all"},
        )

        response = client.get(url)

        assert response.status_code == 404


class TestTabIntro:
    def test_a_tab_without_an_intro_shows_the_sections_intro(
        self, mock_site_context: Site
    ) -> None:
        html = _get("tabbed").content.decode()

        assert "stub-intro" in html
        assert "stub-tab-intro" not in html

    def test_a_tab_with_an_intro_shows_it_in_place_of_the_sections(
        self, mock_site_context: Site
    ) -> None:
        html = _get("tabbed/__tab/active").content.decode()

        assert "stub-tab-intro" in html
        assert 'class="stub-intro"' not in html

    def test_a_tabs_intro_renders_inside_the_tabs_card(
        self, mock_site_context: Site
    ) -> None:
        page = lxml.html.fromstring(_get("tabbed/__tab/active").content.decode())

        assert page.cssselect("[data-panel-box] .stub-tab-intro")


def _bulk_action_names(path_string: str) -> list[str]:
    panel = _get(path_string).context["panel"]
    return [action.action_name for action in panel.get_bulk_actions()]


class TestTabRowSequence:
    def test_a_tab_with_a_row_sequence_shows_those_rows(
        self, mock_site_context: Site
    ) -> None:
        response = _get("row-sources/__tab/computed")

        assert "sequence-0" in response.content.decode()

    def test_a_tabs_row_sequence_pages(self, mock_site_context: Site) -> None:
        response = _get("row-sources/__tab/computed", {"computed_items-page": "2"})

        assert "sequence-5" in response.content.decode()

    def test_a_row_sequence_is_only_its_own_tabs(self, mock_site_context: Site) -> None:
        response = _get("row-sources")

        assert "sequence-0" not in response.content.decode()

    def test_a_table_a_sequence_cannot_serve_is_refused(
        self, mock_site_context: Site
    ) -> None:
        with pytest.raises(ImproperlyConfigured, match="search_fields"):
            _get("searched-sequence")


class TestTabBulkActions:
    def test_a_tab_without_its_own_bulk_actions_has_the_sections(
        self, mock_site_context: Site
    ) -> None:
        names = _bulk_action_names("row-sources")

        assert names == ["stub_bulk"]

    def test_a_tabs_bulk_actions_replace_the_sections(
        self, mock_site_context: Site
    ) -> None:
        names = _bulk_action_names("row-sources/__tab/own")

        assert names == ["stub_extend_bulk"]

    def test_the_sections_bulk_action_does_not_resolve_on_a_tab_with_its_own(
        self, mock_site_context: Site
    ) -> None:
        response = _post("row-sources/__tab/own/__actions/stub_bulk")

        assert response.status_code == 404


class TestTabRefreshAfterBulkAction:
    def test_a_finished_bulk_action_fires_the_tabs_refresh_events(
        self, mock_site_context: Site
    ) -> None:
        stub = make_stub(name="Quartz", is_active=True)
        client = Client()
        client.force_login(make_staff_user())
        url = reverse(TABBED, kwargs={"path_string": "row-sources/__actions/stub_bulk"})

        response = client.post(
            url,
            {
                "mode": "keys",
                "keys": [str(stub.pk)],
                "confirmed": "1",
                "expected_count": "1",
            },
            HTTP_HX_REQUEST="true",
        )

        assert list(json.loads(response["HX-Trigger"])) == ["sharedChanged"]
