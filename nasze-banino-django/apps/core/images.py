"""Obrazy portalu: konwersja do WebP, unikalne nazwy plików i opisy dla SEO.

Rozkaz Szymona z 2026-08-01: **każdy** obraz wgrany do portalu — przez klienta
w kreatorze ogłoszenia albo przez administratora w panelu — jest zamieniany na WebP.
Powód jest praktyczny: WebP waży zwykle 25–35% mniej niż JPEG przy tej samej jakości,
a szybkość wczytywania strony jest czynnikiem oceny w wyszukiwarce.

Trzy rzeczy dzieją się tu razem, bo są nierozdzielne:

1. **Konwersja.** Cokolwiek przyszło (JPEG, PNG, HEIC z telefonu, GIF), wychodzi WebP.
2. **Unikalna nazwa.** Do nazwy dokładamy skrót treści pliku. To nie jest kaprys:
   dwa różne zdjęcia o nazwie `IMG_1234.jpg` nie mogą się nadpisać, a Google nie
   powinien widzieć wielu adresów prowadzących do tego samego obrazu.
3. **Opis alternatywny i tytuł.** Każdy obraz ma `alt` i `title`. Jeśli człowiek ich
   nie wpisał, składamy je z tego, co portal już wie o obiekcie — patrz `AutoOpisMixin`.

Skalowanie i jakość ustawia się w panelu (`SeoSettings`), a nie w kodzie, bo to
decyzja redakcyjna: ile ważą zdjęcia wobec tego, jak wyglądają.
"""

from __future__ import annotations

import hashlib
import io
from pathlib import Path
from urllib.parse import urlsplit

from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile, UploadedFile
from django.db import models
from django.utils.text import slugify
from PIL import Image, ImageOps

#: Rozszerzenie i format docelowy. Jedno miejsce, żeby nie rozjechało się z nazwą pliku.
ROZSZERZENIE = ".webp"
FORMAT = "WEBP"

#: Ile znaków skrótu treści dokładamy do nazwy. Osiem znaków szesnastkowych to
#: 4 miliardy kombinacji — dość, żeby nie trafić w kolizję, i krótko, żeby adres
#: obrazu dało się przeczytać.
DLUGOSC_SKROTU = 8

#: Formaty z przezroczystością. Przy nich zostawiamy kanał alfa; przy pozostałych
#: spłaszczamy do RGB, bo WebP bez alfy jest mniejszy.
TRYBY_Z_PRZEZROCZYSTOSCIA = frozenset({"RGBA", "LA", "PA"})


def _ustawienia() -> tuple[int, int, bool]:
    """Zwraca (jakość, najdłuższy bok, czy bez straty) z konfiguracji SEO w panelu."""
    from .models import SeoSettings

    config = SeoSettings.load()
    return (config.image_webp_quality, config.image_max_dimension, config.image_lossless)


def nazwa_webp(nazwa_zrodlowa: str, zawartosc: bytes) -> str:
    """Buduje nazwę pliku wynikowego: czytelny człon plus skrót treści.

    `Zdjęcie Rowerу IMG_20.jpg` → `zdjecie-rower-img-20-1f4a9c2b.webp`

    Człon czytelny zostaje, bo nazwa pliku obrazu jest jednym z sygnałów dla
    wyszukiwarki. Skrót treści daje unikalność bez losowości: dwa różne zdjęcia
    o nazwie `IMG_1234.jpg` nie mogą się nadpisać.

    Uwaga na jedną rzecz sprawdzoną testem: gdy plik o **dokładnie** takiej nazwie
    już leży w magazynie, Django dokleja własny przyrostek (`…-fc6c104b_HEYKR2N.webp`).
    Czyli powtórne wgranie tego samego zdjęcia daje drugi plik, a nie odwołanie do
    pierwszego. Tak jest bezpieczniej — nigdy nie podmieniamy cudzego obrazu — i nie
    warto tego obchodzić, bo odzysk po skrócie treści wymagałby zaufania, że skrót
    nigdy się nie powtórzy między różnymi plikami.
    """
    # `slugify` zostawia podkreślenia, a w adresie obrazu Google czyta jako separator
    # słów wyłącznie łącznik — `img_1234` to dla niego jedno słowo, `img-1234` dwa.
    trzon = slugify(Path(nazwa_zrodlowa).stem).replace("_", "-")[:60] or "obraz"
    skrot = hashlib.sha256(zawartosc).hexdigest()[:DLUGOSC_SKROTU]
    return f"{trzon}-{skrot}{ROZSZERZENIE}"


