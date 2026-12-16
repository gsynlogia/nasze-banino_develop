"""Miejsca reklamowe portalu: belka, prostokąt i pół strony."""

from __future__ import annotations

from django.db import models
from django.utils import timezone

from apps.core.ikony import waliduj_nazwe_ikony
from apps.core.images import AutoOpisMixin, WebPImageField
from apps.core.klasy_css import waliduj_klasy_wygladu
from apps.core.models import TimeStampedModel


class BannerSlot(models.TextChoices):
    """Miejsce, w którym baner się pokazuje — odpowiada formatom z szablonu."""

    LEADERBOARD = "leaderboard", "Belka pozioma (728×90)"
    RECTANGLE = "rectangle", "Prostokąt (300×250)"
    HALF_PAGE = "half_page", "Pół strony (300×600)"


class BannerQuerySet(models.QuerySet):
    """Zapytania o banery aktualnie emitowane."""

    def active(self) -> BannerQuerySet:
        now = timezone.now()
        return self.filter(is_active=True).filter(
            models.Q(starts_at__isnull=True) | models.Q(starts_at__lte=now),
            models.Q(ends_at__isnull=True) | models.Q(ends_at__gt=now),
        )

    def for_slot(self, slot: str) -> BannerQuerySet:
        return self.active().filter(slot=slot)


