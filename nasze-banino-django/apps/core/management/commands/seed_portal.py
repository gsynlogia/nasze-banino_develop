"""Seeder danych startowych portalu — jedyna droga wprowadzania danych do bazy.

Komenda jest idempotentna: można ją uruchamiać wielokrotnie, a rekordy są
dopasowywane po polach naturalnych (nazwa, slug), nie po identyfikatorach.

Treści pochodzą z `apps/core/seed/template-data.json`. Jedna zmiana wobec tego, co
wyszło z szablonu: cztery wiadomości mają `hot: true`, a nie dwie. Czoło strony
głównej pokazuje najnowszą wyróżnioną na dużym zdjęciu i trzy następne jako miniatury
(rozkaz Szymona z 2026-08-03), więc przy dwóch wyróżnionych nie dałoby się zobaczyć,
jak ten układ wygląda.

Plik został raz wyciągnięty
z pierwotnego szablonu React, więc dane startowe są dokładnie takie jak w projekcie
graficznym — bez ręcznego przepisywania. Szablon został usunięty 2026-08-02 (portal
jest już w całości Django), a plik jest od tej pory samodzielnym źródłem: zmiany
w danych startowych wpisuje się w niego wprost.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.banners.models import Banner, BannerFeature, BannerSlot
from apps.core.features import FEATURES
from apps.core.moderacja import StatusModeracji
from apps.core.bloki_strony import RODZAJE
from apps.core.palety import DZIALY
from apps.core.models import (
    BlokStronyGlownej,
    CookieCategory,
    FeatureFlag,
    InfoPage,
    SeoSettings,
    SeoTemplate,
    SiteSettings,
)
from apps.directory.models import (
    Business,
    BusinessCategory,
    BusinessOpeningHours,
    BusinessTag,
)
from apps.events.models import Event, EventCategory
from apps.forum.models import ForumCategory, Reply, Thread
from apps.gallery.models import Album, Photo
from apps.listings.models import (
    Listing,
    ListingCategory,
    ListingPackage,
    ListingPhoto,
    ListingStatus,
)
from apps.news.models import (
    Article,
    ArticleComment,
    ArticleParagraph,
    ArticleSection,
    Category,
)
from apps.payments.models import PaymentSettings
from apps.sport.models import LeagueTableRow, Match

SEED_FILE = Path(__file__).resolve().parents[2] / "seed" / "template-data.json"

POLISH_MONTHS: dict[str, int] = {
    "sty": 1,
    "lut": 2,
    "mar": 3,
    "kwi": 4,
    "maj": 5,
    "cze": 6,
    "lip": 7,
    "sie": 8,
    "wrz": 9,
    "paź": 10,
    "paz": 10,
    "lis": 11,
    "gru": 12,
}

#: Barwa plakietki działu wiadomości. Tablica działów mieszka w `apps/core/palety.py`,
#: bo tę samą przypisuje migracja danych — jedno źródło prawdy dla barw działów.
#: Podstawa użycia zdjęć poglądowych z Unsplash. Sprawdzone w regulaminie
#: (unsplash.com/license, 2026-08-04): wolno pobierać, kopiować, hostować u siebie
#: i używać komercyjnie, przypisanie autora jest opcjonalne. Zapisujemy je i tak —
#: przy zdjęciu cudzym pytanie „na jakiej podstawie" ma mieć odpowiedź w bazie,
#: a nie w pamięci osoby, która je wstawiła.
LICENCJA_ZDJEC_POGLADOWYCH = "licencja Unsplash"

CATEGORY_COLORS: dict[str, str] = DZIALY

DEMO_CLIENT_USERNAME = "klient.demo"
DEMO_CLIENT_EMAIL = "klient.demo@naszebanino.pl"
DEMO_CLIENT_PASSWORD = "Banino2026!klient"


def parse_polish_date(value: str, default_year: int = 2026) -> datetime:
    """Zamienia datę z szablonu (np. `28 lip 2026`, `17 Sie`) na czas z aktywną strefą."""
    parts = value.replace(".", "").split()
    if not parts:
        raise ValueError(f"Pusta data: {value!r}")
    day = int(parts[0])
    month_key = parts[1].lower()[:3] if len(parts) > 1 else "sty"
    month = POLISH_MONTHS.get(month_key)
    if month is None:
        raise ValueError(f"Nieznany miesiąc w dacie {value!r}")
    year = int(parts[2]) if len(parts) > 2 else default_year
    naive = datetime(year, month, day, 10, 0)
    return timezone.make_aware(naive, timezone.get_current_timezone())


def parse_relative_time(value: str) -> datetime:
    """Zamienia opis względny z forum (`2 godz. temu`, `1 dzień temu`) na czas."""
    now = timezone.now()
    lowered = value.lower()
    digits = [int(chunk) for chunk in lowered.replace(".", " ").split() if chunk.isdigit()]
    amount = digits[0] if digits else 1
    if "min" in lowered and "godz" not in lowered:
        return now - timedelta(minutes=amount)
    if "godz" in lowered:
        extra_minutes = digits[1] if len(digits) > 1 else 0
        return now - timedelta(hours=amount, minutes=extra_minutes)
    if "dzień" in lowered or "dni" in lowered:
        return now - timedelta(days=amount)
    return now


class Command(BaseCommand):
    """Wypełnia bazę danymi startowymi identycznymi z szablonem."""

    help = "Wprowadza dane startowe portalu (idempotentnie)."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument(
            "--admin-password",
            dest="admin_password",
            default="",
            help="Hasło konta administratora. Bez podania konto admina nie jest zakładane.",
        )
        parser.add_argument(
            "--admin-username", dest="admin_username", default="admin.banino"
        )
        parser.add_argument(
            "--admin-email", dest="admin_email", default="admin@naszebanino.pl"
        )

    @transaction.atomic
    def handle(self, *args: object, **options: object) -> None:
        data = json.loads(SEED_FILE.read_text(encoding="utf-8"))

        self._seed_feature_flags()
        self._seed_bloki_strony()
        self._seed_site_settings()
        self._seed_payment_settings()
        self._seed_packages()
        self._seed_listing_categories(data["AD_CATS_WITH_COUNT"], data["AD_CATS_FREE"])
        self._seed_articles(data["NEWS"])
        self._seed_events(data["EVENTS"])
        self._seed_businesses(data["BUSINESSES"])
        self._seed_sport(data["STANDINGS"], data["MATCHES"])
        self._seed_gallery(data["GALLERY_ALBUMS"], data["ALBUM_PHOTOS"])
        self._seed_banners()
        self._seed_info_pages()
        self._seed_cookie_categories()
        self._seed_seo()

        client = self._seed_demo_client()
        self._seed_forum(data["THREADS"], data["THREAD_REPLIES"], client)
        self._seed_article_comments(client)
        self._seed_listings(data["ADS_DATA"], client)

        admin_password = str(options["admin_password"])
        if admin_password:
            self._seed_admin(
                username=str(options["admin_username"]),
                email=str(options["admin_email"]),
                password=admin_password,
            )

        self.stdout.write(self.style.SUCCESS("Dane startowe wprowadzone."))

    def _seed_feature_flags(self) -> None:
        for definition in FEATURES:
            FeatureFlag.objects.get_or_create(
                key=definition.key,
                defaults={"is_enabled": definition.default_enabled},
            )
        self.stdout.write(f"Funkcjonalności: {FeatureFlag.objects.count()}")

    #: Kolejność działów na świeżo założonej stronie głównej. Ta sama lista jedzie
    #: w migracji danych `core.0014` — portal, który już stoi, dostaje działy stamtąd.
    BLOKI_STRONY: tuple[str, ...] = (
        "wiadomosci",
        "wydarzenia",
        "najczesciej_czytane",
        "sport",
        "ogloszenia",
        "forum",
        "firmy",
        "galeria",
    )

    def _seed_bloki_strony(self) -> None:
        """Zakłada działy strony głównej z ustawieniami domyślnymi z rejestru."""
        for pozycja, kod in enumerate(self.BLOKI_STRONY):
            rodzaj = RODZAJE[kod]
            BlokStronyGlownej.objects.update_or_create(
                rodzaj=kod,
                defaults={
                    "naglowek": rodzaj.domyslny_naglowek,
                    "liczba_pozycji": rodzaj.domyslna_liczba,
                    "is_active": True,
                    "order": pozycja,
                },
            )

    def _seed_site_settings(self) -> None:
        """Zakłada singleton konfiguracji i dokłada klucze captchy ze środowiska.

        Kluczy Turnstile nie wpisujemy w kod — seeder leży w repozytorium, a klucz
        tajny jest sekretem. Bierzemy je ze zmiennych `TURNSTILE_SITE_KEY`
        i `TURNSTILE_SECRET_KEY`; bez nich portal działa bez captchy.
        """
        settings_row = SiteSettings.load()
        site_key = os.environ.get("TURNSTILE_SITE_KEY", "").strip()
        secret_key = os.environ.get("TURNSTILE_SECRET_KEY", "").strip()
        if site_key and secret_key:
            settings_row.turnstile_site_key = site_key
            settings_row.turnstile_secret_key = secret_key
            settings_row.save(update_fields=["turnstile_site_key", "turnstile_secret_key"])
            self.stdout.write("Turnstile: klucze wpisane ze środowiska")

    def _seed_seo(self) -> None:
        """Zakłada konfigurację SEO i wzorce tytułów dla wszystkich sekcji portalu.

        Wzorce startowe pochodzą z rejestru `seo.SEKCJE`. Ich **treść** jest potem
        edytowalna w panelu, więc seeder nie nadpisuje istniejących rekordów — inaczej
        każde uruchomienie kasowałoby pracę redakcji. Aktualizowana jest tylko etykieta
        i lista dostępnych pól, bo te pochodzą z kodu.
        """
        SeoSettings.load()
        from apps.core.seo import SEKCJE

        SeoTemplate.objects.exclude(key__in=[s.key for s in SEKCJE]).delete()
        nowe = 0
        for sekcja in SEKCJE:
            _, utworzono = SeoTemplate.objects.update_or_create(
                key=sekcja.key,
                defaults={
                    "label": sekcja.label,
                    "placeholders": ", ".join(f"{{{p}}}" for p in sekcja.placeholders),
                },
                create_defaults={
                    "label": sekcja.label,
                    "placeholders": ", ".join(f"{{{p}}}" for p in sekcja.placeholders),
                    "title_pattern": sekcja.title_pattern,
                    "description_pattern": sekcja.description_pattern,
                },
            )
            nowe += int(utworzono)
        self.stdout.write(
            f"Wzorce SEO: {SeoTemplate.objects.count()} sekcji ({nowe} nowych, "
            "istniejące zostały nietknięte)"
        )

    def _seed_cookie_categories(self) -> None:
        """Kategorie ciasteczek do okna zgody. Opisy edytowalne z panelu."""
        categories: list[dict[str, Any]] = [
            {
                "key": CookieCategory.NECESSARY_KEY,
                "name": "Niezbędne",
                "is_required": True,
                "order": 0,
                "description": (
                    "Utrzymują sesję po zalogowaniu, chronią formularze przed nadużyciem "
                    "i pamiętają Twój wybór w tym okienku. Bez nich portal nie zadziała, "
                    "więc nie da się ich wyłączyć."
                ),
            },
            {
                "key": "analityczne",
                "name": "Analityczne",
                "is_required": False,
                "order": 1,
                "description": (
                    "Pozwalają policzyć, które artykuły i ogłoszenia są czytane najczęściej. "
                    "Dane są zbiorcze — nie służą do rozpoznawania konkretnej osoby."
                ),
            },
            {
                "key": "funkcjonalne",
                "name": "Funkcjonalne",
                "is_required": False,
                "order": 2,
                "description": (
                    "Zapamiętują ustawienia, które sam wybierasz: sposób sortowania ogłoszeń, "
                    "zwinięte sekcje, ostatnio używane filtry."
                ),
            },
            {
                "key": "marketingowe",
                "name": "Marketingowe",
                "is_required": False,
                "order": 3,
                "description": (
                    "Pozwalają mierzyć skuteczność reklam lokalnych firm. Portal nie wstawia "
                    "skryptów zewnętrznych sieci reklamowych — kreacje emitujemy sami."
                ),
            },
        ]
        CookieCategory.objects.exclude(
            key__in=[category["key"] for category in categories]
        ).delete()
        for category in categories:
            CookieCategory.objects.update_or_create(
                key=category["key"],
                defaults={
                    "name": category["name"],
                    "description": category["description"],
                    "is_required": category["is_required"],
                    "order": category["order"],
                    "is_active": True,
                },
            )
        self.stdout.write(f"Kategorie ciasteczek: {CookieCategory.objects.count()}")

    def _seed_payment_settings(self) -> None:
        settings_row = PaymentSettings.load()
        if not settings_row.bank_account_holder:
            settings_row.bank_account_holder = "Portal Nasze Banino"
            settings_row.bank_account_number = "PL00 0000 0000 0000 0000 0000 0000"
            settings_row.bank_name = "Nazwa banku — do uzupełnienia"
            settings_row.save()

    def _seed_packages(self) -> None:
        """Pakiety startowe. Administrator może je dowolnie zmieniać i dodawać własne."""
        packages = [
            {
                "name": "Bezpłatny",
                "description": "Podstawowa publikacja ogłoszenia bez opłat.",
                "price": Decimal("0.00"),
                "is_premium": False,
                "is_default_free": True,
                "max_categories": 1,
                "max_photos": 1,
                "max_description_chars": 600,
                "duration_days": 30,
                "highlight_days": 0,
                "badge_label": "",
                "order": 0,
            },
            {
                "name": "Standard",
                "description": "Więcej kategorii i zdjęć, dłuższa publikacja.",
                "price": Decimal("19.00"),
                "is_premium": True,
                "is_default_free": False,
                "max_categories": 3,
                "max_photos": 5,
                "max_description_chars": 2000,
                "duration_days": 45,
                "highlight_days": 3,
                "badge_label": "STANDARD",
                "order": 1,
            },
            {
                "name": "Premium",
                "description": "Wyróżnienie na górze listy i pełne limity.",
                "price": Decimal("49.00"),
                "is_premium": True,
                "is_default_free": False,
                "max_categories": 8,
                "max_photos": 12,
                "max_description_chars": 6000,
                "duration_days": 60,
                "highlight_days": 14,
                "badge_label": "PREMIUM",
                "order": 2,
            },
        ]
        for entry in packages:
            ListingPackage.objects.update_or_create(name=entry["name"], defaults=entry)
        self.stdout.write(f"Pakiety ogłoszeń: {ListingPackage.objects.count()}")

    def _seed_listing_categories(
        self, categories: list[dict[str, Any]], free_names: list[str]
    ) -> None:
        free = set(free_names)
        for entry in categories:
            ListingCategory.objects.update_or_create(
                name=entry["name"],
                defaults={
                    "popularity": entry["count"],
                    "is_available_in_free_package": entry["name"] in free,
                    "is_active": True,
                },
            )
        self.stdout.write(f"Kategorie ogłoszeń: {ListingCategory.objects.count()}")

    def _seed_articles(self, articles: list[dict[str, Any]]) -> None:
        for entry in articles:
            category, _ = Category.objects.get_or_create(
                name=entry["cat"],
                defaults={
                    "badge_class": CATEGORY_COLORS.get(entry["cat"], entry["catColor"])
                },
            )
            section = (
                ArticleSection.SPORT if entry["cat"] == "Sport" else ArticleSection.NEWS
            )
            article, _ = Article.objects.update_or_create(
                title=entry["title"],
                defaults={
                    "section": section,
                    "category": category,
                    "excerpt": entry["excerpt"],
                    "image_url": entry["img"],
                    "obraz_licencja": LICENCJA_ZDJEC_POGLADOWYCH,
                    "author": entry["author"],
                    "view_count": entry["views"],
                    "is_hot": entry["hot"],
                    "published_at": parse_polish_date(entry["date"]),
                    "is_published": True,
                },
            )
            article.paragraphs.all().delete()
            ArticleParagraph.objects.bulk_create(
                [
                    ArticleParagraph(article=article, order=index, text=text)
                    for index, text in enumerate(entry["content"])
                ]
            )
        self.stdout.write(f"Artykuły: {Article.objects.count()}")

    def _seed_events(self, events: list[dict[str, Any]]) -> None:
        for entry in events:
            category, _ = EventCategory.objects.get_or_create(name=entry["cat"])
            Event.objects.update_or_create(
                title=entry["title"],
                defaults={
                    "category": category,
                    "starts_at": parse_polish_date(entry["date"]),
                    "location": entry["location"],
                    "description": entry["desc"],
                    "organizer": entry["organizer"],
                    "contact": entry["contact"],
                    "is_free": entry["free"],
                    "price_label": entry["price"],
                    "is_published": True,
                    # Dane startowe pochodzą od redakcji, więc są zatwierdzone.
                    "moderation_status": StatusModeracji.ZAAKCEPTOWANE,
                },
            )
        self.stdout.write(f"Wydarzenia: {Event.objects.count()}")

    def _seed_businesses(self, businesses: list[dict[str, Any]]) -> None:
        for entry in businesses:
            category, _ = BusinessCategory.objects.get_or_create(name=entry["cat"])
            business, _ = Business.objects.update_or_create(
                name=entry["name"],
                defaults={
                    "category": category,
                    "address": entry["addr"],
                    "phone": entry["phone"],
                    "description": entry["desc"],
                    "image_url": entry.get("img") or "",
                    "is_published": True,
                },
            )
            business.opening_hours.all().delete()
            BusinessOpeningHours.objects.bulk_create(
                [
                    BusinessOpeningHours(business=business, order=index, label=label)
                    for index, label in enumerate(entry["hours"])
                ]
            )
            business.tags.all().delete()
            BusinessTag.objects.bulk_create(
                [
                    BusinessTag(business=business, order=index, label=label)
                    for index, label in enumerate(entry["tags"])
                ]
            )
        self.stdout.write(f"Firmy: {Business.objects.count()}")

    def _seed_sport(
        self, standings: list[dict[str, Any]], matches: list[dict[str, Any]]
    ) -> None:
        for row in standings:
            LeagueTableRow.objects.update_or_create(
                position=row["pos"],
                defaults={
                    "team": row["team"],
                    "played": row["p"],
                    "won": row["w"],
                    "drawn": row["d"],
                    "lost": row["l"],
                    "goals": row["g"],
                    "points": row["pts"],
                    "is_highlighted": bool(row.get("highlight", False)),
                },
            )
        for entry in matches:
            kickoff_date = parse_polish_date(entry["date"])
            hour, minute = (int(part) for part in entry["time"].split(":"))
            kickoff = kickoff_date.replace(hour=hour, minute=minute)
            Match.objects.update_or_create(
                home_team=entry["home"],
                away_team=entry["away"],
                defaults={"kickoff": kickoff, "location": entry["location"]},
            )
        self.stdout.write(
            f"Tabela: {LeagueTableRow.objects.count()} · terminarz: {Match.objects.count()}"
        )

    @staticmethod
    def _fallback_album_photos(cover_url: str, title: str) -> list[dict[str, str]]:
        """Zdjęcia albumu, dla którego szablon nie ma własnego zestawu.

        Szablon React w takim wypadku pokazuje okładkę i pięć zdjęć zapasowych —
        żaden album nie jest tam pusty. Tutaj te same zdjęcia trafiają do bazy,
        bo pusty album wyglądałby na awarię, a nie na album.
        """
        stock = "https://images.unsplash.com/{0}?w=900&h=600&fit=crop&auto=format"
        return [
            {"img": cover_url, "caption": title},
            {"img": stock.format("photo-1545160277-b035b25fd070"), "caption": "Kolejne zdjęcie z albumu"},
            {"img": stock.format("photo-1760416404713-0e1802e5f53a"), "caption": "Widok panoramiczny"},
            {"img": stock.format("photo-1518531933037-91b2f5f229cc"), "caption": "Park Gminny"},
            {"img": stock.format("photo-1560472355-536de3962603"), "caption": "Mieszkańcy w akcji"},
            {"img": stock.format("photo-1477959858617-67f85cf4f1df"), "caption": "Centrum Banina"},
        ]

    def _seed_gallery(
        self, albums: list[dict[str, Any]], photos: dict[str, list[dict[str, Any]]]
    ) -> None:
        for entry in albums:
            album, _ = Album.objects.update_or_create(
                title=entry["title"],
                defaults={
                    "tag": entry["tag"],
                    "cover_url": entry["img"],
                    "is_published": True,
                },
            )
            album_photos = photos.get(str(entry["id"])) or self._fallback_album_photos(
                entry["img"], entry["title"]
            )
            album.photos.all().delete()
            Photo.objects.bulk_create(
                [
                    Photo(
                        album=album,
                        order=index,
                        caption=photo["caption"],
                        image_url=photo["img"],
                        obraz_licencja=LICENCJA_ZDJEC_POGLADOWYCH,
                    )
                    for index, photo in enumerate(album_photos)
                ]
            )
        self.stdout.write(f"Albumy: {Album.objects.count()}")

    def _seed_banners(self) -> None:
        """Kreacje reklamowe odtworzone 1:1 z szablonu, ale jako dane w bazie."""
        banners: list[dict[str, Any]] = [
            {
                "slot": BannerSlot.LEADERBOARD,
                "advertiser": "Pizzeria Bella Banino",
                "headline": "Pizzeria Bella Banino",
                "body": "Zamów z dowozem · Pon–Nd 12:00–22:00 · Dowóz GRATIS od 40 zł",
                "call_to_action": "Zamów online",
                "note": "tel. 58 301 99 10",
                "icon": "pizza",
                "icon_class": "text-4xl",
                "background_class": "bg-[#8A0413]",
                "text_class": "text-white",
                "accent_class": "text-[#E8D3B8]",
                "cta_class": "bg-white text-red-700 font-black",
                "note_class": "text-orange-200",
                "order": 0,
            },
            {
                "slot": BannerSlot.LEADERBOARD,
                "advertiser": "Nowe Mieszkania w Baninie",
                "headline": "Nowe Mieszkania w Baninie",
                "body": "Deweloper Trójmiasto · Gotowe klucze Q1 2027 · Cicha lokalizacja",
                "call_to_action": "Sprawdź ofertę",
                "price_prefix": "już od",
                "price_label": "499 000 zł",
                "icon": "house",
                "icon_class": "w-14 h-14 bg-[#14526B] flex items-center justify-center text-3xl",
                "container_class": "px-6",
                "background_class": "bg-[#0A1628]",
                "text_class": "text-white",
                "accent_class": "text-[#BBD3DE]",
                "cta_class": "bg-[#D0021B] text-white font-bold",
                "order": 1,
            },
            {
                "slot": BannerSlot.RECTANGLE,
                "advertiser": "AUTO-SERWIS Nowak",
                "headline": "AUTO-SERWIS Nowak",
                # Twarde złamanie wiersza — w szablonie te dwie linie stoją
                # w jednym akapicie, rozdzielone znacznikiem `<br>`.
                "body": "Klimatyzacja · Opony · Serwis ogólny\nBanino, ul. Gdańska 78",
                "body_class": "text-gray-400 text-sm mb-3",
                "call_to_action": "Zadzwoń: 503 211 456",
                "note": "REKLAMA",
                "note_class": "text-gray-600",
                "icon": "wrench",
                "background_class": "bg-[#1a1a2e]",
                "text_class": "text-white",
                "accent_class": "text-gray-400",
                "cta_class": "bg-[#D0021B] text-white font-bold",
                "order": 0,
            },
            {
                "slot": BannerSlot.RECTANGLE,
                "advertiser": "Apteka Zdrowie",
                "headline": "Apteka Zdrowie",
                "body": "Banino · ul. Główna 15",
                "body_class": "text-green-200 text-sm mb-1",
                "secondary_body": "Pon–Pt 8:00–19:00\nSob 9:00–14:00",
                "secondary_body_class": "text-green-300 text-sm mb-3",
                "call_to_action": "Sprawdź godziny",
                "note": "REKLAMA",
                "note_class": "text-green-900",
                "icon": "plus",
                "icon_class": (
                    "w-12 h-12 bg-white flex items-center justify-center mb-3 "
                    "text-green-700 font-black text-2xl"
                ),
                "background_class": "bg-[#1B5E4B]",
                "text_class": "text-white",
                "accent_class": "text-[#C3DCD2]",
                "cta_class": "bg-white text-green-700 font-bold",
                "order": 1,
            },
            {
                "slot": BannerSlot.RECTANGLE,
                "advertiser": "Sklep Pod Lipą",
                "headline": "Promocje tygodnia",
                "headline_class": "text-xl text-white",
                "body": "Sklep „Pod Lipą” · Banino",
                "body_class": "text-yellow-100 text-sm mb-2",
                "secondary_body": "Sezon na owoce i warzywa",
                "secondary_body_class": "bg-[#0A1628] text-white text-sm font-bold px-2 py-1 mb-3",
                "call_to_action": "Zobacz gazetkę →",
                "note": "REKLAMA",
                "note_class": "text-orange-900/60",
                "icon": "shopping-cart",
                "background_class": "bg-[#8A4B10]",
                "text_class": "text-white",
                "accent_class": "text-[#E8D3B8]",
                "cta_class": "bg-white text-orange-600 font-black",
                "order": 2,
            },
            {
                "slot": BannerSlot.HALF_PAGE,
                "advertiser": "Banino Park",
                "headline": "Nowe osiedle",
                "headline_highlight": "Banino Park",
                "body": "34 domy w zabudowie bliźniaczej. Cicha okolica, blisko szkoły i przyrody.",
                "call_to_action": "Zapytaj o ofertę",
                "price_label": "680 000 zł",
                "note": "baninopark.pl · 58 999 00 11",
                "note_class": "text-blue-500",
                "icon": "building-2",
                "icon_class": "text-5xl mb-4",
                "background_class": "bg-[#0A1628]",
                "text_class": "text-white",
                "accent_class": "text-[#BBD3DE]",
                "cta_class": "bg-[#D0021B] text-white font-bold",
                "order": 0,
            },
        ]
        half_page_features = [
            "Dom bliźniak 110 m²",
            "Ogród od 200 m²",
            "Garaż w cenie",
            "Gotowe Q2 2027",
        ]
        for entry in banners:
            banner, _ = Banner.objects.update_or_create(
                slot=entry["slot"], advertiser=entry["advertiser"], defaults=entry
            )
            if entry["slot"] == BannerSlot.HALF_PAGE:
                banner.features.all().delete()
                BannerFeature.objects.bulk_create(
                    [
                        BannerFeature(banner=banner, order=index, label=label)
                        for index, label in enumerate(half_page_features)
                    ]
                )
        self.stdout.write(f"Banery: {Banner.objects.count()}")

    def _seed_info_pages(self) -> None:
        """Strony informacyjne ze stopki — treść startowa, edytowalna z panelu."""
        settings_row = SiteSettings.load()
        pages: list[dict[str, Any]] = [
            {
                "title": "O nas",
                "order": 0,
                "lead": "Kim jesteśmy i po co powstał ten portal.",
                "body": (
                    "Nasze Banino to lokalny portal informacyjny dla mieszkańców Banina "
                    "i całej gminy Żukowo. Piszemy o tym, co dzieje się obok: o remontach "
                    "dróg, o szkole, o klubie sportowym, o wydarzeniach na rynku.\n\n"
                    "Portal prowadzi mała redakcja, a znaczną część treści tworzą sami "
                    "mieszkańcy — dodają ogłoszenia, oceniają lokalne firmy i piszą na forum.\n\n"
                    "Nie jesteśmy związani z żadną partią ani z urzędem. Jeśli widzisz błąd "
                    "albo masz temat, o którym powinniśmy napisać — napisz do nas."
                ),
            },
            {
                "title": "Kontakt",
                "order": 1,
                "lead": "Napisz, zadzwoń albo wpadnij do redakcji.",
                "body": (
                    f"Adres redakcji: {settings_row.contact_address}\n\n"
                    f"E-mail: {settings_row.contact_email}\n\n"
                    f"Telefon: {settings_row.contact_phone}\n\n"
                    "Sprawy ogłoszeń i płatności najszybciej załatwimy mailem — podaj "
                    "wtedy numer zamówienia, zaczyna się od „NB-”."
                ),
            },
            {
                "title": "Reklama",
                "order": 2,
                "lead": "Formaty reklamowe i zasięg portalu.",
                "body": (
                    "Portal ma trzy miejsca reklamowe: belkę poziomą na stronie głównej "
                    "i w artykułach, prostokąt w kolumnie bocznej oraz format pół strony "
                    "w sekcjach z długą treścią.\n\n"
                    "Kreacje przygotowujemy sami na podstawie Twoich materiałów — nie "
                    "wstawiamy skryptów zewnętrznych sieci reklamowych, więc strona zostaje "
                    "szybka, a dane czytelników nie wychodzą na zewnątrz.\n\n"
                    "Firmy z gminy mają też bezpłatną wizytówkę w katalogu „Firmy i usługi”. "
                    "O warunki emisji zapytaj mailem."
                ),
            },
            {
                "title": "Regulamin",
                "order": 3,
                "lead": "Zasady korzystania z portalu.",
                "body": (
                    "1. Konto zakłada osoba pełnoletnia, podając prawdziwy adres e-mail. "
                    "Jedna osoba prowadzi jedno konto.\n\n"
                    "2. Ogłoszenia dotyczą Banina i gminy Żukowo. Zabronione są ogłoszenia "
                    "sprzeczne z prawem, wprowadzające w błąd oraz dotyczące towarów, "
                    "którymi nie wolno handlować.\n\n"
                    "3. Czas publikacji ogłoszenia i limity (liczba zdjęć, kategorii, znaków "
                    "opisu) wynikają z wybranego pakietu. Aktualne pakiety i ceny widać przy "
                    "dodawaniu ogłoszenia.\n\n"
                    "4. Na forum i w opiniach o firmach piszemy z szacunkiem. Wpisy obraźliwe, "
                    "reklamowe i nieprawdziwe są usuwane, a konto może zostać zablokowane.\n\n"
                    "5. Opinię o firmie wystawia się raz. Ocena ma opierać się na własnym "
                    "doświadczeniu.\n\n"
                    "6. Płatności obsługuje operator zewnętrzny. Numeru karty nie przyjmujemy "
                    "na naszym serwerze. Zwrot opłaty za wyróżnienie oznacza zdjęcie "
                    "ogłoszenia z portalu.\n\n"
                    "7. Redakcja może odmówić publikacji ogłoszenia lub wpisu, jeśli łamie "
                    "powyższe zasady. Opłatę za nieopublikowane ogłoszenie zwracamy."
                ),
            },
            {
                "title": "Prywatność",
                "order": 4,
                "lead": "Jakie dane zbieramy i co z nimi robimy.",
                "body": (
                    "Konto: przechowujemy nazwę użytkownika, adres e-mail, nazwę widoczną "
                    "publicznie oraz — jeśli je podasz — telefon i miejscowość. Hasło jest "
                    "zapisywane w postaci skrótu, nie da się go odczytać.\n\n"
                    "Ogłoszenia i wpisy: treść, zdjęcia i podpis, który sam wybierasz. "
                    "Publicznie pokazujemy nazwę widoczną, nigdy adresu e-mail.\n\n"
                    "Płatności: numer zamówienia, kwotę, status i dane do faktury, jeśli je "
                    "podasz. Danych karty nie widzimy ani nie przechowujemy.\n\n"
                    "Newsletter: sam adres e-mail. Wypisanie się jest natychmiastowe — "
                    "wystarczy napisać do redakcji.\n\n"
                    "Ciasteczka: jedno na sesję logowania i jedno na ochronę formularzy przed "
                    "nadużyciem. Nie używamy ciasteczek reklamowych ani zewnętrznych "
                    "narzędzi analitycznych.\n\n"
                    "Pogodę pobieramy z zewnętrznej usługi meteorologicznej, przekazując jej "
                    "wyłącznie współrzędne Banina — nie Twoje.\n\n"
                    "Masz prawo wglądu w swoje dane, ich poprawienia i usunięcia konta. "
                    "Napisz na adres redakcji podany w zakładce Kontakt."
                ),
            },
            {
                # Tytuł daje adres `informacje/polityka-cookies/` — pod tym adresem
                # szuka jej pasek zgody (`COOKIE_POLICY_SLUG`).
                "title": "Polityka cookies",
                "order": 5,
                "lead": "Jakich plików cookie używamy i jak zmienić swój wybór.",
                "body": (
                    "Pliki cookie to małe wpisy, które portal zostawia w Twojej przeglądarce. "
                    "Dzielimy je na cztery grupy i o trzech z nich decydujesz sam.\n\n"
                    "Niezbędne — utrzymują sesję po zalogowaniu, chronią formularze przed "
                    "nadużyciem i pamiętają Twój wybór w okienku zgody. Bez nich portal nie "
                    "zadziała, więc są zawsze aktywne.\n\n"
                    "Analityczne — pozwalają policzyć, które artykuły i ogłoszenia są czytane "
                    "najczęściej. Dane są zbiorcze i nie służą do rozpoznawania osoby.\n\n"
                    "Funkcjonalne — zapamiętują ustawienia, które sam wybierasz: sposób "
                    "sortowania ogłoszeń, zwinięte sekcje, ostatnio używane filtry.\n\n"
                    "Marketingowe — pozwalają mierzyć skuteczność reklam lokalnych firm. "
                    "Portal nie wstawia skryptów zewnętrznych sieci reklamowych.\n\n"
                    "Twój wybór zapisujemy w jednym pliku cookie o nazwie „zgoda_cookies” "
                    "na rok. Możesz go zmienić w każdej chwili — w lewym dolnym narożniku "
                    "strony jest przycisk z ciasteczkiem, który otwiera to samo okno "
                    "ustawień. Odrzucenie grup opcjonalnych nie ogranicza dostępu do treści.\n\n"
                    "Osobno działa captcha Cloudflare Turnstile, która chroni formularz "
                    "rejestracji i dodawania ogłoszenia. Jest częścią grupy niezbędnej, bo "
                    "bez niej te formularze zostałyby zasypane zgłoszeniami automatów."
                ),
            },
        ]
        InfoPage.objects.exclude(title__in=[page["title"] for page in pages]).delete()
        for page in pages:
            InfoPage.objects.update_or_create(
                title=page["title"],
                defaults={
                    "lead": page["lead"],
                    "body": page["body"],
                    "order": page["order"],
                    "show_in_footer": True,
                    "is_published": True,
                },
            )
        self.stdout.write(f"Strony informacyjne: {InfoPage.objects.count()}")

    def _seed_demo_client(self) -> User:
        """Konto przykładowego klienta — właściciel ogłoszeń i wpisów startowych."""
        existing = User.objects.filter(username=DEMO_CLIENT_USERNAME).first()
        if existing is not None:
            return existing
        return User.objects.create_client(
            username=DEMO_CLIENT_USERNAME,
            email=DEMO_CLIENT_EMAIL,
            password=DEMO_CLIENT_PASSWORD,
            display_name="Mieszkaniec Banina",
            first_name="Klient",
            last_name="Demonstracyjny",
        )

    # Kolejność i ikona jak w szablonie; barwa z tablicy działów (`palety.DZIALY`).
    FORUM_CATEGORIES: tuple[tuple[str, str], ...] = (
        ("Infrastruktura", "construction"),
        ("Gastronomia", "pizza"),
        ("Edukacja", "graduation-cap"),
        ("Sport", "volleyball"),
        ("Sąsiedzi", "users"),
        ("Ogłoszenia", "pin"),
    )

    def _seed_forum(
        self,
        threads: list[dict[str, Any]],
        replies: dict[str, list[dict[str, Any]]],
        client: User,
    ) -> None:
        for position, (name, icon) in enumerate(self.FORUM_CATEGORIES):
            ForumCategory.objects.update_or_create(
                name=name,
                defaults={"icon": icon, "color_class": DZIALY[name], "order": position},
            )
        for entry in threads:
            category, _ = ForumCategory.objects.get_or_create(name=entry["cat"])
            thread, _ = Thread.objects.update_or_create(
                title=entry["title"],
                defaults={
                    "category": category,
                    "author": client,
                    "author_label": entry["author"],
                    "content": entry["content"],
                    "view_count": entry["views"],
                    "is_hot": entry["hot"],
                    "moderation_status": StatusModeracji.ZAAKCEPTOWANE,
                },
            )
            Thread.objects.filter(pk=thread.pk).update(
                created_at=parse_relative_time(entry["time"])
            )
            thread.replies.all().delete()
            for reply in replies.get(str(entry["id"]), []):
                created = Reply.objects.create(
                    thread=thread,
                    author=client,
                    author_label=reply["author"],
                    content=reply["content"],
                    moderation_status=StatusModeracji.ZAAKCEPTOWANE,
                )
                Reply.objects.filter(pk=created.pk).update(
                    created_at=parse_relative_time(reply["time"])
                )
        self.stdout.write(
            f"Wątki: {Thread.objects.count()} · odpowiedzi: {Reply.objects.count()}"
        )

    def _seed_listings(self, listings: list[dict[str, Any]], client: User) -> None:
        free_package = ListingPackage.default_free()
        premium_package = ListingPackage.objects.filter(is_premium=True).order_by(
            "-price"
        ).first()
        for entry in listings:
            package = (
                premium_package
                if entry["premium"] and premium_package is not None
                else free_package
            )
            listing, _ = Listing.objects.update_or_create(
                title=entry["title"],
                defaults={
                    "owner": client,
                    "package": package,
                    "description": entry["desc"],
                    "price_label": entry["price"],
                    "location": entry["location"],
                    "contact_phone": entry["phone"],
                    "seller_label": entry["seller"],
                    "status": ListingStatus.DRAFT,
                    "moderation_status": StatusModeracji.ZAAKCEPTOWANE,
                },
            )
            category, _ = ListingCategory.objects.get_or_create(name=entry["type"])
            listing.categories.set([category])
            listing.photos.all().delete()
            if entry.get("img"):
                ListingPhoto.objects.create(
                    listing=listing, order=0, image_url=entry["img"]
                )
            listing.publish()
        self.stdout.write(f"Ogłoszenia: {Listing.objects.count()}")

    def _seed_article_comments(self, client: User) -> None:
        """Komentarze pod pierwszym artykułem — treść jak w szablonie."""
        article = Article.objects.filter(section=ArticleSection.NEWS).order_by("id").first()
        if article is None:
            return
        comments = [
            ("Mieszkaniec_Banino", "3 godz. temu", "Nareszcie! Czekaliśmy na to latami. Teraz może przez centrum będzie można przejść spokojnie."),
            ("Anna_K", "2 godz. temu", "Mam nadzieję, że prace nie będą zbyt uciążliwe dla mieszkańców. Hałas i kurz to zmora każdej budowy."),
            ("Piotr_z_Banina", "1 godz. temu", "Budimex to solidna firma. Jeśli terminarz zostanie dotrzymany, to świetna wiadomość."),
            ("mama_z_banina", "45 min temu", "A co z chodnikiem przy szkole? Może przy okazji też coś się poprawi?"),
        ]
        article.comments.all().delete()
        for label, when, text in comments:
            created = ArticleComment.objects.create(
                article=article,
                author=client,
                author_label=label,
                content=text,
                moderation_status=StatusModeracji.ZAAKCEPTOWANE,
            )
            ArticleComment.objects.filter(pk=created.pk).update(
                created_at=parse_relative_time(when)
            )
        self.stdout.write(f"Komentarze: {ArticleComment.objects.count()}")

    def _seed_admin(self, *, username: str, email: str, password: str) -> None:
        """Zakłada konto administratora. Hasło podawane wyłącznie z linii komend."""
        existing = User.objects.filter(username=username).first()
        if existing is not None:
            existing.set_password(password)
            existing.save(update_fields=["password"])
            self.stdout.write(f"Zaktualizowano hasło konta administratora: {username}")
            return
        User.objects.create_superuser(
            username=username,
            email=email,
            password=password,
            display_name="Redakcja Nasze Banino",
        )
        self.stdout.write(f"Utworzono konto administratora: {username}")
