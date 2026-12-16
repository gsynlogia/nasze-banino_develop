"""Widoki płatności: podsumowanie zamówienia, start bramki i powiadomienie serwerowe."""

from __future__ import annotations

from typing import Any

import requests
from django.contrib import messages
from django.db import transaction
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from django.views.generic import DetailView, View

from apps.core.features import Feature
from apps.core.mixins import ClientRequiredMixin

from .jws import fetch_certificate_pem, verify_detached_signature
from .models import (
    Payment,
    PaymentMethod,
    PaymentNotification,
    PaymentSettings,
    PaymentStatus,
)
from .services import (
    NOTIFICATION_SUCCESS_BODY,
    TPAY_GROUP_BLIK,
    TPAY_GROUP_CARD,
    TPAY_STATUS_CHARGEBACK,
    TPAY_STATUS_PAID,
    TpayApiError,
    TpayNotConfigured,
    amounts_match,
    create_tpay_transaction,
    notification_url,
    verify_notification_checksum,
)


class PaymentDetailView(ClientRequiredMixin, DetailView):
    """Podsumowanie zamówienia z wyborem sposobu zapłaty.

    Zamówienie widzi wyłącznie jego właściciel — numer zamówienia w adresie nie
    wystarcza, żeby zobaczyć czyjeś dane.
    """

    template_name = "payments/payment_detail.html"
    context_object_name = "payment"
    slug_field = "reference"
    slug_url_kwarg = "reference"

    def get_queryset(self) -> Any:
        return Payment.objects.filter(user=self.request.user).select_related(
            "listing", "package"
        )

    def get_context_data(self, **kwargs: object) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        config = PaymentSettings.load()
        enabled = self.request.features
        context["config"] = config
        context["tpay_available"] = (
            enabled[Feature.PAYMENTS_TPAY] and config.is_tpay_configured
        )
        context["tpay_enabled_but_unconfigured"] = (
            enabled[Feature.PAYMENTS_TPAY] and not config.is_tpay_configured
        )
        bank_available = (
            enabled[Feature.PAYMENTS_BANK_TRANSFER] and config.is_bank_transfer_configured
        )
        context["bank_transfer_available"] = bank_available
        payment: Payment = self.object
        context["amount_label"] = f"{payment.amount:.2f} zł".replace(".", ",")
        context["step_labels"] = ("Zamówienie", "Dane", "Płatność", "Potwierdzenie")
        # Opłacone zamówienie stoi na ostatnim kroku, nieopłacone zaczyna od pierwszego.
        context["initial_step"] = 4 if payment.status == PaymentStatus.PAID else 1
        channels: list[tuple[str, str]] = []
        if enabled[Feature.PAYMENTS_TPAY]:
            channels.append(("blik", "📱 BLIK"))
            channels.append(("card", "💳 Karta"))
        if bank_available:
            channels.append(("transfer", "🏦 Przelew"))
        context["channel_choices"] = channels
        context["initial_channel"] = channels[0][0] if channels else ""
        return context


class TpayStartView(ClientRequiredMixin, View):
    """Zapisuje dane nabywcy i uruchamia wybrany sposób zapłaty.

    Kanał wybrany na stronie (BLIK, karta, przelew tradycyjny) decyduje, czy
    idziemy do bramki, czy pokazujemy dane do przelewu. Dane karty nigdy nie
    trafiają na nasz serwer — zbiera je formularz Tpay.
    """

    #: Kanały bramki obsługiwane przez wybór na stronie płatności.
    GATEWAY_CHANNELS = {
        "blik": TPAY_GROUP_BLIK,
        "card": TPAY_GROUP_CARD,
    }

    @staticmethod
    def _store_buyer(payment: Payment, request: HttpRequest) -> None:
        """Zapisuje dane do potwierdzenia — pola nieobowiązkowe, więc bez walidacji."""
        payment.buyer_name = request.POST.get("buyer_name", "").strip()[:160]
        payment.buyer_email = request.POST.get("buyer_email", "").strip()[:254]
        payment.buyer_tax_id = request.POST.get("buyer_tax_id", "").strip()[:20]
        payment.save(update_fields=["buyer_name", "buyer_email", "buyer_tax_id", "updated_at"])

    def post(self, request: HttpRequest, reference: str) -> HttpResponse:
        payment = get_object_or_404(Payment, reference=reference, user=request.user)
        if payment.status == PaymentStatus.PAID:
            messages.info(request, "To zamówienie jest już opłacone.")
            return redirect("payments:detail", reference=payment.reference)

        self._store_buyer(payment, request)
        channel = request.POST.get("channel", "blik")

        if channel == "transfer":
            if not self.request.features[Feature.PAYMENTS_BANK_TRANSFER]:
                messages.error(request, "Przelew tradycyjny jest wyłączony.")
                return redirect("payments:detail", reference=payment.reference)
            payment.method = PaymentMethod.BANK_TRANSFER
            payment.status = PaymentStatus.PENDING
            payment.save(update_fields=["method", "status", "updated_at"])
            return redirect("payments:return", reference=payment.reference)

        base_url = f"{request.scheme}://{request.get_host()}"
        return_url = request.build_absolute_uri(
            reverse("payments:return", kwargs={"reference": payment.reference})
        )
        # `isdecimal`, nie `isdigit`: to drugie przepuszcza znaki uznane w Unicode
        # za cyfry, których nie da się użyć jako cyfry kodu (np. `²`). Do bramki
        # płatności ma iść sześć zwykłych cyfr albo nic.
        blik_code = "".join(
            sign for sign in request.POST.get("blik_code", "") if sign.isdecimal()
        )[:6]
        try:
            created = create_tpay_transaction(
                payment=payment,
                notification_url=notification_url(base_url),
                return_url=return_url,
                channel_group_id=self.GATEWAY_CHANNELS.get(channel),
                blik_code=blik_code if channel == "blik" else "",
            )
        except TpayNotConfigured as exc:
            messages.error(request, str(exc))
            return redirect("payments:detail", reference=payment.reference)
        except TpayApiError as exc:
            messages.error(request, f"Bramka płatności nie odpowiedziała: {exc}")
            return redirect("payments:detail", reference=payment.reference)
        return redirect(created.payment_url)


