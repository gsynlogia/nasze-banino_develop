"""Usuwa z katalogu mediów pliki, do których nic w bazie nie prowadzi.

🔴 Powód powstania: do 2026-08-05 `WebPImageField` zapisywał **dwa** pliki na każdy wgrany
obraz — oryginał (bo `FileField.pre_save` zatwierdza plik od razu) i dopiero po nim wersję
WebP. Baza znała tylko WebP. Na DEV zostały po tym 224 pliki, do których nic nie prowadzi.
Sam błąd jest naprawiony; ta komenda sprząta to, co zdążyło się nazbierać.

To nie jest tylko marnowane miejsce. Oryginał leżał pod przewidywalnym adresem — dla
grafiki asystenta `/media/artykuly/RRRR/MM/<slug>.jpg` — czyli pełnowymiarowe zdjęcie
**nieopublikowanego** artykułu było publicznie dostępne, i to bez wypalonego oznaczenia
„wygenerowane przez AI".

🔴 Komenda **domyślnie nic nie usuwa**. Wypisuje listę i czeka. Usunięcie wymaga `--usun`,
bo z plików nie ma odwrotu, a pomyłka w zbieraniu odwołań kosztowałaby zdjęcia redakcji.

    manage.py usun_sieroty_mediow          # tylko pokazuje
    manage.py usun_sieroty_mediow --usun   # usuwa
"""

from __future__ import annotations

from argparse import ArgumentParser
from pathlib import Path
from typing import Any

from django.apps import apps
from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import models


def uzywane_pliki() -> set[str]:
    """Nazwy wszystkich plików, do których prowadzi cokolwiek w bazie.

    Przechodzimy **każde** pole plikowe w każdym modelu. Zaszyta lista pól byłaby tu
    najgorszym z możliwych rozwiązań: pominięte pole oznacza usunięte zdjęcie.
    """
    nazwy: set[str] = set()
    for model in apps.get_models():
        pola = [
            pole.name
            for pole in model._meta.get_fields()
            if isinstance(pole, models.FileField)
        ]
        if not pola:
            continue
        # `_base_manager`: menedżer domyślny w części modeli odsiewa treść
        # nieopublikowaną, a jej zdjęcia też są używane.
        for wartosci in model._base_manager.values_list(*pola).iterator():
            nazwy.update(str(wartosc) for wartosc in wartosci if wartosc)
    return nazwy


class Command(BaseCommand):
    help = "Pokazuje (a z --usun usuwa) pliki mediów, do których nic w bazie nie prowadzi."

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument(
            "--usun",
            action="store_true",
            help="Naprawdę usuń wypisane pliki. Bez tego komenda tylko pokazuje.",
        )

    def handle(self, *args: object, **opcje: Any) -> None:
        usuwac = bool(opcje["usun"])
        korzen = Path(settings.MEDIA_ROOT)
        if not korzen.is_dir():
            self.stdout.write(f"Katalog mediów {korzen} nie istnieje — nie ma czego sprzątać.")
            return

        uzywane = uzywane_pliki()
        sieroty: list[Path] = []
        bajty = 0
        for plik in sorted(korzen.rglob("*")):
            if not plik.is_file():
                continue
            wzgledna = plik.relative_to(korzen).as_posix()
            if wzgledna in uzywane:
                continue
            sieroty.append(plik)
            bajty += plik.stat().st_size

        for plik in sieroty:
            self.stdout.write(
                f"  {'usuwam' if usuwac else 'usunęłabym'}: {plik.relative_to(korzen)}"
            )
            if usuwac:
                plik.unlink()

        if not sieroty:
            self.stdout.write(self.style.SUCCESS("Nie ma sierot — każdy plik ma swój wpis."))
            return
        podsumowanie = (
            f"Usunięte: {len(sieroty)} plików ({bajty // 1024} kB)."
            if usuwac
            else (
                f"Sierot: {len(sieroty)} ({bajty // 1024} kB). Nic nie usunęłam — "
                "przejrzyj listę i uruchom ponownie z --usun."
            )
        )
        self.stdout.write(self.style.SUCCESS(podsumowanie))
