"""Panel administratora: konfiguracja płatności, zamówienia i powiadomienia."""

from __future__ import annotations

from django.contrib import admin
from django.http import HttpRequest
from unfold.admin import ModelAdmin

from apps.core.edytor import EdytorAdminMixin

from .models import Payment, PaymentNotification, PaymentSettings


@admin.register(PaymentSettings)
class PaymentSettingsAdmin(EdytorAdminMixin, ModelAdmin):
    """Miejsce, w którym wpisuje się klucze Tpay i dane do przelewu."""

    fieldsets = (
        (
            "Tpay",
            {
                "fields": (
                    "tpay_environment",
                    "tpay_client_id",
                    "tpay_client_secret",
                    "tpay_merchant_id",
                    "tpay_security_code",
                    "tpay_verify_jws",
                ),
                "description": (
                    "Po wpisaniu kluczy płatność online działa od razu. "
                    "Adres powiadomień do wklejenia w panelu Tpay: "
                    "/platnosci/powiadomienie/tpay/"
                ),
            },
        ),
        (
            "Przelew tradycyjny",
            {
                "fields": (
                    "bank_account_holder",
                    "bank_account_number",
                    "bank_name",
                    "bank_transfer_title_prefix",
                    "bank_transfer_instructions",
                )
            },
        ),
    )

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: object = None) -> bool:
        return False


@admin.register(Payment)
class PaymentAdmin(ModelAdmin):
    """Zamówienia płatności. Przelew tradycyjny zatwierdza się akcją."""

    list_display = ("reference", "user", "listing", "package", "method", "status", "amount", "paid_at")
    list_filter = ("status", "method", "package")
    search_fields = ("reference", "user__username", "listing__title", "tpay_transaction_id")
    autocomplete_fields = ("user", "listing", "package")
    readonly_fields = ("reference", "tpay_transaction_id", "tpay_payment_url", "paid_at")
    date_hierarchy = "created_at"
    actions = ("zaksieguj_przelew",)

    @admin.action(description="Zaksięguj przelew i opublikuj ogłoszenie")
    def zaksieguj_przelew(self, request: HttpRequest, queryset: object) -> None:
        booked = 0
        for payment in queryset:
            payment.mark_paid()
            booked += 1
        self.message_user(request, f"Zaksięgowano {booked} płatności.")


@admin.register(PaymentNotification)
class PaymentNotificationAdmin(ModelAdmin):
    """Ślad każdego powiadomienia z bramki — także odrzuconego."""

    list_display = ("created_at", "payment", "is_verified", "rejection_reason", "source_ip")
    list_filter = ("is_verified",)
    search_fields = ("raw_body", "rejection_reason")
    readonly_fields = ("payment", "raw_body", "signature_header", "source_ip", "is_verified", "rejection_reason")

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False
