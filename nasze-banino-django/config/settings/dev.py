"""Ustawienia lokalne (MacBook) — domena naszebanino.syn.test."""

from __future__ import annotations

from .base import *  # noqa: F403
from .base import env_bool, env_list

DEBUG = env_bool("DJANGO_DEBUG", True)

# `0.0.0.0` świadomie usunięte z listy: serwer deweloperski musi być bindowany
# szeroko, żeby dosięgnął go kontener `dev-npm`, ale to nie znaczy, że ma
# odpowiadać na żądania kierowane wprost na adres IP maszyny. Ruch przychodzi
# przez proxy z nagłówkiem `Host: naszebanino.syn.test`.
ALLOWED_HOSTS = env_list(
    "DJANGO_ALLOWED_HOSTS",
    ["naszebanino.syn.test", "naszbanino.syn.test", "localhost", "127.0.0.1"],
)

CSRF_TRUSTED_ORIGINS = env_list(
    "DJANGO_CSRF_TRUSTED_ORIGINS",
    [
        "https://naszebanino.syn.test",
        "https://naszbanino.syn.test",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    ],
)

# Lokalnie mail leci na konsolę — link potwierdzający widać w logu serwera,
# więc całą drogę „rejestracja → klik w mailu" da się przejść bez wysyłki.
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
DEFAULT_FROM_EMAIL = "noresponse@mail.nasze-banino.synlogia.dev"

# Lokalnie pliki statyczne serwuje Django/WhiteNoise bez manifestu,
# żeby brak zbudowanego bundla nie wywalał całej strony.
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
