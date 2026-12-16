"""Ustawienia dostępności czytania portalu: rozmiar tekstu, kontrast, motyw.

Wymóg Szymona z 2026-08-01: czytelnik ma móc sam powiększyć tekst, wzmocnić
kontrast i wybrać motyw jasny, ciemny albo taki, jaki ma w systemie.

Dlaczego to siedzi w **ciasteczku**, a nie w pamięci przeglądarki: ustawienie musi
być znane serwerowi jeszcze przed wysłaniem strony. Wtedy `<html>` wychodzi już
z właściwymi atrybutami i nie ma mignięcia jasnym tłem u kogoś, kto wybrał ciemny
motyw. Odczyt z `localStorage` wymagałby skryptu w nagłówku, a polityka
bezpieczeństwa treści portalu nie dopuszcza skryptów wpisanych w stronę.

Wartość z ciasteczka **nigdy** nie idzie do HTML wprost. Każde pole jest sprawdzane
wobec zamkniętej listy dozwolonych wartości, a nieznana wartość dostaje wartość
domyślną. Ciasteczko jest pod kontrolą czytelnika, więc traktujemy je jak każde
inne dane z zewnątrz.
"""

from __future__ import annotations

from dataclasses import dataclass

from django.http import HttpRequest, HttpResponse

#: Nazwa ciasteczka z ustawieniami. Jedno ciasteczko, trzy pola.
COOKIE_NAME = "dostepnosc"

#: Jak długo pamiętamy wybór. Rok — ustawienie dostępności to nie sesja.
COOKIE_MAX_AGE = 365 * 24 * 60 * 60


@dataclass(frozen=True, slots=True)
class Opcja:
    """Jedna możliwość do wyboru w panelu — wartość, podpis i ikona."""

    wartosc: str
    etykieta: str
    ikona: str


#: Skala tekstu w procentach. Kolejność ma znaczenie: przyciski „mniejsza"
#: i „większa" przechodzą po tej liście krok po kroku.
#: 150% mieści się w wymaganiu WCAG 1.4.4 (tekst do 200% bez utraty treści) —
#: dalej portal nadal działa, bo powiększanie samej przeglądarki nikt nie zabiera.
SKALE: tuple[str, ...] = ("90", "100", "115", "130", "150")
SKALA_DOMYSLNA = "100"

KONTRASTY: tuple[Opcja, ...] = (
    Opcja("normalny", "Zwykły", "contrast"),
    Opcja("wysoki", "Wzmocniony", "contrast"),
)
KONTRAST_DOMYSLNY = "normalny"

MOTYWY: tuple[Opcja, ...] = (
    Opcja("systemowy", "Jak w systemie", "monitor"),
    Opcja("jasny", "Jasny", "sun"),
    Opcja("ciemny", "Ciemny", "moon"),
)
MOTYW_DOMYSLNY = "systemowy"

#: Słowa kluczowe zmiany skali dla przycisków, które działają bez JavaScriptu.
KROK_MNIEJSZA = "mniejsza"
KROK_WIEKSZA = "wieksza"


@dataclass(frozen=True, slots=True)
class Dostepnosc:
    """Ustawienia czytania jednego czytelnika."""

    skala: str
    kontrast: str
    motyw: str

    def do_ciasteczka(self) -> str:
        """Zapis do ciasteczka: `skala:115|kontrast:wysoki|motyw:ciemny`."""
        return f"skala:{self.skala}|kontrast:{self.kontrast}|motyw:{self.motyw}"


DOMYSLNE = Dostepnosc(
    skala=SKALA_DOMYSLNA, kontrast=KONTRAST_DOMYSLNY, motyw=MOTYW_DOMYSLNY
)


def _dozwolona(wartosc: str, dozwolone: tuple[str, ...], domyslna: str) -> str:
    """Zwraca wartość tylko wtedy, gdy jest na liście. Inaczej — domyślną."""
    return wartosc if wartosc in dozwolone else domyslna


def wartosci_kontrastu() -> tuple[str, ...]:
    return tuple(opcja.wartosc for opcja in KONTRASTY)


