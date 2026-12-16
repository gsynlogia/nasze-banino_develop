"""Rdzeń wyszukiwarki wspólny dla strony wyników i podpowiedzi w nagłówku.

Oba widoki pytają o to samo — różnią się tylko limitem i tym, co pokazują.
Trzymanie zapytań w jednym miejscu gwarantuje, że podpowiedź nigdy nie pokaże
treści, której pełne wyniki nie zawierają.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation

from django.db.models import Q

from apps.core.features import Feature
from apps.directory.models import Business
from apps.events.models import Event
from apps.forum.models import Thread
from apps.gallery.models import Album
from apps.listings.models import Listing
from apps.news.models import Article

# Górny kres suwaka ceny — 1:1 z `PRICE_MAX` w szablonie React.
PRICE_MAX = 1_000_000
PRICE_STEP = 10_000

MIN_QUERY_LENGTH = 2
# Podpowiedzi w nagłówku ruszają od trzeciego znaku, tak jak w szablonie.
MIN_SUGGESTION_LENGTH = 3

_PRICE_PATTERN = re.compile(r"[\d.]+")


def parse_price(label: str) -> Decimal | None:
    """Wyciąga liczbę z etykiety ceny („1 250 zł” → 1250).

    Ogłoszenia trzymają cenę jako tekst, bo szablon dopuszcza wpisy w rodzaju
    „Do negocjacji”. Filtr ceny musi więc czytać liczbę z napisu, a wpis bez
    liczby wypada z filtrowanego zakresu — dokładnie jak w szablonie.
    """
    match = _PRICE_PATTERN.search(label.replace(" ", "").replace(" ", "").replace(",", "."))
    if match is None:
        return None
    try:
        return Decimal(match.group(0))
    except InvalidOperation:
        return None


@dataclass(frozen=True)
class SearchSections:
    """Wyniki rozbite na sekcje portalu."""

    articles: list[Article]
    businesses: list[Business]
    listings: list[Listing]
    events: list[Event]
    threads: list[Thread]
    albums: list[Album]

    @property
    def total(self) -> int:
        return (
            len(self.articles)
            + len(self.businesses)
            + len(self.listings)
            + len(self.events)
            + len(self.threads)
            + len(self.albums)
        )


#: Ile ogłoszeń pobrać z bazy, gdy działa filtr ceny.
#:
#: Cena ogłoszenia jest w bazie **napisem** („1 250 zł", „Do negocjacji"), bo tak
#: dopuszcza szablon — więc widełek nie da się przeliczyć zapytaniem do bazy i
#: liczbę trzeba wyczytać w Pythonie. Gdyby filtr pracował na tych samych
#: dwudziestu wynikach, które idą na stronę, zawężanie ceny gubiłoby ogłoszenia
#: pasujące, ale stojące dalej w kolejce. Dlatego przy włączonym filtrze bierzemy
#: z bazy szerszy zestaw i wycinamy stronę **po** zawężeniu.
LISTING_PRICE_SCAN_LIMIT = 500


def collect(
    query: str,
    features: dict[str, bool],
    *,
    limit: int = 20,
    thread_limit: int | None = None,
    album_limit: int | None = None,
    listing_limit: int | None = None,
    listing_category_slugs: tuple[str, ...] = (),
) -> SearchSections:
    """Przeszukuje wyłącznie włączone sekcje portalu.

    Wyłączona funkcjonalność nie jest odpytywana — inaczej wyniki zdradzałyby
    treści, których portal w danej konfiguracji nie udostępnia.

    Kategorie ogłoszeń zawęża **baza** (`listing_category_slugs`), a nie kod
    po pobraniu listy: filtrowanie po fakcie działałoby tylko na tym, co już
    przyszło, czyli dokładnie tak, jak filtrowanie w przeglądarce.
    """
    threads_max = limit if thread_limit is None else thread_limit
    albums_max = limit if album_limit is None else album_limit

    articles: list[Article] = []
    if features[Feature.NEWS]:
        articles = list(
            Article.objects.na_listach()
            .filter(Q(title__icontains=query) | Q(excerpt__icontains=query))
            .select_related("category")[:limit]
        )

    businesses: list[Business] = []
    if features[Feature.DIRECTORY]:
        businesses = list(
            Business.objects.filter(is_published=True)
            .filter(
                Q(name__icontains=query)
                | Q(description__icontains=query)
                | Q(category__name__icontains=query)
            )
            .select_related("category")
            .distinct()[:limit]
        )

    listings: list[Listing] = []
    if features[Feature.LISTINGS]:
        zapytanie_ogloszen = (
            Listing.objects.visible()
            .filter(
                Q(title__icontains=query)
                | Q(description__icontains=query)
                | Q(categories__name__icontains=query)
            )
            .prefetch_related("photos", "categories")
        )
        if listing_category_slugs:
            zapytanie_ogloszen = zapytanie_ogloszen.filter(
                categories__slug__in=listing_category_slugs
            )
        listings = list(
            zapytanie_ogloszen.distinct()[: limit if listing_limit is None else listing_limit]
        )

    events: list[Event] = []
    if features[Feature.EVENTS]:
        events = list(
            Event.objects.published()
            .filter(
                Q(title__icontains=query)
                | Q(description__icontains=query)
                | Q(category__name__icontains=query)
            )
            .select_related("category")
            .distinct()[:limit]
        )

    threads: list[Thread] = []
    if features[Feature.FORUM]:
        threads = list(
            Thread.objects.zaakceptowane()
            .filter(Q(title__icontains=query) | Q(content__icontains=query))
            .select_related("category")
            .prefetch_related("replies")[:threads_max]
        )

    albums: list[Album] = []
    if features[Feature.GALLERY]:
        albums = list(
            Album.objects.published()
            .filter(Q(title__icontains=query) | Q(tag__icontains=query))
            .prefetch_related("photos")[:albums_max]
        )

    return SearchSections(
        articles=articles,
        businesses=businesses,
        listings=listings,
        events=events,
        threads=threads,
        albums=albums,
    )


def filter_listings_by_price(
    listings: list[Listing], low: int, high: int
) -> list[Listing]:
    """Zawęża ogłoszenia do widełek cenowych.

    Poniżej progu zerowego i powyżej maksimum nie filtrujemy — suwak w tych
    skrajnych położeniach znaczy „dowolna cena”, a wtedy wpisy bez liczby
    w etykiecie (np. „Do negocjacji”) mają zostać na liście.
    """
    if low <= 0 and high >= PRICE_MAX:
        return listings
    kept: list[Listing] = []
    for listing in listings:
        price = parse_price(listing.price_label)
        if price is None:
            continue
        if low > 0 and price < low:
            continue
        if high < PRICE_MAX and price > high:
            continue
        kept.append(listing)
    return kept


def sort_listings(listings: list[Listing], sort_by: str) -> list[Listing]:
    """Porządkuje ogłoszenia według wyboru z panelu filtrów."""
    if sort_by == "price-asc":
        return sorted(listings, key=lambda item: parse_price(item.price_label) or Decimal(0))
    if sort_by == "price-desc":
        return sorted(
            listings,
            key=lambda item: parse_price(item.price_label) or Decimal(0),
            reverse=True,
        )
    if sort_by == "newest":
        # Ogłoszenia bez daty publikacji trafiają na koniec, a nie na początek —
        # brak daty nie znaczy „najnowsze”.
        published = [item for item in listings if item.published_at is not None]
        pending = [item for item in listings if item.published_at is None]
        published.sort(key=_published_at, reverse=True)
        return published + pending
    return listings


def _published_at(listing: Listing) -> datetime:
    """Data publikacji do sortowania — wywoływana wyłącznie dla ogłoszeń z datą."""
    published_at = listing.published_at
    if published_at is None:  # pragma: no cover - odfiltrowane przed wywołaniem
        raise ValueError("Ogłoszenie bez daty publikacji nie podlega sortowaniu po dacie.")
    return published_at
