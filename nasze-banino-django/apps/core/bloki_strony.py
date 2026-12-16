"""Działy strony głównej — co się na niej pokazuje, w jakiej kolejności i ile.

Rozkaz Szymona z 2026-08-03: „na naszemiasto czy trojmiasto na stronie głównej jest
więcej, u nas ona jest krótka. Trzeba dorobić kategorie, oczywiście z obsługą również
w panelu, abyśmy mogli tym w pełni zarządzać".

Strona główna była wcześniej wpisana w szablon: kolejność sekcji, ich nagłówki i liczba
pozycji siedziały w HTML-u. Zmiana czegokolwiek wymagała wejścia w kod, czyli łamała
zasadę z `CLAUDE.md` — każda funkcjonalność ma dać się ustawić z panelu.

Teraz każdy dział to rekord `BlokStronyGlownej`: można go wyłączyć, przestawić
przeciąganiem, zmienić mu nagłówek i liczbę pozycji. **Zachowanie** działu (skąd bierze
dane i jak wygląda) mieszka tutaj, w rejestrze — bo tego z panelu ustawić się nie da
i nie powinno.

Dokładanie działu: dopisz `RodzajBloku` do `RODZAJE`, zrób szablon w
`templates/includes/bloki/` i dopisz rekord w seederze oraz w migracji danych.
Pilnuje tego test `tests/test_bloki_strony.py` — bez szablonu albo bez wpisu w seederze
nie przejdzie.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from django.urls import reverse

from apps.core.features import Feature


@dataclass(frozen=True)
class RodzajBloku:
    """Opis jednego rodzaju działu strony głównej.

    `dane` dostaje limit i zwraca gotową listę pozycji. `feature` decyduje, czy dział
    w ogóle się pokazuje — dzięki temu wyłączenie modułu w panelu (np. forum) zabiera
    go także ze strony głównej i nie ma dwóch miejsc do pamiętania.
    """

    kod: str
    etykieta: str
    szablon: str
    #: Gdzie dział stoi na stronie. `glowna` — szeroka kolumna z lewej, `boczna` — węższy
    #: pasek z prawej, `pelna` — własna sekcja na całą szerokość. Strefa jest częścią
    #: **projektu działu**, nie decyzją redakcyjną: szablon jest napisany pod konkretną
    #: szerokość i przestawienie go w inne miejsce dałoby rozjechany układ. W panelu
    #: widać ją jako informację, żeby administrator rozumiał, co gdzie ustawia.
    strefa: str
    feature: Feature
    domyslny_naglowek: str
    domyslna_liczba: int
    #: Skąd wziąć pozycje. Wołane leniwie, przy budowaniu strony. Drugi argument to
    #: identyfikatory artykułów, które stoją już na czole strony — dział wiadomości ma
    #: ich nie powtarzać, bo ta sama wiadomość dwa razy na jednym ekranie wygląda
    #: na usterkę. Działy o innej treści ten argument pomijają.
    dane: Callable[[int, frozenset[int]], Sequence[Any]]
    #: Nazwa trasy „zobacz wszystkie". Pusta, gdy dział nie ma swojej podstrony.
    trasa_wiecej: str = ""
    #: Podpis odnośnika „zobacz wszystkie", gdy ma być inny niż „Wszystkie".
    etykieta_wiecej: str = ""
    #: Dział na ciemnym tle — szablon nagłówka sekcji potrzebuje o tym wiedzieć.
    na_ciemnym: bool = False


def _wiadomosci(limit: int, bez: frozenset[int]) -> Sequence[Any]:
    """Najnowsze wiadomości, **bez tych z czoła strony**.

    Bez tego wykluczenia czoło i pierwszy dział pokazywały te same cztery wiadomości
    jedna pod drugą — a redakcja wyróżniła je właśnie po to, żeby stały wyżej.
    """
    from apps.news.models import Article, ArticleSection

    return list(
        Article.objects.na_listach()
        .filter(section=ArticleSection.NEWS)
        .exclude(pk__in=bez)
        .select_related("category")[:limit]
    )


def _najczesciej_czytane(limit: int, bez: frozenset[int]) -> Sequence[Any]:
    """Najchętniej czytane wiadomości — po liczbie odsłon, nie po dacie.

    Osobne zapytanie, a nie sortowanie listy z działu „Wiadomości": tam wchodzi tylko
    kilka najnowszych, a najczęściej czytany tekst może być z zeszłego miesiąca.
    """
    from apps.news.models import Article, ArticleSection

    return list(
        Article.objects.na_listach()
        .filter(section=ArticleSection.NEWS)
        .select_related("category")
        .order_by("-view_count", "-published_at")[:limit]
    )


def _wydarzenia(limit: int, bez: frozenset[int]) -> Sequence[Any]:
    from apps.events.models import Event

    return list(Event.objects.published().select_related("category")[:limit])


def _sport(limit: int, bez: frozenset[int]) -> Sequence[Any]:
    from apps.news.models import Article, ArticleSection

    return list(
        Article.objects.na_listach()
        .filter(section=ArticleSection.SPORT)
        .select_related("category")[:limit]
    )


def _ogloszenia(limit: int, bez: frozenset[int]) -> Sequence[Any]:
    from apps.listings.models import Listing

    return list(
        Listing.objects.visible()
        .promoted_first()
        .prefetch_related("photos", "categories")[:limit]
    )


def _firmy(limit: int, bez: frozenset[int]) -> Sequence[Any]:
    """Firmy z katalogu — najlepiej oceniane pierwsze, potem po nazwie.

    Ocena jest liczona z opinii, więc sortujemy w Pythonie: pole w bazie by kłamało
    przy każdej nowej opinii, a katalog ma kilkadziesiąt wpisów, nie kilkadziesiąt
    tysięcy. Firmy bez ani jednej opinii idą na koniec, nie na początek.
    """
    from apps.directory.models import Business

    firmy = list(
        Business.objects.filter(is_published=True)
        .select_related("category")
        .prefetch_related("reviews")
    )
    firmy.sort(key=lambda f: (-f.rating_count, -float(f.rating_average), f.name))
    return firmy[:limit]


def _forum(limit: int, bez: frozenset[int]) -> Sequence[Any]:
    from apps.forum.models import Thread

    return list(
        Thread.objects.zaakceptowane().select_related("category", "author")[:limit]
    )


def _galeria(limit: int, bez: frozenset[int]) -> Sequence[Any]:
    from apps.gallery.models import Album

    return list(Album.objects.published()[:limit])


#: Strefy strony głównej w kolejności rysowania.
STREFY: tuple[str, ...] = ("glowna", "boczna", "pelna")

#: Nazwy stref dla panelu.
NAZWY_STREF: dict[str, str] = {
    "glowna": "kolumna główna",
    "boczna": "pasek z prawej",
    "pelna": "cała szerokość",
}

#: Wszystkie rodzaje działów. Kolejność tutaj to kolejność **domyślna** przy zakładaniu
#: portalu; potem rozstrzyga pole `order` rekordu, które administrator ustawia
#: przeciąganiem.
RODZAJE: dict[str, RodzajBloku] = {
    "wiadomosci": RodzajBloku(
        kod="wiadomosci",
        strefa="glowna",
        etykieta="Wiadomości lokalne",
        szablon="includes/bloki/wiadomosci.html",
        feature=Feature.NEWS,
        domyslny_naglowek="Wiadomości lokalne",
        domyslna_liczba=6,
        dane=_wiadomosci,
        trasa_wiecej="news:list",
    ),
    "wydarzenia": RodzajBloku(
        kod="wydarzenia",
        strefa="pelna",
        etykieta="Nadchodzące wydarzenia",
        szablon="includes/bloki/wydarzenia.html",
        feature=Feature.EVENTS,
        domyslny_naglowek="Nadchodzące wydarzenia",
        domyslna_liczba=3,
        dane=_wydarzenia,
        trasa_wiecej="events:list",
        etykieta_wiecej="Pełny kalendarz",
        na_ciemnym=True,
    ),
    "najczesciej_czytane": RodzajBloku(
        kod="najczesciej_czytane",
        strefa="boczna",
        etykieta="Najczęściej czytane",
        szablon="includes/bloki/najczesciej_czytane.html",
        feature=Feature.NEWS,
        domyslny_naglowek="Najczęściej czytane",
        domyslna_liczba=5,
        dane=_najczesciej_czytane,
        trasa_wiecej="news:list",
    ),
    "sport": RodzajBloku(
        kod="sport",
        strefa="pelna",
        etykieta="Sport",
        szablon="includes/bloki/sport.html",
        feature=Feature.SPORT,
        domyslny_naglowek="Sport",
        domyslna_liczba=3,
        dane=_sport,
        trasa_wiecej="sport:list",
    ),
    "ogloszenia": RodzajBloku(
        kod="ogloszenia",
        strefa="pelna",
        etykieta="Ogłoszenia",
        szablon="includes/bloki/ogloszenia.html",
        feature=Feature.LISTINGS,
        domyslny_naglowek="Ogłoszenia mieszkańców",
        domyslna_liczba=6,
        dane=_ogloszenia,
        trasa_wiecej="listings:list",
    ),
    "firmy": RodzajBloku(
        kod="firmy",
        strefa="pelna",
        etykieta="Firmy i usługi",
        szablon="includes/bloki/firmy.html",
        feature=Feature.DIRECTORY,
        domyslny_naglowek="Firmy i usługi z Banina",
        domyslna_liczba=3,
        dane=_firmy,
        trasa_wiecej="directory:list",
        etykieta_wiecej="Cały katalog",
    ),
    "forum": RodzajBloku(
        kod="forum",
        strefa="boczna",
        etykieta="Forum mieszkańców",
        szablon="includes/bloki/forum.html",
        feature=Feature.FORUM,
        domyslny_naglowek="O czym mówi Banino",
        domyslna_liczba=4,
        dane=_forum,
        trasa_wiecej="forum:list",
        etykieta_wiecej="Całe forum",
    ),
    "galeria": RodzajBloku(
        kod="galeria",
        strefa="pelna",
        etykieta="Galeria",
        szablon="includes/bloki/galeria.html",
        feature=Feature.GALLERY,
        domyslny_naglowek="Banino na zdjęciach",
        domyslna_liczba=3,
        dane=_galeria,
        trasa_wiecej="gallery:list",
    ),
}


def wybor_rodzajow() -> list[tuple[str, str]]:
    """Lista wyboru dla pola `rodzaj` w panelu."""
    return [(rodzaj.kod, rodzaj.etykieta) for rodzaj in RODZAJE.values()]


def zbierz(
    wlaczone: dict[str, bool], z_czola: frozenset[int] = frozenset()
) -> dict[str, list[dict[str, Any]]]:
    """Buduje działy strony głównej, pogrupowane po strefach.

    Zwraca słownik `strefa → lista działów`, bo szablon rysuje trzy różne miejsca:
    szeroką kolumnę, pasek z prawej i sekcje na całą szerokość pod nimi.

    Pomija działy wyłączone w panelu, działy nieznanego rodzaju (mogły zostać po
    usunięciu kodu) i takie, które nie mają ani jednej pozycji — puste nagłówki
    z niczym pod spodem wyglądają na awarię portalu.
    """
    from apps.core.models import BlokStronyGlownej

    gotowe: dict[str, list[dict[str, Any]]] = {strefa: [] for strefa in STREFY}
    for rekord in BlokStronyGlownej.objects.filter(is_active=True):
        rodzaj = RODZAJE.get(rekord.rodzaj)
        if rodzaj is None or not wlaczone.get(rodzaj.feature, False):
            continue
        pozycje = rodzaj.dane(rekord.liczba_pozycji, z_czola)
        if not pozycje:
            continue
        gotowe[rodzaj.strefa].append(
            {
                "kod": rodzaj.kod,
                "szablon": rodzaj.szablon,
                "naglowek": rekord.naglowek or rodzaj.domyslny_naglowek,
                "pozycje": pozycje,
                "adres_wiecej": reverse(rodzaj.trasa_wiecej) if rodzaj.trasa_wiecej else "",
                "etykieta_wiecej": rodzaj.etykieta_wiecej,
                "na_ciemnym": rodzaj.na_ciemnym,
            }
        )
    return gotowe
