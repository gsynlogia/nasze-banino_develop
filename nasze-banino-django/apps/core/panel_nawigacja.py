"""Boczne menu panelu — pogrupowane po tym, co redakcja robi, nie po nazwach aplikacji.

Rozkaz Szymona z 2026-08-05: „w panelu jeszcze powinna być zakładka ustawienia, gdzie
ustawiamy, między innymi, właśnie wydawcę i redaktora naczelnego".

Domyślnie panel pokazywał listę aplikacji Django — czyli podział techniczny (`core`,
`listings`, `payments`), a nie ludzki. Trafienie do konfiguracji portalu wymagało wiedzy,
że nazywa się ona „core". Grupy niżej opisują **czynności**: co się pisze, co się zatwierdza,
co się ustawia.

🔴 `show_all_applications` zostaje włączone. To nie jest zapomniany przełącznik: gdyby nowy
model nie trafił do żadnej grupy, byłby nie do znalezienia. Z tym przełącznikiem zawsze jest
druga droga — pełna lista aplikacji.

Uprawnienia: sekcje **Ustawienia** i **Konta** widzi tylko administrator. Moderator ma
zatwierdzać treść, nie zmieniać konfiguracji portalu ani zakładać kont. Odnośnik, który
i tak skończyłby się odmową, lepiej schować niż pokazywać.

Import modeli siedzi **wewnątrz** funkcji sprawdzających. Ten moduł wczytuje się z pliku
ustawień, czyli zanim Django zdąży zbudować rejestr aplikacji.
"""

from __future__ import annotations

from typing import Any

from django.http import HttpRequest
from django.urls import reverse_lazy


def _konto_panelu(request: HttpRequest) -> bool:
    uzytkownik = getattr(request, "user", None)
    return bool(uzytkownik is not None and uzytkownik.is_authenticated and uzytkownik.is_staff)


def tylko_administrator(request: HttpRequest) -> bool:
    """Czy konto ma poziom administratora — do sekcji ustawień i kont."""
    from apps.accounts.models import RolaPanelu
    from apps.accounts.uprawnienia import czy_ma_poziom

    if not _konto_panelu(request):
        return False
    return czy_ma_poziom(request.user, RolaPanelu.ADMIN)


def _pozycja(tytul: str, ikona: str, nazwa_adresu: str, **dodatki: Any) -> dict[str, Any]:
    """Jedna pozycja menu. `reverse_lazy`, bo adresy nie istnieją w chwili wczytania."""
    return {"title": tytul, "icon": ikona, "link": reverse_lazy(nazwa_adresu), **dodatki}


def _lista(tytul: str, ikona: str, model: str, **dodatki: Any) -> dict[str, Any]:
    """Pozycja prowadząca do listy obiektów modelu (`app.model`)."""
    app, nazwa = model.split(".")
    return _pozycja(tytul, ikona, f"admin:{app}_{nazwa}_changelist", **dodatki)


