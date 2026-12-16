"""Panel administratora: konfiguracja portalu i przełączniki funkcjonalności."""

from __future__ import annotations

from django.contrib import admin
from django.http import HttpRequest
from unfold.admin import ModelAdmin

from .edytor import EdytorAdminMixin
from .kolejnosc import SortowalnyAdminMixin

from .models import (
    BlokStronyGlownej,
    CookieCategory,
    MapSettings,
    FeatureFlag,
    InfoPage,
    ModerationSettings,
    NewsletterSubscriber,
    SeoSettings,
    SeoTemplate,
    SiteSettings,
)
from .services import invalidate_feature_cache


@admin.register(SiteSettings)
class SiteSettingsAdmin(ModelAdmin):
    """Konfiguracja globalna — jeden rekord, którego nie da się usunąć ani zdublować."""

    fieldsets = (
        ("Portal", {"fields": ("site_name", "site_tagline", "meta_description")}),
        (
            "Stopka",
            {
                "fields": ("footer_about", "newsletter_note"),
                "description": (
                    "Teksty w stopce portalu. Wcześniej były wpisane w szablonie, "
                    "więc żadnej zmiany nie dało się zrobić z panelu."
                ),
            },
        ),
        (
            "Logo",
            {
                "fields": ("logo_overline", "logo_word", "logo_suffix"),
                "description": (
                    "Napisy w znaku portalu w nagłówku i w stopce. Sygnet (czerwony "
                    "kwadrat z domkiem) jest grafiką i zmienia się w szablonie."
                ),
            },
        ),
        (
            "Wydawca i odpowiedzialność redakcyjna",
            {
                "fields": ("publisher_name", "editor_in_chief"),
                "description": (
                    "Kto wydaje portal i kto odpowiada za treść. Te dane stoją w stopce "
                    "i są podstawą wyjątku z art. 50 ust. 4 rozporządzenia (UE) 2024/1689: "
                    "tekst przygotowany przez asystenta AI nie wymaga oznaczenia tylko "
                    "wtedy, gdy przechodzi przez redakcję i konkretna osoba albo firma "
                    "ponosi odpowiedzialność redakcyjną za publikację."
                ),
            },
        ),
        ("Kontakt", {"fields": ("contact_email", "contact_phone", "contact_address")}),
        (
            "Media społecznościowe",
            {"fields": ("facebook_url", "instagram_url", "youtube_url", "twitter_url")},
        ),
        (
            "Pogoda w nagłówku",
            {
                "fields": (
                    "weather_latitude",
                    "weather_longitude",
                    "weather_location_label",
                    "weather_cache_minutes",
                )
            },
        ),
        (
            "Kalendarz imprez",
            {
                "fields": ("event_default_duration_minutes",),
                "description": (
                    "Czas trwania używany w widoku linii czasu, gdy wydarzenie nie "
                    "ma podanej godziny zakończenia."
                ),
            },
        ),
        ("Ogłoszenia", {"fields": ("listing_free_days", "listing_locations")}),
        (
            "Captcha Cloudflare Turnstile",
            {
                "fields": ("turnstile_site_key", "turnstile_secret_key"),
                "description": (
                    "Oba klucze z panelu Cloudflare → Turnstile. Dopóki którykolwiek "
                    "jest pusty, captcha nie pojawia się i formularze działają bez niej."
                ),
            },
        ),
    )

    def has_add_permission(self, request: HttpRequest) -> bool:
        """Rekord powstaje sam przy pierwszym użyciu — dodawanie kolejnych nie ma sensu."""
        return False

    def has_delete_permission(self, request: HttpRequest, obj: object = None) -> bool:
        return False


