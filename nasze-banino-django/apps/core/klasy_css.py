"""Sprawdzanie, czy klasa wyglądu wpisana w panelu naprawdę coś robi.

Kreacje reklamowe mają pola z klasami wyglądu wpisywanymi ręcznie („tło",
„klasa nagłówka"). Tailwind buduje arkusz z tego, co widzi w plikach, więc klasa
wymyślona w panelu może w arkuszu nie istnieć — i wtedy nie robi **nic**. Tak
właśnie znikało zielone tło baneru apteki: klasa była w bazie, w arkuszu jej nie
było, a nikt nie dostał żadnego ostrzeżenia.

Walidator porównuje wpisaną klasę z **gotowym arkuszem** (`static/dist/portal.css`).
To jedyne sprawdzenie, które mówi prawdę: nie „czy taka klasa istnieje
w Tailwindzie", tylko „czy ta strona ją zna".

Arkusz czytamy raz i trzymamy w pamięci procesu — to plik budowany przy wdrożeniu,
więc w trakcie działania portalu się nie zmienia.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError

#: Selektory klas w arkuszu, z ucieczkami Tailwinda (`.bg-\[\#0A1628\]`).
_SELEKTOR = re.compile(r"\.((?:[\w-]|\\.)+)")

#: Klasy, których w arkuszu nie ma i być nie musi — to nie są utilities Tailwinda.
#: Zostawiamy je w spokoju, żeby walidator nie zabraniał własnych nazw z projektu.
WLASNE_KLASY = frozenset({"lucide", "marka", "ticker-track", "dual-range", "scrollbar-hide"})


def sciezka_arkusza() -> Path:
    """Ścieżka zbudowanego arkusza portalu."""
    return Path(settings.BASE_DIR) / "static" / "dist" / "portal.css"


@lru_cache(maxsize=1)
def dostepne_klasy() -> frozenset[str]:
    """Zbiór nazw klas obecnych w zbudowanym arkuszu.

    Brak pliku arkusza (np. świeży klon repozytorium przed budową frontu) daje
    pusty zbiór — walidator wtedy nie blokuje niczego, bo nie ma czym porównać.
    """
    plik = sciezka_arkusza()
    if not plik.is_file():
        return frozenset()
    tresc = plik.read_text(encoding="utf-8")
    return frozenset(
        dopasowanie.group(1).replace("\\", "") for dopasowanie in _SELEKTOR.finditer(tresc)
    )


def waliduj_klasy_wygladu(wartosc: str) -> None:
    """Odrzuca klasy, których nie ma w zbudowanym arkuszu.

    Puste pole przechodzi — nie każda kreacja musi nadpisywać wygląd.
    """
    dostepne = dostepne_klasy()
    if not wartosc or not dostepne:
        return
    nieznane = [
        klasa
        for klasa in wartosc.split()
        if klasa not in dostepne and klasa not in WLASNE_KLASY
    ]
    if nieznane:
        raise ValidationError(
            "Te klasy nie istnieją w arkuszu portalu, więc nic by nie zmieniły: "
            "%(klasy)s. Wybierz barwę z palety (Konfiguracja → paleta w pomocy pola) "
            "albo poproś o dopisanie jej do `apps/core/palety.py` i przebudowanie "
            "arkusza.",
            params={"klasy": ", ".join(nieznane)},
            code="klasa_spoza_arkusza",
        )
