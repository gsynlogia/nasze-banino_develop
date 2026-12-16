"""Modele bazowe portalu: singleton konfiguracji, flagi funkcjonalności, wspólne miksy."""

from __future__ import annotations

from typing import ClassVar, Self

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone
from django.utils.text import slugify

from .bloki_strony import wybor_rodzajow
from .edytor import TrescHtmlMixin
from .features import FEATURES_BY_KEY
from .images import WebPImageField


class TimeStampedModel(models.Model):
    """Wspólne znaczniki czasu — jedno miejsce, zamiast powtarzania w każdym modelu."""

    created_at = models.DateTimeField("utworzono", auto_now_add=True)
    updated_at = models.DateTimeField("zmodyfikowano", auto_now=True)

    class Meta:
        abstract = True


class PublishedQuerySet(models.QuerySet):
    """Zapytania wspólne dla wszystkich treści publikowanych."""

    def published(self) -> PublishedQuerySet:
        return self.filter(is_published=True, published_at__lte=timezone.now())

    def na_listach(self) -> PublishedQuerySet:
        """Treść, która wolno pokazać na listach, w wyszukiwarce i w mapie strony.

        Domyślnie to samo co `published`. Modele z poziomami dostępu (artykuły) zawężają
        to dalej — a listy i mapa strony wołają **tę** metodę, więc dołożenie nowego
        poziomu dostępu nie wymaga obchodzenia wszystkich widoków.
        """
        return self.published()


class PublishableModel(TimeStampedModel):
    """Treść, którą redakcja może przygotować i opublikować w wybranym momencie."""

    is_published = models.BooleanField("opublikowane", default=True)
    published_at = models.DateTimeField("data publikacji", default=timezone.now)

    objects = PublishedQuerySet.as_manager()

    class Meta:
        abstract = True


class SluggedModel(models.Model):
    """Model z adresem przyjaznym dla wyszukiwarek, wyliczanym z pola źródłowego."""

    slug = models.SlugField("adres URL", max_length=220, unique=True, blank=True)

    slug_source_field: ClassVar[str] = "title"

    class Meta:
        abstract = True

    def build_slug(self) -> str:
        """Buduje unikalny slug z pola źródłowego, dokładając licznik przy kolizji."""
        raw = getattr(self, self.slug_source_field)
        base = slugify(str(raw), allow_unicode=False)[:200]
        if not base:
            base = self._meta.model_name or "wpis"
        candidate = base
        counter = 2
        queryset = type(self)._default_manager.all()
        if self.pk is not None:
            queryset = queryset.exclude(pk=self.pk)
        while queryset.filter(slug=candidate).exists():
            candidate = f"{base}-{counter}"
            counter += 1
        return candidate

    def save(self, *args: object, **kwargs: object) -> None:
        if not self.slug:
            self.slug = self.build_slug()
        super().save(*args, **kwargs)


class SingletonModel(models.Model):
    """Model o dokładnie jednym rekordzie — konfiguracja globalna.

    Jedyność wymuszona twardo: klucz główny przypinany do 1 przy zapisie,
    usuwanie zablokowane. Dostęp wyłącznie przez `load()`.
    """

    SINGLETON_PK = 1

    class Meta:
        abstract = True

    def save(self, *args: object, **kwargs: object) -> None:
        self.pk = self.SINGLETON_PK
        kwargs.pop("force_insert", None)
        super().save(*args, **kwargs)

    def delete(self, *args: object, **kwargs: object) -> None:
        raise ValidationError("Konfiguracji globalnej nie można usunąć.")

    @classmethod
    def load(cls) -> Self:
        """Zwraca jedyny rekord konfiguracji, zakładając go przy pierwszym użyciu."""
        instance, _ = cls.objects.get_or_create(pk=cls.SINGLETON_PK)
        return instance


