"""Czytanie liczb z danych przysłanych w żądaniu.

Dlaczego to ma osobne miejsce: `str.isdigit()` **nie znaczy** „da się zamienić
na liczbę". Przepuszcza cyfry w indeksie górnym i inne znaki uznane w Unicode za
cyfry — a `int()` już ich nie przyjmuje i rzuca `ValueError`. Wzorzec
`if surowe.isdigit(): int(surowe)` wygląda więc na bezpieczny, a kończy się
błędem 500 na publicznej podstronie. Znalazł to przegląd bezpieczeństwa
2026-08-01: `/wydarzenia/?miesiac=²` wywracało widok listy wydarzeń, a `score=²`
— zapis oceny firmy.

Jedna funkcja dla wszystkich takich miejsc, żeby ta pułapka nie wróciła w kolejnym.
"""

from __future__ import annotations


def liczba_calkowita(surowe: str, *, od: int | None = None, do: int | None = None) -> int | None:
    """Zwraca liczbę całkowitą z tekstu albo `None`, gdy nią nie jest.

    `od` i `do` zawężają dopuszczalny zakres (włącznie). Wartość poza zakresem
    jest tym samym co brak wartości — widok ma wtedy jedną drogę obsługi, a nie dwie.

    Sprawdzenie robi sam `int()`, bo tylko on wie, co potrafi przeczytać.
    """
    try:
        wartosc = int(surowe)
    except (TypeError, ValueError):
        return None
    if od is not None and wartosc < od:
        return None
    if do is not None and wartosc > do:
        return None
    return wartosc
