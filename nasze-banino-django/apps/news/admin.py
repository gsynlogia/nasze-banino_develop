"""Panel administratora: aktualności, akapity i komentarze."""

from __future__ import annotations

from django.contrib import admin
from unfold.admin import ModelAdmin, TabularInline

from apps.core.edytor import EdytorAdminMixin
from apps.core.kolejnosc import PrzeciaganieWierszyMixin, SortowalnyAdminMixin
from apps.core.moderacja_panel import ModeracjaAdminMixin
from apps.core.panel_obrazy import OPIS_POCHODZENIA, POLA_POCHODZENIA, PodgladObrazuAdminMixin

from .models import Article, ArticleComment, ArticleParagraph, ArticlePin, Category


class ArticleParagraphInline(EdytorAdminMixin, PrzeciaganieWierszyMixin, TabularInline):
    """Akapity treści redagowane razem z artykułem."""

    model = ArticleParagraph
    extra = 1
    fields = ("order", "text")


class ArticlePinInline(PrzeciaganieWierszyMixin, TabularInline):
    """Punkty na mapie redagowane razem z artykułem.

    Rozkaz Szymona z 2026-08-04: artykuł ma móc dostać mapę, a pinezkę stawia się
    współrzędnymi — „jedna bądź więcej", a do pinezki „mogę, ale nie muszę przyczepić
    grafikę". Współrzędne wpisuje się wprost, bo asystent AI podaje je liczbami; do
    szukania po adresie jest pole adresu na wizytówce firmy i w wydarzeniu.
    """

    model = ArticlePin
    extra = 0
    fields = ("order", "label", "latitude", "longitude", "image")
    verbose_name = "punkt na mapie"
    verbose_name_plural = "punkty na mapie (mapa pojawia się, gdy jest choć jeden)"


@admin.register(Category)
class CategoryAdmin(SortowalnyAdminMixin, ModelAdmin):
    list_display = ("name", "badge_class", "order", "slug")
    list_editable = ("badge_class",)
    search_fields = ("name",)
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Article)
class ArticleAdmin(PodgladObrazuAdminMixin, ModelAdmin):
    list_display = ("title", "section", "category", "is_published", "is_hot", "published_at", "view_count")
    # Filtr „obraz wygenerowany przez AI" nie jest ciekawostką: pozwala w jednym
    # kliknięciu sprawdzić, czy wszystkie maszynowe ilustracje są oznaczone.
    list_filter = ("section", "category", "is_published", "is_hot", "access_level", "review_state", "obraz_ai")
    search_fields = ("title", "excerpt", "author")
    date_hierarchy = "published_at"
    inlines = (ArticleParagraphInline, ArticlePinInline)
    prepopulated_fields = {"slug": ("title",)}
    fieldsets = (
        (None, {"fields": ("title", "slug", "section", "category", "author")}),
        ("Treść", {"fields": ("excerpt", "image", "image_url", "podglad_obrazu")}),
        (
            "Pochodzenie zdjęcia",
            {"fields": POLA_POCHODZENIA, "description": OPIS_POCHODZENIA},
        ),
        (
            "Publikacja i dostępność",
            {
                "fields": (
                    "is_published",
                    "published_at",
                    "is_hot",
                    "access_level",
                    "review_state",
                    "review_note",
                    "view_count",
                ),
                "description": (
                    "„Dostępność” decyduje, ile widzi niezalogowany czytelnik. Prywatny "
                    "materiał nie trafia na listy, do wyszukiwarki portalu, do mapy strony "
                    "ani do Google — czyta go tylko zalogowany."
                ),
            },
        ),
    )


@admin.register(ArticleComment)
class ArticleCommentAdmin(ModeracjaAdminMixin, ModelAdmin):
    """Moderacja komentarzy — ukrycie zostawia ślad, usunięcie nie jest konieczne."""

    list_display = (
        "author_label",
        "article",
        "moderation_status",
        "is_visible",
        "created_at",
    )
    list_filter = ("moderation_status", "is_visible")
    list_editable = ("is_visible",)
    search_fields = ("author_label", "content", "article__title")
    autocomplete_fields = ("article",)
