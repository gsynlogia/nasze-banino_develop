"""Ikony portalu — wyłącznie zestaw Lucide (https://lucide.dev/icons/).

Rozkaz Szymona z 2026-08-01: żadnych emoji, żadnych znaków tekstowych w roli ikony.
Wszystko jedną, spójną kreską z Lucide.

Ikony rysuje znacznik szablonu `{% ikona "map-pin" %}`, a nazwy trzymane w bazie
(kategorie forum, rozdziały dokumentacji, kreacje reklamowe) są sprawdzane wobec
rejestru. Dzięki temu administrator nie zapisze ikony, której nie ma — zamiast
pustego miejsca na stronie dostaje błąd walidacji przy zapisie.
"""

from __future__ import annotations

from django.core.exceptions import ValidationError

from .ikony_dane import KSZTALTY
from .marki_dane import KSZTALTY_MAREK

#: Domyślny rozmiar w pikselach. Ten sam co większość ikon w szablonie React.
DOMYSLNY_ROZMIAR = 16

#: Ikona pokazywana, gdy w bazie siedzi nazwa spoza rejestru. Nie zostawiamy pustki,
#: bo dziura w układzie strony jest gorsza niż widoczny znak zapytania.
IKONA_ZASTEPCZA = "circle-alert"


def dostepne_ikony() -> list[tuple[str, str]]:
    """Lista nazw do pola wyboru w panelu — posortowana, gotowa na `choices`."""
    return [(nazwa, nazwa) for nazwa in sorted(KSZTALTY)]


def istnieje(nazwa: str) -> bool:
    """Czy taka ikona jest w rejestrze."""
    return nazwa in KSZTALTY


def waliduj_nazwe_ikony(wartosc: str) -> None:
    """Walidator pól modelu trzymających nazwę ikony.

    Puste pole przechodzi — nie każda kategoria musi mieć ikonę. Nazwa spoza
    zestawu jest odrzucana z podpowiedzią, gdzie szukać właściwej.
    """
    if not wartosc:
        return
    if not istnieje(wartosc):
        raise ValidationError(
            "„%(nazwa)s” nie jest ikoną z zestawu Lucide. Nazwy znajdziesz na "
            "https://lucide.dev/icons/ — wpisz dokładnie tak, jak tam widnieje "
            "(np. „map-pin”). Jeśli ikony brakuje w portalu, trzeba ją dodać do "
            "listy w `tools/zbuduj_ikony.py`.",
            params={"nazwa": wartosc},
            code="nieznana_ikona",
        )


def ksztalty(nazwa: str) -> str:
    """Zwraca kształty ikony. Nieznana nazwa daje ikonę zastępczą, nie wyjątek.

    Widok nie może się wywalić z powodu literówki w bazie — walidacja pilnuje tego
    przy zapisie, a tutaj chodzi już tylko o to, żeby strona się wyrenderowała.
    """
    return KSZTALTY.get(nazwa) or KSZTALTY[IKONA_ZASTEPCZA]


def ksztalty_marki(nazwa: str) -> str:
    """Zwraca kształty godła serwisu społecznościowego.

    Nazwa spoza rejestru daje pusty kształt, a nie ikonę zastępczą: godło marki
    stawiamy tylko wtedy, gdy mamy właściwe. Podstawienie czegokolwiek innego
    byłoby wprowadzaniem w błąd co do tego, gdzie prowadzi odnośnik.
    """
    return KSZTALTY_MAREK.get(nazwa, "")
