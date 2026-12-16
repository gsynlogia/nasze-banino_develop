"""Katalog lokalnych firm wraz z ocenami mieszkańców."""

from __future__ import annotations

from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Avg, Count
from django.urls import reverse

from apps.core.edytor import TrescHtmlMixin
from apps.core.images import AutoOpisMixin, WebPImageField
from apps.core.moderacja import ModerowanaQuerySet, ModerowanaTresc, skroc
from apps.core.models import SluggedModel, TimeStampedModel


class BusinessCategory(SluggedModel, TimeStampedModel):
    """Branża firmy: Handel, Motoryzacja, Gastronomia, Budownictwo, Edukacja, Zdrowie."""

    name = models.CharField("nazwa", max_length=80, unique=True)
    order = models.PositiveSmallIntegerField("kolejność", default=0)

    slug_source_field = "name"

    class Meta:
        verbose_name = "branża"
        verbose_name_plural = "branże"
        ordering = ("order", "name")

    def __str__(self) -> str:
        return self.name


class Business(AutoOpisMixin, TrescHtmlMixin, SluggedModel, TimeStampedModel):
    """Wpis firmy w katalogu."""

    name = models.CharField("nazwa firmy", max_length=200)
    category = models.ForeignKey(
        BusinessCategory,
        on_delete=models.PROTECT,
        related_name="businesses",
        verbose_name="branża",
    )
    address = models.CharField("adres", max_length=200)
    phone = models.CharField("telefon", max_length=40)
    description = models.TextField("opis")
    #: Opis firmy redaguje panel, więc trzyma HTML — patrz `TrescHtmlMixin`.
    pola_html = ("description",)
    # ── Punkt na mapie ─────────────────────────────────────────────────────────
    # Współrzędne trzymamy przy treści, a nie odpytujemy wyszukiwarki adresów przy
    # każdym wyświetleniu: usługa jest darmowa i ma limity, a adres i tak się nie
    # zmienia. Puste pola znaczą „bez mapy" — wtedy sekcja mapy się nie pokazuje.
    latitude = models.DecimalField(
        "szerokość geograficzna", max_digits=9, decimal_places=6, null=True, blank=True
    )
    longitude = models.DecimalField(
        "długość geograficzna", max_digits=9, decimal_places=6, null=True, blank=True
    )

    image = WebPImageField("zdjęcie", upload_to="firmy/", blank=True)
    image_url = models.URLField("adres zdjęcia", max_length=500, blank=True)
    is_published = models.BooleanField("widoczna w katalogu", default=True)

    slug_source_field = "name"

    class Meta:
        verbose_name = "firma"
        verbose_name_plural = "firmy"
        ordering = ("name",)

    def __str__(self) -> str:
        return self.name

    def opis_zrodlowy(self) -> str:
        """Opis zdjęcia firmy — nazwa, branża i miejscowość."""
        czlony = [self.name]
        kategoria = getattr(self.category, "name", "")
        if kategoria:
            czlony.append(kategoria)
        if getattr(self, "address", ""):
            czlony.append(self.address)
        return " — ".join(czlony)

    def get_absolute_url(self) -> str:
        return reverse("directory:detail", kwargs={"slug": self.slug})

    @property
    def display_image(self) -> str:
        if self.image:
            return self.image.url
        return self.image_url

    @property
    def rating_average(self) -> Decimal:
        """Średnia ocen zaokrąglona do jednego miejsca po przecinku.

        Liczą się wyłącznie oceny zatwierdzone w panelu. Inaczej wystarczyłoby
        wystawić jedną gwiazdkę, żeby zbić ocenę firmy jeszcze przed tym, jak
        ktokolwiek tę ocenę przeczytał.
        """
        summary = self.reviews.zaakceptowane().aggregate(
            average=Avg("score"), total=Count("id")
        )
        average = summary["average"]
        if average is None:
            return Decimal("0.0")
        return Decimal(str(average)).quantize(Decimal("0.1"))

    @property
    def rating_count(self) -> int:
        return self.reviews.zaakceptowane().count()


class BusinessOpeningHours(models.Model):
    """Wiersz godzin otwarcia — dowolny opis, tak jak w szablonie."""

    business = models.ForeignKey(
        Business, on_delete=models.CASCADE, related_name="opening_hours", verbose_name="firma"
    )
    order = models.PositiveSmallIntegerField("kolejność", default=0)
    label = models.CharField("wiersz", max_length=80)

    class Meta:
        verbose_name = "godziny otwarcia"
        verbose_name_plural = "godziny otwarcia"
        ordering = ("order", "id")

    def __str__(self) -> str:
        return f"{self.business.name}: {self.label}"


class BusinessTag(models.Model):
    """Znacznik oferty firmy pokazywany jako plakietka."""

    business = models.ForeignKey(
        Business, on_delete=models.CASCADE, related_name="tags", verbose_name="firma"
    )
    order = models.PositiveSmallIntegerField("kolejność", default=0)
    label = models.CharField("etykieta", max_length=80)

    class Meta:
        verbose_name = "znacznik oferty"
        verbose_name_plural = "znaczniki oferty"
        ordering = ("order", "id")

    def __str__(self) -> str:
        return self.label


class BusinessReview(ModerowanaTresc, TimeStampedModel):
    """Ocena firmy wystawiona przez zalogowanego klienta.

    Jedno konto = jedna ocena danej firmy. W szablonie oceny dało się mnożyć przez
    czyszczenie pamięci przeglądarki — tutaj pilnuje tego ograniczenie w bazie.
    """

    business = models.ForeignKey(
        Business, on_delete=models.CASCADE, related_name="reviews", verbose_name="firma"
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="business_reviews",
        verbose_name="autor",
    )
    score = models.PositiveSmallIntegerField(
        "ocena", validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    comment = models.TextField("komentarz", blank=True, max_length=1000)

    objects = ModerowanaQuerySet.as_manager()

    class Meta:
        verbose_name = "ocena firmy"
        verbose_name_plural = "oceny firm"
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=["business", "author"], name="jedna_ocena_firmy_na_konto"
            )
        ]

    def __str__(self) -> str:
        return f"{self.business.name}: {self.score}/5"

    def moderacja_tytul(self) -> str:
        return f"{self.score}/5 dla firmy {self.business.name}"

    def moderacja_wyciag(self) -> str:
        return skroc(self.comment)

    def moderacja_autor(self) -> str:
        return self.author.get_username()

    def moderacja_adres_publiczny(self) -> str:
        """Ocena nie ma własnej strony — prowadzimy do wizytówki firmy."""
        return self.business.get_absolute_url()