class Banner(AutoOpisMixin, TimeStampedModel):
    """Baner reklamowy z opcjonalnym okresem emisji.

    Wygląd jest opisany danymi (klasy tła, tekstu i akcentu oraz ikona), a nie
    zaszyty w szablonie. Dzięki temu kreacje z szablonu React dają się odtworzyć
    jeden do jednego, a administrator może dodawać własne bez zmiany kodu.
    """

    slot = models.CharField("miejsce", max_length=16, choices=BannerSlot.choices)
    advertiser = models.CharField("reklamodawca", max_length=120)
    headline = models.CharField("nagłówek", max_length=120)
    headline_highlight = models.CharField(
        "wyróżniona część nagłówka",
        max_length=120,
        blank=True,
        help_text="Druga linia nagłówka w kolorze akcentu, np. nazwa inwestycji.",
    )
    headline_highlight_class = models.CharField(
        "klasa wyróżnionej części nagłówka", max_length=60, default="text-[#D0021B]"
    )
    # Treść jest wielolinijkowa, bo w części kreacji z szablonu jeden akapit ma
    # dwa wiersze złamane twardo. Szablon renderuje ją z `whitespace-pre-line`.
    body = models.TextField("treść", max_length=200, blank=True)
    secondary_body = models.TextField("druga linia treści", max_length=200, blank=True)
    call_to_action = models.CharField(
        "napis na przycisku", max_length=60, blank=True, default="Zapytaj o ofertę"
    )
    price_label = models.CharField("cena / wyróżniona liczba", max_length=60, blank=True)
    price_prefix = models.CharField("podpis nad ceną", max_length=40, blank=True)
    note = models.CharField("dopisek", max_length=80, blank=True)
    icon = models.CharField(
        "ikona",
        max_length=40,
        blank=True,
        validators=[waliduj_nazwe_ikony],
        help_text="Nazwa ikony z zestawu Lucide (https://lucide.dev/icons/), np. „map-pin”. Portal nie używa emoji — wszystkie ikony są jedną kreską z tego zestawu.",
    )
    icon_class = models.CharField(
        "klasa ikony",
        max_length=120,
        default="text-4xl mb-2",
        help_text=(
            "Wygląd ikony. Pozwala odtworzyć kreację, w której znak siedzi "
            "w kolorowym kwadracie, a nie stoi samotnie."
        ),
        validators=[waliduj_klasy_wygladu],
    )
    background_class = models.CharField(
        "klasa tła", max_length=80, default="bg-[#0A1628]",
        help_text="Klasa Tailwind z palety portalu, np. bg-[#8A0413] albo bg-[#0A1628].",
        validators=[waliduj_klasy_wygladu],
    )
    text_class = models.CharField(
        "klasa tekstu",
        max_length=80,
        default="text-white",
        validators=[waliduj_klasy_wygladu],
    )
    accent_class = models.CharField(
        "klasa tekstu pomocniczego",
        max_length=80,
        default="text-[#BBD3DE]",
        validators=[waliduj_klasy_wygladu],
    )
    headline_class = models.CharField(
        "klasa nagłówka",
        max_length=80,
        default="text-lg",
        help_text="Rozmiar i kolor nagłówka kreacji, np. text-lg albo text-xl text-white.",
        validators=[waliduj_klasy_wygladu],
    )
    container_class = models.CharField(
        "klasa marginesu kreacji",
        max_length=60,
        blank=True,
        help_text="Wewnętrzny margines kreacji, np. px-6. Puste pole = wartość domyślna formatu.",
        validators=[waliduj_klasy_wygladu],
    )
    body_class = models.CharField(
        "klasa treści",
        max_length=120,
        blank=True,
        help_text="Pełny zestaw klas akapitu treści. Puste pole = klasa tekstu pomocniczego.",
        validators=[waliduj_klasy_wygladu],
    )
    secondary_body_class = models.CharField(
        "klasa drugiej linii",
        max_length=120,
        blank=True,
        help_text=(
            "Pełny zestaw klas drugiej linii. Pozwala odtworzyć kreację, w której "
            "druga linia jest plakietką na ciemnym tle, a nie zwykłym tekstem. "
            "Puste pole = klasa tekstu pomocniczego."
        ),
        validators=[waliduj_klasy_wygladu],
    )
    cta_class = models.CharField(
        "klasa przycisku",
        max_length=120,
        default="bg-white text-[#0A1628] font-bold",
        help_text="Tło, kolor i grubość napisu na przycisku kreacji.",
        validators=[waliduj_klasy_wygladu],
    )
    note_class = models.CharField(
        "klasa dopisku",
        max_length=80,
        default="opacity-60",
        help_text="Kolor dopisku „REKLAMA” — w każdej kreacji inny.",
        validators=[waliduj_klasy_wygladu],
    )
    target_url = models.URLField("adres docelowy", max_length=500, blank=True)
    image = WebPImageField("grafika", upload_to="banery/", blank=True)
    image_url = models.URLField("adres grafiki", max_length=500, blank=True)

    is_active = models.BooleanField("aktywny", default=True)
    starts_at = models.DateTimeField("emisja od", null=True, blank=True)
    ends_at = models.DateTimeField("emisja do", null=True, blank=True)
    order = models.PositiveSmallIntegerField("kolejność", default=0)

    objects = BannerQuerySet.as_manager()

    class Meta:
        verbose_name = "baner reklamowy"
        verbose_name_plural = "banery reklamowe"
        ordering = ("slot", "order", "-created_at")

    def __str__(self) -> str:
        return f"{self.get_slot_display()}: {self.advertiser}"

    def opis_zrodlowy(self) -> str:
        """Opis kreacji reklamowej — z nagłówka i nazwy reklamodawcy.

        Sięgał tu wcześniej po `self.title`, którego ten model nie ma; nikt tego
        nie zauważył, bo opis składał się dopiero przy wyświetlaniu, a szablony
        kreacji nie pokazują obrazu z opisem. Wyszło przy uzupełnianiu opisu
        w chwili zapisu.
        """
        czlony = [c for c in (self.headline, self.advertiser) if c]
        return f"Reklama: {' — '.join(czlony)}" if czlony else "Reklama"

    @property
    def display_image(self) -> str:
        if self.image:
            return self.image.url
        return self.image_url


class BannerFeature(models.Model):
    """Punkt na liście zalet w kreacji formatu pół strony."""

    banner = models.ForeignKey(
        Banner, on_delete=models.CASCADE, related_name="features", verbose_name="baner"
    )
    order = models.PositiveSmallIntegerField("kolejność", default=0)
    label = models.CharField("treść punktu", max_length=120)

    class Meta:
        verbose_name = "punkt kreacji"
        verbose_name_plural = "punkty kreacji"
        ordering = ("order", "id")

    def __str__(self) -> str:
        return self.label
