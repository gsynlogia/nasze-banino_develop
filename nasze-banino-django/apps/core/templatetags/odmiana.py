"""Odmiana rzeczownika przez liczebnik — po polsku.

Portal pisał „1 wątków", „1 odpowiedzi", „1 zdjęć". Polszczyzna ma trzy formy przy
liczebniku, a nie dwie jak angielski, więc filtr `pluralize` z Django tu nie wystarcza:
zna tylko „jeden" i „wiele".

Uwaga Szymona z 2026-08-03: portal ma nie wyglądać na złożony maszynowo. Zła odmiana
liczebnika jest jednym z pierwszych miejsc, po których to widać — człowiek redagujący
stronę nigdy nie napisze „1 wątków".

Użycie w szablonie:

    {{ liczba }} {{ liczba|odmien:"wątek,wątki,wątków" }}

Kolejność form: dla jednego, dla dwóch, dla pięciu.
"""

from __future__ import annotations

from django import template

register = template.Library()


@register.filter
def odmien(liczba: object, formy: str) -> str:
    """Zwraca formę rzeczownika pasującą do liczby.

    Zasada polska: 1 → forma pierwsza; 2–4 → druga; pozostałe → trzecia. Wyjątkiem
    są nastki (12, 13, 14 i każde `…12`–`…14`), które idą jak „pięć", nie jak „dwa" —
    mówimy „dwanaście wątków", a nie „dwanaście wątki".

    Wartość, której nie da się odczytać jako liczby, dostaje formę trzecią: to ta,
    która pasuje do „wielu", więc zdanie zostaje sensowne nawet przy pustym polu.
    """
    czesci = [czesc.strip() for czesc in formy.split(",")]
    if len(czesci) != 3:
        raise template.TemplateSyntaxError(
            "Filtr `odmien` wymaga trzech form po przecinku, np. \"wątek,wątki,wątków\"."
        )
    jeden, dwa, wiele = czesci

    try:
        wartosc = abs(int(liczba))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return wiele

    if wartosc == 1:
        return jeden
    if wartosc % 100 in range(12, 15):
        return wiele
    if wartosc % 10 in (2, 3, 4):
        return dwa
    return wiele
