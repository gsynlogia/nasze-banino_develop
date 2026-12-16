"""Buduje rejestr ikon Lucide dla portalu.

Bierze pliki SVG z `frontend/node_modules/lucide-static/icons/` i zapisuje
`apps/core/ikony_dane.py` — słownik `nazwa → wnętrze SVG`. Do rejestru wchodzą
wyłącznie ikony wymienione w `IKONY`, bo pełny zestaw to 2007 plików i nie ma
powodu wozić go w kodzie.

Dlaczego wnętrze SVG w Pythonie, a nie plik albo sprite:

- rysujemy je znacznikiem szablonu, więc idą w HTML bez dodatkowego żądania,
- kolor bierze się z `currentColor`, czyli działa `text-[#D0021B]` jak przy tekście,
- nie ma nic do wczytywania, więc polityka bezpieczeństwa treści nie ma z tym problemu,
- ikony w bazie (kategorie forum, rozdziały dokumentacji) trzymają samą **nazwę**,
  a nazwa jest sprawdzana wobec tego rejestru — nie da się zapisać ikony, której nie ma.

Uruchomienie po dołożeniu nowej ikony do `IKONY`:

    .venv/bin/python tools/zbuduj_ikony.py

Plik wynikowy jest generowany; nie edytuje się go ręcznie.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

KATALOG_PROJEKTU = Path(__file__).resolve().parent.parent
NODE_MODULES = KATALOG_PROJEKTU / "frontend" / "node_modules"
ZRODLO = NODE_MODULES / "lucide-static" / "icons"
WYNIK = KATALOG_PROJEKTU / "apps" / "core" / "ikony_dane.py"
ZRODLO_MAREK = NODE_MODULES / "simple-icons" / "icons"
WYNIK_MAREK = KATALOG_PROJEKTU / "apps" / "core" / "marki_dane.py"

#: Ikony używane w portalu. Nazwy dokładnie takie jak na https://lucide.dev/icons/.
#: Trzymane w jednym miejscu, żeby dało się sprawdzić, czy któraś nie jest już martwa.
IKONY: tuple[str, ...] = (
    # nawigacja i sterowanie
    "arrow-right",
    "arrow-left",
    "arrow-up",
    "chevron-right",
    "chevron-down",
    "chevron-left",
    "x",
    "menu",
    "search",
    "plus",
    "minus",
    "check",
    "external-link",
    "loader-circle",
    "hourglass",
    "diamond",
    "dot",
    # pasek dostępności
    "accessibility",
    "a-arrow-up",
    "a-arrow-down",
    "a-large-small",
    "contrast",
    "moon",
    "monitor",
    "rotate-ccw",
    # zastępnik obrazka, którego nie da się wyświetlić
    "image-off",
    # dane ogłoszenia i wizytówki
    "map-pin",
    "phone",
    "mail",
    "eye",
    "clock",
    "calendar",
    "calendar-days",
    "tag",
    "banknote",
    "user",
    "users",
    "camera",
    "image",
    "images",
    "star",
    "heart",
    "flame",
    "pin",
    "trophy",
    "ticket",
    "newspaper",
    "message-circle",
    "message-square",
    "thumbs-up",
    "pen-line",
    "reply",
    "share-2",
    "trash-2",
    "pencil",
    "upload",
    "download",
    # stany i komunikaty
    "circle-check-big",
    "circle-alert",
    "triangle-alert",
    "info",
    "lightbulb",
    "party-popper",
    "mail-check",
    "inbox",
    "lock",
    "shield",
    "shield-check",
    "ban",
    "cookie",
    "settings",
    "log-out",
    "log-in",
    "layout-dashboard",
    "clipboard-list",
    "file-text",
    "book-open",
    # pogoda
    "sun",
    "cloud",
    "cloud-sun",
    "cloud-rain",
    "cloud-snow",
    "cloud-lightning",
    "cloud-fog",
    "wind",
    "thermometer",
    # kategorie i dokumentacja
    "house",
    "building-2",
    "landmark",
    "shopping-cart",
    "car",
    "briefcase",
    "wrench",
    "hammer",
    "pizza",
    "dog",
    "baby",
    "sofa",
    "shirt",
    "smartphone",
    "laptop",
    "bike",
    "trees",
    "graduation-cap",
    "stethoscope",
    "scissors",
    "puzzle",
    "brick-wall",
    "construction",
    "code",
    "database",
    "server",
    "scan-search",
    "git-branch",
    "test-tube-diagonal",
    "credit-card",
    "megaphone",
)

#: Lucide **nie ma** ikon marek — usunięto je z zestawu jako znaki towarowe. Kwadraty
#: w stopce stały więc z kodami tekstowymi (`fb`, `ig`, `yt`, `tw`), a to nie wyglądało
#: jak odnośnik do serwisu. Znaki marek bierzemy z drugiego zestawu: Simple Icons
#: (licencja CC0-1.0, czyli domena publiczna), bo tam są to oficjalne godła.
#:
#: Różnią się rysunkiem od Lucide i muszą: godło marki to pełny kształt, nie kreska.
#: Dlatego mają osobny rejestr i osobny znacznik `{% ikona_marki %}` — wypełnienie
#: `currentColor` zamiast obrysu. Wrzucenie ich do wspólnego rejestru dałoby
#: czarne plamy tam, gdzie szablon oczekuje kreski.
MARKI: tuple[str, ...] = (
    "facebook",
    "instagram",
    "youtube",
    "x",
)


def wnetrze_svg(sciezka: Path) -> str:
    """Zwraca same kształty ze środka `<svg>`, bez atrybutów opakowania.

    Atrybuty (`width`, `class`, `stroke`) nadaje znacznik szablonu, żeby rozmiar
    i kolor dały się ustawić w miejscu użycia. Z pliku bierzemy wyłącznie geometrię.

    `<title>` z plików Simple Icons wylatuje: nazwę dla czytnika ekranu podaje
    znacznik szablonu w `aria-label`, a dwa źródła nazwy dawałyby ją dwa razy.
    """
    tresc = sciezka.read_text(encoding="utf-8")
    dopasowanie = re.search(r"<svg[^>]*>(.*)</svg>", tresc, re.DOTALL)
    if dopasowanie is None:
        raise SystemExit(f"Plik {sciezka.name} nie wygląda na SVG.")
    środek = re.sub(r"<title>.*?</title>", "", dopasowanie.group(1), flags=re.DOTALL)
    # Wcięcia i znaki nowej linii tylko puchną w HTML — zwijamy do jednej linii.
    środek = re.sub(r"\s+", " ", środek).strip()
    return środek


def zapisz_rejestr(
    nazwy: tuple[str, ...],
    zrodlo: Path,
    wynik: Path,
    stala: str,
    opis: str,
    zestaw: str,
) -> None:
    """Zapisuje jeden plik rejestru kształtów. Wspólne dla Lucide i dla marek."""
    if not zrodlo.is_dir():
        raise SystemExit(f"Brak katalogu {zrodlo}. Uruchom najpierw `npm install` w `frontend/`.")

    brakujace = [nazwa for nazwa in nazwy if not (zrodlo / f"{nazwa}.svg").is_file()]
    if brakujace:
        raise SystemExit(
            f"Te ikony nie istnieją w zestawie {zestaw}: " + ", ".join(brakujace)
        )

    powtorzone = sorted({n for n in nazwy if nazwy.count(n) > 1})
    if powtorzone:
        raise SystemExit(f"Powtórzone nazwy w liście dla {zestaw}: " + ", ".join(powtorzone))

    wiersze = [
        f'"""{opis}',
        "",
        "Nie edytuj ręcznie. Odtworzenie: `.venv/bin/python tools/zbuduj_ikony.py`.",
        '"""',
        "",
        "from __future__ import annotations",
        "",
        "#: Nazwa ikony → kształty ze środka znacznika `<svg>`.",
        f"{stala}: dict[str, str] = {{",
    ]
    for nazwa in sorted(nazwy):
        wiersze.append(f'    "{nazwa}": {wnetrze_svg(zrodlo / f"{nazwa}.svg")!r},')
    wiersze.append("}")
    wiersze.append("")

    wynik.write_text("\n".join(wiersze), encoding="utf-8")
    print(f"Zapisano {wynik.relative_to(KATALOG_PROJEKTU)} — {len(nazwy)} ikon ({zestaw}).")


def main() -> None:
    zapisz_rejestr(
        IKONY,
        ZRODLO,
        WYNIK,
        "KSZTALTY",
        "Kształty ikon Lucide używanych w portalu — PLIK GENEROWANY.",
        "Lucide (lucide.dev/icons)",
    )
    zapisz_rejestr(
        MARKI,
        ZRODLO_MAREK,
        WYNIK_MAREK,
        "KSZTALTY_MAREK",
        "Godła serwisów społecznościowych — PLIK GENEROWANY.\n\n"
        "Źródło: pakiet `simple-icons` (licencja CC0-1.0). Kształty są pełne,\n"
        "nie obrysowane — rysuje je znacznik `{% ikona_marki %}`.",
        "Simple Icons (simpleicons.org)",
    )


if __name__ == "__main__":
    sys.exit(main())
