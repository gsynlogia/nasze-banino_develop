"""Weryfikacja podpisu `X-JWS-Signature` z powiadomień Tpay.

Panel obiecywał tę weryfikację, a kod jej nie robił — flaga była martwa. Tutaj jest
zaimplementowana zgodnie z RFC 7515 w wariancie z odłączoną treścią (detached
payload): nagłówek zawiera `chroniony_nagłówek..podpis`, a treścią jest surowe ciało
żądania.

Certyfikat podpisujący Tpay udostępnia pod
`https://secure.tpay.com/x509/notifications-jws.pem`. Pobieramy go raz i trzymamy
w buforze, bo nie zmienia się często, a odpytywanie przy każdym powiadomieniu
uzależniałoby księgowanie płatności od dostępności cudzego serwera.
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass

import requests
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509 import load_pem_x509_certificate
from django.core.cache import cache

CERTIFICATE_URL = "https://secure.tpay.com/x509/notifications-jws.pem"
CERTIFICATE_CACHE_KEY = "payments:tpay-jws-certificate"
CERTIFICATE_CACHE_SECONDS = 24 * 60 * 60
REQUEST_TIMEOUT_SECONDS = 10
SUPPORTED_ALGORITHM = "RS256"


@dataclass(frozen=True, slots=True)
class SignatureCheck:
    """Wynik weryfikacji podpisu."""

    is_valid: bool
    reason: str


def _decode_segment(segment: str) -> bytes:
    """Dekoduje segment base64url bez dopełnienia."""
    padding_length = (-len(segment)) % 4
    return base64.urlsafe_b64decode(segment + "=" * padding_length)


def fetch_certificate_pem() -> str:
    """Pobiera certyfikat podpisujący Tpay, buforując go na dobę."""
    cached = cache.get(CERTIFICATE_CACHE_KEY)
    if isinstance(cached, str) and cached:
        return cached
    response = requests.get(CERTIFICATE_URL, timeout=REQUEST_TIMEOUT_SECONDS)
    response.raise_for_status()
    pem = response.text
    cache.set(CERTIFICATE_CACHE_KEY, pem, CERTIFICATE_CACHE_SECONDS)
    return pem


def verify_detached_signature(
    *, signature_header: str, raw_body: bytes, certificate_pem: str
) -> SignatureCheck:
    """Sprawdza podpis JWS z odłączoną treścią.

    Zwraca wynik z powodem odrzucenia, a nie sam `bool`, żeby powód dało się zapisać
    w śladzie powiadomienia.
    """
    if not signature_header:
        return SignatureCheck(False, "Brak nagłówka X-JWS-Signature.")

    parts = signature_header.split(".")
    if len(parts) != 3 or parts[1] != "":
        return SignatureCheck(
            False, "Nagłówek nie ma postaci odłączonego podpisu JWS (naglowek..podpis)."
        )

    protected_segment, _, signature_segment = parts

    # Algorytm sprawdzamy PRZED dekodowaniem podpisu, żeby powód odrzucenia
    # wskazywał faktyczną przyczynę, a nie „nieczytelny podpis”.
    try:
        header = json.loads(_decode_segment(protected_segment))
    except (ValueError, json.JSONDecodeError):
        return SignatureCheck(False, "Nagłówek podpisu jest nieczytelny.")

    if not isinstance(header, dict):
        return SignatureCheck(False, "Nagłówek podpisu nie jest obiektem JSON.")
    algorithm = header.get("alg")
    if algorithm != SUPPORTED_ALGORITHM:
        return SignatureCheck(False, f"Nieobsługiwany algorytm podpisu: {algorithm}.")

    try:
        signature = _decode_segment(signature_segment)
    except ValueError:
        return SignatureCheck(False, "Podpis jest nieczytelny.")

    try:
        certificate = load_pem_x509_certificate(certificate_pem.encode("utf-8"))
    except ValueError:
        return SignatureCheck(False, "Certyfikat podpisujący jest nieczytelny.")

    public_key = certificate.public_key()
    if not isinstance(public_key, rsa.RSAPublicKey):
        return SignatureCheck(False, "Certyfikat nie zawiera klucza RSA.")

    signing_input = protected_segment.encode("ascii") + b"." + base64.urlsafe_b64encode(
        raw_body
    ).rstrip(b"=")
    try:
        public_key.verify(signature, signing_input, padding.PKCS1v15(), hashes.SHA256())
    except InvalidSignature:
        return SignatureCheck(False, "Podpis nie zgadza się z treścią powiadomienia.")

    return SignatureCheck(True, "")