def do_webp(plik: UploadedFile) -> ContentFile | None:
    """Zamienia wgrany plik na WebP. Zwraca `None`, gdy to nie jest obraz.

    Obraz jest przy okazji obracany zgodnie z zapisem EXIF (zdjęcia z telefonu
    bywają zapisane „na boku") i zmniejszany, jeśli przekracza ustawiony w panelu
    najdłuższy bok. Zwrot `None` zamiast wyjątku jest świadomy: o tym, że plik nie
    jest obrazem, ma powiedzieć walidacja formularza, a nie warstwa zapisu.
    """
    jakosc, maks_bok, bez_straty = _ustawienia()
    plik.seek(0)
    surowe = plik.read()
    plik.seek(0)
    try:
        obraz = Image.open(io.BytesIO(surowe))
        obraz.load()
    except (OSError, ValueError, Image.DecompressionBombError):
        return None

    # Obrót z EXIF musi pójść przed skalowaniem, inaczej liczylibyśmy boki na leżąco.
    obraz = ImageOps.exif_transpose(obraz) or obraz

    if obraz.mode in TRYBY_Z_PRZEZROCZYSTOSCIA or "transparency" in obraz.info:
        obraz = obraz.convert("RGBA")
    else:
        obraz = obraz.convert("RGB")

    if maks_bok > 0 and max(obraz.size) > maks_bok:
        obraz.thumbnail((maks_bok, maks_bok), Image.Resampling.LANCZOS)

    bufor = io.BytesIO()
    obraz.save(bufor, format=FORMAT, quality=jakosc, lossless=bez_straty, method=6)
    dane = bufor.getvalue()
    return ContentFile(dane, name=nazwa_webp(plik.name or "obraz", dane))


class WebPImageField(models.ImageField):
    """Pole obrazu, które **zawsze** zapisuje WebP.

    Konwersja siedzi w polu, a nie w formularzu ani w widoku, i to jest tu sedno:
    obraz może przyjść z kreatora ogłoszenia, z panelu administratora, z seedera
    albo z komendy naprawczej. Gdyby zamiana leżała w jednym z tych miejsc, pozostałe
    wpuszczałyby do portalu pliki JPEG i cały wysiłek byłby pozorny.
    """

    def pre_save(self, model_instance: models.Model, add: bool) -> object:
        """Zamienia wgrany plik na WebP **przed** zatwierdzeniem go w magazynie.

        🔴 Kolejność jest tu wszystkim i wcześniej była odwrotna. `FileField.pre_save`
        zapisuje plik do magazynu od razu — więc konwersja po wywołaniu `super()` dawała
        **dwa** pliki: oryginał pod własną nazwą i WebP. Baza znała tylko WebP, a oryginał
        zostawał na dysku na zawsze. Zmierzone 2026-08-05: w bazie 75 obrazów, wszystkie
        `.webp`, a na dysku 373 pliki, do których nic nie prowadziło. Gorzej: oryginał
        grafiki asystenta leżał pod przewidywalnym adresem `/media/artykuly/RRRR/MM/<slug>.jpg`,
        czyli pełnowymiarowe zdjęcie **nieopublikowanego** artykułu było publicznie dostępne.

        Dlatego najpierw podmieniamy wartość pola na przetworzony plik, a dopiero potem
        pozwalamy `FileField` go zatwierdzić. Wynik: jeden plik, jedna nazwa, żadnych sierot.

        Przetwarzamy wyłącznie świeżo wgrany plik. Obraz już zapisany w portalu nie ma
        `file` typu upload i nie wolno go ruszać przy każdym zapisie — inaczej każda
        edycja opisu obniżałaby jakość zdjęcia o kolejne kilka procent.
        """
        plik = getattr(model_instance, self.attname, None)
        surowy = getattr(plik, "_file", None)
        if isinstance(surowy, UploadedFile):
            przetworzony = do_webp(surowy)
            if przetworzony is not None:
                przetworzony.seek(0)
                # Przypisanie do pola, nie `plik.save(...)`: to drugie zatwierdziłoby plik
                # tu, a `super().pre_save` zapisałby go drugi raz.
                setattr(
                    model_instance,
                    self.attname,
                    SimpleUploadedFile(
                        przetworzony.name or "obraz.webp",
                        przetworzony.read(),
                        content_type="image/webp",
                    ),
                )
        return super().pre_save(model_instance, add)


