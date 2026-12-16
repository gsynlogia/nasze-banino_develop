"""Zapisuje paletę klas wyglądu do pliku, który czyta Tailwind.

Po co: część klas wyglądu jest w bazie (kolor plakietki kategorii, kafelka forum,
tło kreacji reklamowej), a Tailwind buduje arkusz z tego, co widzi w plikach.
Klasy z bazy nie były więc w arkuszu i nie robiły nic — kwadraty działów forum
były niewidoczne, a kolorowe banery przezroczyste.

Ten plik jest **generowany**; źródłem prawdy jest `apps/core/palety.py`.
Uruchomienie po dopisaniu barwy:

    .venv/bin/python tools/zbuduj_palete.py && (cd frontend && npm run build:css)
"""

from __future__ import annotations

import sys
from pathlib import Path

KATALOG_PROJEKTU = Path(__file__).resolve().parent.parent
WYNIK = KATALOG_PROJEKTU / "frontend" / "src" / "klasy-palety.txt"

sys.path.insert(0, str(KATALOG_PROJEKTU))

from apps.core.palety import klasy_palety  # noqa: E402 — ścieżka musi być pierwsza


def main() -> None:
    klasy = klasy_palety()
    naglowek = (
        "# PLIK GENEROWANY — nie edytować ręcznie.\n"
        "# Źródło: apps/core/palety.py\n"
        "# Odtworzenie: .venv/bin/python tools/zbuduj_palete.py\n"
        "#\n"
        "# Tailwind czyta ten plik przez `@source` w portal.css, dzięki czemu barwy\n"
        "# wybierane w panelu administratora trafiają do arkusza, choćby żaden\n"
        "# szablon jeszcze ich nie używał.\n"
    )
    WYNIK.write_text(naglowek + "\n".join(klasy) + "\n", encoding="utf-8")
    print(f"Zapisano {WYNIK.relative_to(KATALOG_PROJEKTU)} — {len(klasy)} klas palety.")


if __name__ == "__main__":
    sys.exit(main())