class SiteSettings(SingletonModel):
    """Globalna konfiguracja portalu — w pełni edytowalna z panelu administratora."""

    site_name = models.CharField("nazwa portalu", max_length=120, default="Nasze Banino")
    site_tagline = models.CharField(
        "hasło", max_length=200, default="Portal informacyjny Banina i gminy Żukowo"
    )
    meta_description = models.TextField(
        "opis dla wyszukiwarek",
        default=(
            "Aktualności, wydarzenia, ogłoszenia i katalog firm z Banina "
            "oraz gminy Żukowo."
        ),
    )
    footer_about = models.TextField(
        "stopka — o portalu",
        default=(
            "Portal mieszkańców Banina i gminy Żukowo. Piszemy o tym, co dzieje się "
            "na miejscu: inwestycjach, wydarzeniach, sprawach szkoły i sąsiedztwa."
        ),
        help_text=(
            "Akapit pod znakiem portalu w stopce. Był wpisany w szablonie — teraz "
            "redakcja zmienia go bez dotykania kodu."
        ),
    )
    newsletter_note = models.CharField(
        "stopka — podpis pod newsletterem",
        max_length=200,
        default="Jedna wiadomość w tygodniu z tym, co najważniejsze w Baninie.",
        help_text="Zdanie zachęty przy formularzu zapisu na newsletter.",
    )
    logo_overline = models.CharField(
        "logo — słowo nad nazwą",
        max_length=30,
        default="nasze",
        blank=True,
        help_text=(
            "Drobny napis nad znakiem, pisany kapitalikami. Szablon miał tu "
            "„nasza”, co nie zgadzało się z nazwą portalu."
        ),
    )
    logo_word = models.CharField("logo — nazwa", max_length=30, default="BANINO")
    logo_suffix = models.CharField(
        "logo — końcówka", max_length=10, default=".pl", blank=True
    )
    publisher_name = models.CharField(
        "wydawca",
        max_length=200,
        blank=True,
        help_text=(
            "Kto wydaje portal: nazwa firmy albo imię i nazwisko. 🔴 To pole jest podstawą "
            "wyjątku z art. 50 ust. 4 rozporządzenia (UE) 2024/1689: tekst przygotowany "
            "przez asystenta AI nie wymaga oznaczenia tylko wtedy, gdy przechodzi przez "
            "redakcję i **konkretna osoba albo firma ponosi odpowiedzialność redakcyjną** "
            "za publikację. Puste pole = portal tego nie pokazuje."
        ),
    )
    editor_in_chief = models.CharField(
        "redaktor naczelny",
        max_length=200,
        blank=True,
        help_text=(
            "Imię i nazwisko osoby odpowiadającej za treść. Stoi w stopce razem z wydawcą — "
            "tak samo jak w prasie lokalnej."
        ),
    )
    contact_email = models.EmailField("e-mail kontaktowy", default="redakcja@naszebanino.pl")
    contact_phone = models.CharField("telefon", max_length=40, default="58 681 90 11")
    contact_address = models.CharField(
        "adres redakcji", max_length=200, default="ul. Rynkowa 1, 80-297 Banino"
    )
    facebook_url = models.URLField("Facebook", blank=True)
    youtube_url = models.URLField("YouTube", blank=True)
    instagram_url = models.URLField("Instagram", blank=True)
    twitter_url = models.URLField("X (Twitter)", blank=True)

    weather_latitude = models.DecimalField(
        "szerokość geograficzna (pogoda)", max_digits=8, decimal_places=5, default=54.35200
    )
    weather_longitude = models.DecimalField(
        "długość geograficzna (pogoda)", max_digits=8, decimal_places=5, default=18.34100
    )
    weather_location_label = models.CharField(
        "podpis lokalizacji pogody", max_length=80, default="Banino"
    )
    weather_cache_minutes = models.PositiveSmallIntegerField(
        "czas buforowania pogody (min)", default=30
    )

    event_default_duration_minutes = models.PositiveSmallIntegerField(
        "domyślny czas trwania wydarzenia (min)",
        default=120,
        help_text=(
            "Używane w widoku linii czasu, gdy wydarzenie nie ma podanej godziny "
            "zakończenia."
        ),
    )

    listing_free_days = models.PositiveSmallIntegerField(
        "czas publikacji ogłoszenia bez pakietu (dni)",
        default=30,
        help_text="Używane, gdy moduł pakietów płatnych jest wyłączony.",
    )
    listing_locations = models.TextField(
        "miejscowości w ogłoszeniach",
        default="Banino\nŻukowo\nChwaszczyno\nLeźno\nOtomin\nMiszewo\nPępowo",
        help_text="Po jednej w wierszu. Lista wyboru w formularzu dodawania ogłoszenia.",
    )

    turnstile_site_key = models.CharField(
        "Turnstile — klucz witryny",
        max_length=80,
        blank=True,
        help_text="Klucz publiczny widgetu Cloudflare Turnstile. Panel → Turnstile.",
    )
    turnstile_secret_key = models.CharField(
        "Turnstile — klucz tajny",
        max_length=80,
        blank=True,
        help_text="Klucz serwerowy do sprawdzania odpowiedzi. Nigdy nie trafia do przeglądarki.",
    )

    class Meta:
        verbose_name = "konfiguracja portalu"
        verbose_name_plural = "konfiguracja portalu"

    def __str__(self) -> str:
        return self.site_name

    @property
    def listing_location_choices(self) -> list[str]:
        """Miejscowości do wyboru w formularzu ogłoszenia, bez pustych wierszy."""
        return [line.strip() for line in self.listing_locations.splitlines() if line.strip()]

    @property
    def turnstile_ready(self) -> bool:
        """Czy captcha ma czym działać.

        Bez obu kluczy nie stawiamy widgetu ani nie odrzucamy formularzy — inaczej
        świeża instalacja portalu blokowałaby rejestrację, dopóki ktoś nie wpisze
        kluczy Cloudflare.
        """
        return bool(self.turnstile_site_key and self.turnstile_secret_key)