@admin.register(MapSettings)
class MapSettingsAdmin(ModelAdmin):
    """Konfiguracja map — jeden rekord, tu zmienia się dostawcę map."""

    fieldsets = (
        (
            "Kafle mapy",
            {
                "fields": ("tile_url", "tile_attribution", "max_zoom"),
                "description": (
                    "Dostawca map. Dziś OpenStreetMap, bo jest bezpłatny. Zmiana adresu "
                    "kafli przestawia wszystkie mapy w portalu — kod nie zakłada, kto je "
                    "podaje. Podpisu źródła nie wolno usuwać: przy OpenStreetMap wymagają "
                    "go warunki korzystania."
                ),
            },
        ),
        (
            "Wyszukiwanie adresów",
            {
                "fields": ("geocoder_url", "geocoder_country_codes"),
                "description": (
                    "Usługa podpowiadająca adresy w formularzach. Portal pyta ją przez "
                    "własny serwer i buforuje odpowiedzi na dobę. Puste pole wyłącza "
                    "podpowiedzi — mapy działają dalej."
                ),
            },
        ),
        (
            "Widok początkowy",
            {
                "fields": (
                    "default_latitude",
                    "default_longitude",
                    "default_zoom",
                    "detail_zoom",
                )
            },
        ),
    )

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: object = None) -> bool:
        return False


@admin.register(BlokStronyGlownej)
class BlokStronyGlownejAdmin(SortowalnyAdminMixin, ModelAdmin):
    """Działy strony głównej: co pokazać, w jakiej kolejności i ile pozycji.

    Rozkaz Szymona z 2026-08-03: strona główna ma być dłuższa i w pełni zarządzalna
    z panelu. Kolejność ustawia się **przeciąganiem** wiersza, nie wpisywaniem numeru.

    Rodzaj działu wybiera się przy zakładaniu i potem już nie zmienia: to on decyduje,
    skąd dział bierze treść i jak wygląda. Zmiana rodzaju na istniejącym rekordzie
    zamieniłaby dział w inny i zostawiła nagłówek nie na miejscu.
    """

    list_display = ("etykieta_rodzaju", "naglowek", "liczba_pozycji", "is_active")
    list_editable = ("naglowek", "liczba_pozycji", "is_active")
    list_filter = ("is_active",)
    ordering = ("order",)

    @admin.display(description="dział")
    def etykieta_rodzaju(self, obj: BlokStronyGlownej) -> str:
        return obj.etykieta_rodzaju

    def get_readonly_fields(
        self, request: HttpRequest, obj: object = None
    ) -> tuple[str, ...]:
        return ("rodzaj",) if obj is not None else ()


@admin.register(FeatureFlag)
class FeatureFlagAdmin(ModelAdmin):
    """Przełączniki funkcjonalności portalu.

    Klucze pochodzą z rejestru w kodzie, więc panel je przełącza, ale nie wymyśla.
    """

    list_display = ("label", "group", "is_enabled", "description")
    list_editable = ("is_enabled",)
    list_filter = ("is_enabled",)
    ordering = ("key",)
    search_fields = ("key",)

    @admin.display(description="funkcjonalność", ordering="key")
    def label(self, obj: FeatureFlag) -> str:
        return obj.label

    @admin.display(description="grupa")
    def group(self, obj: FeatureFlag) -> str:
        return obj.group

    @admin.display(description="opis")
    def description(self, obj: FeatureFlag) -> str:
        return obj.description

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: object = None) -> bool:
        return False

    def save_model(self, request: HttpRequest, obj: FeatureFlag, form: object, change: bool) -> None:
        super().save_model(request, obj, form, change)
        invalidate_feature_cache()

    def save_related(self, request: HttpRequest, form: object, formsets: object, change: bool) -> None:
        super().save_related(request, form, formsets, change)
        invalidate_feature_cache()


@admin.register(InfoPage)
class InfoPageAdmin(EdytorAdminMixin, SortowalnyAdminMixin, ModelAdmin):
    """Strony informacyjne pokazywane w stopce."""

    list_display = ("title", "order", "show_in_footer", "is_published")
    list_editable = ("show_in_footer", "is_published")
    list_filter = ("show_in_footer", "is_published")
    search_fields = ("title", "body")
    prepopulated_fields = {"slug": ("title",)}


