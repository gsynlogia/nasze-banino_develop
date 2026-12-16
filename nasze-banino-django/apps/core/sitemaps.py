"""Mapa strony i `robots.txt`.

`django.contrib.sitemaps` był w projekcie wpisany do zainstalowanych aplikacji, ale
nie miał ani jednego adresu — czyli był martwym wpisem. Teraz robi to, do czego służy:
podaje wyszukiwarce pełną listę podstron, które mają być zindeksowane.

Zasada nadrzędna: **do mapy trafia wyłącznie to, co jest publicznie widoczne.**
Ogłoszenie oczekujące na potwierdzenie adresu e-mail albo na zapłatę jest dla gościa
portalu niewidoczne, więc nie może być w mapie — wskazywanie wyszukiwarce adresu,
który odpowiada 404, obniża ocenę całej witryny.
"""

from __future__ import annotations

from datetime import datetime

from django.contrib.sitemaps import Sitemap
from django.db.models import QuerySet
from django.http import HttpRequest, HttpResponse
from django.urls import reverse

from .features import Feature
from .models import InfoPage, SeoSettings
from .services import is_enabled


class BazowaMapa(Sitemap):
    """Wspólne ustawienia wszystkich map: protokół i pusta lista przy wyłączonym dziale."""

    protocol = "https"

    #: Funkcjonalność, od której zależy ten dział portalu.
    wymagana_funkcjonalnosc = ""

    def dostepne(self) -> bool:
        """Czy dział jest w tej chwili włączony w panelu."""
        return not self.wymagana_funkcjonalnosc or is_enabled(self.wymagana_funkcjonalnosc)


class MapaStron(BazowaMapa):
    """Stałe adresy portalu: strona główna, listy działów, strony informacyjne."""

    changefreq = "daily"
    priority = 0.9

    def items(self) -> list[str]:
        nazwy = ["core:home"]
        for funkcjonalnosc, nazwa in (
            (Feature.NEWS, "core:home"),
            (Feature.SPORT, "sport:list"),
            (Feature.EVENTS, "events:list"),
            (Feature.DIRECTORY, "directory:list"),
            (Feature.LISTINGS, "listings:list"),
            (Feature.LISTINGS, "listings:create"),
            (Feature.FORUM, "forum:list"),
            (Feature.GALLERY, "gallery:list"),
        ):
            if is_enabled(funkcjonalnosc) and nazwa not in nazwy:
                nazwy.append(nazwa)
        return nazwy

    def location(self, item: str) -> str:
        return reverse(item)


class MapaArtykulow(BazowaMapa):
    changefreq = "weekly"
    priority = 0.8
    wymagana_funkcjonalnosc = Feature.NEWS

    def items(self) -> QuerySet[object]:
        from apps.news.models import Article

        if not self.dostepne():
            return Article.objects.none()
        return Article.objects.na_listach().order_by("-published_at")

    def lastmod(self, obj: object) -> datetime:
        return obj.updated_at


class MapaOgloszen(BazowaMapa):
    """Wyłącznie ogłoszenia widoczne publicznie — patrz `Listing.objects.visible()`."""

    changefreq = "daily"
    priority = 0.7
    wymagana_funkcjonalnosc = Feature.LISTINGS

    def items(self) -> QuerySet[object]:
        from apps.listings.models import Listing

        if not self.dostepne():
            return Listing.objects.none()
        return Listing.objects.visible().order_by("-published_at")

    def lastmod(self, obj: object) -> datetime:
        return obj.updated_at


class MapaFirm(BazowaMapa):
    changefreq = "monthly"
    priority = 0.6
    wymagana_funkcjonalnosc = Feature.DIRECTORY

    def items(self) -> QuerySet[object]:
        from apps.directory.models import Business

        if not self.dostepne():
            return Business.objects.none()
        return Business.objects.filter(is_published=True)

    def lastmod(self, obj: object) -> datetime:
        return obj.updated_at


class MapaWydarzen(BazowaMapa):
    changefreq = "weekly"
    priority = 0.6
    wymagana_funkcjonalnosc = Feature.EVENTS

    def items(self) -> QuerySet[object]:
        from apps.events.models import Event

        if not self.dostepne():
            return Event.objects.none()
        return Event.objects.published()

    def lastmod(self, obj: object) -> datetime:
        return obj.updated_at


class MapaWatkow(BazowaMapa):
    changefreq = "daily"
    priority = 0.5
    wymagana_funkcjonalnosc = Feature.FORUM

    def items(self) -> QuerySet[object]:
        from apps.forum.models import Thread

        if not self.dostepne():
            return Thread.objects.none()
        return Thread.objects.all()

    def lastmod(self, obj: object) -> datetime:
        return obj.updated_at


class MapaAlbumow(BazowaMapa):
    changefreq = "monthly"
    priority = 0.5
    wymagana_funkcjonalnosc = Feature.GALLERY

    def items(self) -> QuerySet[object]:
        from apps.gallery.models import Album

        if not self.dostepne():
            return Album.objects.none()
        return Album.objects.published()

    def lastmod(self, obj: object) -> datetime:
        return obj.updated_at


class MapaInformacji(BazowaMapa):
    changefreq = "monthly"
    priority = 0.4

    def items(self) -> QuerySet[InfoPage]:
        return InfoPage.objects.published()

    def lastmod(self, obj: InfoPage) -> datetime:
        return obj.updated_at


#: Rejestr map przekazywany widokowi `sitemap`. Klucz staje się częścią adresu.
MAPY = {
    "strony": MapaStron,
    "wiadomosci": MapaArtykulow,
    "ogloszenia": MapaOgloszen,
    "firmy": MapaFirm,
    "wydarzenia": MapaWydarzen,
    "forum": MapaWatkow,
    "galeria": MapaAlbumow,
    "informacje": MapaInformacji,
}


def robots_txt(request: HttpRequest) -> HttpResponse:
    """Wystawia `robots.txt`.

    Panel administratora i panel klienta są zamknięte dla robotów — nie ma tam nic
    do zindeksowania, a próby wejścia tylko zużywają budżet indeksowania witryny.
    Adres mapy strony podajemy wprost, bo to najpewniejsza droga, żeby wyszukiwarka
    ją znalazła.
    """
    from .seo import adres_bazowy

    config = SeoSettings.load()
    wiersze = ["User-agent: *"]
    if config.noindex:
        # Środowisko oznaczone jako nieindeksowane odcinamy w całości — inaczej
        # wersja testowa portalu konkurowałaby w wynikach z wersją prawdziwą.
        wiersze.append("Disallow: /")
    else:
        wiersze += [
            "Disallow: /panel/",
            "Disallow: /konto/",
            "Disallow: /platnosci/",
            "Disallow: /szukaj/",
            "Allow: /",
            "",
            f"Sitemap: {adres_bazowy(request)}{reverse('sitemap')}",
        ]
    dodatkowe = config.robots_extra.strip()
    if dodatkowe:
        wiersze += ["", dodatkowe]
    return HttpResponse("\n".join(wiersze) + "\n", content_type="text/plain; charset=utf-8")