class PaymentReturnView(ClientRequiredMixin, View):
    """Strona powrotu z bramki.

    Powrót przeglądarki nie jest dowodem zapłaty — jedynym dowodem jest zweryfikowane
    powiadomienie serwerowe. Tutaj tylko informujemy klienta o stanie zamówienia.
    """

    def get(self, request: HttpRequest, reference: str) -> HttpResponse:
        payment = get_object_or_404(Payment, reference=reference, user=request.user)
        return render(request, "payments/payment_return.html", {"payment": payment})


@method_decorator(csrf_exempt, name="dispatch")
class TpayNotificationView(View):
    """Powiadomienie serwerowe z Tpay.

    Punkt jest zwolniony z ochrony CSRF, bo woła go serwer bramki, a nie przeglądarka
    użytkownika. W zamian każde powiadomienie jest weryfikowane sumą kontrolną md5sum
    liczoną z kodu bezpieczeństwa i zapisywane w całości — także gdy zostanie odrzucone.
    """

    def post(self, request: HttpRequest) -> HttpResponse:
        config = PaymentSettings.load()
        # Surowe ciało czytamy PRZED sięgnięciem do `request.POST` — po sparsowaniu
        # strumienia Django nie pozwala już odczytać `body`, a ślad powiadomienia
        # musi powstać także wtedy, gdy weryfikacja je odrzuci.
        raw_body = request.body.decode("utf-8", errors="replace")[:20000]
        data = {key: str(value) for key, value in request.POST.items()}
        record = PaymentNotification(
            raw_body=raw_body,
            gateway_transaction_id=data.get("tr_id", "")[:64],
            gateway_status=data.get("tr_status", "")[:32],
            signature_header=request.headers.get("X-JWS-Signature", ""),
            source_ip=request.META.get("REMOTE_ADDR"),
        )

        reference = data.get("tr_crc", "")
        payment = Payment.objects.filter(reference=reference).first()
        record.payment = payment

        if payment is None:
            record.rejection_reason = "Nieznany numer zamówienia w polu tr_crc."
            record.save()
            return HttpResponse("Nieznane zamówienie", status=400)

        if data.get("id", "") != config.tpay_merchant_id:
            record.rejection_reason = "Niezgodny identyfikator sprzedawcy."
            record.save()
            return HttpResponse("Niezgodny sprzedawca", status=400)

        if not verify_notification_checksum(data, config):
            record.rejection_reason = "Niepoprawna suma kontrolna md5sum."
            record.save()
            return HttpResponse("Niepoprawna suma kontrolna", status=400)

        # Suma kontrolna nie obejmuje pola `tr_status`, więc sama nie broni przed
        # powtórzeniem przechwyconego powiadomienia z podmienionym statusem.
        # Dopiero podpis JWS wiąże cały ładunek z nadawcą.
        if config.tpay_verify_jws:
            try:
                certificate_pem = fetch_certificate_pem()
            except requests.RequestException as exc:
                record.rejection_reason = f"Nie udało się pobrać certyfikatu Tpay: {exc}"
                record.save()
                return HttpResponse("Brak certyfikatu do weryfikacji", status=503)
            check = verify_detached_signature(
                signature_header=record.signature_header,
                raw_body=request.body,
                certificate_pem=certificate_pem,
            )
            if not check.is_valid:
                record.rejection_reason = f"Podpis JWS odrzucony: {check.reason}"
                record.save()
                return HttpResponse("Niepoprawny podpis", status=400)

        if not amounts_match(payment, data.get("tr_amount", "")):
            record.rejection_reason = "Kwota powiadomienia nie zgadza się z zamówieniem."
            record.save()
            return HttpResponse("Niezgodna kwota", status=400)

        # Powtórka tej samej transakcji w tym samym statusie: potwierdzamy odbiór
        # (bramka ma przestać ponawiać), ale nie zmieniamy stanu zamówienia.
        powtorka = PaymentNotification.objects.filter(
            is_verified=True,
            gateway_transaction_id=record.gateway_transaction_id,
            gateway_status=record.gateway_status,
        ).exists()
        if powtorka:
            record.rejection_reason = "Powtórzone powiadomienie — pominięte."
            record.save()
            return HttpResponse(NOTIFICATION_SUCCESS_BODY, content_type="text/plain")

        record.is_verified = True
        record.save()

        status = data.get("tr_status", "")
        with transaction.atomic():
            if status == TPAY_STATUS_PAID:
                payment.method = PaymentMethod.TPAY
                payment.save(update_fields=["method", "updated_at"])
                payment.mark_paid()
            elif status == TPAY_STATUS_CHARGEBACK:
                payment.mark_refunded()

        return HttpResponse(NOTIFICATION_SUCCESS_BODY, content_type="text/plain")