@admin.register(SeoSettings)
class SeoSettingsAdmin(ModelAdmin):
    """Konfiguracja SEO i optymalizacji obrazów — jeden rekord, jak pozostałe singletony."""

    fieldsets = (
        (
            "Adres kanoniczny",
            {
                "fields": ("canonical_base_url",),
                "description": (
                    "Najważniejsze pole na tej stronie. Bez niego ta sama treść pod dwoma "
                    "domenami wygląda dla wyszukiwarki jak dwa różne, powielone serwisy."
                ),
            },
        ),
        (
            "Tytuły i opisy",
            {
                "fields": (
                    "title_pattern",
                    "home_title",
                    "title_max_length",
                    "description_max_length",
                    "default_description",
                ),
                "description": (
                    "Tytuł każdej podstrony powstaje ze wzorca sekcji (patrz „wzorce SEO "
                    "podstron”) wstawionego w ten wzorzec ogólny."
                ),
            },
        ),
        (
            "Obraz do udostępnień i ikona strony",
            {"fields": ("share_image", "favicon")},
        ),
        (
            "Widoczność w wyszukiwarkach",
            {"fields": ("noindex", "google_site_verification", "robots_extra")},
        ),
        (
            "Zamiana obrazów na WebP",
            {
                "fields": ("image_webp_quality", "image_max_dimension", "image_lossless"),
                "description": (
                    "Dotyczy wszystkich obrazów wgrywanych do portalu — i przez redakcję, "
                    "i przez klientów w kreatorze ogłoszenia. Zmiana obowiązuje od "
                    "następnego wgrania; obrazy już zapisane zostają nietknięte."
                ),
            },
        ),
    )

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: object = None) -> bool:
        return False


@admin.register(SeoTemplate)
class SeoTemplateAdmin(ModelAdmin):
    """Wzorce tytułów i opisów poszczególnych sekcji portalu.

    Kluczy nie da się dodawać ani usuwać z panelu — każdy musi mieć odpowiednik
    w kodzie, inaczej byłby wzorcem, którego nic nie używa. Treść wzorców jest
    w pełni edytowalna i to ona decyduje, jak portal wygląda w wynikach wyszukiwania.
    """

    list_display = ("label", "title_pattern", "placeholders")
    list_editable = ("title_pattern",)
    search_fields = ("label", "title_pattern", "description_pattern")
    readonly_fields = ("label", "key", "placeholders")
    fields = ("label", "key", "placeholders", "title_pattern", "description_pattern")

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: object = None) -> bool:
        return False


@admin.register(CookieCategory)
class CookieCategoryAdmin(SortowalnyAdminMixin, ModelAdmin):
    """Kategorie plików cookie pokazywane w okienku zgody.

    Klucz jest nieedytowalny po utworzeniu: zapisane zgody wskazują właśnie na
    niego, więc jego zmiana unieważniłaby zgody wszystkich czytelników.
    """

    list_display = ("name", "key", "is_required", "order", "is_active")
    list_editable = ("is_active",)
    list_filter = ("is_required", "is_active")
    search_fields = ("name", "key", "description")

    def get_readonly_fields(
        self, request: HttpRequest, obj: CookieCategory | None = None
    ) -> tuple[str, ...]:
        return ("key",) if obj is not None else ()


@admin.register(NewsletterSubscriber)
class NewsletterSubscriberAdmin(ModelAdmin):
    """Adresy zapisane na newsletter."""

    list_display = ("email", "is_active", "created_at")
    list_filter = ("is_active",)
    search_fields = ("email",)
    readonly_fields = ("created_at", "updated_at")

    def has_add_permission(self, request: HttpRequest) -> bool:
        """Zapisu dokonuje czytelnik ze stopki, nie administrator za niego."""
        return False


@admin.register(ModerationSettings)
class ModerationSettingsAdmin(ModelAdmin):
    """Które treści od klientów wymagają zatwierdzenia przed pokazaniem na portalu."""

    fieldsets = (
        (
            "Zatwierdzanie treści od klientów",
            {
                "fields": (
                    "listings_require_review",
                    "events_require_review",
                    "forum_threads_require_review",
                    "forum_replies_require_review",
                    "reviews_require_review",
                    "comments_require_review",
                ),
                "description": (
                    "Włączony przełącznik znaczy: treść czeka w „Zatwierdzaniu treści”, "
                    "aż ktoś podejmie decyzję. Wyłączenie dotyczy tylko treści dodanych "
                    "później — to, co już czeka w kolejce, dalej czeka."
                ),
            },
        ),
    )

    def has_delete_permission(self, request: HttpRequest, obj: object = None) -> bool:
        """Konfiguracji nie usuwamy — jest jedna i musi istnieć."""
        return False
