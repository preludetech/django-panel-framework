"""Minimal Django settings for running the framework's unit tests with no host project."""

from __future__ import annotations

import tempfile
from os import getpid
from pathlib import Path

SECRET_KEY = "panel-framework-standalone-tests"  # noqa: S105  # pragma: allowlist secret
DEBUG = False
TIME_ZONE = "UTC"
USE_TZ = True
ALLOWED_HOSTS = ["testserver"]
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
STATIC_URL = "/static/"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
        # A file, so each live server thread has its own connection. An in-memory
        # database is one connection shared by every thread, and two requests at
        # once could read nothing from it and answer 404 for a row that exists.
        "TEST": {
            "NAME": Path(tempfile.gettempdir())
            / f"panel_framework_test_{getpid()}.sqlite3"
        },
    },
}

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.sites",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.admin",
    "django_cotton.apps.SimpleAppConfig",
    "panel_framework",
    "tests.standalone_app",
]

# The admin's system checks require these three.
MIDDLEWARE = [
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
]

AUTH_USER_MODEL = "standalone_app.User"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "OPTIONS": {
            "loaders": [
                "django_cotton.cotton_loader.Loader",
                "django.template.loaders.filesystem.Loader",
                "django.template.loaders.app_directories.Loader",
            ],
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "tests.standalone_app.context_processors.site_name",
            ],
            "builtins": ["django_cotton.templatetags.cotton"],
        },
    },
]

TASKS = {"default": {"BACKEND": "django.tasks.backends.immediate.ImmediateBackend"}}

# The components are named with hyphens, as in a host project that keeps hyphenated file names.
COTTON_SNAKE_CASED_NAMES = False

ROOT_URLCONF = "tests.root_urls"
