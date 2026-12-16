"""Płatności za pakiety ogłoszeń: bramka Tpay oraz przelew tradycyjny.

Konfiguracja jest singletonem edytowalnym z panelu — klucze Tpay i dane bankowe
wpisuje Szymon, a integracja jest gotowa do działania natychmiast po ich podaniu.
"""

from __future__ import annotations

import secrets
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.core.edytor import TrescHtmlMixin
from django.utils import timezone

from apps.core.models import SingletonModel, TimeStampedModel
from apps.listings.models import ListingStatus


class TpayEnvironment(models.TextChoices):
    """Środowisko bramki Tpay."""

    SANDBOX = "sandbox", "Sandbox (testowe)"
    PRODUCTION = "production", "Produkcyjne"


class PaymentSettings(TrescHtmlMixin, SingletonModel):
    """Konfiguracja płatności — jeden rekord, ustawiany w panelu administratora."""

    tpay_environment = models.CharField(
        "środowisko Tpay",
        max_length=12,
        choices=TpayEnvironment.choices,
        default=TpayEnvironment.SANDBOX,
    )
    tpay_client_id = models.CharField("Tpay client_id", max_length=120, blank=True)
    tpay_client_secret = models.CharField("Tpay client_secret", max_length=200, blank=True)
    tpay_merchant_id = models.CharField(
        "Tpay ID sprzedawcy",
        max_length=40,
        blank=True,
        help_text="Pole `id` przychodzące w powiadomieniu z Tpay.",
    )
    tpay_security_code = models.CharField(
        "Tpay kod bezpieczeństwa",
        max_length=120,
        blank=True,
        help_text="Kod z panelu Tpay, używany do wyliczenia sumy kontrolnej md5sum.",
    )
    tpay_verify_jws = models.BooleanField(
        "weryfikuj podpis X-JWS-Signature",
        default=True,
        help_text=(
            "Tpay nie udostępnia stałej listy adresów IP, więc podpis JWS jest "
            "podstawowym dowodem autentyczności powiadomienia."
        ),
    )

    bank_account_holder = models.CharField("odbiorca przelewu", max_length=160, blank=True)
    bank_account_number = models.CharField("numer rachunku", max_length=40, blank=True)
    bank_name = models.CharField("nazwa banku", max_length=120, blank=True)
    bank_transfer_title_prefix = models.CharField(
        "przedrostek tytułu przelewu", max_length=40, default="Ogłoszenie"
    )
    #: Instrukcja przelewu trzyma HTML z edytora w panelu.
    pola_html = ("bank_transfer_instructions",)

    bank_transfer_instructions = models.TextField(
        "instrukcja dla klienta",
        blank=True,
        default=(
            "Po zaksięgowaniu przelewu ogłoszenie zostanie opublikowane przez redakcję. "
            "W tytule przelewu prosimy podać numer zamówienia."
        ),
    )

    class Meta:
        verbose_name = "konfiguracja płatności"
        verbose_name_plural = "konfiguracja płatności"

    def __str__(self) -> str:
        return f"Płatności ({self.get_tpay_environment_display()})"

    @property
    def tpay_api_base_url(self) -> str:
        """Adres bazowy Open API Tpay dla wybranego środowiska."""
        if self.tpay_environment == TpayEnvironment.PRODUCTION:
            return "https://api.tpay.com"
        return "https://openapi.sandbox.tpay.com"

    @property
    def is_tpay_configured(self) -> bool:
        """Czy wpisano wszystkie dane potrzebne do rozmowy z bramką."""
        return bool(
            self.tpay_client_id
            and self.tpay_client_secret
            and self.tpay_merchant_id
            and self.tpay_security_code
        )

    @property
    def is_bank_transfer_configured(self) -> bool:
        return bool(self.bank_account_holder and self.bank_account_number)


class PaymentMethod(models.TextChoices):
    """Sposób zapłaty wybrany przez klienta."""

    TPAY = "tpay", "Płatność online (Tpay)"
    BANK_TRANSFER = "bank_transfer", "Przelew tradycyjny"


class PaymentStatus(models.TextChoices):
    """Status zamówienia płatności."""

    NEW = "new", "Nowa"
    PENDING = "pending", "W trakcie"
    PAID = "paid", "Zapłacona"
    FAILED = "failed", "Nieudana"
    REFUNDED = "refunded", "Zwrócona"
    CANCELLED = "cancelled", "Anulowana"


