"""Ustawienia serwera DEV/produkcyjnego — wdrożenie dopiero po akceptacji Szymona."""

from __future__ import annotations

from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F403
from .base import env, env_bool, env_list

DEBUG = False

# Klucz produkcyjny NIE MA wartości domyślnej. Wcześniej ustawienia produkcyjne
# schodziły po cichu na klucz deweloperski, a znany klucz pozwala podrobić
# ciasteczko sesji, token CSRF i token resetu hasła. Lepiej nie wystartować.
SECRET_KEY = env("DJANGO_SECRET_KEY", "")
if not SECRET_KEY or SECRET_KEY.startswith("dev-only-key"):
    raise ImproperlyConfigured(
        "Ustaw zmienną DJANGO_SECRET_KEY na losowy, tajny klucz. "
        "Produkcja nie uruchomi się z kluczem deweloperskim."
    )

# Kanoniczna nazwa środowiska DEV to wersja z łącznikiem — na niej opiera się
# domena wysyłkowa `mail.nasze-banino.synlogia.dev`. Wersja bez łącznika istniała
# wcześniej w strefie DNS i zostaje dopuszczona, żeby stare odnośniki nie padały.
ALLOWED_HOSTS = env_list(
    "DJANGO_ALLOWED_HOSTS",
    ["nasze-banino.synlogia.dev", "naszebanino.synlogia.dev"],
)
CSRF_TRUSTED_ORIGINS = env_list(
    "DJANGO_CSRF_TRUSTED_ORIGINS",
    ["https://nasze-banino.synlogia.dev", "https://naszebanino.synlogia.dev"],
)

SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", True)
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 31_536_000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# Poczta wychodząca przez Postmark. Nazwa użytkownika i hasło SMTP to ten sam
# token serwera — tak działa Postmark, to nie pomyłka w konfiguracji.
EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = env("DJANGO_EMAIL_HOST", "smtp.postmarkapp.com")
EMAIL_PORT = int(env("DJANGO_EMAIL_PORT", "587"))
EMAIL_USE_TLS = True
EMAIL_HOST_USER = env("POSTMARK_SERVER_TOKEN", "")
EMAIL_HOST_PASSWORD = env("POSTMARK_SERVER_TOKEN", "")
EMAIL_TIMEOUT = 15
DEFAULT_FROM_EMAIL = env(
    "DJANGO_DEFAULT_FROM_EMAIL", "noresponse@mail.nasze-banino.synlogia.dev"
)
SERVER_EMAIL = DEFAULT_FROM_EMAIL
