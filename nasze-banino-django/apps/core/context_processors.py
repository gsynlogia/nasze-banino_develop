"""Dane wspólne dla wszystkich szablonów: konfiguracja portalu i nawigacja.

Nawigacja jest budowana z flag funkcjonalności, więc wyłączenie sekcji w panelu
usuwa ją też z menu — bez ręcznego poprawiania szablonu w dwóch miejscach.
"""

from __future__ import annotations

from dataclasses import dataclass

from django.http import HttpRequest

from .dostepnosc import DOMYSLNE, KONTRASTY, MOTYWY
from .dostepnosc import odczytaj as odczytaj_dostepnosc
from .features import Feature
from .services import site_settings as load_site_settings
from .weather import IKONY_POGODY, WeatherReading, current_weather


@dataclass(frozen=True, slots=True)
class NavItem:
    """Pozycja menu głównego.

    `section_prefix` to przedrostek adresu całego działu. Dzięki niemu pozycja
    zostaje podświetlona także na stronach szczegółów — w szablonie React robiła
    to mapa `PAGE_SECTION`, a wcześniejsze porównywanie ściętych adresów
    na stronach szczegółów nigdy nie trafiało.
    """

    label: str
    url_name: str
    feature: str
    section_prefix: str


@dataclass(frozen=True, slots=True)
class SocialLink:
    """Kwadrat z odnośnikiem do profilu w stopce.

    Kolor podświetlenia jest inny dla każdego serwisu — 1:1 z szablonem — więc
    jedzie razem z adresem, a nie jako cztery kopie tego samego kawałka szablonu.

    `icon` to nazwa godła z rejestru Simple Icons. Stały tu wcześniej kody
    literowe (`fb`, `ig`, `yt`, `tw`) — nikt nie czyta „tw” jako „X”.
    """

    icon: str
    title: str
    url: str
    hover_class: str


#: Adres strony z polityką ciasteczek. Seeder zakłada ją pod tym właśnie adresem.
COOKIE_POLICY_SLUG = "polityka-cookies"

NAV_ITEMS: tuple[NavItem, ...] = (
    NavItem("Wiadomości", "core:home", Feature.NEWS, "/aktualnosci/"),
    NavItem("Firmy i usługi", "directory:list", Feature.DIRECTORY, "/firmy/"),
    NavItem("Kalendarz", "events:list", Feature.EVENTS, "/wydarzenia/"),
    NavItem("Ogłoszenia", "listings:list", Feature.LISTINGS, "/ogloszenia/"),
    NavItem("Sport", "sport:list", Feature.SPORT, "/sport/"),
    NavItem("Forum", "forum:list", Feature.FORUM, "/forum/"),
    NavItem("Galeria", "gallery:list", Feature.GALLERY, "/galeria/"),
)


def active_nav_label(path: str) -> str:
    """Zwraca etykietę działu, w którym jesteśmy — także na stronie szczegółów."""
    for item in NAV_ITEMS:
        if path.startswith(item.section_prefix):
            return item.label
    if path == "/":
        return "Wiadomości"
    return ""


def site_settings(request: HttpRequest) -> dict[str, object]:
    """Wystawia singleton konfiguracji, mapę flag i odczyt pogody."""
    reading: WeatherReading | None = None
    if request.features.get(Feature.WEATHER, False):
        reading = current_weather()
    return {
        "site": load_site_settings(),
        "features": request.features,
        "weather": reading,
        # Wszystkie ikony, jakie widżet pogody może pokazać. Przeglądarka odświeża
        # odczyt bez przeładowania strony i przełącza widoczność gotowych kształtów,
        # zamiast wstawiać znaczniki z odpowiedzi HTTP.
        "weather_icons": IKONY_POGODY if reading is not None else (),
    }


def seo_glowne(request: HttpRequest) -> dict[str, object]:
    """Dane SEO potrzebne w nagłówku KAŻDEJ podstrony, także tej bez `SeoMixin`.

    Ikona strony i kod weryfikacyjny Google nie zależą od tego, co jest na podstronie,
    więc nie ma powodu, żeby każdy widok je podawał. Reszta danych SEO (tytuł, opis,
    kanonikal) powstaje w widoku, bo zależy od treści.
    """
    from .models import SeoSettings

    config = SeoSettings.load()
    return {
        "seo_favicon_url": config.favicon.url if config.favicon else "",
        "seo_google_verification": config.google_site_verification,
    }


