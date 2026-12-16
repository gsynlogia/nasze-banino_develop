"""Panel administratora: ogłoszenia, kategorie i w pełni edytowalne pakiety."""

from __future__ import annotations

from django.contrib import admin
from django.http import HttpRequest
from django.utils import timezone
from unfold.admin import ModelAdmin, TabularInline

from apps.core.kolejnosc import PrzeciaganieWierszyMixin, SortowalnyAdminMixin

from apps.core.moderacja_panel import ModeracjaAdminMixin

from .models import Listing, ListingCategory, ListingPackage, ListingPhoto, ListingStatus


class ListingPhotoInline(PrzeciaganieWierszyMixin, TabularInline):
    model = ListingPhoto
    extra = 1
    fields = ("order", "image", "image_url")


@admin.register(ListingCategory)
class ListingCategoryAdmin(ModelAdmin):
    list_display = ("name", "popularity", "is_available_in_free_package", "is_active", "slug")
    list_editable = ("popularity", "is_available_in_free_package", "is_active")
    search_fields = ("name",)
    prepopulated_fields = {"slug": ("name",)}


@admin.register(ListingPackage)
class ListingPackageAdmin(SortowalnyAdminMixin, ModelAdmin):
    """Pakiety publikacji — wszystkie limity i ceny do zmiany z panelu."""

    list_display = (
        "name",
        "price",
        "is_premium",
        "is_default_free",
        "max_categories",
        "max_photos",
        "max_description_chars",
        "duration_days",
        "highlight_days",
        "is_active",
        "order",
    )
    list_editable = (
        "price",
        "max_categories",
        "max_photos",
        "max_description_chars",
        "duration_days",
        "highlight_days",
        "is_active",
    )
    list_filter = ("is_premium", "is_active")
    search_fields = ("name",)
    prepopulated_fields = {"slug": ("name",)}
    fieldsets = (
        (None, {"fields": ("name", "slug", "description", "order", "is_active")}),
        (
            "Rodzaj i cena",
            {
                "fields": ("is_premium", "is_default_free", "price", "badge_label"),
                "description": (
                    "Pakiet bezpłatny musi mieć cenę 0. Dokładnie jeden pakiet może być "
                    "domyślnym bezpłatnym — to on obowiązuje przy wyłączonym module płatnym."
                ),
            },
        ),
        (
            "Limity",
            {
                "fields": (
                    "max_categories",
                    "max_photos",
                    "max_description_chars",
                    "duration_days",
                    "highlight_days",
                )
            },
        ),
    )


@admin.register(Listing)
class ListingAdmin(ModeracjaAdminMixin, ModelAdmin):
    """Ogłoszenia klientów wraz z zatwierdzaniem treści."""

    list_display = (
        "title",
        "owner",
        "package",
        "moderation_status",
        "status",
        "published_at",
        "expires_at",
        "view_count",
    )
    list_filter = ("moderation_status", "status", "package", "categories")
    search_fields = ("title", "description", "owner__username", "seller_label")
    autocomplete_fields = ("owner", "package")
    filter_horizontal = ("categories",)
    date_hierarchy = "created_at"
    inlines = (ListingPhotoInline,)
    # Zatwierdzanie i odrzucanie treści przychodzi z `ModeracjaAdminMixin` — tu
    # dokładamy akcje dotyczące samego cyklu życia ogłoszenia.
    actions = (
        "zatwierdz_tresc",
        "odrzuc_tresc",
        "opublikuj",
        "oznacz_wygasle",
    )
    readonly_fields = ("view_count",)

    @admin.action(description="Opublikuj wybrane ogłoszenia")
    def opublikuj(self, request: HttpRequest, queryset: object) -> None:
        """Publikuje przez wspólny serwis, a nie wprost przez `publish()`.

        Wywołanie `publish()` z ręki omijało oba warunki: potwierdzony adres e-mail
        i zapłatę. Akcja z panelu wypuszczała więc na portal ogłoszenie premium,
        za które nikt nie zapłacił — i to bez śladu, że coś zostało pominięte.
        Teraz decyzję podejmuje `finalize_listing`, a administrator dostaje jasną
        informację, ile ogłoszeń nadal na coś czeka i na co.
        """
        from .services import finalize_listing

        wyniki = [finalize_listing(listing) for listing in queryset]
        opublikowane = sum(1 for stan in wyniki if stan == ListingStatus.PUBLISHED)
        czeka_na_email = sum(1 for stan in wyniki if stan == ListingStatus.AWAITING_EMAIL)
        czeka_na_zaplate = sum(1 for stan in wyniki if stan == ListingStatus.AWAITING_PAYMENT)
        komunikat = f"Opublikowano {opublikowane} ogłoszeń."
        if czeka_na_email:
            komunikat += (
                f" {czeka_na_email} czeka na potwierdzenie adresu e-mail właściciela "
                "— potwierdź je na koncie użytkownika, jeśli tożsamość jest pewna."
            )
        if czeka_na_zaplate:
            komunikat += f" {czeka_na_zaplate} czeka na zapłatę za pakiet."
        self.message_user(request, komunikat)

    # Osobnej akcji „odrzuć ogłoszenie" już nie ma: odrzucenie należy do zatwierdzania
    # treści (`odrzuc_tresc` z miksu), które zapisuje kto i kiedy zdecydował oraz
    # ustawia stan ogłoszenia przez `po_odrzuceniu`. Dawna wersja zmieniała sam status
    # zapytaniem `update()`, więc decyzja nie zostawiała po sobie śladu.

    @admin.action(description="Oznacz jako wygasłe")
    def oznacz_wygasle(self, request: HttpRequest, queryset: object) -> None:
        updated = queryset.update(status=ListingStatus.EXPIRED, updated_at=timezone.now())
        self.message_user(request, f"Oznaczono {updated} ogłoszeń jako wygasłe.")
