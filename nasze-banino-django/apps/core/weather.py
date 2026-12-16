"""Pogoda z Open-Meteo — bez klucza API, z buforowaniem po stronie serwera.

W szablonie zapytanie leciało z przeglądarki przy każdym wejściu. Tutaj odpytujemy
raz na ustawiony w panelu okres i podajemy gotowy wynik, więc portal nie zależy od
tego, czy przeglądarka użytkownika dosięgnie zewnętrznej usługi.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import requests
from django.core.cache import cache

from .services import site_settings

logger = logging.getLogger(__name__)

#: Klucz bufora z **wersją zawartości odczytu**. Podniesienie wersji unieważnia stare
#: wpisy: 2026-08-01 kody pogody przestały wskazywać emoji, a zaczęły nazwy ikon Lucide,
#: a chwilę później odczyt zyskał polski opis stanu pogody. Bez zmiany klucza w nagłówku
#: portalu przez pół godziny wisiałby stary wpis z buforu, mimo poprawnego kodu.
WEATHER_CACHE_KEY = "core:weather:zrodla-4"
OPEN_METEO_ENDPOINT = "https://api.open-meteo.com/v1/forecast"
MET_NORWAY_ENDPOINT = "https://api.met.no/weatherapi/locationforecast/2.0/compact"
WTTR_ENDPOINT = "https://wttr.in"
REQUEST_TIMEOUT_SECONDS = 6

#: Kody pogody WMO → ikona Lucide i **polski** opis stanu pogody.
#:
#: Jedna tabela, nie dwie równoległe — inaczej dopisanie kodu w jednym miejscu
#: i pominięcie go w drugim daje ikonę bez opisu albo opis bez ikony.
#: Nazwy stanów są nazwami zjawisk według WMO, więc siedzą w kodzie razem z kodami,
#: a nie w panelu: to nie treść portalu, tylko słownik zewnętrznej normy.
WMO_POGODA: tuple[tuple[tuple[int, ...], str, str], ...] = (
    ((0,), "sun", "Słonecznie"),
    ((1, 2), "cloud-sun", "Częściowe zachmurzenie"),
    ((3,), "cloud", "Zachmurzenie"),
    ((45, 48), "cloud-fog", "Mgła"),
    ((51, 53, 55), "cloud-rain", "Mżawka"),
    ((56, 57), "cloud-rain", "Mżawka lodowa"),
    ((61, 63, 65), "cloud-rain", "Deszcz"),
    ((66, 67), "cloud-rain", "Deszcz lodowy"),
    ((80, 81, 82), "cloud-rain", "Przelotne opady"),
    ((71, 73, 75, 77), "cloud-snow", "Śnieg"),
    ((85, 86), "cloud-snow", "Przelotny śnieg"),
    ((95, 96, 99), "cloud-lightning", "Burza"),
)

#: Odczyt bez danych — kod nieznany albo usługa nie odpowiedziała.
IKONA_ZASTEPCZA = "thermometer"
OPIS_ZASTEPCZY = "Brak danych"

#: Wszystkie ikony, jakie widżet może pokazać. Szablon rysuje je wszystkie i pokazuje
#: jedną, bo przeglądarka odświeża pogodę bez przeładowania strony, a podmiana kształtu
#: przez `innerHTML` byłaby wstawianiem znaczników z odpowiedzi HTTP do drzewa strony.
IKONY_POGODY: tuple[str, ...] = (
    *dict.fromkeys(ikona for _, ikona, _ in WMO_POGODA),
    IKONA_ZASTEPCZA,
)


@dataclass(frozen=True, slots=True)
class WeatherReading:
    """Odczyt pogody podawany do szablonu i do przeglądarki."""

    temperature: int | None
    wind_speed: int | None
    icon: str
    label: str
    condition: str


def icon_for_code(code: int) -> str:
    """Zwraca ikonę dla kodu pogody WMO."""
    for codes, icon, _ in WMO_POGODA:
        if code in codes:
            return icon
    return IKONA_ZASTEPCZA


def opis_dla_kodu(code: int) -> str:
    """Zwraca polski opis stanu pogody dla kodu WMO."""
    for codes, _, opis in WMO_POGODA:
        if code in codes:
            return opis
    return OPIS_ZASTEPCZY


#: Kody pogody WWO (serwis wttr.in) → ikona i opis. Zakresy, bo kodów jest ~50,
#: a stanów, które portal rozróżnia — osiem.
WWO_POGODA: tuple[tuple[tuple[int, int], str, str], ...] = (
    ((113, 113), "sun", "Słonecznie"),
    ((116, 116), "cloud-sun", "Częściowe zachmurzenie"),
    ((119, 122), "cloud", "Zachmurzenie"),
    ((143, 143), "cloud-fog", "Mgła"),
    ((176, 200), "cloud-rain", "Przelotne opady"),
    ((227, 230), "cloud-snow", "Zamieć śnieżna"),
    ((248, 260), "cloud-fog", "Mgła"),
    ((263, 284), "cloud-rain", "Mżawka"),
    ((293, 302), "cloud-rain", "Deszcz"),
    ((305, 311), "cloud-rain", "Ulewa"),
    ((314, 350), "cloud-snow", "Deszcz ze śniegiem"),
    ((353, 359), "cloud-rain", "Przelotne opady"),
    ((362, 377), "cloud-snow", "Przelotny śnieg"),
    ((386, 395), "cloud-lightning", "Burza"),
)

#: Początki kodów pogody MET Norway → ikona i opis. Serwis podaje nazwy w rodzaju
#: `partlycloudy_day`, `heavyrainshowers_night` — rozstrzyga początek nazwy.
MET_POGODA: tuple[tuple[str, str, str], ...] = (
    ("clearsky", "sun", "Słonecznie"),
    ("fair", "sun", "Pogodnie"),
    ("partlycloudy", "cloud-sun", "Częściowe zachmurzenie"),
    ("cloudy", "cloud", "Zachmurzenie"),
    ("fog", "cloud-fog", "Mgła"),
    ("lightrain", "cloud-rain", "Słaby deszcz"),
    ("heavyrain", "cloud-rain", "Ulewa"),
    ("rain", "cloud-rain", "Deszcz"),
    ("sleet", "cloud-snow", "Deszcz ze śniegiem"),
    ("snow", "cloud-snow", "Śnieg"),
    ("thunder", "cloud-lightning", "Burza"),
)


def _z_kodu_wwo(kod: int) -> tuple[str, str]:
    """Ikona i opis dla kodu pogody serwisu wttr.in."""
    for (od, do), ikona, opis in WWO_POGODA:
        if od <= kod <= do:
            return ikona, opis
    return IKONA_ZASTEPCZA, OPIS_ZASTEPCZY


def _z_symbolu_met(symbol: str) -> tuple[str, str]:
    """Ikona i opis dla symbolu pogody MET Norway.

    Dopasowanie idzie od najdłuższej nazwy, bo `heavyrain` zaczyna się inaczej niż
    `rain`, ale `rainshowers` zaczyna się tak samo jak `rain` — bez sortowania
    „ulewa" wypadłaby jako zwykły deszcz.
    """
    nazwa = symbol.split("_")[0].lower()
    for przedrostek, ikona, opis in sorted(MET_POGODA, key=lambda w: -len(w[0])):
        if nazwa.startswith(przedrostek):
            return ikona, opis
    return IKONA_ZASTEPCZA, OPIS_ZASTEPCZY


def _zapytaj(adres: str, parametry: dict[str, str], naglowki: dict[str, str]) -> object | None:
    """Jedno zapytanie do zewnętrznej usługi. Każda awaria to `None`."""
    try:
        odpowiedz = requests.get(
            adres, params=parametry, headers=naglowki, timeout=REQUEST_TIMEOUT_SECONDS
        )
        odpowiedz.raise_for_status()
        return odpowiedz.json()
    except (requests.RequestException, ValueError):
        return None


def _z_open_meteo(szerokosc: str, dlugosc: str, naglowki: dict[str, str]) -> tuple[int, int | None, str, str] | None:
    """Odczyt z Open-Meteo. Bez klucza, kody WMO."""
    dane = _zapytaj(
        OPEN_METEO_ENDPOINT,
        {
            "latitude": szerokosc,
            "longitude": dlugosc,
            "current": "temperature_2m,weather_code,wind_speed_10m",
        },
        naglowki,
    )
    if not isinstance(dane, dict):
        return None
    biezace = dane.get("current")
    if not isinstance(biezace, dict):
        return None
    temperatura = biezace.get("temperature_2m")
    kod = biezace.get("weather_code")
    wiatr = biezace.get("wind_speed_10m")
    if not isinstance(temperatura, (int, float)) or not isinstance(kod, int):
        return None
    return (
        round(temperatura),
        round(wiatr) if isinstance(wiatr, (int, float)) else None,
        icon_for_code(kod),
        opis_dla_kodu(kod),
    )


def _z_met_norway(szerokosc: str, dlugosc: str, naglowki: dict[str, str]) -> tuple[int, int | None, str, str] | None:
    """Odczyt z MET Norway. Bez klucza, wymaga nagłówka identyfikującego portal."""
    dane = _zapytaj(MET_NORWAY_ENDPOINT, {"lat": szerokosc, "lon": dlugosc}, naglowki)
    if not isinstance(dane, dict):
        return None
    szereg = dane.get("properties", {}).get("timeseries") if isinstance(dane.get("properties"), dict) else None
    if not isinstance(szereg, list) or not szereg or not isinstance(szereg[0], dict):
        return None
    wpis = szereg[0].get("data")
    if not isinstance(wpis, dict):
        return None
    szczegoly = wpis.get("instant", {}).get("details") if isinstance(wpis.get("instant"), dict) else None
    if not isinstance(szczegoly, dict):
        return None
    temperatura = szczegoly.get("air_temperature")
    wiatr = szczegoly.get("wind_speed")
    if not isinstance(temperatura, (int, float)):
        return None
    nastepna = wpis.get("next_1_hours") or wpis.get("next_6_hours") or {}
    symbol = ""
    if isinstance(nastepna, dict) and isinstance(nastepna.get("summary"), dict):
        symbol = str(nastepna["summary"].get("symbol_code", ""))
    ikona, opis = _z_symbolu_met(symbol)
    return (
        round(temperatura),
        # MET podaje wiatr w metrach na sekundę, portal pokazuje kilometry na godzinę.
        round(wiatr * 3.6) if isinstance(wiatr, (int, float)) else None,
        ikona,
        opis,
    )


def _z_wttr(szerokosc: str, dlugosc: str, naglowki: dict[str, str]) -> tuple[int, int | None, str, str] | None:
    """Odczyt z wttr.in. Bez klucza, kody WWO."""
    dane = _zapytaj(f"{WTTR_ENDPOINT}/{szerokosc},{dlugosc}", {"format": "j1"}, naglowki)
    if not isinstance(dane, dict):
        return None
    biezace = dane.get("current_condition")
    if not isinstance(biezace, list) or not biezace or not isinstance(biezace[0], dict):
        return None
    wpis = biezace[0]
    try:
        temperatura = int(wpis["temp_C"])
        kod = int(wpis["weatherCode"])
    except (KeyError, TypeError, ValueError):
        return None
    try:
        wiatr: int | None = int(wpis["windspeedKmph"])
    except (KeyError, TypeError, ValueError):
        wiatr = None
    ikona, opis = _z_kodu_wwo(kod)
    return temperatura, wiatr, ikona, opis


#: Kolejność pytania o pogodę. Pierwsze źródło, które odpowie sensownie, wygrywa.
#:
#: Po co trzy: 2026-08-02 Open-Meteo zaczęło odpowiadać `429 — dzienny limit
#: wyczerpany` i w nagłówku portalu wisiało „Brak danych". Darmowa usługa ma prawo
#: mieć limit, więc portal nie może stać na jednej. Wszystkie trzy są bezpłatne
#: i nie wymagają klucza; MET Norway wymaga nagłówka identyfikującego nadawcę
#: i to jedyny ich warunek.
ZRODLA_POGODY: tuple[tuple[str, object], ...] = (
    ("open-meteo", _z_open_meteo),
    ("met.no", _z_met_norway),
    ("wttr.in", _z_wttr),
)

#: Jak długo nie pytamy ponownie, gdy **żadne** źródło nie odpowiedziało.
#: Bez tego każde wejście na stronę główną odpalałoby trzy zapytania po kolei.
BUFOR_AWARII_SEKUND = 300


def current_weather() -> WeatherReading:
    """Zwraca pogodę dla lokalizacji z konfiguracji portalu.

    Pyta źródła po kolei i bierze pierwszą sensowną odpowiedź. Gdy nie odpowie
    żadne — zwraca odczyt zastępczy i zapamiętuje go **na krótko**, żeby kolejne
    wejścia na stronę nie odpalały trzech zapytań pod rząd.
    """
    cached = cache.get(WEATHER_CACHE_KEY)
    if isinstance(cached, WeatherReading):
        return cached

    settings_row = site_settings()
    naglowki = {"User-Agent": f"NaszeBanino/1.0 ({settings_row.contact_email})"}
    szerokosc = str(settings_row.weather_latitude)
    dlugosc = str(settings_row.weather_longitude)

    for nazwa, zrodlo in ZRODLA_POGODY:
        wynik = zrodlo(szerokosc, dlugosc, naglowki)  # type: ignore[operator]
        if wynik is None:
            logger.info("Pogoda: źródło %s nie odpowiedziało, próbuję następnego.", nazwa)
            continue
        temperatura, wiatr, ikona, opis = wynik
        reading = WeatherReading(
            temperature=temperatura,
            wind_speed=wiatr,
            icon=ikona,
            label=settings_row.weather_location_label,
            condition=opis,
        )
        cache.set(WEATHER_CACHE_KEY, reading, settings_row.weather_cache_minutes * 60)
        return reading

    logger.warning("Pogoda: żadne z %d źródeł nie odpowiedziało.", len(ZRODLA_POGODY))
    fallback = WeatherReading(
        temperature=None,
        wind_speed=None,
        icon=IKONA_ZASTEPCZA,
        label=settings_row.weather_location_label,
        condition=OPIS_ZASTEPCZY,
    )
    cache.set(WEATHER_CACHE_KEY, fallback, BUFOR_AWARII_SEKUND)
    return fallback
