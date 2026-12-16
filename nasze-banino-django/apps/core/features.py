"""Rejestr funkcjonalności portalu, które da się włączyć i wyłączyć z panelu.

Rejestr jest **jedynym** źródłem prawdy o istniejących flagach. Panel administratora
pozwala je przełączać, ale nie wymyślać nowych — dzięki temu żadna flaga nie zostaje
osierocona i każda ma w kodzie miejsce, które ją sprawdza.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class FeatureDefinition:
    """Opis jednej przełączalnej funkcjonalności."""

    key: str
    label: str
    description: str
    default_enabled: bool
    group: str


class Feature:
    """Klucze flag — używane w kodzie zamiast literałów tekstowych."""

    NEWS = "news"
    SPORT = "sport"
    EVENTS = "events"
    LISTINGS = "listings"
    DIRECTORY = "directory"
    FORUM = "forum"
    GALLERY = "gallery"
    SEARCH = "search"
    WEATHER = "weather"
    TICKER = "ticker"
    ACCESSIBILITY = "accessibility"
    MAPS = "maps"
    BANNERS = "banners"
    REGISTRATION = "registration"
    BUSINESS_RATINGS = "business_ratings"
    LISTING_PHOTOS = "listing_photos"
    PREMIUM_PACKAGES = "premium_packages"
    PAYMENTS_TPAY = "payments_tpay"
    PAYMENTS_BANK_TRANSFER = "payments_bank_transfer"


FEATURES: tuple[FeatureDefinition, ...] = (
    FeatureDefinition(
        key=Feature.NEWS,
        label="Aktualności",
        description="Sekcja wiadomości wraz ze stronami artykułów.",
        default_enabled=True,
        group="Treść",
    ),
    FeatureDefinition(
        key=Feature.SPORT,
        label="Sport",
        description="Sekcja sportowa: artykuły, tabela ligowa i terminarz.",
        default_enabled=True,
        group="Treść",
    ),
    FeatureDefinition(
        key=Feature.EVENTS,
        label="Kalendarz imprez",
        description="Kalendarz wydarzeń wraz ze stronami szczegółów.",
        default_enabled=True,
        group="Treść",
    ),
    FeatureDefinition(
        key=Feature.GALLERY,
        label="Galeria",
        description="Albumy zdjęć z podglądem pełnoekranowym.",
        default_enabled=True,
        group="Treść",
    ),
    FeatureDefinition(
        key=Feature.DIRECTORY,
        label="Katalog firm",
        description="Baza lokalnych firm z danymi kontaktowymi.",
        default_enabled=True,
        group="Społeczność",
    ),
    FeatureDefinition(
        key=Feature.BUSINESS_RATINGS,
        label="Oceny firm",
        description="Możliwość oceniania firm w katalogu przez zalogowanych klientów.",
        default_enabled=True,
        group="Społeczność",
    ),
    FeatureDefinition(
        key=Feature.FORUM,
        label="Forum",
        description="Forum dyskusyjne mieszkańców: wątki i odpowiedzi.",
        default_enabled=True,
        group="Społeczność",
    ),
    FeatureDefinition(
        key=Feature.LISTINGS,
        label="Ogłoszenia",
        description="Ogłoszenia drobne wraz z dodawaniem przez klientów.",
        default_enabled=True,
        group="Ogłoszenia",
    ),
    FeatureDefinition(
        key=Feature.LISTING_PHOTOS,
        label="Zdjęcia w ogłoszeniach",
        description="Załączanie zdjęć do ogłoszeń.",
        default_enabled=True,
        group="Ogłoszenia",
    ),
    FeatureDefinition(
        key=Feature.PREMIUM_PACKAGES,
        label="Pakiety płatne",
        description=(
            "Cały moduł pakietów premium. Wyłączony — portal działa w 100% "
            "bezpłatnie, każde ogłoszenie dostaje pakiet darmowy."
        ),
        # Domyślnie włączony, bo szablon portalu pokazuje wybór pakietów przy
        # dodawaniu ogłoszenia. Jeden przełącznik w panelu robi z portalu
        # serwis w całości bezpłatny.
        default_enabled=True,
        group="Ogłoszenia",
    ),
    FeatureDefinition(
        key=Feature.PAYMENTS_TPAY,
        label="Płatności online (Tpay)",
        description="Płatność za pakiet przez bramkę Tpay.",
        default_enabled=True,
        group="Płatności",
    ),
    FeatureDefinition(
        key=Feature.PAYMENTS_BANK_TRANSFER,
        label="Przelew tradycyjny",
        description="Płatność zwykłym przelewem na dane bankowe z panelu.",
        default_enabled=True,
        group="Płatności",
    ),
    FeatureDefinition(
        key=Feature.SEARCH,
        label="Wyszukiwarka",
        description="Wyszukiwanie po wiadomościach, firmach i ogłoszeniach.",
        default_enabled=True,
        group="Portal",
    ),
    FeatureDefinition(
        key=Feature.REGISTRATION,
        label="Rejestracja klientów",
        description="Zakładanie nowych kont klienckich z formularza na stronie.",
        default_enabled=True,
        group="Portal",
    ),
    FeatureDefinition(
        key=Feature.WEATHER,
        label="Pogoda",
        description="Widżet pogodowy w nagłówku (Open-Meteo, bez klucza API).",
        default_enabled=True,
        group="Portal",
    ),
    FeatureDefinition(
        key=Feature.TICKER,
        label="Pasek informacyjny",
        description="Przewijany pasek najnowszych wiadomości pod nagłówkiem.",
        default_enabled=True,
        group="Portal",
    ),
    FeatureDefinition(
        key=Feature.MAPS,
        label="Mapy",
        description=(
            "Mapa na wizytówce firmy, w wydarzeniu i w ogłoszeniu oraz podpowiedzi "
            "adresu w formularzach. Dostawcę map (dziś OpenStreetMap) zmienia się "
            "w „Konfiguracja map”, bez dotykania kodu."
        ),
        default_enabled=True,
        group="Portal",
    ),
    FeatureDefinition(
        key=Feature.ACCESSIBILITY,
        label="Ustawienia dostępności",
        description=(
            "Panel czytelnika: rozmiar tekstu, wzmocniony kontrast, motyw jasny "
            "lub ciemny. Wyłączenie zabiera czytelnikom te ustawienia — portal "
            "wraca wtedy do jednego, jasnego wyglądu."
        ),
        default_enabled=True,
        group="Portal",
    ),
    FeatureDefinition(
        key=Feature.BANNERS,
        label="Banery reklamowe",
        description="Miejsca reklamowe: belka, prostokąt i pół strony.",
        default_enabled=True,
        group="Portal",
    ),
)

FEATURES_BY_KEY: dict[str, FeatureDefinition] = {item.key: item for item in FEATURES}
