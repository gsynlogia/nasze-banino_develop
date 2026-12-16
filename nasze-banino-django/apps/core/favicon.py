"""Ikona strony rysowana z logo portalu.

Szymon: „brakuje również poprawnego favikona, może być takie samo, jak jest na logo".

Ikona jest **rysowana**, nie wgrywana: ten sam czerwony kwadrat i ten sam sygnet domu,
co w nagłówku portalu. Trzy powody, żeby zrobić to tak, a nie plikiem w `static/`:

- kolory i kształt biorą się z jednego miejsca, więc zmiana barwy marki nie zostawia
  starej ikony w karcie przeglądarki,
- SVG waży kilkaset bajtów i jest ostry w każdym rozmiarze, także na ekranach
  o dużej gęstości — plik PNG trzeba by wozić w czterech wielkościach,
- administrator, który chce własną ikonę, wgrywa ją w panelu (`SeoSettings.favicon`)
  i wtedy ona ma pierwszeństwo. Rysowana jest drogą zapasową, która nigdy nie zawodzi.
"""

from __future__ import annotations

from django.http import HttpRequest, HttpResponse

#: Sygnet z `templates/includes/logo.html` — dom o pięciu odcinkach. Ten sam kształt.
SYGNET = "M12 2L3 9V22H9V15H15V22H21V9L12 2Z"

#: Barwy marki. Zgodne z `#D0021B` i `#0A1628` używanymi w całym portalu.
CZERWIEN = "#D0021B"

#: Ikona jest niezmienna między wdrożeniami, więc wolno ją buforować długo.
BUFOR_SEKUND = 60 * 60 * 24 * 30


def zbuduj_svg() -> str:
    """Składa ikonę: czerwone tło na całym kwadracie i biały sygnet w środku.

    Tło idzie na całą powierzchnię (bez marginesu), bo przeglądarki i tak przycinają
    ikonę do zaokrąglonego kwadratu — margines zostawiłby wtedy widoczną obwódkę.
    """
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
        'width="512" height="512" role="img" aria-label="Nasze Banino">'
        f'<rect width="24" height="24" fill="{CZERWIEN}"/>'
        '<g transform="translate(12 12) scale(0.72) translate(-12 -12)">'
        f'<path d="{SYGNET}" fill="#ffffff" fill-opacity="0.95"/>'
        "</g></svg>"
    )


def favicon(request: HttpRequest) -> HttpResponse:
    """Wystawia ikonę strony jako SVG."""
    odpowiedz = HttpResponse(zbuduj_svg(), content_type="image/svg+xml")
    odpowiedz["Cache-Control"] = f"public, max-age={BUFOR_SEKUND}, immutable"
    return odpowiedz
