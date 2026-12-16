"""Panel administratora: forum z moderacją wątków i odpowiedzi."""

from __future__ import annotations

from django.contrib import admin
from unfold.admin import ModelAdmin, TabularInline

from apps.core.kolejnosc import SortowalnyAdminMixin
from apps.core.moderacja_panel import ModeracjaAdminMixin

from .models import ForumCategory, Reply, ReplyLike, Thread


class ReplyInline(TabularInline):
    model = Reply
    extra = 0
    fields = ("author_label", "content", "created_at")
    readonly_fields = ("created_at",)


@admin.register(ForumCategory)
class ForumCategoryAdmin(SortowalnyAdminMixin, ModelAdmin):
    list_display = ("name", "order", "slug")
    search_fields = ("name",)
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Thread)
class ThreadAdmin(ModeracjaAdminMixin, ModelAdmin):
    list_display = (
        "title",
        "category",
        "author_label",
        "moderation_status",
        "is_hot",
        "is_locked",
        "view_count",
        "created_at",
    )
    list_filter = ("moderation_status", "category", "is_hot", "is_locked")
    list_editable = ("is_hot", "is_locked")
    search_fields = ("title", "content", "author_label")
    prepopulated_fields = {"slug": ("title",)}
    inlines = (ReplyInline,)


@admin.register(Reply)
class ReplyAdmin(ModeracjaAdminMixin, ModelAdmin):
    list_display = ("author_label", "thread", "moderation_status", "created_at")
    list_filter = ("moderation_status",)
    search_fields = ("content", "author_label", "thread__title")
    autocomplete_fields = ("thread",)


@admin.register(ReplyLike)
class ReplyLikeAdmin(ModelAdmin):
    list_display = ("reply", "user", "created_at")
    search_fields = ("user__username",)
