"""Wspólne ustawienia projektu Nasze Banino.

Warianty środowiskowe: `config.settings.dev` (lokalnie) i `config.settings.prod`.
Żadne ustawienie nie jest duplikowane między wariantami — wariant tylko nadpisuje.
"""

from __future__ import annotations

import os
from pathlib import Path

from django.templatetags.static import static

BASE_DIR = Path(__file__).resolve().parent.parent.parent


def _wczytaj_plik_env() -> None:
    """Wczytuje `.env` z katalogu projektu, jeżeli istnieje.

    Na serwerze zmienne wstrzykuje Docker (`env_file` w `deploy/compose.dev.yml`)
    i **to one mają pierwszeństwo** — dlatego nie nadpisujemy tego, co już jest
    w środowisku. Plik służy pracy lokalnej: Szymon prosił o ustawienia asystenta
    „w zmiennej środowiskowej .env", a Django samo takiego pliku nie czyta.

    Bez zewnętrznej biblioteki: to kilkanaście wierszy, a każda kolejna zależność
    to kolejna rzecz do aktualizowania.
    """
    plik = BASE_DIR / ".env"
    if not plik.exists():
        return
    for wiersz in plik.read_text(encoding="utf-8").splitlines():
        oczyszczony = wiersz.strip()
        if not oczyszczony or oczyszczony.startswith("#") or "=" not in oczyszczony:
            continue
        nazwa, wartosc = oczyszczony.split("=", 1)
        os.environ.setdefault(nazwa.strip(), wartosc.strip().strip("\"" + "'"))


_wczytaj_plik_env()


def env(name: str, default: str) -> str:
    """Zwraca zmienną środowiskową albo wartość domyślną."""
    return os.environ.get(name, default)


def env_bool(name: str, default: bool) -> bool:
    """Zwraca zmienną środowiskową zinterpretowaną jako flaga logiczna."""
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def env_list(name: str, default: list[str]) -> list[str]:
    """Zwraca listę z przecinkami jako separatorem."""
    raw = os.environ.get(name)
    if not raw:
        return default
    return [item.strip() for item in raw.split(",") if item.strip()]


SECRET_KEY = env("DJANGO_SECRET_KEY", "dev-only-key-nasze-banino-local")

INSTALLED_APPS = [
    "unfold",
    "unfold.contrib.filters",
    "unfold.contrib.forms",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.sitemaps",
    "django_htmx",
    "apps.core",
    "apps.accounts",
    "apps.asystent",
    "apps.media_library",
    "apps.news",
    "apps.sport",
    "apps.events",
    "apps.directory",
    "apps.listings",
    "apps.forum",
    "apps.gallery",
    "apps.banners",
    "apps.payments",
    "apps.search",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "django_htmx.middleware.HtmxMiddleware",
    "apps.core.middleware.FeatureFlagMiddleware",
    "apps.core.middleware.SecurityHeadersMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.accounts.panel_menu.open_menu_sections",
                "apps.core.context_processors.site_settings",
                "apps.core.context_processors.navigation",
                "apps.core.context_processors.cookie_consent",
                "apps.core.context_processors.dostepnosc",
                "apps.core.context_processors.mapa",
                "apps.core.context_processors.seo_glowne",
                # Dzwonek zatwierdzania treści w nagłówku panelu. Liczy się tylko
                # na stronach panelu i tylko dla kont pracowniczych.
                "apps.core.moderacja_panel.dane_dzwonka",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# Baza: teraz SQLite, docelowo PostgreSQL. Przełączenie odbywa się wyłącznie
# przez zmienne środowiskowe — kod aplikacji nie zawiera niczego zależnego od dialektu.
if env("DB_ENGINE", "sqlite") == "postgres":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": env("DB_NAME", "nasze_banino"),
            "USER": env("DB_USER", "nasze_banino"),
            "PASSWORD": env("DB_PASSWORD", ""),
            "HOST": env("DB_HOST", "127.0.0.1"),
            "PORT": env("DB_PORT", "5432"),
        }
    }
else:
    # Ścieżka pliku bazy jest ustawialna, bo w kontenerze dane muszą leżeć
    # w podmontowanym katalogu — inaczej przebudowa obrazu kasowałaby bazę.
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": env("SQLITE_PATH", str(BASE_DIR / "db.sqlite3")),
        }
    }

# Bufor. Domyślny `LocMemCache` jest osobny dla każdego procesu, więc wyłączenie
# funkcjonalności w panelu docierałoby tylko do tego robotnika, który obsłużył
# żądanie. Pod wieloma robotnikami trzeba wspólnego bufora — stąd przełącznik.
if env("CACHE_URL", ""):
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": env("CACHE_URL", ""),
        }
    }
else:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.db.DatabaseCache",
            "LOCATION": "portal_cache",
        }
    }

AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "pl"
TIME_ZONE = "Europe/Warsaw"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}

MEDIA_URL = "/media/"
# Wgrane zdjęcia też muszą przeżyć przebudowę obrazu, więc katalog jest ustawialny.
MEDIA_ROOT = env("MEDIA_ROOT", str(BASE_DIR / "media"))

#: Magazyn plików biblioteki mediów — **poza** `MEDIA_ROOT` i to jest tu sedno.
#:
#: 🔴 `MEDIA_ROOT` jest serwowany wprost (WhiteNoise w `config/wsgi.py`), więc plik
#: w folderze chronionym hasłem byłby dostępny pod swoim adresem bez żadnego pytania.
#: Hasło pilnowałoby wtedy tylko strony z listą, a nie samych plików. Biblioteka ma
#: osobny katalog i jedyną drogę przez widok, który sprawdza dostęp.
PRIVATE_MEDIA_ROOT = env("PRIVATE_MEDIA_ROOT", str(BASE_DIR / "dane-prywatne"))

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Rozdział światów: klient loguje się pod /konto/, administrator pod /panel/.
LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "accounts:dashboard"
LOGOUT_REDIRECT_URL = "core:home"

SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_HTTPONLY = False
CSRF_COOKIE_SAMESITE = "Lax"
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"

MESSAGE_STORAGE = "django.contrib.messages.storage.session.SessionStorage"

from apps.core.panel_nawigacja import NAWIGACJA  # noqa: E402

UNFOLD = {
    "SITE_TITLE": "Nasze Banino — panel",
    "SITE_HEADER": "Nasze Banino",
    "SITE_SUBHEADER": "Panel administracyjny portalu",
    "SHOW_HISTORY": True,
    "SHOW_VIEW_ON_SITE": True,
    "COLORS": {
        "primary": {
            "50": "254 242 242",
            "100": "254 226 226",
            "200": "254 202 202",
            "300": "252 165 165",
            "400": "248 113 113",
            "500": "208 2 27",
            "600": "185 2 24",
            "700": "153 27 27",
            "800": "127 29 29",
            "900": "10 22 40",
            "950": "8 17 32",
        },
    },
    "SIDEBAR": {
        "show_search": True,
        # Zostaje włączone świadomie: gdyby nowy model nie trafił do żadnej grupy
        # w `NAWIGACJA`, byłby nie do znalezienia. Tak zawsze jest druga droga.
        "show_all_applications": True,
        # Menu pogrupowane po czynnościach redakcji, nie po nazwach aplikacji Django.
        # Sekcja „Ustawienia" — rozkaz Szymona z 2026-08-05.
        "navigation": NAWIGACJA,
    },
    # Arkusz i skrypt panelu na **każdej** stronie panelu: kursor wskazujący,
    # przejścia, okno potwierdzenia usunięcia i przeciąganie kolejności. Wcześniej
    # jechały przez `Media` wybranych ekranów, więc okno potwierdzenia nie istniało
    # tam, gdzie nie było sortowania.
    "STYLES": [lambda request: static("panel/panel.css")],
    "SCRIPTS": [lambda request: static("dist/panel.js")],
    # Strona zatwierdzania treści od klientów. Nazwa („moderacja") staje się nazwą
    # adresu w przestrzeni panelu, czyli `admin:moderacja`.
    "SITE_VIEWS": [
        ("moderacja/", "moderacja", "apps.core.moderacja_panel.ModeracjaView"),
        # Własne dane i hasło — dla każdego konta panelu, dla siebie.
        ("moje-konto/", "moje-konto", "apps.accounts.panel_konto.MojeKontoView"),
        # Asystent AI: research w sieci i pisanie artykułów do przeczytania przez redakcję.
        ("asystent/", "asystent", "apps.asystent.panel.AsystentView"),
        # Decyzja redakcji o jednym artykule — tylko POST, z belki podglądu i z kolejki.
        (
            "artykuly/<int:pk>/decyzja/",
            "artykul-decyzja",
            "apps.news.panel_review.ArticleReviewView",
        ),
        # Zapis rozwiniętych sekcji bocznego menu — osobno dla każdego konta.
        ("menu-sekcje/", "menu-sekcje", "apps.accounts.panel_menu.MenuSectionView"),
    ],
}
