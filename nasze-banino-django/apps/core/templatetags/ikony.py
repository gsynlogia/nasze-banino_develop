"""Znacznik szablonu rysujący ikonę Lucide.

Użycie:

    {% load ikony %}
    {% ikona "map-pin" %}
    {% ikona "star" rozmiar=14 klasa="text-amber-500" %}
    {% ikona kategoria.icon rozmiar=20 opis="Kategoria ogłoszenia" %}

Ikona wchodzi w HTML jako `<svg>` z `stroke="currentColor"`, więc kolor bierze się
z klasy tekstu elementu nadrzędnego — dokładnie tak, jak działały wcześniej emoji.

Dostępność: ikona bez `opis` dostaje `aria-hidden="true"`, bo jest ozdobą przy tekście,
który i tak wszystko mówi. Ikona z `opis` staje się obrazkiem z etykietą — używamy tego
tam, gdzie ikona jest **jedyną** treścią przycisku albo odnośnika. Bez tego rozróżnienia
czytnik ekranu albo milczy tam, gdzie powinien mówić, albo powtarza to samo dwa razy.
"""

from __future__ import annotations

from django import template
from django.utils.html import escape
from django.utils.safestring import SafeString, mark_safe

from ..ikony import DOMYSLNY_ROZMIAR, ksztalty, ksztalty_marki

register = template.Library()


@register.simple_tag
def ikona(
    nazwa: str,
    rozmiar: int | str = DOMYSLNY_ROZMIAR,
    klasa: str = "",
    opis: str = "",
    grubosc: float | str = 2,
    wypelnienie: str = "none",
) -> SafeString:
    """Rysuje ikonę Lucide o podanej nazwie.

    `rozmiar` — bok kwadratu w pikselach. `klasa` dokłada klasy CSS.
    `opis` podany niepusty czyni z ikony element opisany dla czytników ekranu.
    `grubosc` odpowiada grubości kreski Lucide (domyślnie 2).
    `wypelnienie` wypełnia wnętrze kształtu — `"currentColor"` daje znak pełny,
    a nie obrysowany. Potrzebne tam, gdzie szablon miał pełny znak z czcionki:
    gwiazdka oceny `★` bez wypełnienia czyta się jako „puste”, a nie „przyznane”.
    """
    nazwa_tekst = str(nazwa or "")
    klasy = f"lucide lucide-{escape(nazwa_tekst)}"
    if klasa:
        klasy = f"{klasy} {escape(str(klasa))}"

    if opis:
        dostepnosc = f'role="img" aria-label="{escape(str(opis))}"'
    else:
        dostepnosc = 'aria-hidden="true" focusable="false"'

    return mark_safe(  # noqa: S308 — kształty pochodzą z wygenerowanego rejestru, nie od użytkownika
        f'<svg class="{klasy}" xmlns="http://www.w3.org/2000/svg" '
        f'width="{escape(str(rozmiar))}" height="{escape(str(rozmiar))}" '
        f'viewBox="0 0 24 24" fill="{escape(str(wypelnienie))}" stroke="currentColor" '
        f'stroke-width="{escape(str(grubosc))}" stroke-linecap="round" '
        f'stroke-linejoin="round" {dostepnosc}>{ksztalty(nazwa_tekst)}</svg>'
    )


@register.simple_tag
def ikona_marki(nazwa: str, opis: str, rozmiar: int | str = 18, klasa: str = "") -> SafeString:
    """Rysuje godło serwisu społecznościowego (Simple Icons).

    Osobny znacznik, bo godło marki to kształt **pełny**, a ikona Lucide — kreska.
    Wspólny znacznik musiałby rozstrzygać, z którego rejestru brać nazwę, i przy
    zbiegu nazw (`x` jest i krzyżykiem w Lucide, i znakiem serwisu X) wybrałby źle.

    `opis` jest wymagany: godło stoi samo w odnośniku, więc bez etykiety czytnik
    ekranu przeczytałby „odnośnik” i nic więcej. Nazwa spoza rejestru daje pusty
    znacznik — nie podstawiamy cudzego godła pod cudzy odnośnik.
    """
    klasy = f"marka marka-{escape(str(nazwa))}"
    if klasa:
        klasy = f"{klasy} {escape(str(klasa))}"
    return mark_safe(  # noqa: S308 — kształty pochodzą z wygenerowanego rejestru, nie od użytkownika
        f'<svg class="{klasy}" xmlns="http://www.w3.org/2000/svg" '
        f'width="{escape(str(rozmiar))}" height="{escape(str(rozmiar))}" '
        f'viewBox="0 0 24 24" fill="currentColor" role="img" '
        f'aria-label="{escape(str(opis))}">{ksztalty_marki(str(nazwa))}</svg>'
    )