class BlokStronyGlownej(TimeStampedModel):
    """Dział strony głównej — kolejność, nagłówek i liczba pozycji z panelu.

    Rozkaz Szymona z 2026-08-03: strona główna ma być dłuższa, z większą liczbą działów,
    „oczywiście z obsługą również w panelu, abyśmy mogli tym w pełni zarządzać".
    Wcześniej kolejność sekcji, ich nagłówki i liczba kafelków siedziały w szablonie.

    Zachowanie działu (skąd bierze dane, jak wygląda, jakiego modułu wymaga) mieszka
    w rejestrze `apps/core/bloki_strony.py` — tego z panelu ustawić się nie da i nie
    powinno. Tutaj są tylko decyzje redakcyjne.

    Kolejność ustawia się **przeciąganiem** wiersza w panelu, nie wpisywaniem numeru
    (bezwzględny zakaz nr 6 z `CLAUDE.md`).
    """

    rodzaj = models.CharField(
        "dział",
        max_length=40,
        unique=True,
        choices=wybor_rodzajow,
        help_text=(
            "Skąd dział bierze treść. Lista pochodzi z rejestru działów "
            "(`apps/core/bloki_strony.py`) i jest **funkcją**, nie stałą — dzięki temu "
            "dołożenie działu w kodzie nie wymaga migracji. Jeden dział jednego "
            "rodzaju, bo dwa takie same pokazywałyby to samo dwa razy."
        ),
    )
    naglowek = models.CharField(
        "nagłówek",
        max_length=120,
        blank=True,
        help_text="Napis nad działem. Puste pole zostawia nazwę domyślną.",
    )
    liczba_pozycji = models.PositiveSmallIntegerField(
        "liczba pozycji",
        default=3,
        validators=[MinValueValidator(1), MaxValueValidator(12)],
        help_text="Ile kafelków pokazać w tym dziale. Od 1 do 12.",
    )
    is_active = models.BooleanField("pokazuj na stronie głównej", default=True)
    order = models.PositiveSmallIntegerField("kolejność", default=0)

    class Meta:
        verbose_name = "dział strony głównej"
        verbose_name_plural = "działy strony głównej"
        ordering = ("order", "id")

    def __str__(self) -> str:
        return self.naglowek or self.rodzaj

    @property
    def etykieta_rodzaju(self) -> str:
        """Nazwa rodzaju dla listy w panelu — z rejestru, nie z bazy."""
        from apps.core.bloki_strony import RODZAJE

        rodzaj = RODZAJE.get(self.rodzaj)
        return rodzaj.etykieta if rodzaj is not None else f"{self.rodzaj} (nieznany)"


