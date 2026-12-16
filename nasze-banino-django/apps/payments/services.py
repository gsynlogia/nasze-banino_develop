"""Usługi płatności: zamówienia, bramka Tpay i weryfikacja powiadomień.

Integracja jest kompletna i czeka wyłącznie na klucze wpisane w panelu. Do tego czasu
tryb sandbox działa na danych demonstracyjnych, a brak kluczy jest komunikowany
wyraźnie, zamiast cicho udawać, że płatność przeszła.

Kontrakt Tpay odczytany z dokumentacji (docs-api.tpay.com):
  · autoryzacja  — POST /oauth/auth, `application/x-www-form-urlencoded`,
                   pola `client_id` i `client_secret`, w odpowiedzi `access_token`
                   i `expires_in`; token idzie w nagłówku `Authorization: Bearer`,
  · transakcja   — POST /transactions z `amount`, `description`, `hiddenDescription`,
                   `payer.email`, `callbacks.notification.url`, `pay.groupId`,
                   w odpowiedzi `transactionId` i `transactionPaymentUrl`,
  · powiadomienie— POST z polami `id`, `tr_id`, `tr_date`, `tr_crc`, `tr_amount`,
                   `tr_paid`, `tr_currency`, `tr_desc`, `tr_status`, `tr_error`,
                   `tr_email`, `md5sum`, `test_mode`;
                   md5sum = md5(id + tr_id + tr_amount + tr_crc + kod bezpieczeństwa),
                   dodatkowo podpis w nagłówku `X-JWS-Signature`;
                   odpowiedź serwera musi mieć kod 200 i treść `TRUE`.
"""

from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass
from decimal import Decimal

import requests
from django.core.cache import cache
from django.urls import reverse

from apps.listings.models import Listing, ListingPackage

from .models import Payment, PaymentMethod, PaymentSettings, PaymentStatus

TOKEN_CACHE_KEY = "payments:tpay-token"
REQUEST_TIMEOUT_SECONDS = 15
NOTIFICATION_SUCCESS_BODY = "TRUE"

# Numery grup kanałów płatności w Tpay. Klient wybiera kanał u nas, a bramka
# otwiera się od razu na właściwym ekranie.
TPAY_GROUP_BLIK = 150
TPAY_GROUP_CARD = 103
TPAY_STATUS_PAID = "true"
TPAY_STATUS_CHARGEBACK = "chargeback"


class TpayNotConfigured(RuntimeError):
    """Brak kluczy Tpay — bramki nie da się użyć, dopóki nie zostaną wpisane."""


class TpayApiError(RuntimeError):
    """Bramka odpowiedziała błędem albo nie odpowiedziała w ogóle."""


@dataclass(frozen=True, slots=True)
class TpayTransaction:
    """Wynik utworzenia transakcji w bramce."""

    transaction_id: str
    payment_url: str


def create_payment_order(*, listing: Listing, package: ListingPackage) -> Payment:
    """Zakłada zamówienie płatności za publikację ogłoszenia w danym pakiecie."""
    payment = Payment(
        user=listing.owner,
        listing=listing,
        package=package,
        method=PaymentMethod.BANK_TRANSFER,
        status=PaymentStatus.NEW,
        amount=package.price,
    )
    payment.full_clean()
    payment.save()
    return payment


