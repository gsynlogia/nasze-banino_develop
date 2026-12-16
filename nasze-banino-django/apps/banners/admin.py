"""Panel administratora: banery reklamowe."""

from __future__ import annotations

from django.contrib import admin
from unfold.admin import ModelAdmin, TabularInline

from apps.core.kolejnosc import PrzeciaganieWierszyMixin, SortowalnyAdminMixin

from .models import Banner, BannerFeature


class BannerFeatureInline(PrzeciaganieWierszyMixin, TabularInline):
    model = BannerFeature
    extra = 1
    fields = ("order", "label")


@admin.register(Banner)
class BannerAdmin(SortowalnyAdminMixin, ModelAdmin):
    """Kreacje reklamowe. Wygląd opisany danymi, więc nie wymaga zmian w kodzie."""

    list_display = ("advertiser", "slot", "headline", "is_active", "starts_at", "ends_at", "order")
    list_filter = ("slot", "is_active")
    list_editable = ("is_active",)
    search_fields = ("advertiser", "headline", "body")
    inlines = (BannerFeatureInline,)
    fieldsets = (
        (None, {"fields": ("slot", "advertiser", "target_url", "order", "is_active")}),
        ("Treść", {"fields": ("headline", "body", "secondary_body", "call_to_action", "note")}),
        ("Wyróżniona liczba", {"fields": ("price_prefix", "price_label")}),
        (
            "Wygląd",
            {
                "fields": ("icon", "background_class", "text_class", "accent_class", "image", "image_url"),
                "description": "Klasy Tailwind z palety portalu, np. bg-[#8A0413], text-white, text-[#E8D3B8].",
            },
        ),
        ("Okres emisji", {"fields": ("starts_at", "ends_at")}),
    )