class FeatureFlag(TimeStampedModel):
    """Przełącznik jednej funkcjonalności portalu.

    Rekordy powstają wyłącznie z rejestru w `features.py` (seeder), więc panel
    administratora przełącza istniejące funkcje, a nie tworzy nieobsługiwanych kluczy.
    """

    key = models.CharField("klucz", max_length=60, unique=True, editable=False)
    is_enabled = models.BooleanField("włączona", default=True)

    class Meta:
        verbose_name = "funkcjonalność"
        verbose_name_plural = "funkcjonalności portalu"
        ordering = ("key",)

    def __str__(self) -> str:
        state = "włączona" if self.is_enabled else "wyłączona"
        return f"{self.label} ({state})"

    @property
    def label(self) -> str:
        definition = FEATURES_BY_KEY.get(self.key)
        return definition.label if definition is not None else self.key

    @property
    def description(self) -> str:
        definition = FEATURES_BY_KEY.get(self.key)
        return definition.description if definition is not None else ""

    @property
    def group(self) -> str:
        definition = FEATURES_BY_KEY.get(self.key)
        return definition.group if definition is not None else "Inne"


class InfoPage(SluggedModel, TrescHtmlMixin, PublishableModel):
    """Strona informacyjna portalu: O nas, Kontakt, Reklama, Regulamin, Prywatność.

    Szablon React miał te pozycje w stopce jako przyciski, które nic nie robiły.
    Tutaj są treścią z bazy — redakcja pisze je w panelu, a odnośnik w stopce
    prowadzi do prawdziwej strony.
    """

    title = models.CharField("tytuł", max_length=200)
    lead = models.CharField("zajawka", max_length=300, blank=True)
    body = models.TextField(
        "treść",
        help_text=(
            "Treść strony. Formatowanie robi się przyciskami edytora — "
            "pogrubienie, wypunktowanie, nagłówek, odnośnik."
        ),
    )
    #: Treść strony informacyjnej trzyma HTML z edytora w panelu.
    pola_html = ("body",)
    order = models.PositiveSmallIntegerField("kolejność", default=0)
    show_in_footer = models.BooleanField("pokazuj w stopce", default=True)

    slug_source_field = "title"

    class Meta:
        verbose_name = "strona informacyjna"
        verbose_name_plural = "strony informacyjne"
        ordering = ("order", "title")

    def __str__(self) -> str:
        return self.title

    def get_absolute_url(self) -> str:
        from django.urls import reverse

        return reverse("core:info_page", kwargs={"slug": self.slug})

    @property
    def paragraph_list(self) -> list[str]:
        """Treść rozbita na akapity — pusty wiersz kończy akapit."""
        return [block.strip() for block in self.body.split("\n\n") if block.strip()]


class NewsletterSubscriber(TimeStampedModel):
    """Zapis na newsletter portalu.

    W szablonie React pole i przycisk newslettera były ozdobą. Tutaj zapis trafia
    do bazy, a administrator widzi listę adresów w panelu.
    """

    email = models.EmailField("adres e-mail", unique=True)
    is_active = models.BooleanField("aktywny", default=True)

    class Meta:
        verbose_name = "zapis na newsletter"
        verbose_name_plural = "zapisy na newsletter"
        ordering = ("-created_at",)

    def __str__(self) -> str:
        return self.email


