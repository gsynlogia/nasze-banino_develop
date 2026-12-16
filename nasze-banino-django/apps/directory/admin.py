"""Panel administratora: katalog firm wraz z ocenami."""

from __future__ import annotations

from django.contrib import admin
from unfold.admin import ModelAdmin, TabularInline

from apps.core.kolejnosc import PrzeciaganieWierszyMixin, SortowalnyAdminMixin

from apps.core.edytor import EdytorAdminMixin
from apps.core.moderacja_panel import ModeracjaAdminMixin

from .models import (
    Business,
    BusinessCategory,
    BusinessOpeningHours,
    BusinessReview,
    BusinessTag,
)


class OpeningHoursInline(PrzeciaganieWierszyMixin, TabularInline):
    model = BusinessOpeningHours
    extra = 1
    fields = ("order", "label")


class TagInline(PrzeciaganieWierszyMixin, TabularInline):
    model = BusinessTag
    extra = 1
    fields = ("order", "label")


@admin.register(BusinessCategory)
class BusinessCategoryAdmin(SortowalnyAdminMixin, ModelAdmin):
    list_display = ("name", "order", "slug")
    search_fields = ("name",)
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Business)
class BusinessAdmin(EdytorAdminMixin, ModelAdmin):
    list_display = ("name", "category", "phone", "rating_average", "rating_count", "is_published")
    list_filter = ("category", "is_published")
    list_editable = ("is_published",)
    search_fields = ("name", "address", "description")
    prepopulated_fields = {"slug": ("name",)}
    inlines = (OpeningHoursInline, TagInline)

    @admin.display(description="średnia ocen")
    def rating_average(self, obj: Business) -> str:
        return str(obj.rating_average)

    @admin.display(description="liczba ocen")
    def rating_count(self, obj: Business) -> int:
        return obj.rating_count


@admin.register(BusinessReview)
class BusinessReviewAdmin(ModeracjaAdminMixin, ModelAdmin):
    """Moderacja ocen firm."""

    list_display = ("business", "author", "score", "moderation_status", "created_at")
    list_filter = ("moderation_status", "score")
    search_fields = ("business__name", "author__username", "comment")
    autocomplete_fields = ("business", "author")
