"""Cloudflare Turnstile — captcha formularzy publicznych.

Sprawdzenie odpowiedzi to jedno wywołanie HTTP do Cloudflare. Siedzi ono w osobnej,
maleńkiej funkcji `verify_token` z jednego powodu: test ma ją podmienić i **nigdy**
nie sięgać do sieci. Test, który zależy od cudzego serwera, nie mówi nic o naszym
kodzie — raz przejdzie, raz nie.

Gdy klucze nie są wpisane w panelu, captcha jest wyłączona i formularze przechodzą
normalnie. Świeżo postawiony portal nie może blokować rejestracji tylko dlatego,
że nikt jeszcze nie zajrzał do Cloudflare.
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from dataclasses import dataclass

from django import forms
from django.core.exceptions import ValidationError

from .services import site_settings

#: Dziennik captchy. Kody błędów z Cloudflare mówią, CZY to podrobiony token,
#: wygasły token, zły klucz tajny, czy brak łączności — bez ich zapisania nieudana
#: captcha byłaby nieodróżnialna od awarii i nie dałoby się jej zdiagnozować.
logger = logging.getLogger(__name__)

#: Adres sprawdzania odpowiedzi po stronie Cloudflare.
SITEVERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"

#: Nazwa pola, pod którą widget Cloudflare wstawia token do formularza.
TOKEN_FIELD = "cf-turnstile-response"

#: Ile czekamy na Cloudflare. Krótko — formularz nie może wisieć minutę.
TIMEOUT_SECONDS = 10


@dataclass(frozen=True, slots=True)
class TurnstileResult:
    """Wynik sprawdzenia odpowiedzi captchy."""

    success: bool
    error_codes: tuple[str, ...] = ()


def verify_token(token: str, secret: str, remote_ip: str = "") -> TurnstileResult:
    """Pyta Cloudflare, czy token jest prawdziwy.

    Błąd sieci traktujemy jako **niepowodzenie**. Odwrotna decyzja („nie wiem, więc
    przepuszczam") zamieniłaby captchę w ozdobę — wystarczyłoby odciąć nam ruch do
    Cloudflare, żeby przestała cokolwiek chronić.
    """
    payload = {"secret": secret, "response": token}
    if remote_ip:
        payload["remoteip"] = remote_ip
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        SITEVERIFY_URL,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            data = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
        return TurnstileResult(success=False, error_codes=("brak-odpowiedzi",))
    if not isinstance(data, dict):
        return TurnstileResult(success=False, error_codes=("zla-odpowiedz",))
    codes = data.get("error-codes")
    return TurnstileResult(
        success=bool(data.get("success")),
        error_codes=tuple(str(code) for code in codes) if isinstance(codes, list) else (),
    )


class TurnstileWidget(forms.Widget):
    """Widget, który świadomie nic nie rysuje.

    Pole `cf-turnstile-response` wstawia do formularza **skrypt Cloudflare**, wewnątrz
    kontenera z szablonu `includes/turnstile.html`. Gdyby Django narysowało tu własne
    ukryte pole o tej samej nazwie, przeglądarka wysłałaby dwie wartości i sprawdzenie
    trafiałoby raz na pustą.
    """

    def render(
        self,
        name: str,
        value: object,
        attrs: dict[str, str] | None = None,
        renderer: object = None,
    ) -> str:
        return ""


class TurnstileField(forms.Field):
    """Pole formularza sprawdzające odpowiedź captchy.

    Sam kontener widgetu rysuje szablon `includes/turnstile.html`, więc wygląd
    i skrypt Cloudflare są w jednym miejscu dla wszystkich formularzy.
    """

    widget = TurnstileWidget
    default_error_messages = {
        "required": "Potwierdź, że nie jesteś robotem.",
        "invalid": "Nie udało się potwierdzić, że nie jesteś robotem. Spróbuj ponownie.",
    }

    def __init__(self, **kwargs: object) -> None:
        # Pole zawsze przychodzi pod nazwą narzuconą przez skrypt Cloudflare.
        kwargs.setdefault("required", True)
        super().__init__(**kwargs)
        self.remote_ip = ""

    def clean(self, value: object) -> str:
        settings_row = site_settings()
        if not settings_row.turnstile_ready:
            # Captcha nieskonfigurowana — pole nie blokuje wysłania formularza.
            return ""
        token = str(value or "").strip()
        if not token:
            raise ValidationError(self.error_messages["required"], code="required")
        result = verify_token(
            token, settings_row.turnstile_secret_key, remote_ip=self.remote_ip
        )
        if not result.success:
            logger.warning(
                "Turnstile odrzucił odpowiedź: %s",
                ", ".join(result.error_codes) or "bez kodu",
            )
            raise ValidationError(self.error_messages["invalid"], code="invalid")
        return token


class TurnstileFormMixin:
    """Dokłada captchę do dowolnego formularza — także `ModelForm`.

    Mixin, nie klasa bazowa: chronione formularze to w większości `ModelForm`, więc
    wspólny przodek dziedziczący po `forms.Form` w ogóle by się z nimi nie złożył.
    """

    fields: dict[str, forms.Field]
    errors: dict[str, list[str]]

    @property
    def turnstile_errors(self) -> list[str]:
        """Błędy captchy do pokazania w szablonie.

        Pole nazywa się `cf-turnstile-response`, bo taką nazwę narzuca skrypt
        Cloudflare. Kropkowej składni szablonu Django nie da się użyć do nazwy
        z łącznikami, więc szablon dostaje gotową listę.
        """
        return list(self.errors.get(TOKEN_FIELD, []))

    def attach_turnstile(self, remote_ip: str) -> None:
        """Dokłada pole captchy i podaje mu adres wysyłającego.

        Adres idzie do Cloudflare razem z tokenem — dzięki temu token wykradziony
        z cudzej sesji nie przechodzi z innej maszyny.
        """
        field = TurnstileField(label="")
        field.remote_ip = remote_ip
        self.fields[TOKEN_FIELD] = field
