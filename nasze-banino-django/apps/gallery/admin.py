"""Panel administratora: albumy i zdjęcia."""

from __future__ import annotations

from django.contrib import admin
from unfold.admin import ModelAdmin, TabularInline

from apps.core.kolejnosc import PrzeciaganieWierszyMixin, SortowalnyAdminMixin
from apps.core.panel_obrazy import OPIS_POCHODZENIA, POLA_POCHODZENIA, PodgladObrazuAdminMixin

from .models import Album, Photo


class PhotoInline(PrzeciaganieWierszyMixin, TabularInline):
    model = Photo
    extra = 1
    # Pochodzenie zdjęcia jest też w wierszu listy: album zwykle wypełnia się hurtem
    # i przechodzenie do osobnego formularza po każde zdjęcie zniechęcałoby do wpisania.
    fields = ("order", "caption", "image", "image_url", *POLA_POCHODZENIA)


@admin.register(Album)
class AlbumAdmin(ModelAdmin):
    list_display = ("title", "tag", "photo_count", "is_published", "published_at")
    list_filter = ("tag", "is_published")
    list_editable = ("is_published",)
    search_fields = ("title", "tag")
    prepopulated_fields = {"slug": ("title",)}
    inlines = (PhotoInline,)

    @admin.display(description="liczba zdjęć")
    def photo_count(self, obj: Album) -> int:
        return obj.photo_count


@admin.register(Photo)
class PhotoAdmin(PodgladObrazuAdminMixin, SortowalnyAdminMixin, ModelAdmin):
    list_display = ("caption", "album", "order", "obraz_ai")
    list_filter = ("obraz_ai",)
    search_fields = ("caption", "album__title")
    autocomplete_fields = ("album",)
    fieldsets = (
        (None, {"fields": ("album", "order", "caption")}),
        ("Plik", {"fields": ("image", "image_url", "podglad_obrazu")}),
        (
            "Pochodzenie zdjęcia",
            {"fields": POLA_POCHODZENIA, "description": OPIS_POCHODZENIA},
        ),
        ("Opisy", {"fields": ("alt_text", "title_text")}),
    )
