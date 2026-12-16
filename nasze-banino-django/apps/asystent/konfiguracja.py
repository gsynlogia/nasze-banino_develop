"""Konfiguracja asystenta AI — wszystko ze zmiennych środowiskowych.

Rozkaz Szymona z 2026-08-04: miejscowości i strony do przeszukania mają być
**tablicami w `.env`**, nie w kodzie. „Jak będę chciał zrobić na temat Szczecina, to on
stamtąd powie, że to jest Szczecin", a przy Trójmieście w tablicy stoją Gdynia, Gdańsk
i Sopot — jedna instalacja portalu obsługuje jedno miasto albo jeden zespół miast,
i decyduje o tym plik `.env`, nie wdrożenie nowego kodu.

Czytamy przy każdym użyciu, nie raz przy starcie: zmiana klucza albo listy miejscowości
ma zadziałać po restarcie kontenera, bez przebudowy obrazu.

Klucze nie mają wartości domyślnych. Pusty klucz nie jest „trybem demonstracyjnym" —
asystent wtedy jasno mówi, czego brakuje, zamiast wymyślać treść bez researchu.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field


def _lista(nazwa: str) -> list[str]:
    """Tablica ze zmiennej środowiskowej — pozycje po przecinkach, bez pustych."""
    surowa = os.environ.get(nazwa, "")
    return [pozycja.strip() for pozycja in surowa.split(",") if pozycja.strip()]


@dataclass(frozen=True)
class Konfiguracja:
    """Zebrane ustawienia asystenta."""

    klucz_gemini: str
    klucz_fal: str
    model_gemini: str
    model_obrazu: str
    miejscowosci: list[str] = field(default_factory=list)
    zrodla: list[str] = field(default_factory=list)

    @property
    def gotowy_do_researchu(self) -> bool:
        """Do napisania artykułu trzeba klucza, miejscowości i choć jednego źródła."""
        return bool(self.klucz_gemini and self.miejscowosci and self.zrodla)

    @property
    def gotowy_do_grafiki(self) -> bool:
        return bool(self.klucz_fal)

    def czego_brakuje(self) -> list[str]:
        """Lista brakujących ustawień — wprost nazwami zmiennych z `.env`."""
        braki: list[str] = []
        if not self.klucz_gemini:
            braki.append("ASYSTENT_GEMINI_KLUCZ")
        if not self.miejscowosci:
            braki.append("ASYSTENT_MIEJSCOWOSCI")
        if not self.zrodla:
            braki.append("ASYSTENT_ZRODLA")
        return braki

    @property
    def opis_obszaru(self) -> str:
        """Miejscowości jednym zdaniem — do polecenia dla modelu."""
        return ", ".join(self.miejscowosci)


def odczytaj() -> Konfiguracja:
    """Wczytuje konfigurację asystenta ze środowiska."""
    return Konfiguracja(
        klucz_gemini=os.environ.get("ASYSTENT_GEMINI_KLUCZ", "").strip(),
        klucz_fal=os.environ.get("ASYSTENT_FAL_KLUCZ", "").strip(),
        # Model z rodziny Flash: research w sieci plus pisanie po polsku, tanio i szybko.
        model_gemini=os.environ.get("ASYSTENT_GEMINI_MODEL", "gemini-2.5-flash").strip(),
        model_obrazu=os.environ.get("ASYSTENT_FAL_MODEL", "fal-ai/flux/schnell").strip(),
        miejscowosci=_lista("ASYSTENT_MIEJSCOWOSCI"),
        zrodla=_lista("ASYSTENT_ZRODLA"),
    )