class SeoSettings(SingletonModel):
    """Konfiguracja SEO i optymalizacji obrazów — w całości edytowalna z panelu.

    Wszystko, co wpływa na to, jak portal wygląda w wynikach wyszukiwania, siedzi
    tutaj, a nie w kodzie: wzorce tytułów, adres kanoniczny, obraz do udostępnień,
    ikona strony i parametry zamiany obrazów na WebP.
    """

    canonical_base_url = models.URLField(
        "adres kanoniczny portalu",
        blank=True,
        help_text=(
            "Np. https://naszebanino.pl — bez ukośnika na końcu. Wszystkie odnośniki "
            "kanoniczne i mapa strony będą wskazywać na ten adres. Puste = adres brany "
            "z bieżącego żądania, co przy dwóch domenach na jednej aplikacji daje "
            "dwa różne adresy tej samej strony i wyszukiwarka traktuje je jak duplikaty."
        ),
    )
    title_pattern = models.CharField(
        "wzorzec tytułu podstrony",
        max_length=200,
        default="{tytul} — {portal}",
        help_text=(
            "Sposób łączenia tytułu podstrony z nazwą portalu. Dostępne pola: "
            "{tytul}, {portal}, {haslo}."
        ),
    )
    home_title = models.CharField(
        "tytuł strony głównej",
        max_length=200,
        default="{portal} — {haslo}",
        help_text="Strona główna ma własny wzorzec. Pola: {portal}, {haslo}.",
    )
    title_max_length = models.PositiveSmallIntegerField(
        "maksymalna długość tytułu",
        default=65,
        help_text=(
            "Dłuższe tytuły wyszukiwarka ucina. Portal skróci je sam na granicy słowa, "
            "żeby w wynikach nie było urwanego wyrazu."
        ),
    )
    description_max_length = models.PositiveSmallIntegerField(
        "maksymalna długość opisu",
        default=160,
        help_text="Zalecane 150–160 znaków. Dłuższe opisy są ucinane w wynikach.",
    )
    default_description = models.TextField(
        "opis zapasowy",
        default=(
            "Aktualności, wydarzenia, ogłoszenia i katalog firm z Banina "
            "oraz gminy Żukowo."
        ),
        help_text="Używany, gdy podstrona nie ma z czego złożyć własnego opisu.",
    )
    share_image = WebPImageField(
        "obraz do udostępnień",
        upload_to="seo/",
        blank=True,
        help_text=(
            "Grafika pokazywana przy odnośniku do portalu w mediach społecznościowych "
            "i komunikatorach. Zalecane 1200×630. Zostanie zamieniona na WebP."
        ),
    )
    favicon = WebPImageField(
        "ikona strony (favicon)",
        upload_to="seo/",
        blank=True,
        help_text=(
            "Ikona w karcie przeglądarki. Zalecane 512×512, kwadrat. Puste = portal "
            "rysuje ikonę z logo (czerwony kwadrat z sygnetem), więc karta nigdy nie "
            "zostaje z pustym miejscem."
        ),
    )
    google_site_verification = models.CharField(
        "kod weryfikacyjny Google",
        max_length=120,
        blank=True,
        help_text="Wartość z Google Search Console (sam kod, bez znacznika meta).",
    )
    robots_extra = models.TextField(
        "dodatkowe reguły robots.txt",
        blank=True,
        help_text=(
            "Dopisywane na końcu pliku robots.txt. Adres mapy strony i blokada panelu "
            "są dodawane przez portal automatycznie — nie trzeba ich tu powtarzać."
        ),
    )
    noindex = models.BooleanField(
        "poproś wyszukiwarki o nieindeksowanie",
        default=False,
        help_text=(
            "Włącz na środowisku testowym, żeby wersja rozwojowa portalu nie trafiła "
            "do wyników wyszukiwania obok wersji prawdziwej."
        ),
    )

    image_webp_quality = models.PositiveSmallIntegerField(
        "jakość WebP",
        default=82,
        validators=[MinValueValidator(1), MaxValueValidator(100)],
        help_text="82 to dobry punkt równowagi. Powyżej 90 pliki rosną bez widocznego zysku.",
    )
    image_max_dimension = models.PositiveIntegerField(
        "najdłuższy bok obrazu (piksele)",
        default=1920,
        help_text=(
            "Wgrane obrazy większe niż to są zmniejszane. 0 wyłącza zmniejszanie. "
            "Zdjęcie z telefonu ma zwykle 4000 pikseli — na stronie to czysta strata."
        ),
    )
    image_lossless = models.BooleanField(
        "WebP bez strat",
        default=False,
        help_text=(
            "Włącz tylko dla grafik z ostrymi krawędziami (logo, schematy). "
            "Dla zdjęć daje pliki kilkukrotnie większe bez widocznej różnicy."
        ),
    )

    class Meta:
        verbose_name = "SEO i obrazy"
        verbose_name_plural = "SEO i obrazy"

    def __str__(self) -> str:
        return "Konfiguracja SEO i obrazów"