class AutoOpisMixin(models.Model):
    """Dokłada obrazowi opis alternatywny i tytuł — wpisany albo złożony z danych.

    Wymóg Szymona: „zdjęcie ma wymagać zawsze altów, albo mają być autoalty i title".
    Wybraliśmy drogę drugą, bo pierwsza w praktyce kończy się altami w rodzaju
    „zdjęcie1" — człowiek zmuszony do wypełnienia pola wpisuje cokolwiek, a taki opis
    jest dla wyszukiwarki gorszy niż złożony automatycznie z prawdziwych danych.

    Model dziedziczący podaje `opis_zrodlowy()` — zdanie opisujące, co jest na obrazie.
    Pola `alt_text` i `title_text` zostają do ręcznej poprawy i mają pierwszeństwo.
    """

    alt_text = models.CharField(
        "opis alternatywny (alt)",
        max_length=200,
        blank=True,
        help_text=(
            "Czym jest ten obraz, dla osób korzystających z czytnika ekranu i dla "
            "wyszukiwarki. Puste pole = opis składany automatycznie z danych obiektu."
        ),
    )
    title_text = models.CharField(
        "tytuł obrazu (title)",
        max_length=200,
        blank=True,
        help_text="Podpowiedź po najechaniu kursorem. Puste = tak jak opis alternatywny.",
    )

    class Meta:
        abstract = True

    def opis_zrodlowy(self) -> str:
        """Zdanie opisujące obraz, składane z danych obiektu.

        Nadpisywane w każdym modelu z obrazem — tylko on wie, co go opisuje.
        """
        raise NotImplementedError

    def save(self, *args: object, **kwargs: object) -> None:
        """Zapisuje obiekt, uzupełniając pusty opis i tytuł obrazu.

        Rozkaz Szymona z 2026-08-02: opis i tytuł mają być **wymagane**, a jeśli
        jakimś cudem nie zostaną wpisane — wygenerowane. Robimy to przy zapisie,
        a nie dopiero przy wyświetlaniu, z trzech powodów:

        · redaktor widzi w panelu gotowy tekst i może go poprawić, zamiast zgadywać,
          co portal wstawi,
        · opis jedzie razem z danymi (eksport, kopia zapasowa, przyszłe API),
        · wyszukiwarka widzi to samo, co panel — jedna wersja prawdy.

        Wpisany tekst ma pierwszeństwo i nigdy nie jest nadpisywany.
        """
        if not self.alt_text:
            self.alt_text = self.opis_zrodlowy()[:200]
        if not self.title_text:
            self.title_text = self.alt_text[:200]
        super().save(*args, **kwargs)

    @property
    def seo_alt(self) -> str:
        """Opis alternatywny gotowy do wstawienia w szablon. Nigdy pusty."""
        return self.alt_text.strip() or self.opis_zrodlowy()

    @property
    def seo_title(self) -> str:
        """Tytuł obrazu gotowy do wstawienia w szablon. Nigdy pusty."""
        return self.title_text.strip() or self.seo_alt


#: Zdanie, którym oznaczamy obraz powstały w modelu generatywnym.
#:
#: 🔴 Nie jest to ozdoba redakcyjna, tylko obowiązek. Rozporządzenie (UE) 2024/1689
#: (AI Act) w art. 50 ust. 4 nakazuje temu, kto **stosuje** system AI, ujawnić, że obraz
#: został wygenerowany lub zmanipulowany, gdy przedstawia istniejące osoby, miejsca,
#: obiekty albo zdarzenia w sposób, który mógłby zostać wzięty za autentyczny. Nasze
#: ilustracje wyglądają jak zdjęcia prasowe z Banina, więc mieszczą się w tym opisie.
#: Przepis stosuje się od 2 sierpnia 2026 — czyli już.
PODPIS_AI = "Ilustracja wygenerowana przez sztuczną inteligencję"

