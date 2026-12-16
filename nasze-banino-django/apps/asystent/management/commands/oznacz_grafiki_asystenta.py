"""Dooznacza grafiki artykułów, które asystent napisał przed wprowadzeniem oznaczeń.

Artykuły powstałe wcześniej mają grafikę z fal.ai, ale nie mają ani pola `obraz_ai`,
ani napisu wypalonego w pliku — bo jednego i drugiego wtedy nie było. Publikacja takiego
artykułu wystawiłaby maszynową ilustrację bez wymaganej informacji (art. 50 rozporządzenia
(UE) 2024/1689, stosowany od 2 sierpnia 2026).

Które artykuły to są, wiemy z **dziennika asystenta**: każde zamówienie zapisuje tytuły,
które napisał. Nie zgadujemy po nazwie pliku ani po dacie.

Ograniczenie, o którym trzeba wiedzieć: dopasowujemy po tytule, a tytuły nie są w portalu
unikalne. Artykuł napisany ręcznie pod dokładnie tym samym tytułem zostałby oznaczony jako
maszynowy. W praktyce się to nie zdarza, bo asystent odsiewa powtórzenia tytułów — ale gdyby
kiedyś zaczęło, właściwym lekiem jest zapisywanie w dzienniku numerów artykułów, nie nazw.

Idempotentna: artykuł już oznaczony jest pomijany, więc wolno uruchamiać wielokrotnie.

    manage.py oznacz_grafiki_asystenta
    manage.py oznacz_grafiki_asystenta --sprawdz
"""

from __future__ import annotations

from argparse import ArgumentParser
from typing import Any

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management.base import BaseCommand

from apps.asystent.models import ZadanieAsystenta
from apps.asystent.obrazy import oznacz_jako_ai
from apps.news.models import Article


class Command(BaseCommand):
    help = "Oznacza jako wygenerowane przez AI grafiki artykułów napisanych przez asystenta."

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument(
            "--sprawdz", action="store_true", help="Nic nie zmienia, tylko wypisuje."
        )

    def handle(self, *args: object, **opcje: Any) -> None:
        tylko_sprawdz = bool(opcje["sprawdz"])
        tytuly = self._tytuly_z_dziennika()
        if not tytuly:
            self.stdout.write("Dziennik asystenta jest pusty — nie ma czego oznaczać.")
            return

        oznaczone = bez_napisu = 0
        for artykul in Article.objects.filter(title__in=tytuly, obraz_ai=False):
            self.stdout.write(
                f"  {'oznaczyłabym' if tylko_sprawdz else 'oznaczam'}: {artykul.title}"
            )
            oznaczone += 1
            if tylko_sprawdz:
                continue

            artykul.obraz_ai = True
            if not artykul.obraz_licencja:
                artykul.obraz_licencja = "grafika wygenerowana na zamówienie redakcji"
            pola = ["obraz_ai", "obraz_licencja"]
            if artykul.image:
                try:
                    self._wypal_napis(artykul)
                except OSError as blad:
                    # Brakujący plik na dysku nie może przerwać całej komendy — pozostałe
                    # artykuły mają zostać oznaczone. Tak samo robi `pobierz_obrazy`.
                    self.stderr.write(f"  bez napisu w pliku: {artykul.title} ({blad})")
                    bez_napisu += 1
                else:
                    pola.append("image")
            artykul.save(update_fields=pola)

        podsumowanie = (
            f"Oznaczyłabym: {oznaczone}."
            if tylko_sprawdz
            else f"Oznaczone: {oznaczone}. Bez napisu w pliku: {bez_napisu}."
        )
        self.stdout.write(self.style.SUCCESS(podsumowanie))

    def _tytuly_z_dziennika(self) -> set[str]:
        """Tytuły, które asystent zapisał w dzienniku pracy."""
        # Wiersz dziennika ma postać „Tytuł — potwierdzone przez: a, b", więc bierzemy
        # człon przed myślnikiem oddzielającym potwierdzenia.
        return {
            wiersz.split(" — potwierdzone przez:")[0].strip()
            for zadanie in ZadanieAsystenta.objects.exclude(tytuly="")
            for wiersz in zadanie.lista_tytulow
        }

    def _wypal_napis(self, artykul: Article) -> None:
        """Podmienia plik obrazu na ten sam obraz z wypalonym oznaczeniem.

        Przypisanie do pola, a nie `image.save(...)`: to drugie omija konwersję do WebP
        w `WebPImageField`.
        """
        artykul.image.open("rb")
        try:
            surowe = artykul.image.read()
        finally:
            artykul.image.close()
        artykul.image = SimpleUploadedFile(
            artykul.image.name.rsplit("/", 1)[-1],
            oznacz_jako_ai(surowe),
            content_type="image/jpeg",
        )