class SeoTemplate(TimeStampedModel):
    """Wzorzec tytułu i opisu dla jednej sekcji portalu.

    Rekordy zakłada seeder z rejestru w `seo.py`, więc panel nie pozwala dodawać
    własnych kluczy — klucz musi mieć odpowiednik w kodzie, inaczej byłby wzorcem,
    którego nic nie używa. Sama **treść** wzorców jest w pełni edytowalna, i to jest
    tu sedno: o tym, jak portal wygląda w wynikach wyszukiwania, decyduje redakcja.
    """

    key = models.SlugField("klucz sekcji", max_length=60, unique=True, editable=False)
    label = models.CharField("sekcja", max_length=120, editable=False)
    title_pattern = models.CharField(
        "wzorzec tytułu",
        max_length=250,
        help_text="Pola w nawiasach klamrowych zostaną podstawione danymi podstrony.",
    )
    description_pattern = models.TextField(
        "wzorzec opisu",
        blank=True,
        help_text="Puste = opis składany z treści podstrony albo opis zapasowy.",
    )
    placeholders = models.CharField("dostępne pola", max_length=250, editable=False)

    class Meta:
        verbose_name = "wzorzec SEO podstrony"
        verbose_name_plural = "wzorce SEO podstron"
        ordering = ("label",)

    def __str__(self) -> str:
        return self.label


class CookieCategory(TimeStampedModel):
    """Jedna kategoria plików cookie pokazywana w oknie zgody.

    Opisy są treścią prawną, a nie ozdobą szablonu — muszą dać się poprawić
    z panelu bez wydania nowej wersji portalu.
    """

    #: Klucz kategorii niezbędnej. Jej nie da się odznaczyć.
    NECESSARY_KEY = "niezbedne"

    key = models.SlugField(
        "klucz",
        max_length=40,
        unique=True,
        help_text="Nazwa techniczna zapisywana w ciasteczku zgody. Nie zmieniaj po wdrożeniu.",
    )
    name = models.CharField("nazwa", max_length=120)
    description = models.TextField("opis", help_text="Co portal robi z tą grupą ciasteczek.")
    is_required = models.BooleanField(
        "niezbędna",
        default=False,
        help_text="Kategorii niezbędnej użytkownik nie może odznaczyć.",
    )
    order = models.PositiveSmallIntegerField("kolejność", default=0)
    is_active = models.BooleanField("pokazuj", default=True)

    class Meta:
        verbose_name = "kategoria plików cookie"
        verbose_name_plural = "kategorie plików cookie"
        ordering = ("order", "pk")

    def __str__(self) -> str:
        return self.name


