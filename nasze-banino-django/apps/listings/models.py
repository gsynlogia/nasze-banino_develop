"""Ogłoszenia drobne wraz z w pełni konfigurowalnymi pakietami publikacji.

Pakiety są danymi, nie kodem: administrator zakłada własne, ustala ceny i limity
(kategorie, zdjęcia, znaki, czas publikacji, czas wyróżnienia). Gdy moduł pakietów
płatnych jest wyłączony, każde ogłoszenie dostaje pakiet bezpłatny i portal działa
w całości darmowo — bez zmiany w kodzie.
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.urls import reverse
from django.utils import timezone

from apps.core.images import AutoOpisMixin, WebPImageField
from apps.core.moderacja import ModerowanaQuerySet, ModerowanaTresc, skroc
from apps.core.models import SluggedModel, TimeStampedModel
from apps.core.services import site_settings


class ListingCategory(SluggedModel, TimeStampedModel):
    """Kategoria ogłoszeń."""

    name = models.CharField("nazwa", max_length=80, unique=True)
    popularity = models.PositiveIntegerField(
        "popularność",
        default=0,
        help_text="Liczba pokazywana przy kategorii i decydująca o kolejności.",
    )
    is_available_in_free_package = models.BooleanField(
        "dostępna w pakiecie bezpłatnym",
        default=True,
        help_text="Wyłączenie zostawia tę kategorię wyłącznie dla pakietów płatnych.",
    )
    is_active = models.BooleanField("aktywna", default=True)

    slug_source_field = "name"

    class Meta:
        verbose_name = "kategoria ogłoszeń"
        verbose_name_plural = "kategorie ogłoszeń"
        ordering = ("-popularity", "name")

    def __str__(self) -> str:
        return self.name


class ListingPackage(SluggedModel, TimeStampedModel):
    """Pakiet publikacji ogłoszenia — w całości edytowalny z panelu."""

    name = models.CharField("nazwa pakietu", max_length=80, unique=True)
    description = models.TextField("opis", blank=True)
    price = models.DecimalField(
        "cena (zł)",
        max_digits=8,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    is_premium = models.BooleanField(
        "pakiet płatny",
        default=False,
        help_text="Pakiety płatne pokazują się tylko przy włączonym module pakietów.",
    )
    is_default_free = models.BooleanField(
        "pakiet bezpłatny domyślny",
        default=False,
        help_text=(
            "Pakiet nadawany automatycznie, gdy moduł pakietów płatnych jest wyłączony. "
            "Dokładnie jeden pakiet może mieć tę flagę."
        ),
    )

    max_categories = models.PositiveSmallIntegerField("maksymalna liczba kategorii", default=1)
    max_photos = models.PositiveSmallIntegerField("maksymalna liczba zdjęć", default=1)
    max_description_chars = models.PositiveIntegerField("limit znaków opisu", default=600)
    duration_days = models.PositiveSmallIntegerField("czas publikacji (dni)", default=30)
    highlight_days = models.PositiveSmallIntegerField(
        "czas wyróżnienia (dni)",
        default=0,
        help_text="Jak długo ogłoszenie trzyma się na górze listy wyników.",
    )
    badge_label = models.CharField(
        "etykieta plakietki", max_length=40, blank=True, help_text="Np. PREMIUM albo WYRÓŻNIONE."
    )

    is_active = models.BooleanField("aktywny", default=True)
    order = models.PositiveSmallIntegerField("kolejność", default=0)

    slug_source_field = "name"

    class Meta:
        verbose_name = "pakiet ogłoszeń"
        verbose_name_plural = "pakiety ogłoszeń"
        ordering = ("order", "price", "name")
        constraints = [
            models.UniqueConstraint(
                fields=["is_default_free"],
                condition=models.Q(is_default_free=True),
                name="jeden_domyslny_pakiet_bezplatny",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(is_premium=True)
                    | models.Q(is_premium=False, price=Decimal("0.00"))
                ),
                name="pakiet_bezplatny_ma_cene_zero",
            ),
        ]

    def __str__(self) -> str:
        if self.is_premium:
            return f"{self.name} — {self.price} zł"
        return f"{self.name} — bezpłatny"

    def clean(self) -> None:
        super().clean()
        if self.is_default_free and self.is_premium:
            raise ValidationError(
                {"is_default_free": "Pakiet domyślny musi być pakietem bezpłatnym."}
            )

    @property
    def price_label(self) -> str:
        """Cena pokazywana na karcie pakietu — grosze tylko wtedy, gdy są."""
        if self.price % 1:
            return f"{self.price:.2f} zł".replace(".", ",")
        return f"{int(self.price)} zł"

    @property
    def feature_lines(self) -> list[str]:
        """Punkty na karcie pakietu, wyliczone z limitów ustawionych w panelu.

        Nie ma osobnego pola z opisem punktów, bo wtedy administrator mógłby
        obiecać na karcie coś innego, niż pakiet naprawdę daje.
        """
        lines = [
            f"Ogłoszenie przez {self.duration_days} dni",
            f"Do {self.max_photos} zdjęć",
            f"Do {self.max_categories} kategorii",
            f"Opis do {self.max_description_chars} znaków",
        ]
        if self.highlight_days:
            lines.insert(1, f"Wyróżnienie na górze listy przez {self.highlight_days} dni")
        if self.badge_label:
            lines.append(f"Etykieta „{self.badge_label}”")
        return lines

    @classmethod
    def default_free(cls) -> ListingPackage:
        """Zwraca pakiet bezpłatny używany, gdy moduł pakietów płatnych jest wyłączony."""
        package = cls.objects.filter(is_default_free=True, is_active=True).first()
        if package is None:
            raise ListingPackage.DoesNotExist(
                "Brak aktywnego pakietu bezpłatnego — uruchom seeder pakietów."
            )
        return package


class ListingStatus(models.TextChoices):
    """Cykl życia ogłoszenia."""

    DRAFT = "draft", "Szkic"
    AWAITING_EMAIL = "awaiting_email", "Oczekuje na potwierdzenie adresu e-mail"
    AWAITING_PAYMENT = "awaiting_payment", "Oczekuje na płatność"
    AWAITING_REVIEW = "awaiting_review", "Oczekuje na zatwierdzenie"
    PUBLISHED = "published", "Opublikowane"
    REJECTED = "rejected", "Odrzucone"
    EXPIRED = "expired", "Wygasłe"


class ListingQuerySet(ModerowanaQuerySet):
    """Zapytania publiczne — jedno miejsce definiujące, co widzi gość portalu."""

    def visible(self) -> ListingQuerySet:
        """Ogłoszenia widoczne na portalu.

        Warunek zatwierdzenia jest tutaj, a nie w widokach: gość portalu widzi
        ogłoszenia w kilku miejscach (lista, strona główna, szukanie, kategorie),
        a jedno zapomniane sito wystawiłoby niezatwierdzoną treść.
        """
        now = timezone.now()
        return self.zaakceptowane().filter(
            status=ListingStatus.PUBLISHED,
            published_at__lte=now,
            expires_at__gt=now,
        )

    def promoted_first(self) -> ListingQuerySet:
        """Wyróżnione na górze, dopóki trwa ich okno wyróżnienia."""
        now = timezone.now()
        return self.annotate(
            is_currently_promoted=models.Case(
                models.When(highlight_until__gt=now, then=models.Value(1)),
                default=models.Value(0),
                output_field=models.IntegerField(),
            )
        ).order_by("-is_currently_promoted", "-published_at", "-id")


class Listing(SluggedModel, ModerowanaTresc, TimeStampedModel):
    """Ogłoszenie drobne dodane przez klienta portalu.

    Publikacja wymaga zatwierdzenia w panelu (rozkaz Szymona z 2026-08-02) — samo
    potwierdzenie adresu i opłacenie pakietu nie wystawia treści na portal.
    """

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="listings",
        verbose_name="właściciel",
    )
    package = models.ForeignKey(
        ListingPackage,
        on_delete=models.PROTECT,
        related_name="listings",
        verbose_name="pakiet",
    )
    categories = models.ManyToManyField(
        ListingCategory, related_name="listings", verbose_name="kategorie"
    )

    title = models.CharField("tytuł", max_length=200)
    description = models.TextField("opis")
    price_label = models.CharField(
        "cena",
        max_length=60,
        blank=True,
        help_text="Dowolny tekst, np. 285 000 zł, 60 zł/h albo do ustalenia.",
    )
    location = models.CharField("lokalizacja", max_length=120, default="Banino")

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
    contact_phone = models.CharField("telefon kontaktowy", max_length=40)
    seller_label = models.CharField("podpis sprzedającego", max_length=80)

    status = models.CharField(
        "status", max_length=20, choices=ListingStatus.choices, default=ListingStatus.DRAFT
    )
    published_at = models.DateTimeField("data publikacji", null=True, blank=True)
    expires_at = models.DateTimeField("data wygaśnięcia", null=True, blank=True)
    highlight_until = models.DateTimeField("wyróżnione do", null=True, blank=True)
    view_count = models.PositiveIntegerField("liczba odsłon", default=0)

    objects = ListingQuerySet.as_manager()

    class Meta:
        verbose_name = "ogłoszenie"
        verbose_name_plural = "ogłoszenia"
        ordering = ("-published_at", "-created_at")
        indexes = [
            models.Index(fields=["status", "-published_at"]),
            models.Index(fields=["expires_at"]),
        ]

    def __str__(self) -> str:
        return self.title

    def get_absolute_url(self) -> str:
        return reverse("listings:detail", kwargs={"slug": self.slug})

    @property
    def is_visible(self) -> bool:
        """Czy ogłoszenie jest teraz widoczne publicznie.

        Warunek zatwierdzenia jest tu **i** w zapytaniu `visible()`. To nie jest
        powtórzenie z niedopatrzenia: zapytanie odsiewa listy, a ta właściwość
        rozstrzyga o pojedynczym ogłoszeniu, do którego ktoś wchodzi adresem.
        """
        now = timezone.now()
        return (
            self.jest_zaakceptowana
            and self.status == ListingStatus.PUBLISHED
            and self.published_at is not None
            and self.published_at <= now
            and self.expires_at is not None
            and self.expires_at > now
        )

    @property
    def is_promoted(self) -> bool:
        """Czy trwa okno wyróżnienia na liście wyników."""
        return self.highlight_until is not None and self.highlight_until > timezone.now()

    @property
    def days_left(self) -> int:
        """Ile dni publikacji zostało — pokazywane klientowi w jego panelu."""
        if self.expires_at is None:
            return 0
        remaining = self.expires_at - timezone.now()
        return max(remaining.days, 0)

    @property
    def is_awaiting_email(self) -> bool:
        """Czy ogłoszenie czeka na potwierdzenie adresu e-mail właściciela.

        Wystawione jako właściwość, żeby szablony nie porównywały stanu z wpisanym
        z palca łańcuchem — taka kopia rozjechałaby się przy zmianie nazwy stanu.
        """
        return self.status == ListingStatus.AWAITING_EMAIL

    def publish(self) -> None:
        """Publikuje ogłoszenie, licząc okna czasowe z pakietu.

        Czas publikacji bierzemy z pakietu; przy wyłączonym module pakietów pakiet
        bezpłatny ma czas z konfiguracji portalu, więc jedno pokrętło w panelu
        wystarcza do zmiany zachowania całego portalu.
        """
        now = timezone.now()
        duration = self.package.duration_days
        if not self.package.is_premium:
            duration = site_settings().listing_free_days
        self.published_at = now
        self.expires_at = now + timedelta(days=duration)
        if self.package.highlight_days > 0:
            self.highlight_until = now + timedelta(days=self.package.highlight_days)
        self.status = ListingStatus.PUBLISHED
        self.save(
            update_fields=[
                "published_at",
                "expires_at",
                "highlight_until",
                "status",
                "updated_at",
            ]
        )

    def mark_expired(self) -> None:
        """Oznacza ogłoszenie jako wygasłe — wołane przez komendę porządkową."""
        self.status = ListingStatus.EXPIRED
        self.save(update_fields=["status", "updated_at"])

    # ── zatwierdzanie w panelu ──────────────────────────────────────────────────

    def po_akceptacji(self) -> None:
        """Po zatwierdzeniu dopuszczamy ogłoszenie tą samą drogą, co zawsze.

        Nie publikujemy tu wprost: `finalize_listing` sprawdza jeszcze potwierdzenie
        adresu i opłatę. Gdyby akceptacja publikowała sama, zatwierdzenie ogłoszenia
        gościa z niepotwierdzonym adresem obeszłoby obie bramki.
        """
        from .services import finalize_listing

        finalize_listing(self)

    def po_odrzuceniu(self) -> None:
        """Odrzucone ogłoszenie znika z portalu i widzi to jego autor w panelu."""
        if self.status != ListingStatus.REJECTED:
            self.status = ListingStatus.REJECTED
            self.save(update_fields=["status", "updated_at"])

    def moderacja_tytul(self) -> str:
        return self.title

    def moderacja_wyciag(self) -> str:
        return skroc(self.description)

    def moderacja_autor(self) -> str:
        return self.seller_label or self.owner.get_username()


class ListingPhoto(AutoOpisMixin, models.Model):
    """Zdjęcie ogłoszenia trzymane jako plik, nie jako base64 w przeglądarce."""

    listing = models.ForeignKey(
        Listing, on_delete=models.CASCADE, related_name="photos", verbose_name="ogłoszenie"
    )
    order = models.PositiveSmallIntegerField("kolejność", default=0)
    image = WebPImageField("plik", upload_to="ogloszenia/%Y/%m/", blank=True)
    image_url = models.URLField("adres zdjęcia", max_length=500, blank=True)

    class Meta:
        verbose_name = "zdjęcie ogłoszenia"
        verbose_name_plural = "zdjęcia ogłoszeń"
        ordering = ("order", "id")

    def __str__(self) -> str:
        return f"{self.listing.title} — zdjęcie {self.order}"

    def opis_zrodlowy(self) -> str:
        """Opis składany z ogłoszenia, kategorii i miejscowości.

        Mówi to, co człowiek widzi, a przy kilku zdjęciach jednego ogłoszenia każde
        dostaje swój numer — więc opisy się nie powtarzają i wyszukiwarka nie widzi
        kilku identycznych `alt` na jednej stronie.
        """
        listing = self.listing
        kategoria = listing.categories.first()
        czlony = [listing.title]
        if kategoria is not None:
            czlony.append(kategoria.name)
        if listing.location:
            czlony.append(listing.location)
        podstawa = " — ".join(czlony)
        return f"{podstawa} (zdjęcie {self.order + 1})" if self.order else podstawa

    @property
    def display_image(self) -> str:
        if self.image:
            return self.image.url
        return self.image_url
