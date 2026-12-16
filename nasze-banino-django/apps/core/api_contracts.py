"""Kontrakty danych między backendem a przeglądarką — jedno źródło prawdy.

Każda odpowiedź JSON portalu jest opisana tutaj dataklasą. Widok buduje odpowiedź
wyłącznie z tych dataklas, a komenda `export_api_types` generuje z nich interfejsy
TypeScript. Dzięki temu front nie może dostać pola, którego nie zna, ani stracić
pola, którego oczekuje — rozjazd kończy się błędem sprawdzania typów, nie cichą
awarią w przeglądarce.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, fields
from typing import Any, ClassVar


@dataclass(frozen=True, slots=True)
class ApiPayload:
    """Wspólna baza kontraktów. Nazwa interfejsu jest jawna, nie zgadywana."""

    typescript_name: ClassVar[str] = ""

    def to_dict(self) -> dict[str, Any]:
        """Zwraca dokładnie te pola, które opisuje kontrakt."""
        return asdict(self)

    @classmethod
    def field_names(cls) -> tuple[str, ...]:
        return tuple(item.name for item in fields(cls))


@dataclass(frozen=True, slots=True)
class WeatherPayload(ApiPayload):
    """Odczyt pogody dla widżetu w nagłówku."""

    typescript_name: ClassVar[str] = "WeatherPayload"

    available: bool
    temperature: int | None
    windSpeed: int | None
    icon: str
    label: str
    condition: str


@dataclass(frozen=True, slots=True)
class AccessibilityPayload(ApiPayload):
    """Ustawienia dostępności po zmianie — rozstrzygnięte przez serwer.

    Przeglądarka nie liczy nowej skali sama: klika „większa", a serwer odpowiada
    wartością z listy. Lista kroków istnieje wtedy w jednym miejscu.
    """

    typescript_name: ClassVar[str] = "AccessibilityPayload"

    skala: str
    kontrast: str
    motyw: str


@dataclass(frozen=True, slots=True)
class CalendarEventPayload(ApiPayload):
    """Jedno wydarzenie dla widoku kalendarza w przeglądarce."""

    typescript_name: ClassVar[str] = "CalendarEventPayload"

    id: int
    title: str
    start: str
    end: str
    url: str
    category: str
    location: str
    priceLabel: str
    isFree: bool
    endEstimated: bool


@dataclass(frozen=True, slots=True)
class CalendarPayload(ApiPayload):
    """Wydarzenia z zakresu dat — odpowiedź dla widoku kalendarza.

    Zakres i kategorię zawęża **serwer**. Przeglądarka pyta o konkretny miesiąc
    i dostaje tylko jego wydarzenia; nie ma tu wczytywania wszystkiego i
    przesiewania na miejscu.
    """

    typescript_name: ClassVar[str] = "CalendarPayload"

    events: list[CalendarEventPayload]


@dataclass(frozen=True, slots=True)
class MapPlacePayload(ApiPayload):
    """Jedno miejsce podpowiedziane przez wyszukiwarkę adresów."""

    typescript_name: ClassVar[str] = "MapPlacePayload"

    label: str
    latitude: str
    longitude: str


@dataclass(frozen=True, slots=True)
class MapSearchPayload(ApiPayload):
    """Odpowiedź wyszukiwarki adresów dla pola z podpowiedziami.

    Współrzędne idą jako tekst, a nie liczba zmiennoprzecinkowa: mają wrócić do
    serwera w takiej samej postaci, w jakiej przyszły, bez zaokrągleń po drodze.
    """

    typescript_name: ClassVar[str] = "MapSearchPayload"

    results: list[MapPlacePayload]


@dataclass(frozen=True, slots=True)
class ReplyLikePayload(ApiPayload):
    """Wynik przełączenia polubienia odpowiedzi na forum."""

    typescript_name: ClassVar[str] = "ReplyLikePayload"

    replyId: int
    liked: bool
    likeCount: int


@dataclass(frozen=True, slots=True)
class ListingPackagePayload(ApiPayload):
    """Pakiet ogłoszeń w formularzu dodawania — limity i podsumowanie."""

    typescript_name: ClassVar[str] = "ListingPackagePayload"

    id: int
    name: str
    priceLabel: str
    isPremium: bool
    badgeLabel: str
    maxCategories: int
    maxPhotos: int
    maxDescriptionChars: int
    durationDays: int
    highlightDays: int
    features: list[str]


@dataclass(frozen=True, slots=True)
class ListingCategoryPayload(ApiPayload):
    """Kategoria ogłoszeń w formularzu dodawania."""

    typescript_name: ClassVar[str] = "ListingCategoryPayload"

    id: int
    name: str
    availableInFreePackage: bool


@dataclass(frozen=True, slots=True)
class ListingWizardInitialPayload(ApiPayload):
    """Stan początkowy kreatora ogłoszenia — także po odrzuceniu formularza."""

    typescript_name: ClassVar[str] = "ListingWizardInitialPayload"

    packageId: int
    location: str
    title: str
    description: str
    categoryIds: list[int]


CONTRACTS: tuple[type[ApiPayload], ...] = (
    WeatherPayload,
    MapPlacePayload,
    MapSearchPayload,
    AccessibilityPayload,
    CalendarEventPayload,
    CalendarPayload,
    ReplyLikePayload,
    ListingPackagePayload,
    ListingCategoryPayload,
    ListingWizardInitialPayload,
)
