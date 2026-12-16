"""Biblioteka mediów: foldery i pliki z własnym poziomem dostępu.

Rozkaz Szymona z 2026-08-05: „nie widzę zakładki, która się nazywa media, żebym tutaj mógł
wchodzić, tworzyć foldery, dogrywać zdjęcia, dogrywać filmiki, pliki, dokumenty (…) jeżeli
będę chciał udostępnić coś prywatnego komuś, to musi wpisać hasło".

Trzy decyzje projektowe, każda z powodem:

🔴 **Pliki biblioteki leżą POZA katalogiem mediów portalu.** Katalog `MEDIA_ROOT` jest
serwowany wprost (WhiteNoise w `config/wsgi.py`), więc plik w folderze chronionym hasłem
byłby dostępny pod swoim adresem bez żadnego pytania — hasło pilnowałoby wtedy tylko strony
z listą, a nie samych plików. Biblioteka ma osobny magazyn i **jedyną** drogę do pliku
przez widok, który sprawdza dostęp.

🔴 **Dostęp dziedziczy się w dół i wygrywa ostrzejszy.** Folder publiczny wewnątrz folderu
prywatnego jest prywatny. Inaczej wystarczyłaby jedna pomyłka w podfolderze, żeby wystawić
zawartość całej gałęzi.

🔴 **Hasło udostępnienia trzymamy w postaci jawnej** — i to jest świadomy kompromis, nie
przeoczenie. Szymon poprosił wprost: „ja chcę to hasło tak naprawdę widzieć". Skrót
jednokierunkowy byłby bezpieczniejszy, ale wtedy hasła nie da się pokazać ani podyktować
odbiorcy. Ograniczamy skutki: hasło widzi tylko konto panelu, nie jest hasłem do żadnego
konta, a folder z hasłem nie daje dostępu do niczego poza swoimi plikami.
"""

from __future__ import annotations

import os
import secrets
from pathlib import Path

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.db import models
from django.urls import reverse
from django.utils.text import slugify

from apps.core.models import TimeStampedModel

class BibliotekaStorage(FileSystemStorage):
    """Magazyn plików biblioteki — poza `MEDIA_ROOT`, więc nic nie serwuje ich wprost.

    Ścieżkę czyta z ustawień **przy każdym użyciu**, nie raz przy wczytaniu modułu.
    Dzięki temu test może ją podmienić (`override_settings`) i nie zaśmieca katalogu
    prywatnego portalu — a przy zaszytej ścieżce pliki testów lądowałyby razem
    z prawdziwymi dokumentami redakcji.
    """

    @property
    def base_location(self) -> str:
        return str(settings.PRIVATE_MEDIA_ROOT)

    @property
    def location(self) -> str:
        return os.path.abspath(self.base_location)


#: Jedna instancja dla całej biblioteki — migracje odwołują się do niej po nazwie.
biblioteka_storage = BibliotekaStorage()

#: Rozszerzenia rozpoznawane jako obraz, film i dokument. Po nich panel wie, czy pokazać
#: podgląd, odtwarzacz, czy samą ikonę pliku.
ROZSZERZENIA_OBRAZOW = frozenset({".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif", ".svg"})
ROZSZERZENIA_FILMOW = frozenset({".mp4", ".webm", ".mov", ".m4v", ".ogv"})

#: Ile znaków ma hasło proponowane przy zakładaniu folderu chronionego.
DLUGOSC_HASLA = 10


class MediaAccess(models.TextChoices):
    """Kto może wejść do folderu i pobrać jego pliki.

    Wartości po polsku, bo pokazujemy je w panelu.
    """

    PUBLIC = "publiczny", "Publiczny — widzi każdy"
    AFTER_LOGIN = "po_zalogowaniu", "Po zalogowaniu w portalu"
    PASSWORD = "haslo", "Po podaniu hasła"
    PRIVATE = "prywatny", "Tylko panel administratora"


#: Od najluźniejszego do najostrzejszego. Po tej kolejności dziedziczenie wybiera
#: ostrzejszy poziom, gdy folder nadrzędny jest bardziej zamknięty niż podfolder.
SUROWOSC: tuple[str, ...] = (
    MediaAccess.PUBLIC,
    MediaAccess.AFTER_LOGIN,
    MediaAccess.PASSWORD,
    MediaAccess.PRIVATE,
)


def losowe_haslo() -> str:
    """Proponowane hasło udostępnienia — czytelne, bez znaków łatwych do pomylenia."""
    znaki = "abcdefghijkmnpqrstuvwxyz23456789"
    return "".join(secrets.choice(znaki) for _ in range(DLUGOSC_HASLA))