class MapSettings(SingletonModel):
    """Konfiguracja map portalu — w całości edytowalna z panelu.

    🔴 **Tu się zmienia dostawcę map.** Portal nigdzie nie zakłada, kto podaje
    kafle ani kto rozpoznaje adresy: bierze to z tych pól. Dziś jest to
    OpenStreetMap, bo Google Maps jest płatne (rozkaz Szymona z 2026-08-02).
    Przejście na inne źródło to zmiana dwóch adresów w tym formularzu, bez
    dotykania kodu.

    Kod obsługi map jest w `apps/core/maps.py` i w `frontend/src/map.ts` —
    obie nazwy są ogólne, żeby przy przyszłej zmianie dostawcy dało się je
    znaleźć jednym szukaniem po słowie „map”.
    """

    tile_url = models.CharField(
        "adres kafli mapy",
        max_length=300,
        default="https://tile.openstreetmap.org/{z}/{x}/{y}.png",
        help_text=(
            "Wzorzec adresu kafla ze znacznikami {z}/{x}/{y}. Domyślnie "
            "OpenStreetMap. Zmiana tego pola zmienia wygląd wszystkich map w portalu."
        ),
    )
    tile_attribution = models.CharField(
        "podpis źródła map",
        max_length=300,
        default='© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
        help_text=(
            "Podpis wymagany przez dostawcę map, pokazywany w rogu mapy. "
            "Usunięcie go przy OpenStreetMap łamie warunki korzystania."
        ),
    )
    max_zoom = models.PositiveSmallIntegerField("największe przybliżenie", default=19)

    geocoder_url = models.CharField(
        "adres wyszukiwania miejsc",
        max_length=300,
        default="https://nominatim.openstreetmap.org/search",
        blank=True,
        help_text=(
            "Usługa rozpoznająca adresy wpisywane w formularzach. Puste pole "
            "wyłącza podpowiedzi adresu — mapy działają dalej."
        ),
    )
    geocoder_country_codes = models.CharField(
        "kraje w podpowiedziach",
        max_length=60,
        default="pl",
        help_text="Kody krajów po przecinku. Zawęża podpowiedzi do właściwego obszaru.",
    )

    default_latitude = models.DecimalField(
        "środek mapy — szerokość", max_digits=9, decimal_places=6, default=54.352000
    )
    default_longitude = models.DecimalField(
        "środek mapy — długość", max_digits=9, decimal_places=6, default=18.341000
    )
    default_zoom = models.PositiveSmallIntegerField("przybliżenie ogólne", default=12)
    detail_zoom = models.PositiveSmallIntegerField("przybliżenie na punkcie", default=16)

    class Meta:
        verbose_name = "konfiguracja map"
        verbose_name_plural = "konfiguracja map"

    def __str__(self) -> str:
        return "Konfiguracja map"

    def user_agent(self) -> str:
        """Nagłówek identyfikujący portal wobec usługi wyszukiwania miejsc.

        Nominatim wymaga, żeby dało się rozpoznać, kto pyta, i podaje to jako
        warunek korzystania. Bierzemy adres kontaktowy portalu z konfiguracji,
        żeby nie było go w kodzie.
        """
        from .services import site_settings

        return f"NaszeBanino/1.0 ({site_settings().contact_email})"


class ModerationSettings(SingletonModel):
    """Które treści od klientów wymagają zatwierdzenia, zanim pokażą się na portalu.

    Rozkaz Szymona z 2026-08-02: wszystko, co dodaje klient, przechodzi przez panel.
    Dlatego każdy przełącznik startuje **włączony**. Zostają w panelu, bo portal ma
    być zarządzalny bez wchodzenia w kod — a rozmowa na forum, w której każda
    odpowiedź czeka na redakcję, przestaje być rozmową. To administrator ma
    decydować, gdzie sito jest potrzebne, a gdzie przeszkadza.
    """

    listings_require_review = models.BooleanField(
        "ogłoszenia wymagają zatwierdzenia",
        default=True,
        help_text="Ogłoszenie klienta pojawia się na portalu dopiero po decyzji w panelu.",
    )
    events_require_review = models.BooleanField(
        "zgłoszone wydarzenia wymagają zatwierdzenia", default=True
    )
    forum_threads_require_review = models.BooleanField(
        "wątki na forum wymagają zatwierdzenia", default=True
    )
    forum_replies_require_review = models.BooleanField(
        "odpowiedzi na forum wymagają zatwierdzenia",
        default=True,
        help_text=(
            "Włączone znaczy, że każda odpowiedź czeka na redakcję. Przy żywej "
            "dyskusji bywa to uciążliwe — wtedy warto wyłączyć samo to pole."
        ),
    )
    reviews_require_review = models.BooleanField(
        "oceny firm wymagają zatwierdzenia",
        default=True,
        help_text="Niezatwierdzona ocena nie liczy się też do średniej firmy.",
    )
    comments_require_review = models.BooleanField(
        "komentarze pod artykułami wymagają zatwierdzenia", default=True
    )

    class Meta:
        verbose_name = "zatwierdzanie treści"
        verbose_name_plural = "zatwierdzanie treści"

    def __str__(self) -> str:
        return "Zatwierdzanie treści od klientów"
