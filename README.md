# django-panel-framework

Panels for Django: list and instance pages, data tables, filters, actions, bulk runs, a quick
view and dialogs, built on django-cotton, HTMX and Alpine.js.

Requires Python 3.13+ and Django 6.0.x.

## Licence

The framework is MIT. See `LICENSE`. The icon SVGs come from Heroicons, also MIT. Its notice is in
`panel_framework/templates/panel_framework/icons/HEROICONS_LICENSE.txt`. The package also carries
htmx (0BSD) and Alpine.js (MIT) in `panel_framework/static/panel_framework/vendor/`, with their
licences beside them.

## Contributing

Outside contributions (pull requests, patches) are not accepted for now.

## Install

1. Add the dependency to `pyproject.toml`, pinned to a release tag:

   ```toml
   dependencies = [
       "django-panel-framework @ git+https://github.com/preludetech/django-panel-framework.git@v0.45.0",
   ]
   ```

2. Add the apps to `INSTALLED_APPS`:

   ```python
   INSTALLED_APPS = [
       # ...
       "django.contrib.sites",
       "django.contrib.staticfiles",
       "django_cotton.apps.SimpleAppConfig",
       "panel_framework",
   ]
   ```

   `SimpleAppConfig` leaves the template settings to you, so set the loaders and register Cotton's
   tags in `TEMPLATES["OPTIONS"]` (and leave `APP_DIRS` out, because `loaders` replaces it):

   ```python
   "loaders": [
       "django_cotton.cotton_loader.Loader",
       "django.template.loaders.filesystem.Loader",
       "django.template.loaders.app_directories.Loader",
   ],
   "builtins": ["django_cotton.templatetags.cotton"],
   ```

   Set `COTTON_SNAKE_CASED_NAMES = False`: the framework's component files are named with hyphens.

3. Run `python manage.py migrate`.

4. Describe an interface and give it a URL:

   ```python
   # my_app/views.py
   from django.contrib.auth.decorators import login_required
   from django.db.models import QuerySet
   from django.http import HttpRequest, HttpResponse

   from panel_framework.tables import Column, DataTable
   from panel_framework.views import ListViewConfig, NavGroup, panel_framework_view

   from my_app.models import Book


   class BookTable(DataTable):
       search_fields = ["title"]
       default_sort = "title"

       @staticmethod
       def get_queryset(request: HttpRequest) -> QuerySet[Book]:
           return Book.objects.order_by("title")

       @staticmethod
       def get_columns() -> list[Column]:
           return [
               Column(
                   header="Title",
                   template_name="cotton/data-table-cells/text.html",
                   attr="title",
                   sortable=True,
               ),
           ]


   class Books(ListViewConfig):
       url_name = "books"
       menu_label = "Books"
       table_key = "books"
       list_view = BookTable


   @login_required
   def interface(request: HttpRequest, path_string: str = "") -> HttpResponse:
       return panel_framework_view(
           [NavGroup("Library", [Books])],
           request,
           path_string,
           url_name="my_app:interface",
       )
   ```

   ```python
   # my_app/urls.py
   app_name = "my_app"
   urlpatterns = [
       re_path(r"^manage/(?P<path_string>.*)$", views.interface, name="interface"),
   ]
   ```

   `/manage/books` is now a working page: navigation, a searchable and sortable table, and the
   framework's stylesheet and scripts, all served from the package's static files.

## Scoped interfaces

An interface can work inside one scope at a time, such as a tenant, a team or a project. Describe
the scope with a `ScopeConfig`, put its slug in the URL and pass the config to the view:

```python
from panel_framework.scoping import ScopeConfig
from panel_framework.views import panel_framework_view, scope_root_view

SCOPE = ScopeConfig(
    model=Team,
    accessible_to=lambda user: Team.objects.filter(members=user).order_by("name"),
    request_attr="team",
    url_kwarg="team_slug",
    session_key="last_team_slug",
)


@login_required
def interface(
    request: HttpRequest, team_slug: str, path_string: str = ""
) -> HttpResponse:
    return panel_framework_view(
        SECTIONS, request, path_string, url_name="my_app:interface", scope_config=SCOPE
    )


@login_required
def root(request: HttpRequest) -> HttpResponse:
    return scope_root_view(
        request, config=SECTIONS, scope_config=SCOPE, url_name="my_app:interface"
    )
```

The view matches the slug against `accessible_to(user)`, so a scope the user cannot reach is a 404.
It remembers the scope in the session and sets it on `request.team`. The sidebar shows a switcher
above the menu, and a switch keeps the visitor on the section they were viewing. `scope_root_view`
redirects the bare root to the remembered scope. See `docs/reference.md` for letting users create a
scope.

## Reference

Settings, host requirements, system checks, panels and views, scoped interfaces, tables and filters, actions, dialogs,
the quick view, testing, templates and Alpine components are in `docs/reference.md`. What you can change is in `panel_framework/CUSTOMISING.md`.

## Claude Code plugin

The repository ships a Claude Code plugin, `panel-framework`. It gives Claude the framework's rules
as skills (panels, tables, actions, dialogs, testing, templates and what a project must provide),
plus `/panel-framework:init` and `/panel-framework:update`.

Install it from the marketplace this repository holds:

```
/plugin marketplace add preludetech/django-panel-framework
/plugin install panel-framework@panel-framework
```

To try a checkout instead, point Claude Code at the plugin directory:

```
claude --plugin-dir claude_plugins/panel-framework
```

### Loading it in a project through settings

To have every contributor get the plugin at the version the project pins, add this to the
project's `.claude/settings.json`. Set `ref` to the tag in the project's `pyproject.toml`:

```json
{
  "extraKnownMarketplaces": {
    "panel-framework": {
      "source": {
        "source": "github",
        "repo": "preludetech/django-panel-framework",
        "ref": "v0.5.1"
      }
    }
  },
  "enabledPlugins": {
    "panel-framework@panel-framework": true
  }
}
```

Each person then runs this once:

```
claude plugin install panel-framework@panel-framework --scope project
```

Claude Code offers the marketplace only after you trust the folder, so a repository you have not
opened and trusted yet will not load it. Move `ref` to the new tag whenever you bump the
dependency.

### Setting it up

Run `/panel-framework:init`. It needs the `plugin-base` plugin. Without `plugin-base`, set up by
hand:

1. Create `.claude/panel-framework/config.md` from
   `claude_plugins/panel-framework/templates/config.md` and fill in each key.
2. Merge `claude_plugins/panel-framework/templates/settings.json` into `.claude/settings.json`.
3. Follow `claude_plugins/panel-framework/resources/init_steps.md`.

## Component reference

`panel_framework.urls` serves a page that shows every component. Include it under `DEBUG`:

```python
if settings.DEBUG:
    urlpatterns += [path("panel-framework/", include("panel_framework.urls"))]
```

## Customising

The defaults need no configuration. `panel_framework/CUSTOMISING.md` covers what you can change:
colours, any template, the page shell, compiling the framework into your own Tailwind build, icons
and components.

## Developing

To change the framework and see the result in your project before you release a tag, see
`DEVELOPING_WITH_A_HOST.md`.

The stylesheet the default shell links is compiled and committed. After changing a template's
classes or a file in `panel_framework/css/`, run `npm ci` once, then `npm run panel_framework_css`,
and commit `panel_framework/static/panel_framework/css/panel_framework.css`. A test fails while the
committed file is stale.