def dostepnosc(request: HttpRequest) -> dict[str, object]:
    """Ustawienia czytania i listy możliwości do panelu dostępności.

    Listy kontrastów i motywów idą z Pythona, a nie z szablonu — po to, żeby
    dołożenie możliwości było zmianą w jednym miejscu.

    Listy skal tu nie ma świadomie: panel zmienia rozmiar krokiem („mniejsza",
    „większa"), a krok liczy serwer. Wystawianie tu całej listy oznaczałoby
    wartość, której nikt nie czyta.
    """
    # Wyłączenie funkcjonalności musi **zdjąć** zapisane ustawienia, a nie tylko
    # schować panel: ciasteczko jest `HttpOnly`, więc czytelnik nie miałby już czym
    # wrócić do jasnego motywu. Portal wraca wtedy do jednego wyglądu — dokładnie
    # tak, jak obiecuje opis flagi w panelu.
    wlaczone = request.features.get(Feature.ACCESSIBILITY, False)
    return {
        "dostepnosc": odczytaj_dostepnosc(request) if wlaczone else DOMYSLNE,
        "dostepnosc_kontrasty": KONTRASTY,
        "dostepnosc_motywy": MOTYWY,
    }


def mapa(request: HttpRequest) -> dict[str, object]:
    """Konfiguracja map dla szablonów.

    Nazwa ogólna, bo szablon ma wiedzieć „mapa", a nie „OpenStreetMap" — dostawcę
    zmienia się w panelu. Konfiguracja idzie do szablonu tylko wtedy, gdy mapy są
    włączone; przy wyłączonej funkcjonalności `map_config` jest `None` i szablony
    po prostu nie rysują mapy.
    """
    from .models import MapSettings

    if not request.features.get(Feature.MAPS, False):
        return {"map_config": None}
    return {"map_config": MapSettings.load()}


def cookie_consent(request: HttpRequest) -> dict[str, object]:
    """Stan zgody na ciasteczka i kategorie do okna ustawień.

    Pasek zgody jest częścią szkieletu strony, więc musi być dostępny na każdym
    widoku — dokładanie go w każdym widoku osobno skończyłoby się tym, że gdzieś
    by go zabrakło.
    """
    from .consent import read_consent
    from .models import CookieCategory

    from .models import InfoPage

    state = read_consent(request)
    return {
        "cookie_consent": state,
        "cookie_categories": list(CookieCategory.objects.filter(is_active=True)),
        # Odnośnik do polityki podajemy wprost, a nie zgadujemy po nazwie strony
        # w pętli po stopce. Gdy strony nie ma, pasek po prostu jej nie linkuje.
        "cookie_policy_page": InfoPage.objects.published()
        .filter(slug=COOKIE_POLICY_SLUG)
        .first(),
    }


def navigation(request: HttpRequest) -> dict[str, object]:
    """Zwraca pozycje menu i treść paska pilnych informacji.

    Pasek jest częścią szkieletu strony, więc jego treść musi być dostępna na każdym
    widoku — inaczej trzeba by ją dokładać w każdym widoku osobno.
    """
    from apps.news.models import Article, ArticleSection

    enabled = request.features
    ticker_articles: list[object] = []
    if enabled.get(Feature.TICKER, False) and enabled.get(Feature.NEWS, False):
        ticker_articles = list(
            Article.objects.na_listach()
            .filter(section=ArticleSection.NEWS)
            .order_by("-published_at")[:8]
        )
    from .models import InfoPage

    settings_row = load_site_settings()
    return {
        "nav_items": [item for item in NAV_ITEMS if enabled.get(item.feature, False)],
        "ticker_articles": ticker_articles,
        "active_nav_label": active_nav_label(request.path),
        # Stopka pokazuje strony informacyjne z bazy — dodanie strony w panelu
        # dokłada odnośnik bez zmiany szablonu.
        "footer_pages": list(InfoPage.objects.published().filter(show_in_footer=True)),
        "footer_socials": [
            SocialLink("facebook", "Facebook", settings_row.facebook_url, "hover:bg-[#1877F2]"),
            SocialLink("instagram", "Instagram", settings_row.instagram_url, "hover:bg-[#E4405F]"),
            SocialLink("youtube", "YouTube", settings_row.youtube_url, "hover:bg-[#FF0000]"),
            SocialLink("x", "X", settings_row.twitter_url, "hover:bg-black"),
        ],
    }
