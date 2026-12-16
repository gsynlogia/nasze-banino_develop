"""Kalendarz imprez gminnych."""

from __future__ import annotations

from datetime import datetime, timedelta

from django.db import models
from django.urls import reverse

from apps.core.edytor import TrescHtmlMixin
from apps.core.moderacja import ModerowanaQuerySet, ModerowanaTresc, skroc
from apps.core.tresc_html import na_tekst
from apps.core.models import PublishableModel, PublishedQuerySet, SluggedModel, TimeStampedModel


class EventCategory(SluggedModel, TimeStampedModel):
    """Kategoria wydarzenia: Kultura, Sport, Rodzina, Urząd."""

    name = models.CharField("nazwa", max_length=60, unique=True)
    order = models.PositiveSmallIntegerField("kolejność", default=0)

    slug_source_field = "name"

    class Meta:
        verbose_name = "kategoria wydarzeń"
        verbose_name_plural = "kategorie wydarzeń"
        ordering = ("order", "name")

    def __str__(self) -> str:
        return self.name


class EventQuerySet(PublishedQuerySet, ModerowanaQuerySet):
    """Wydarzenia: publikacja redakcji plus zatwierdzenie zgłoszeń od mieszkańców."""

    def published(self) -> EventQuerySet:
        """Wydarzenia widoczne publicznie.

        Warunek zatwierdzenia dokładamy **tutaj**, a nie w widokach: `published()`
        woła osiem miejsc (lista, siatka kalendarza, linia czasu, strona główna,
        szukanie, powiązane, kanał `.ics`) i każde z nich trzeba by pamiętać osobno.
        """
        return super().published().zaakceptowane()


class Event(SluggedModel, ModerowanaTresc, TrescHtmlMixin, PublishableModel):
    """Wydarzenie w kalendarzu imprez.

    Dwa niezależne warunki widoczności, bo pochodzenie treści bywa różne: redakcja
    włącza `is_published`, a zgłoszenie mieszkańca musi jeszcze przejść zatwierdzenie.
    Zgłoszenie z portalu przychodzi z oboma warunkami niespełnionymi, a zatwierdzenie
    w panelu spełnia je razem.
    """

    title = models.CharField("nazwa wydarzenia", max_length=200)
    category = models.ForeignKey(
        EventCategory,
        on_delete=models.PROTECT,
        related_name="events",
        verbose_name="kategoria",
    )
    starts_at = models.DateTimeField("początek")
    ends_at = models.DateTimeField(
        "koniec",
        null=True,
        blank=True,
        help_text=(
            "Potrzebny do widoku linii czasu — bez niego wydarzenie dostaje czas "
            "trwania z konfiguracji portalu."
        ),
    )
    location = models.CharField("miejsce", max_length=180)
    description = models.TextField("opis")
    #: Opis bywa HTML-em z panelu i zwykłym tekstem ze zgłoszenia mieszkańca —
    #: obie postacie obsługuje filtr `tresc` w szablonie.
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

    organizer = models.CharField("organizator", max_length=180)
    contact = models.CharField("kontakt", max_length=180, blank=True)
    is_free = models.BooleanField("wstęp wolny", default=True)
    price_label = models.CharField(
        "opis ceny",
        max_length=60,
        default="Wstęp wolny",
        help_text="Tekst pokazywany przy wydarzeniu, np. Wstęp wolny albo 25 zł.",
    )

    objects = EventQuerySet.as_manager()

    class Meta:
        verbose_name = "wydarzenie"
        verbose_name_plural = "wydarzenia"
        ordering = ("starts_at",)
        indexes = [models.Index(fields=["starts_at"])]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(ends_at__isnull=True)
                | models.Q(ends_at__gt=models.F("starts_at")),
                name="wydarzenie_konczy_sie_po_rozpoczeciu",
                # Bez tego redaktor dostaje w panelu zdanie o „naruszeniu
                # ograniczenia wydarzenie_konczy_sie_po_rozpoczeciu".
                violation_error_message=(
                    "Koniec wydarzenia musi być późniejszy niż jego początek. "
                    "Zostaw pole puste, jeśli godzina zakończenia nie jest znana."
                ),
            )
        ]

    def __str__(self) -> str:
        return self.title

    def get_absolute_url(self) -> str:
        return reverse("events:detail", kwargs={"slug": self.slug})

    @property
    def koniec(self) -> datetime:
        """Koniec wydarzenia — wpisany albo policzony z domyślnego czasu trwania.

        Linia czasu musi znać koniec każdego wydarzenia, żeby dało się zobaczyć,
        co po czym następuje. Organizatorzy podają godzinę zakończenia rzadko,
        więc brakującą wartość uzupełniamy czasem trwania z konfiguracji portalu
        (zamiast rysować kreskę bez długości albo pomijać wydarzenie).
        """
        if self.ends_at is not None:
            return self.ends_at
        from apps.core.services import site_settings

        return self.starts_at + timedelta(minutes=site_settings().event_default_duration_minutes)

    @property
    def ma_wpisany_koniec(self) -> bool:
        """Czy godzina zakończenia jest podana, czy tylko oszacowana."""
        return self.ends_at is not None

    # ── zatwierdzanie w panelu ──────────────────────────────────────────────────

    def po_akceptacji(self) -> None:
        """Zatwierdzone zgłoszenie mieszkańca wchodzi do kalendarza.

        Zgłoszenie z portalu zapisuje się z `is_published=False`, więc bez tego kroku
        zatwierdzenie zmieniałoby tylko stan zatwierdzenia i wydarzenie dalej nie
        byłoby widoczne — czyli decyzja administratora nie robiłaby nic.
        """
        if not self.is_published:
            self.is_published = True
            self.save(update_fields=["is_published", "updated_at"])

    def po_odrzuceniu(self) -> None:
        """Odrzucone zgłoszenie zostaje w bazie, ale poza kalendarzem."""
        if self.is_published:
            self.is_published = False
            self.save(update_fields=["is_published", "updated_at"])

    def moderacja_tytul(self) -> str:
        return self.title

    def moderacja_wyciag(self) -> str:
        # Bez zdjęcia znaczników w kolejce pokazałyby się `<p>` zamiast treści.
        return skroc(na_tekst(self.description))

    def moderacja_autor(self) -> str:
        return self.organizer
