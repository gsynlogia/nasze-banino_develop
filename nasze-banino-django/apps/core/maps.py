"""Warstwa map portalu — jedno miejsce, w którym siedzi dostawca map.

🔴 **Tu się zmienia dostawcę map.** Cała reszta portalu (szablony, TypeScript,
widoki) mówi „mapa", a nie „OpenStreetMap": pyta o kafle, o geokoder i o punkt,
nie wiedząc, kto je podaje. Wymiana dostawcy — na własny serwer kafli, na Mapbox,
na cokolwiek — to zmiana adresów w `MapSettings` w panelu, a w najgorszym razie
tego jednego pliku. Rozkaz Szymona z 2026-08-02: nazwy mają być ogólne, żeby przy
przyszłej zmianie dało się to znaleźć jednym szukaniem po słowie „map".

Dziś dostawcą jest OpenStreetMap, bo Google Maps jest płatne.

Dlaczego geokoder chodzi przez **nasz** serwer, a nie wprost z przeglądarki:

1. Zasady korzystania z Nominatim wymagają identyfikującego się nadawcy i niskiego
   tempa zapytań. Z przeglądarki nie da się tego pilnować.
2. Zapytania czytelników nie wychodzą do obcego serwisu z ich adresami IP.
3. Odpowiedzi buforujemy, więc te same „Banino" nie pytają zewnętrznej usługi
   po sto razy.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

import requests
from django.core.cache import cache

#: Najkrótsze zapytanie, które ma sens wysyłać do geokodera.
MIN_DLUGOSC_ZAPYTANIA = 3

#: Ile podpowiedzi pokazujemy pod polem adresu.
LIMIT_PODPOWIEDZI = 6

#: Jak długo trzymamy odpowiedź geokodera. Adresy nie zmieniają się co godzinę,
#: a bufor jest głównym sposobem, w jaki portal szanuje limity zewnętrznej usługi.
BUFOR_SEKUND = 24 * 60 * 60

CZAS_OCZEKIWANIA_SEKUND = 6


@dataclass(frozen=True, slots=True)
class MapPlace:
    """Jedno miejsce znalezione przez geokoder."""

    label: str
    latitude: Decimal
    longitude: Decimal


def _klucz_bufora(zapytanie: str) -> str:
    """Klucz bufora — skrót zapytania, bo w kluczu nie może być spacji ani ogonków."""
    skrot = hashlib.sha256(zapytanie.lower().encode("utf-8")).hexdigest()[:16]
    return f"core:map:geocode:{skrot}"


def _liczba(wartosc: object) -> Decimal | None:
    """Współrzędna z odpowiedzi geokodera. Cokolwiek innego niż liczba to `None`."""
    try:
        return Decimal(str(wartosc))
    except (InvalidOperation, TypeError, ValueError):
        return None


def geocode(zapytanie: str) -> list[MapPlace]:
    """Szuka miejsca u dostawcy map i zwraca listę podpowiedzi.

    Zwraca pustą listę, gdy zapytanie jest za krótkie, usługa nie odpowiada albo
    odpowiedź nie ma oczekiwanego kształtu. Widok nie ma się od tego wywalać —
    brak podpowiedzi jest zawsze lepszy niż błąd strony.
    """
    from .models import MapSettings

    fraza = zapytanie.strip()
    if len(fraza) < MIN_DLUGOSC_ZAPYTANIA:
        return []

    klucz = _klucz_bufora(fraza)
    z_bufora = cache.get(klucz)
    if isinstance(z_bufora, list):
        return [MapPlace(**wpis) for wpis in z_bufora]

    config = MapSettings.load()
    if not config.geocoder_url:
        return []

    try:
        odpowiedz = requests.get(
            config.geocoder_url,
            params={
                "q": fraza,
                "format": "jsonv2",
                "limit": str(LIMIT_PODPOWIEDZI),
                "addressdetails": "0",
                # Podpowiadamy przede wszystkim to, co lokalne — portal jest gminny.
                "countrycodes": config.geocoder_country_codes,
                "accept-language": "pl",
            },
            headers={"User-Agent": config.user_agent()},
            timeout=CZAS_OCZEKIWANIA_SEKUND,
        )
        odpowiedz.raise_for_status()
        dane = odpowiedz.json()
    except (requests.RequestException, ValueError):
        return []

    if not isinstance(dane, list):
        return []

    miejsca: list[MapPlace] = []
    for wpis in dane[:LIMIT_PODPOWIEDZI]:
        if not isinstance(wpis, dict):
            continue
        nazwa = wpis.get("display_name")
        szerokosc = _liczba(wpis.get("lat"))
        dlugosc = _liczba(wpis.get("lon"))
        if not isinstance(nazwa, str) or szerokosc is None or dlugosc is None:
            continue
        miejsca.append(MapPlace(label=nazwa, latitude=szerokosc, longitude=dlugosc))

    cache.set(
        klucz,
        [
            {"label": m.label, "latitude": m.latitude, "longitude": m.longitude}
            for m in miejsca
        ],
        BUFOR_SEKUND,
    )
    return miejsca
