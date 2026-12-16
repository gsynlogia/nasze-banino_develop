"""Panel administratora: kalendarz imprez."""

from __future__ import annotations

from django.contrib import admin
from unfold.admin import ModelAdmin

from apps.core.edytor import EdytorAdminMixin
from apps.core.kolejnosc import SortowalnyAdminMixin
from apps.core.moderacja_panel import ModeracjaAdminMixin

from .models import Event, EventCategory


@admin.register(EventCategory)
class EventCategoryAdmin(SortowalnyAdminMixin, ModelAdmin):
    list_display = ("name", "order", "slug")
    search_fields = ("name",)
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Event)
class EventAdmin(EdytorAdminMixin, ModeracjaAdminMixin, ModelAdmin):
    """Wydarzenia. Zgłoszenia mieszkańców przychodzą jako niepublikowane."""

    list_display = (
        "title",
        "category",
        "starts_at",
        "ends_at",
        "location",
        "is_free",
        "moderation_status",
        "is_published",
    )
    list_filter = ("moderation_status", "category", "is_free", "is_published")
    list_editable = ("is_published",)
    search_fields = ("title", "location", "organizer")
    date_hierarchy = "starts_at"
    prepopulated_fields = {"slug": ("title",)}
