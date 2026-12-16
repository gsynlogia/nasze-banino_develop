"""Dane strukturalne JSON-LD dla wyszukiwarek (schema.org).

To jest ta część SEO, która nie zmienia niczego dla czytelnika, a bardzo dużo dla
wyszukiwarki: opisuje wprost, **czym** jest treść na stronie. Ogłoszenie z ceną
i miejscowością opisane jako `Product` z `Offer` może pokazać się w wynikach z ceną,
wydarzenie z datą — w kalendarzu wyników, firma z oceną — z gwiazdkami.

Wychodzi jako `application/ld+json`, czyli dane, nie skrypt wykonywalny — polityka
bezpieczeństwa treści tego nie dotyczy.

Zasada: podajemy wyłącznie to, co portal naprawdę wie. Zmyślony `priceCurrency`
albo wystawiona z powietrza ocena to w oczach Google dane wprowadzające w błąd,
a za to karze mocniej niż za brak danych strukturalnych.
"""

from __future__ import annotations

import json
import re
from decimal import Decimal, InvalidOperation

from django.http import HttpRequest
from django.utils.html import strip_tags

#: Waluta portalu. Wszystkie ceny w ogłoszeniach są w złotych.
WALUTA = "PLN"


def _adres(request: HttpRequest, sciezka: str) -> str:
    """Bezwzględny adres — dane strukturalne nie przyjmują adresów względnych."""
    from .seo import adres_bazowy

    if sciezka.startswith("http"):
        return sciezka
    return f"{adres_bazowy(request)}{sciezka}"


#: Znaki, którymi dałoby się wyjść z bloku `<script>`, zamieniane na sekwencje JSON.
#: `json.dumps` sam tego **nie robi** — zabezpiecza cudzysłowy, ale `<` i `>` przepuszcza.
#: Bez tej podmiany ogłoszenie o tytule `</script><script>alert(1)</script>` wykonywałoby
#: kod na stronie każdego, kto je otworzy. Złapał to test penetracyjny XSS.
UCIECZKI_HTML = {"<": "\\u003c", ">": "\\u003e", "&": "\\u0026", "\u2028": "\\u2028", "\u2029": "\\u2029"}


def _zapisz(dane: dict[str, object]) -> str:
    """Zamienia strukturę na JSON bezpieczny do wstawienia w blok `<script>`.

    `ensure_ascii=False` zostawia polskie znaki jak są — Google czyta UTF-8, a wersja
    z sekwencjami ucieczki jest tylko dłuższa i nieczytelna przy diagnozowaniu. Znaki
    groźne dla HTML zamieniamy osobno, patrz `UCIECZKI_HTML`.
    """
    tekst = json.dumps(dane, ensure_ascii=False, separators=(",", ":"))
    for znak, ucieczka in UCIECZKI_HTML.items():
        tekst = tekst.replace(znak, ucieczka)
    return tekst


def _opis(tekst: str, maks: int = 300) -> str:
    """Czysty tekst opisu, bez znaczników i bez nadmiaru."""
    czysty = re.sub(r"\s+", " ", strip_tags(tekst)).strip()
    return czysty[:maks]


def cena_liczbowa(etykieta: str) -> Decimal | None:
    """Wyciąga liczbę z etykiety ceny („1 200 zł" → 1200).

    Zwraca `None` dla „Do uzgodnienia" i wszystkiego, w czym nie ma liczby —
    wtedy nie podajemy ceny wcale, zamiast podawać zero, które znaczyłoby „gratis".
    """
    surowe = re.sub(r"[^\d,.]", "", etykieta or "").replace(",", ".")
    if not surowe or surowe.count(".") > 1:
        return None
    try:
        wartosc = Decimal(surowe)
    except InvalidOperation:
        return None
    return wartosc if wartosc > 0 else None


def organizacja(request: HttpRequest) -> dict[str, object]:
    """Opis wydawcy — ten sam dla wszystkich treści portalu."""
    from .services import site_settings

    portal = site_settings()
    return {
        "@type": "NewsMediaOrganization",
        "name": portal.site_name,
        "url": _adres(request, "/"),
        "email": portal.contact_email,
        "telephone": portal.contact_phone,
        "address": portal.contact_address,
    }