NAWIGACJA: list[dict[str, Any]] = [
    {
        "title": "Praca redakcji",
        "separator": True,
        "items": [
            _pozycja("Zatwierdzanie treści", "task_alt", "admin:moderacja"),
            _pozycja("Asystent AI", "smart_toy", "admin:asystent", permission=tylko_administrator),
            _lista("Dziennik asystenta", "history", "asystent.zadanieasystenta",
                   permission=tylko_administrator),
            _pozycja("Moje konto", "account_circle", "admin:moje-konto"),
        ],
    },
    {
        "title": "Treść",
        "separator": True,
        "collapsible": True,
        "items": [
            _lista("Artykuły", "article", "news.article"),
            _lista("Kategorie artykułów", "label", "news.category"),
            _lista("Komentarze", "comment", "news.articlecomment"),
            _lista("Terminarz", "sports_soccer", "sport.match"),
            _lista("Tabela ligowa", "leaderboard", "sport.leaguetablerow"),
            _lista("Wydarzenia", "event", "events.event"),
            _lista("Kategorie wydarzeń", "label", "events.eventcategory"),
            _lista("Albumy", "photo_library", "gallery.album"),
            _lista("Zdjęcia", "image", "gallery.photo"),
            _lista("Strony informacyjne", "description", "core.infopage"),
        ],
    },
    {
        # Rozkaz Szymona z 2026-08-05: „to ustaw pod nawigacją pod treść, czyli ma być
        # treść, media, ogłoszenia i firmy".
        "title": "Media",
        "separator": True,
        "collapsible": True,
        "items": [
            _lista("Foldery mediów", "folder", "media_library.mediafolder"),
            _lista("Pliki", "attach_file", "media_library.mediafile"),
        ],
    },
    {
        "title": "Ogłoszenia i firmy",
        "separator": True,
        "collapsible": True,
        "items": [
            _lista("Ogłoszenia", "sell", "listings.listing"),
            _lista("Kategorie ogłoszeń", "label", "listings.listingcategory"),
            _lista("Pakiety ogłoszeń", "workspace_premium", "listings.listingpackage"),
            _lista("Firmy", "storefront", "directory.business"),
            _lista("Branże", "label", "directory.businesscategory"),
            _lista("Oceny firm", "star", "directory.businessreview"),
            _lista("Banery reklamowe", "campaign", "banners.banner"),
        ],
    },
    {
        "title": "Społeczność",
        "separator": True,
        "collapsible": True,
        "items": [
            _lista("Wątki forum", "forum", "forum.thread"),
            _lista("Kategorie forum", "label", "forum.forumcategory"),
            _lista("Odpowiedzi", "reply", "forum.reply"),
            _lista("Zapisy na newsletter", "mail", "core.newslettersubscriber"),
        ],
    },
    {
        "title": "Ustawienia",
        "separator": True,
        "collapsible": True,
        # 🔴 Tu mieszka „kto wydaje portal i kto odpowiada za treść" — od tych danych
        # zależy zwolnienie z oznaczania tekstu przygotowanego maszynowo
        # (art. 50 ust. 4 rozporządzenia (UE) 2024/1689). Szczegóły w `DOSTEPY.md`.
        "items": [
            _lista("Konfiguracja portalu", "settings", "core.sitesettings",
                   permission=tylko_administrator),
            _lista("Działy strony głównej", "dashboard", "core.blokstronyglownej",
                   permission=tylko_administrator),
            _lista("Funkcjonalności portalu", "toggle_on", "core.featureflag",
                   permission=tylko_administrator),
            _lista("SEO i obrazy", "search", "core.seosettings", permission=tylko_administrator),
            _lista("Wzorce SEO podstron", "manage_search", "core.seotemplate",
                   permission=tylko_administrator),
            _lista("Zatwierdzanie treści — reguły", "rule", "core.moderationsettings",
                   permission=tylko_administrator),
            _lista("Konfiguracja map", "map", "core.mapsettings",
                   permission=tylko_administrator),
            _lista("Kategorie plików cookie", "cookie", "core.cookiecategory",
                   permission=tylko_administrator),
            _lista("Konfiguracja płatności", "payments", "payments.paymentsettings",
                   permission=tylko_administrator),
        ],
    },
    {
        "title": "Płatności",
        "separator": True,
        "collapsible": True,
        "items": [
            _lista("Płatności", "receipt_long", "payments.payment",
                   permission=tylko_administrator),
            _lista("Powiadomienia o płatnościach", "notifications", "payments.paymentnotification",
                   permission=tylko_administrator),
        ],
    },
    {
        "title": "Konta",
        "separator": True,
        "collapsible": True,
        "items": [
            _lista("Użytkownicy", "group", "accounts.user", permission=tylko_administrator),
            _lista("Profile klientów", "badge", "accounts.clientprofile",
                   permission=tylko_administrator),
            _lista("Potwierdzenia e-mail", "mark_email_read", "accounts.emailconfirmation",
                   permission=tylko_administrator),
        ],
    },
]
