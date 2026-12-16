"""Wyszukiwarka: strona wyników z filtrami i podpowiedzi na żywo w nagłówku.

Filtry z szablonu React (typ treści, sortowanie, kategorie, widełki cenowe)
żyją w adresie URL, nie w pamięci przeglądarki — dzięki temu wynik da się
podać linkiem i odtworzyć w teście.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

from django.views.generic import TemplateView

from apps.core.features import Feature
from apps.core.mixins import FeatureRequiredMixin, SeoMixin
from apps.listings.models import ListingCategory

from . import services
from .services import MIN_QUERY_LENGTH, MIN_SUGGESTION_LENGTH, PRICE_MAX, PRICE_STEP

# Kolejność i etykiety zgodne z `TYPE_OPTS` w szablonie React.
TYPE_ALL = "all"
TYPE_OPTIONS: tuple[tuple[str, str, str], ...] = (
    (TYPE_ALL, "Wszystkie", "search"),
    ("news", "Wiadomości", "newspaper"),
    ("businesses", "Firmy i usługi", "building-2"),
    ("ads", "Ogłoszenia", "pin"),
    ("events", "Kalendarz", "calendar"),
    ("forum", "Forum", "message-circle"),
    ("gallery", "Galeria", "camera"),
)
SORT_CHOICES: tuple[tuple[str, str], ...] = (
    ("relevant", "Najtrafniejsze"),
    ("newest", "Najnowsze"),
)
SORT_PRICE_CHOICES: tuple[tuple[str, str], ...] = (
    ("price-asc", "Cena: od najniższej"),
    ("price-desc", "Cena: od najwyższej"),
)

#: Ile wyników pokazujemy w jednej sekcji strony wyników.
RESULTS_PER_SECTION = 20


@dataclass(frozen=True)
class TypeOption:
    """Pozycja listy „Typ treści” w kolumnie filtrów."""

    key: str
    label: str
    icon: str
    count: int
    is_active: bool
    querystring: str


def _clamp_price(raw: str, fallback: int) -> int:
    """Czyta wartość suwaka, odrzucając wpisy poza zakresem i nieliczbowe."""
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return fallback
    return max(0, min(PRICE_MAX, value))


class SearchView(SeoMixin, FeatureRequiredMixin, TemplateView):
    """Wyniki wyszukiwania z kolumną filtrów po lewej stronie."""

    seo_key = "search"

    def seo_data(self) -> dict[str, object]:
        return {"fraza": self.request.GET.get("q", "").strip()}

    required_feature = Feature.SEARCH
    template_name = "search/results.html"

    def get_context_data(self, **kwargs: object) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        request = self.request
        query = request.GET.get("q", "").strip()
        selected_types = [value for value in request.GET.getlist("typ") if value]
        selected_categories = [value for value in request.GET.getlist("kategoria") if value]
        sort_by = request.GET.get("sortowanie", "relevant")
        price_low = _clamp_price(request.GET.get("cena_od", ""), 0)
        price_high = _clamp_price(request.GET.get("cena_do", ""), PRICE_MAX)
        if price_low > price_high:
            price_low, price_high = price_high, price_low

        context["query"] = query
        context["sort_by"] = sort_by
        context["price_low"] = price_low
        context["price_high"] = price_high
        context["price_max"] = PRICE_MAX
        context["price_step"] = PRICE_STEP
        context["price_low_percent"] = round(price_low / PRICE_MAX * 100, 4)
        context["price_high_percent"] = round(price_high / PRICE_MAX * 100, 4)
        context["price_high_remainder"] = round(100 - price_high / PRICE_MAX * 100, 4)
        context["selected_categories"] = selected_categories
        context["query_too_short"] = bool(query) and len(query) < MIN_QUERY_LENGTH
        # Lista kategorii zostaje rozwinięta po przeładowaniu, bo w szablonie React
        # zaznaczanie kilku kategorii nie zamyka panelu. Stan jedzie w adresie,
        # a nie w pamięci przeglądarki — inaczej nie dałoby się go odtworzyć.
        context["categories_panel_open"] = request.GET.get("kategorie_otwarte") == "1"

        # Cena ogłoszenia jest w bazie napisem, więc ani zawężanie widełkami, ani
        # porządkowanie po cenie nie da się zrobić zapytaniem — liczbę czyta Python.
        # Gdyby jedno albo drugie pracowało na wyniku przyciętym do strony, filtr
        # gubiłby pasujące ogłoszenia, a sortowanie nigdy nie wyniosłoby na górę
        # najdroższego ogłoszenia w portalu. Dlatego przy obu bierzemy z bazy
        # szerszy zestaw i wycinamy stronę **po** przetworzeniu.
        sortowanie_po_cenie = sort_by in {klucz for klucz, _ in SORT_PRICE_CHOICES}
        filtr_ceny = price_low > 0 or price_high < PRICE_MAX or sortowanie_po_cenie
        if len(query) < MIN_QUERY_LENGTH:
            sections = services.SearchSections([], [], [], [], [], [])
        else:
            sections = services.collect(
                query,
                request.features,
                limit=RESULTS_PER_SECTION,
                listing_limit=(
                    services.LISTING_PRICE_SCAN_LIMIT if filtr_ceny else RESULTS_PER_SECTION
                ),
                listing_category_slugs=tuple(selected_categories),
            )

        listings = services.filter_listings_by_price(
            sections.listings, price_low, price_high
        )
        listings = services.sort_listings(listings, sort_by)[:RESULTS_PER_SECTION]

        counts = {
            "news": len(sections.articles),
            "businesses": len(sections.businesses),
            "ads": len(listings),
            "events": len(sections.events),
            "forum": len(sections.threads),
            "gallery": len(sections.albums),
        }
        counts[TYPE_ALL] = sum(counts.values())

        show_all = TYPE_ALL in selected_types or not selected_types
        active_types = {TYPE_ALL} if show_all else set(selected_types)

        def visible(key: str) -> bool:
            return show_all or key in active_types

        context["articles"] = sections.articles if visible("news") else []
        context["businesses"] = sections.businesses if visible("businesses") else []
        context["listings"] = listings if visible("ads") else []
        context["events"] = sections.events if visible("events") else []
        context["threads"] = sections.threads if visible("forum") else []
        context["albums"] = sections.albums if visible("gallery") else []
        context["total_count"] = (
            len(context["articles"])
            + len(context["businesses"])
            + len(context["listings"])
            + len(context["events"])
            + len(context["threads"])
            + len(context["albums"])
        )
        # Nagłówki sekcji zawierają liczbę wyników — składane tutaj, bo szablon
        # nie ma czym połączyć napisu z liczbą bez sztuczek na filtrach.
        context["articles_title"] = f"Wiadomości ({len(context['articles'])})"
        context["businesses_title"] = f"Firmy i usługi ({len(context['businesses'])})"
        context["listings_title"] = f"Ogłoszenia ({len(context['listings'])})"
        context["events_title"] = f"Kalendarz ({len(context['events'])})"
        context["threads_title"] = f"Forum ({len(context['threads'])})"
        context["albums_title"] = f"Galeria ({len(context['albums'])})"
        context["ads_filter_visible"] = visible("ads")
        context["has_active_ads_filter"] = bool(
            selected_categories or price_low > 0 or price_high < PRICE_MAX
        )
        context["type_options"] = self._type_options(
            query,
            counts,
            active_types,
            sort_by,
            selected_categories,
            price_low,
            price_high,
        )
        context["sort_choices"] = SORT_CHOICES + (
            SORT_PRICE_CHOICES if visible("ads") else ()
        )
        categories = list(ListingCategory.objects.filter(is_active=True))
        context["listing_categories"] = categories
        context["selected_category_labels"] = [
            category.name for category in categories if category.slug in selected_categories
        ]
        context["hidden_filter_pairs"] = self._hidden_filter_pairs(query, selected_types)
        return context

    def _type_options(
        self,
        query: str,
        counts: dict[str, int],
        active_types: set[str],
        sort_by: str,
        selected_categories: list[str],
        price_low: int,
        price_high: int,
    ) -> list[TypeOption]:
        """Buduje listę filtrów typu wraz z adresem po przełączeniu pozycji.

        Przełączanie liczy się na serwerze, bo bez tego każdy kafelek musiałby
        znać stan pozostałych w przeglądarce — a stan i tak ma zostać w adresie.
        Filtry ogłoszeń jadą dalej, tak jak w szablonie React, gdzie zmiana typu
        treści nie czyściła kategorii ani widełek cenowych.
        """
        options: list[TypeOption] = []
        for key, label, icon in TYPE_OPTIONS:
            is_active = key in active_types
            if key == TYPE_ALL:
                next_types: list[str] = []
            elif is_active:
                next_types = sorted(active_types - {TYPE_ALL, key})
            else:
                next_types = sorted((active_types - {TYPE_ALL}) | {key})
            parts: list[str] = []
            if query:
                parts.append(f"q={quote(query)}")
            parts.extend(f"typ={value}" for value in next_types)
            if sort_by != "relevant":
                parts.append(f"sortowanie={quote(sort_by)}")
            parts.extend(f"kategoria={quote(value)}" for value in selected_categories)
            if price_low > 0:
                parts.append(f"cena_od={price_low}")
            if price_high < PRICE_MAX:
                parts.append(f"cena_do={price_high}")
            options.append(
                TypeOption(
                    key=key,
                    label=label,
                    icon=icon,
                    count=counts[key],
                    is_active=is_active,
                    querystring="?" + "&".join(parts) if parts else "?",
                )
            )
        return options

    @staticmethod
    def _hidden_filter_pairs(query: str, selected_types: list[str]) -> list[tuple[str, str]]:
        """Pola ukryte, które formularz filtrów ogłoszeń musi przenieść dalej."""
        pairs: list[tuple[str, str]] = []
        if query:
            pairs.append(("q", query))
        pairs.extend(("typ", value) for value in selected_types)
        return pairs


class SearchSuggestionsView(FeatureRequiredMixin, TemplateView):
    """Podpowiedzi pod polem szukania w nagłówku — fragment wstawiany przez HTMX.

    Zwraca gotowy kawałek strony, a nie dane do złożenia w przeglądarce: jedno
    źródło wyglądu, żadnego składania HTML-a w JavaScripcie.
    """

    required_feature = Feature.SEARCH
    template_name = "search/_suggestions.html"

    def get_context_data(self, **kwargs: object) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        query = self.request.GET.get("q", "").strip()
        context["query"] = query
        if len(query) < MIN_SUGGESTION_LENGTH:
            context["is_open"] = False
            return context

        # Limity 1:1 z szablonu React: po dwa wyniki na sekcję, forum i galeria po jednym.
        sections = services.collect(
            query, self.request.features, limit=2, thread_limit=1, album_limit=1
        )
        context["is_open"] = True
        context["sections"] = sections
        context["has_results"] = sections.total > 0
        return context
