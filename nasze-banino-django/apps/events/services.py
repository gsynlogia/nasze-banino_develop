"""Układanie wydarzeń na linii czasu.

Po co linia czasu: lista mówi, **co** się dzieje, a nie mówi, co po czym. Przy
dwóch imprezach w jednym dniu mieszkaniec chce zobaczyć, czy zdąży z jednej na
drugą — i czy się nachodzą. To wymaga rysunku z osią godzin, a nie kolejnego
spisu.

Rachunek jest tutaj, w Pythonie, a nie w przeglądarce: pozycje pasków dają się
sprawdzić testem, a widok bez JavaScriptu pokazuje dokładnie to samo. Widok
kalendarza miesięcznego prowadzi FullCalendar (licencja MIT), ale jego wersja
z linią czasu jest płatna — więc ta część jest własna.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from django.utils import timezone

from .models import Event

#: Najkrótszy pokazywany zakres godzin w jednym dniu.
#:
#: Bez dolnego kresu jedna godzinna impreza rozciągałaby się na całą szerokość
#: ekranu i wyglądała jak całodniowa.
MINIMALNY_ZAKRES_GODZIN = 6


@dataclass(frozen=True, slots=True)
class PasekWydarzenia:
    """Jedno wydarzenie jako pasek na osi dnia."""

    wydarzenie: Event
    lewo: float
    szerokosc: float
    pasmo: int
    godzina_od: str
    godzina_do: str
    koniec_szacowany: bool


@dataclass(frozen=True, slots=True)
class DzienLinii:
    """Jeden dzień linii czasu: oś godzin i paski poukładane w pasma."""

    data: date
    godziny: tuple[int, ...]
    paski: tuple[PasekWydarzenia, ...]

    @property
    def liczba_pasm(self) -> int:
        return max((pasek.pasmo for pasek in self.paski), default=0) + 1


def _zakres_godzin(poczatki: list[datetime], konce: list[datetime]) -> tuple[int, int]:
    """Godzina początkowa i końcowa osi dla jednego dnia.

    Oś zaczyna się na pełnej godzinie przed pierwszym wydarzeniem i kończy na
    pełnej godzinie po ostatnim, ale nie krócej niż `MINIMALNY_ZAKRES_GODZIN`.
    """
    od = min(moment.hour for moment in poczatki)
    ostatni = max(konce)
    do = ostatni.hour + (1 if ostatni.minute or ostatni.second else 0)
    do = min(max(do, od + 1), 24)
    if do - od < MINIMALNY_ZAKRES_GODZIN:
        brak = MINIMALNY_ZAKRES_GODZIN - (do - od)
        do = min(do + brak, 24)
        od = max(do - MINIMALNY_ZAKRES_GODZIN, 0)
    return od, do


def _pasmo_dla(zajete: list[datetime], poczatek: datetime, koniec: datetime) -> int:
    """Numer pasma, w którym pasek się zmieści bez nachodzenia na inny.

    Pierwsze pasmo, którego ostatnie wydarzenie skończyło się przed początkiem
    tego — inaczej nowe pasmo. Dwie imprezy w tym samym czasie muszą być widoczne
    obok siebie, bo o to w tym widoku chodzi.
    """
    for numer, wolne_od in enumerate(zajete):
        if poczatek >= wolne_od:
            zajete[numer] = koniec
            return numer
    zajete.append(koniec)
    return len(zajete) - 1


def ulozenie_dnia(dzien: date, wydarzenia: list[Event]) -> DzienLinii:
    """Układa wydarzenia jednego dnia na osi godzin.

    Wydarzenie, które przechodzi przez północ, zostaje w dniu rozpoczęcia i jest
    ucięte do końca doby — inaczej pasek wychodziłby poza oś.
    """
    lokalne = [(item, timezone.localtime(item.starts_at)) for item in wydarzenia]
    lokalne.sort(key=lambda para: para[1])
    poczatki = [moment for _, moment in lokalne]
    konce = [
        min(timezone.localtime(item.koniec), moment.replace(hour=23, minute=59, second=59))
        for item, moment in lokalne
    ]
    if not poczatki:
        return DzienLinii(data=dzien, godziny=(), paski=())

    od, do = _zakres_godzin(poczatki, konce)
    minut_na_osi = (do - od) * 60
    zajete: list[datetime] = []
    paski: list[PasekWydarzenia] = []

    for (item, poczatek), koniec in zip(lokalne, konce, strict=True):
        od_minuty = max((poczatek.hour - od) * 60 + poczatek.minute, 0)
        do_minuty = min((koniec.hour - od) * 60 + koniec.minute, minut_na_osi)
        szerokosc = max(do_minuty - od_minuty, 15)  # kwadrans to najwęższy czytelny pasek
        paski.append(
            PasekWydarzenia(
                wydarzenie=item,
                lewo=round(od_minuty / minut_na_osi * 100, 3),
                szerokosc=round(min(szerokosc, minut_na_osi - od_minuty) / minut_na_osi * 100, 3),
                pasmo=_pasmo_dla(zajete, poczatek, koniec),
                godzina_od=poczatek.strftime("%H:%M"),
                godzina_do=koniec.strftime("%H:%M"),
                koniec_szacowany=not item.ma_wpisany_koniec,
            )
        )

    return DzienLinii(data=dzien, godziny=tuple(range(od, do + 1)), paski=tuple(paski))


def linia_czasu(wydarzenia: list[Event]) -> list[DzienLinii]:
    """Grupuje wydarzenia po dniach i układa każdy dzień osobno."""
    po_dniach: dict[date, list[Event]] = {}
    for item in wydarzenia:
        po_dniach.setdefault(timezone.localtime(item.starts_at).date(), []).append(item)
    return [ulozenie_dnia(dzien, po_dniach[dzien]) for dzien in sorted(po_dniach)]