#: Ta sama informacja **bez polskich znaków** — do wypalenia w pikselach obrazu.
#:
#: 🔴 Nie jest to niechlujstwo, tylko wybór z pomiaru. Wbudowany krój Pillow nie ma
#: znaków „ą" i „ę": pierwsza wersja napisu wyszła na obrazie jako „sztuczn□
#: inteligencj□" (zmierzone 2026-08-04). Krój z pliku systemowego rozwiązałby wygląd
#: i zepsułby przenośność — inne ścieżki na macOS i w kontenerze, czyli dokładnie ten
#: rodzaj zaszytej ścieżki, którego w projekcie nie ma prawa być. Informacja waży tu
#: więcej niż ozdoba, więc napis w obrazie jest w samym alfabecie łacińskim, a pełne
#: zdanie po polsku stoi w podpisie pod obrazem.
#:
#: Zmiana tego tekstu na wersję z ogonkami zepsułaby oznaczenie po cichu — pilnuje
#: tego test sprawdzający, że tekst jest w całości w ASCII.
PODPIS_AI_W_OBRAZIE = "Ilustracja wygenerowana przez AI"


class PochodzenieObrazuMixin(models.Model):
    """Skąd wziął się obraz i czym jest — do podpisu pod zdjęciem.

    Trzy pytania, na które portal musi umieć odpowiedzieć przy każdym obrazie:
    czy powstał maszynowo (obowiązek oznaczenia), kto jest autorem (prawo autorskie)
    i na jakiej podstawie go używamy (licencja albo zgoda). Bez zapisania tego przy
    obrazie odpowiedź istnieje tylko w pamięci osoby, która go wstawiła.

    Pola są **puste dla własnych zdjęć redakcji** — wtedy podpisu nie ma i tak ma być.
    Wypełnia się je, gdy obraz jest cudzy albo maszynowy.
    """

    obraz_ai = models.BooleanField(
        "obraz wygenerowany przez AI",
        default=False,
        help_text=(
            "Zaznacz, jeśli obraz powstał w modelu generatywnym. Portal dopisze wtedy pod "
            "zdjęciem wymaganą informację, a sam obraz ma ją wypaloną w dolnym pasku."
        ),
    )
    obraz_autor = models.CharField(
        "autor obrazu",
        max_length=200,
        blank=True,
        help_text="Kto zrobił zdjęcie albo do kogo należy. Puste = zdjęcie własne redakcji.",
    )
    obraz_zrodlo = models.URLField(
        "źródło obrazu",
        max_length=500,
        blank=True,
        help_text="Adres strony, z której obraz pochodzi. Wymagany przy obrazach cudzych.",
    )
    obraz_licencja = models.CharField(
        "podstawa użycia",
        max_length=200,
        blank=True,
        help_text=(
            "Na jakiej podstawie używamy tego obrazu: nazwa licencji (np. CC BY 4.0), "
            "„zgoda właściciela”, „domena publiczna”. Puste przy obrazach własnych."
        ),
    )

    class Meta:
        abstract = True

    @property
    def podpis_obrazu(self) -> str:
        """Podpis do wstawienia pod obrazem. Pusty, gdy nie ma czego podpisywać.

        Kolejność członów jest celowa: informacja o maszynowym pochodzeniu idzie
        **pierwsza**, bo to ona ma trafić do czytelnika nawet wtedy, gdy resztę podpisu
        przegapi. Dalej autor, dalej podstawa użycia.
        """
        czlony: list[str] = []
        if self.obraz_ai:
            czlony.append(PODPIS_AI)
        if self.obraz_autor:
            czlony.append(f"Fot. {self.obraz_autor}")
        elif self.obraz_zrodlo:
            # Obraz cudzy bez podanego autora podpisujemy przynajmniej serwisem, z którego
            # pochodzi. Sam adres w bazie nikogo nie informuje — czytelnik go nie widzi.
            czlony.append(f"Źródło: {self.gospodarz_zrodla}")
        if self.obraz_licencja:
            czlony.append(self.obraz_licencja)
        return " · ".join(czlony)

    @property
    def gospodarz_zrodla(self) -> str:
        """Sama nazwa serwisu z adresu źródła, bez ścieżki. Pusta, gdy źródła nie ma."""
        if not self.obraz_zrodlo:
            return ""
        # `hostname`, nie `netloc`: netloc niesie „użytkownik:hasło@" i numer portu.
        # Zmierzone: dla `https://user:tajne@example.com/foto.jpg` podpis pod zdjęciem
        # wypisywał hasło. `hostname` daje też od razu małe litery.
        gospodarz = urlsplit(self.obraz_zrodlo).hostname or ""
        return gospodarz.removeprefix("www.") or self.obraz_zrodlo