def artykul_jsonld(request: HttpRequest, artykul: object) -> str:
    """Dane strukturalne artykułu (`NewsArticle`)."""
    dane: dict[str, object] = {
        "@context": "https://schema.org",
        "@type": "NewsArticle",
        "headline": artykul.title,
        "description": _opis(artykul.excerpt or artykul.title),
        "datePublished": artykul.published_at.isoformat(),
        "dateModified": artykul.updated_at.isoformat(),
        "mainEntityOfPage": _adres(request, artykul.get_absolute_url()),
        "publisher": organizacja(request),
        "inLanguage": "pl-PL",
    }
    if getattr(artykul, "author", ""):
        dane["author"] = {"@type": "Person", "name": artykul.author}
    if getattr(artykul, "display_image", ""):
        dane["image"] = _adres(request, artykul.display_image)
    if getattr(artykul.category, "name", ""):
        dane["articleSection"] = artykul.category.name
    return _zapisz(dane)


def ogloszenie_jsonld(request: HttpRequest, listing: object) -> str:
    """Dane strukturalne ogłoszenia (`Product` z ofertą).

    Cenę podajemy tylko wtedy, gdy da się ją odczytać jako liczbę. „Do uzgodnienia"
    zostaje bez oferty — lepiej nie podać ceny niż podać nieprawdziwą.
    """
    dane: dict[str, object] = {
        "@context": "https://schema.org",
        "@type": "Product",
        "name": listing.title,
        "description": _opis(listing.description),
        "url": _adres(request, listing.get_absolute_url()),
        "category": ", ".join(k.name for k in listing.categories.all()) or "Ogłoszenia",
    }
    zdjecia = [
        _adres(request, zdjecie.display_image)
        for zdjecie in listing.photos.all()
        if zdjecie.display_image
    ]
    if zdjecia:
        dane["image"] = zdjecia

    cena = cena_liczbowa(listing.price_label)
    if cena is not None:
        dane["offers"] = {
            "@type": "Offer",
            "price": str(cena),
            "priceCurrency": WALUTA,
            "availability": "https://schema.org/InStock",
            "url": _adres(request, listing.get_absolute_url()),
            "areaServed": listing.location,
        }
    return _zapisz(dane)


def wydarzenie_jsonld(request: HttpRequest, wydarzenie: object) -> str:
    """Dane strukturalne wydarzenia (`Event`)."""
    dane: dict[str, object] = {
        "@context": "https://schema.org",
        "@type": "Event",
        "name": wydarzenie.title,
        "description": _opis(wydarzenie.description),
        "startDate": wydarzenie.starts_at.isoformat(),
        "url": _adres(request, wydarzenie.get_absolute_url()),
        "eventStatus": "https://schema.org/EventScheduled",
        "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode",
        "organizer": organizacja(request),
    }
    if wydarzenie.location:
        dane["location"] = {
            "@type": "Place",
            "name": wydarzenie.location,
            "address": wydarzenie.location,
        }
    if getattr(wydarzenie, "ends_at", None):
        dane["endDate"] = wydarzenie.ends_at.isoformat()
    return _zapisz(dane)


def firma_jsonld(request: HttpRequest, firma: object) -> str:
    """Dane strukturalne wizytówki firmy (`LocalBusiness`).

    Ocenę dołączamy dopiero wtedy, gdy firma ma choć jedną opinię. `aggregateRating`
    bez opinii jest w wytycznych Google traktowany jako dane nieprawdziwe.
    """
    dane: dict[str, object] = {
        "@context": "https://schema.org",
        "@type": "LocalBusiness",
        "name": firma.name,
        "description": _opis(firma.description),
        "url": _adres(request, firma.get_absolute_url()),
    }
    if firma.address:
        dane["address"] = {"@type": "PostalAddress", "streetAddress": firma.address}
    if getattr(firma, "phone", ""):
        dane["telephone"] = firma.phone
    if getattr(firma, "website", ""):
        dane["sameAs"] = firma.website
    if getattr(firma, "display_image", ""):
        dane["image"] = _adres(request, firma.display_image)
    if firma.rating_count:
        dane["aggregateRating"] = {
            "@type": "AggregateRating",
            "ratingValue": f"{firma.rating_average:.1f}",
            "reviewCount": firma.rating_count,
            "bestRating": "5",
            "worstRating": "1",
        }
    return _zapisz(dane)