class Payment(TimeStampedModel):
    """Zamówienie płatności za publikację ogłoszenia w wybranym pakiecie."""

    reference = models.CharField(
        "numer zamówienia",
        max_length=32,
        unique=True,
        editable=False,
        help_text="Trafia do Tpay jako hiddenDescription i do tytułu przelewu.",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="payments",
        verbose_name="klient",
    )
    listing = models.ForeignKey(
        "listings.Listing",
        on_delete=models.PROTECT,
        related_name="payments",
        verbose_name="ogłoszenie",
    )
    package = models.ForeignKey(
        "listings.ListingPackage",
        on_delete=models.PROTECT,
        related_name="payments",
        verbose_name="pakiet",
    )
    method = models.CharField("sposób zapłaty", max_length=20, choices=PaymentMethod.choices)
    status = models.CharField(
        "status", max_length=12, choices=PaymentStatus.choices, default=PaymentStatus.NEW
    )
    amount = models.DecimalField("kwota (zł)", max_digits=8, decimal_places=2)
    currency = models.CharField("waluta", max_length=3, default="PLN")

    buyer_name = models.CharField("nabywca", max_length=160, blank=True)
    buyer_email = models.EmailField("e-mail do potwierdzenia", blank=True)
    buyer_tax_id = models.CharField("NIP", max_length=20, blank=True)

    tpay_transaction_id = models.CharField("Tpay transactionId", max_length=64, blank=True)
    tpay_payment_url = models.URLField("Tpay adres płatności", max_length=500, blank=True)
    paid_at = models.DateTimeField("zapłacono", null=True, blank=True)

    class Meta:
        verbose_name = "płatność"
        verbose_name_plural = "płatności"
        ordering = ("-created_at",)
        indexes = [models.Index(fields=["status", "-created_at"])]

    def __str__(self) -> str:
        return f"{self.reference} — {self.amount} {self.currency}"

    def save(self, *args: object, **kwargs: object) -> None:
        if not self.reference:
            self.reference = self._build_reference()
        super().save(*args, **kwargs)

    @staticmethod
    def _build_reference() -> str:
        """Numer zamówienia nieprzewidywalny dla osób trzecich."""
        stamp = timezone.now().strftime("%Y%m%d")
        return f"NB-{stamp}-{secrets.token_hex(4).upper()}"

    def clean(self) -> None:
        super().clean()
        if self.amount < Decimal("0.00"):
            raise ValidationError({"amount": "Kwota nie może być ujemna."})
        if self.listing_id and self.user_id and self.listing.owner_id != self.user_id:
            raise ValidationError(
                {"listing": "Płatność musi dotyczyć ogłoszenia należącego do tego klienta."}
            )

    @property
    def transfer_title(self) -> str:
        """Tytuł przelewu tradycyjnego pokazywany klientowi."""
        prefix = PaymentSettings.load().bank_transfer_title_prefix
        return f"{prefix} {self.reference}"

    def mark_refunded(self) -> None:
        """Odnotowuje zwrot i **zdejmuje ogłoszenie z portalu**.

        Bez tego klient odzyskiwał pieniądze i zostawał z opublikowanym ogłoszeniem.
        """
        if self.status == PaymentStatus.REFUNDED:
            return
        self.status = PaymentStatus.REFUNDED
        self.save(update_fields=["status", "updated_at"])
        self.listing.status = ListingStatus.EXPIRED
        self.listing.highlight_until = None
        self.listing.save(update_fields=["status", "highlight_until", "updated_at"])

    def mark_paid(self) -> None:
        """Odnotowuje zapłatę i przekazuje ogłoszenie do publikacji.

        Powtórne wywołanie nic nie zmienia. Zamówienie zwrócone nie wraca do stanu
        zapłaconego — inaczej powtórka powiadomienia „zapłacone” po zwrocie
        wskrzesiłaby ogłoszenie, za które pieniądze już oddano.
        """
        if self.status in {PaymentStatus.PAID, PaymentStatus.REFUNDED}:
            return
        self.status = PaymentStatus.PAID
        self.paid_at = timezone.now()
        self.save(update_fields=["status", "paid_at", "updated_at"])
        self.listing.package = self.package
        self.listing.save(update_fields=["package", "updated_at"])
        # O publikacji rozstrzyga wspólny serwis, nie to miejsce: zapłata jest tylko
        # jednym z warunków. Ogłoszenie z niepotwierdzonym adresem e-mail zostaje
        # wstrzymane także wtedy, gdy pieniądze już wpłynęły.
        from apps.listings.services import finalize_listing

        finalize_listing(self.listing)


class PaymentNotification(TimeStampedModel):
    """Zapis surowego powiadomienia z bramki — dowód i materiał do rozbieżności.

    Trzymamy każde powiadomienie, także odrzucone, bo brak śladu po nieudanej
    weryfikacji podpisu uniemożliwiłby dochodzenie, co się stało.
    """

    payment = models.ForeignKey(
        Payment,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="notifications",
        verbose_name="płatność",
    )
    raw_body = models.TextField("treść powiadomienia")
    gateway_transaction_id = models.CharField(
        "identyfikator transakcji w bramce",
        max_length=64,
        blank=True,
        help_text="Pole `tr_id` z powiadomienia. Służy do odrzucania powtórek.",
    )
    gateway_status = models.CharField("status z powiadomienia", max_length=32, blank=True)
    signature_header = models.TextField("nagłówek X-JWS-Signature", blank=True)
    source_ip = models.GenericIPAddressField("adres IP nadawcy", null=True, blank=True)
    is_verified = models.BooleanField("weryfikacja przeszła", default=False)
    rejection_reason = models.CharField("powód odrzucenia", max_length=200, blank=True)

    class Meta:
        verbose_name = "powiadomienie o płatności"
        verbose_name_plural = "powiadomienia o płatnościach"
        ordering = ("-created_at",)
        constraints = [
            # Ta sama transakcja w tym samym statusie może zostać przetworzona
            # tylko raz. Bramka ponawia powiadomienia, a powtórka „zapłacone”
            # nie może cofnąć wcześniejszego zwrotu ani przedłużyć publikacji.
            models.UniqueConstraint(
                fields=["gateway_transaction_id", "gateway_status"],
                condition=models.Q(is_verified=True) & ~models.Q(gateway_transaction_id=""),
                name="jedno_przetworzone_powiadomienie_na_transakcje",
            )
        ]

    def __str__(self) -> str:
        state = "zweryfikowane" if self.is_verified else "odrzucone"
        return f"Powiadomienie {self.pk} ({state})"