class MediaFolder(TimeStampedModel):
    """Folder biblioteki. Może mieć folder nadrzędny i własny poziom dostępu."""

    name = models.CharField("nazwa", max_length=160)
    slug = models.SlugField("adres", max_length=180, unique=True, blank=True)
    parent = models.ForeignKey(
        "self",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="children",
        verbose_name="folder nadrzędny",
    )
    description = models.TextField("opis", blank=True)
    access = models.CharField(
        "dostęp",
        max_length=16,
        choices=MediaAccess.choices,
        default=MediaAccess.PRIVATE,
        help_text=(
            "Nowy folder jest domyślnie prywatny — udostępnia się go świadomie, "
            "a nie przez zapomnienie o ustawieniu."
        ),
    )
    share_password = models.CharField(
        "hasło udostępnienia",
        max_length=64,
        blank=True,
        help_text=(
            "Wymagane przy dostępie „po podaniu hasła”. Widoczne tylko w panelu — "
            "możesz je podyktować odbiorcy i zmienić w każdej chwili."
        ),
    )
    order = models.PositiveSmallIntegerField("kolejność", default=0)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="media_folders",
        verbose_name="założył",
    )

    class Meta:
        verbose_name = "folder mediów"
        verbose_name_plural = "foldery mediów"
        ordering = ("order", "name")

    def __str__(self) -> str:
        return self.name

    def save(self, *args: object, **kwargs: object) -> None:
        if not self.slug:
            # Adres składamy z nazwy, a unikalność domyka licznik: dwa foldery „Umowy"
            # w różnych gałęziach to zwykła sytuacja, a adres musi zostać jeden.
            trzon = slugify(self.name)[:150] or "folder"
            kandydat = trzon
            numer = 2
            while MediaFolder.objects.filter(slug=kandydat).exclude(pk=self.pk).exists():
                kandydat = f"{trzon}-{numer}"
                numer += 1
            self.slug = kandydat
        super().save(*args, **kwargs)  # type: ignore[arg-type]

    def get_absolute_url(self) -> str:
        return reverse("media_library:folder", kwargs={"slug": self.slug})

    @property
    def sciezka(self) -> list["MediaFolder"]:
        """Folder i wszyscy jego przodkowie, od korzenia. Do okruszków w panelu."""
        wynik: list[MediaFolder] = []
        biezacy: MediaFolder | None = self
        # Ograniczenie długości chroni przed pętlą, gdyby ktoś ustawił folder sam na siebie
        # przez surowe zapytanie — panel na to nie pozwala.
        while biezacy is not None and len(wynik) < 20:
            wynik.insert(0, biezacy)
            biezacy = biezacy.parent
        return wynik

    @property
    def dostep_wypadkowy(self) -> str:
        """Najostrzejszy poziom dostępu na całej ścieżce od korzenia.

        Folder publiczny wewnątrz prywatnego jest prywatny — inaczej jedna pomyłka
        w podfolderze wystawiłaby zawartość całej gałęzi.
        """
        return max((folder.access for folder in self.sciezka), key=SUROWOSC.index)

    @property
    def haslo_wymagane(self) -> bool:
        return self.dostep_wypadkowy == MediaAccess.PASSWORD

    @property
    def folder_hasla(self) -> "MediaFolder | None":
        """Folder na ścieżce, który wprowadza wymóg hasła. Tam trzymane jest hasło."""
        for folder in self.sciezka:
            if folder.access == MediaAccess.PASSWORD:
                return folder
        return None


class MediaFile(TimeStampedModel):
    """Jeden plik w folderze: zdjęcie, film albo dokument."""

    folder = models.ForeignKey(
        MediaFolder, on_delete=models.CASCADE, related_name="files", verbose_name="folder"
    )
    file = models.FileField("plik", upload_to="biblioteka/%Y/%m/", storage=biblioteka_storage)
    title = models.CharField("tytuł", max_length=200, blank=True)
    alt_text = models.CharField(
        "opis alternatywny",
        max_length=200,
        blank=True,
        help_text="Czym jest ten plik — dla osób korzystających z czytnika ekranu.",
    )
    order = models.PositiveSmallIntegerField("kolejność", default=0)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="media_files",
        verbose_name="wgrał",
    )

    class Meta:
        verbose_name = "plik w bibliotece"
        verbose_name_plural = "pliki w bibliotece"
        ordering = ("order", "id")

    def __str__(self) -> str:
        return self.nazwa_widoczna

    def get_absolute_url(self) -> str:
        return reverse("media_library:plik", kwargs={"pk": self.pk})

    @property
    def nazwa_widoczna(self) -> str:
        """Tytuł wpisany przez redakcję, a bez niego nazwa pliku."""
        return self.title or Path(self.file.name or "plik").name

    @property
    def rozszerzenie(self) -> str:
        return Path(self.file.name or "").suffix.lower()

    @property
    def czy_obraz(self) -> bool:
        return self.rozszerzenie in ROZSZERZENIA_OBRAZOW

    @property
    def czy_film(self) -> bool:
        return self.rozszerzenie in ROZSZERZENIA_FILMOW

    @property
    def rodzaj(self) -> str:
        """Nazwa rodzaju do pokazania w panelu i na stronie folderu."""
        if self.czy_obraz:
            return "obraz"
        if self.czy_film:
            return "film"
        return "dokument"

    @property
    def rozmiar_kb(self) -> int:
        """Rozmiar w kilobajtach. Zero, gdy pliku nie ma na dysku."""
        try:
            return max(1, self.file.size // 1024)
        except (OSError, ValueError):
            return 0