def _access_token(config: PaymentSettings) -> str:
    """Pobiera i buforuje token dostępu do Open API Tpay."""
    cached = cache.get(TOKEN_CACHE_KEY)
    if isinstance(cached, str) and cached:
        return cached

    if not config.is_tpay_configured:
        raise TpayNotConfigured(
            "Uzupełnij client_id, client_secret, ID sprzedawcy i kod bezpieczeństwa Tpay."
        )
    try:
        response = requests.post(
            f"{config.tpay_api_base_url}/oauth/auth",
            data={
                "client_id": config.tpay_client_id,
                "client_secret": config.tpay_client_secret,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError) as exc:
        raise TpayApiError(f"Autoryzacja w Tpay nie udała się: {exc}") from exc

    token = payload.get("access_token")
    expires_in = payload.get("expires_in")
    if not isinstance(token, str) or not token:
        raise TpayApiError("Tpay nie zwrócił pola access_token.")
    lifetime = int(expires_in) if isinstance(expires_in, (int, float, str)) else 3600
    cache.set(TOKEN_CACHE_KEY, token, max(lifetime - 60, 60))
    return token


def create_tpay_transaction(
    *,
    payment: Payment,
    notification_url: str,
    return_url: str,
    channel_group_id: int | None = None,
    blik_code: str = "",
) -> TpayTransaction:
    """Tworzy transakcję w bramce i zwraca adres, na który wysyłamy klienta.

    `channel_group_id` wskazuje kanał wybrany przez klienta (BLIK albo karta),
    dzięki czemu bramka otwiera się od razu na właściwym ekranie. Kod BLIK, jeśli
    klient go wpisał, jedzie do bramki i tam jest realizowany — nie zapisujemy go
    u siebie ani przez chwilę.
    """
    config = PaymentSettings.load()
    token = _access_token(config)
    body: dict[str, object] = {
        "amount": float(payment.amount),
        "description": f"Publikacja ogłoszenia — pakiet {payment.package.name}",
        "hiddenDescription": payment.reference,
        "payer": {
            "email": payment.buyer_email or payment.user.email,
            "name": payment.buyer_name or payment.user.public_name,
        },
        "callbacks": {
            "payerUrls": {"success": return_url, "error": return_url},
            "notification": {"url": notification_url},
        },
    }
    if channel_group_id is not None:
        pay: dict[str, object] = {"groupId": channel_group_id}
        if blik_code:
            pay["blikPaymentData"] = {"blikToken": blik_code}
        body["pay"] = pay
    try:
        response = requests.post(
            f"{config.tpay_api_base_url}/transactions",
            json=body,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError) as exc:
        raise TpayApiError(f"Tpay nie utworzył transakcji: {exc}") from exc

    transaction_id = payload.get("transactionId")
    payment_url = payload.get("transactionPaymentUrl")
    if not isinstance(transaction_id, str) or not isinstance(payment_url, str):
        raise TpayApiError("Odpowiedź Tpay nie zawiera transactionId i transactionPaymentUrl.")

    payment.tpay_transaction_id = transaction_id
    payment.tpay_payment_url = payment_url
    payment.method = PaymentMethod.TPAY
    payment.status = PaymentStatus.PENDING
    payment.save(
        update_fields=[
            "tpay_transaction_id",
            "tpay_payment_url",
            "method",
            "status",
            "updated_at",
        ]
    )
    return TpayTransaction(transaction_id=transaction_id, payment_url=payment_url)


def expected_md5sum(*, merchant_id: str, tr_id: str, tr_amount: str, tr_crc: str, code: str) -> str:
    """Wylicza sumę kontrolną powiadomienia zgodnie z dokumentacją Tpay."""
    raw = f"{merchant_id}{tr_id}{tr_amount}{tr_crc}{code}"
    return hashlib.md5(raw.encode("utf-8")).hexdigest()


def verify_notification_checksum(data: dict[str, str], config: PaymentSettings) -> bool:
    """Sprawdza sumę kontrolną md5sum w czasie stałym względem długości."""
    received = data.get("md5sum", "")
    if not received or not config.tpay_security_code:
        return False
    expected = expected_md5sum(
        merchant_id=data.get("id", ""),
        tr_id=data.get("tr_id", ""),
        tr_amount=data.get("tr_amount", ""),
        tr_crc=data.get("tr_crc", ""),
        code=config.tpay_security_code,
    )
    return hmac.compare_digest(expected, received)


def notification_url(base_url: str) -> str:
    """Bezwzględny adres, który podajemy Tpay jako punkt powiadomień."""
    return f"{base_url.rstrip('/')}{reverse('payments:tpay_notification')}"


def amounts_match(payment: Payment, raw_amount: str) -> bool:
    """Czy zapłacona kwota odpowiada kwocie zamówienia."""
    try:
        paid = Decimal(raw_amount)
    except (ArithmeticError, ValueError):
        return False
    return paid == payment.amount