def wartosci_motywu() -> tuple[str, ...]:
    return tuple(opcja.wartosc for opcja in MOTYWY)


def z_ciasteczka(surowe: str) -> Dostepnosc:
    """Odczytuje ustawienia z zawartości ciasteczka.

    Cokolwiek nie pasuje do wzoru — brak pola, obce pole, wartość spoza listy —
    ląduje na wartości domyślnej. Ciasteczko pisze czytelnik, więc nie ma tu
    miejsca na zaufanie.
    """
    pola: dict[str, str] = {}
    for czlon in surowe.split("|")[:3]:
        nazwa, _, wartosc = czlon.partition(":")
        pola[nazwa.strip()] = wartosc.strip()[:10]
    return Dostepnosc(
        skala=_dozwolona(pola.get("skala", ""), SKALE, SKALA_DOMYSLNA),
        kontrast=_dozwolona(pola.get("kontrast", ""), wartosci_kontrastu(), KONTRAST_DOMYSLNY),
        motyw=_dozwolona(pola.get("motyw", ""), wartosci_motywu(), MOTYW_DOMYSLNY),
    )


def odczytaj(request: HttpRequest) -> Dostepnosc:
    """Ustawienia dostępności z żądania. Brak ciasteczka to wartości domyślne."""
    return z_ciasteczka(request.COOKIES.get(COOKIE_NAME, ""))


def przesun_skale(obecna: str, kierunek: str) -> str:
    """Przesuwa skalę o jeden krok w podanym kierunku, nie wychodząc z listy.

    Krok liczy serwer, a nie przeglądarka — inaczej ta sama lista wartości
    musiałaby istnieć w dwóch miejscach i rozjechałaby się przy pierwszej zmianie.
    """
    pozycja = SKALE.index(obecna) if obecna in SKALE else SKALE.index(SKALA_DOMYSLNA)
    if kierunek == KROK_WIEKSZA:
        pozycja = min(pozycja + 1, len(SKALE) - 1)
    elif kierunek == KROK_MNIEJSZA:
        pozycja = max(pozycja - 1, 0)
    return SKALE[pozycja]


def zastosuj_zmiane(obecne: Dostepnosc, dane: dict[str, str]) -> Dostepnosc:
    """Nakłada na obecne ustawienia to, co przyszło w formularzu.

    Formularz przysyła jedno pole naraz (jeden przycisk = jedna zmiana), więc
    pozostałe wartości mają zostać nietknięte.
    """
    if dane.get("reset"):
        return DOMYSLNE

    skala = obecne.skala
    zadana_skala = dane.get("skala", "")
    if zadana_skala in (KROK_MNIEJSZA, KROK_WIEKSZA):
        skala = przesun_skale(obecne.skala, zadana_skala)
    elif zadana_skala:
        skala = _dozwolona(zadana_skala, SKALE, obecne.skala)

    return Dostepnosc(
        skala=skala,
        kontrast=_dozwolona(dane.get("kontrast", ""), wartosci_kontrastu(), obecne.kontrast),
        motyw=_dozwolona(dane.get("motyw", ""), wartosci_motywu(), obecne.motyw),
    )


def zapisz(response: HttpResponse, ustawienia: Dostepnosc, *, secure: bool) -> None:
    """Wpisuje ustawienia do ciasteczka w odpowiedzi.

    `httponly=True`, bo przeglądarka nie musi tego czytać skryptem: stan pokazują
    atrybuty `<html>`, które wysyła serwer. `samesite="Lax"` wystarcza — zmiana
    ustawienia idzie żądaniem z tej samej strony. `secure` bierzemy z żądania,
    tak samo jak przy zgodzie na ciasteczka, żeby lokalny serwer po HTTP też działał.
    """
    response.set_cookie(
        COOKIE_NAME,
        ustawienia.do_ciasteczka(),
        max_age=COOKIE_MAX_AGE,
        httponly=True,
        samesite="Lax",
        secure=secure,
    )
