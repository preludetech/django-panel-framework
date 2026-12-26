"""Test-only models standing in for a consumer app's tables.

They are test-only models and so get no factory_boy factories; the
constructors in ``helpers.py`` play that role. The ``django_db_setup``
fixture in ``conftest.py`` creates their tables for the test session.

Import them as ``tests.stub_models`` everywhere so Django registers each model
once.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.utils import timezone

from panel_framework.widgets import GridPosition


class StubModel(models.Model):
    name = models.CharField(max_length=120, unique=True)
    kind = models.CharField(
        max_length=8,
        choices=[("a", "Alpha"), ("b", "Beta")],
        default="a",
    )
    is_active = models.BooleanField(default=True)
    sat_score = models.IntegerField(null=True, blank=True, verbose_name="SAT score")
    created_at = models.DateTimeField(default=timezone.now)
    seen_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    seen_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        app_label = "panel_framework"

    def __str__(self) -> str:
        return self.name

    @property
    def display_name(self) -> str:
        return self.name.upper()

    def describe(self) -> str:
        return f"{self.name} ({self.kind})"


class StubChild(models.Model):
    parent = models.ForeignKey(StubModel, on_delete=models.CASCADE)

    class Meta:
        app_label = "panel_framework"

    def __str__(self) -> str:
        return f"StubChild({self.pk})"


class StubGrandchild(models.Model):
    """Exists so Django's Collector puts StubChild in data (not fast_deletes)."""

    parent = models.ForeignKey(StubChild, on_delete=models.CASCADE)

    class Meta:
        app_label = "panel_framework"

    def __str__(self) -> str:
        return f"StubGrandchild({self.pk})"


class StubProtectedChild(models.Model):
    """A child that refuses to let its parent go, so PROTECT can be exercised."""

    parent = models.ForeignKey(StubModel, on_delete=models.PROTECT)

    class Meta:
        app_label = "panel_framework"
        verbose_name = "stub protected child"
        verbose_name_plural = "stub protected children"

    def __str__(self) -> str:
        return f"StubProtectedChild({self.pk})"


class StubRestrictedChild(models.Model):
    """A child that restricts its parent's delete, so RESTRICT can be exercised."""

    parent = models.ForeignKey(StubModel, on_delete=models.RESTRICT)

    class Meta:
        app_label = "panel_framework"
        verbose_name = "stub restricted child"
        verbose_name_plural = "stub restricted children"

    def __str__(self) -> str:
        return f"StubRestrictedChild({self.pk})"


class StubFileModel(models.Model):
    """A record with an optional file. The field names no storage alias: the
    model exists only in the test run, and the autouse fixture in
    ``conftest.py`` swaps in a per-test directory."""

    name = models.CharField(max_length=120)
    attachment = models.FileField(upload_to="stub_files/", blank=True)

    class Meta:
        app_label = "panel_framework"

    def __str__(self) -> str:
        return self.name


class StubEntry(models.Model):
    """An entry that belongs to a StubModel, for the editable-list panel."""

    parent = models.ForeignKey(StubModel, on_delete=models.CASCADE)
    title = models.CharField(max_length=120)
    detail = models.CharField(max_length=120, blank=True)
    position = models.PositiveIntegerField(default=0)

    class Meta:
        app_label = "panel_framework"
        verbose_name = "stub entry"
        verbose_name_plural = "stub entries"

    def __str__(self) -> str:
        return self.title


class StubEntryProtectedChild(models.Model):
    """A child that refuses to let its entry go, so removing an entry can hit PROTECT."""

    entry = models.ForeignKey(StubEntry, on_delete=models.PROTECT)

    class Meta:
        app_label = "panel_framework"
        verbose_name = "stub entry protected child"
        verbose_name_plural = "stub entry protected children"

    def __str__(self) -> str:
        return f"StubEntryProtectedChild({self.pk})"


class StubEntryRestrictedChild(models.Model):
    """A child that restricts its entry's delete, so removing an entry can hit RESTRICT."""

    entry = models.ForeignKey(StubEntry, on_delete=models.RESTRICT)

    class Meta:
        app_label = "panel_framework"
        verbose_name = "stub entry restricted child"
        verbose_name_plural = "stub entry restricted children"

    def __str__(self) -> str:
        return f"StubEntryRestrictedChild({self.pk})"


class StubSortable(models.Model):
    """A record with a stored position, for reorderable tables. A pinned one
    cannot be moved; an archived one is outside every table and action."""

    name = models.CharField(max_length=120)
    position = models.IntegerField()
    is_pinned = models.BooleanField(default=False)
    is_archived = models.BooleanField(default=False)

    class Meta:
        app_label = "panel_framework"

    def __str__(self) -> str:
        return self.name


class Workspace(models.Model):
    """A scope a user can work inside, for the scoped-interface tests."""

    name = models.CharField(max_length=120, unique=True)
    slug = models.SlugField(unique=True)

    class Meta:
        app_label = "panel_framework"
        verbose_name = "workspace"

    def __str__(self) -> str:
        return self.name


class WorkspaceMember(models.Model):
    """Makes a workspace accessible to one user."""

    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)

    class Meta:
        app_label = "panel_framework"

    def __str__(self) -> str:
        return f"WorkspaceMember({self.pk})"


class StubBanner(models.Model):
    """What the stub form of editor widgets edits."""

    label = models.CharField(max_length=120)
    position = models.CharField(max_length=20, choices=GridPosition.choices)
    badge_position = models.CharField(
        max_length=20,
        choices=GridPosition.choices,
        blank=True,
        default=GridPosition.TOP_LEFT,
    )
    background_colour = models.CharField(max_length=20, blank=True)
    text_colour = models.CharField(max_length=20, default="ink")
    alignment = models.CharField(
        max_length=20,
        choices=[("left", "Left"), ("centre", "Centre"), ("right", "Right")],
        default="left",
    )
    text_size = models.PositiveIntegerField(default=56)
    title = models.TextField(blank=True)
    body = models.TextField(blank=True)
    background = models.ForeignKey(
        StubModel,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    gallery = models.ManyToManyField(StubModel, blank=True, related_name="+")

    class Meta:
        app_label = "panel_framework"

    def __str__(self) -> str:
        return self.label
