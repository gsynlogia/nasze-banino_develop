// PLIK GENEROWANY — nie edytować ręcznie.
// Źródło: apps/core/api_contracts.py
// Odtworzenie: python manage.py export_api_types

/** Odczyt pogody dla widżetu w nagłówku. */
export interface WeatherPayload {
  readonly available: boolean;
  readonly temperature: number | null;
  readonly windSpeed: number | null;
  readonly icon: string;
  readonly label: string;
  readonly condition: string;
}

/** Jedno miejsce podpowiedziane przez wyszukiwarkę adresów. */
export interface MapPlacePayload {
  readonly label: string;
  readonly latitude: string;
  readonly longitude: string;
}

/** Odpowiedź wyszukiwarki adresów dla pola z podpowiedziami. */
export interface MapSearchPayload {
  readonly results: readonly MapPlacePayload[];
}

/** Ustawienia dostępności po zmianie — rozstrzygnięte przez serwer. */
export interface AccessibilityPayload {
  readonly skala: string;
  readonly kontrast: string;
  readonly motyw: string;
}

/** Jedno wydarzenie dla widoku kalendarza w przeglądarce. */
export interface CalendarEventPayload {
  readonly id: number;
  readonly title: string;
  readonly start: string;
  readonly end: string;
  readonly url: string;
  readonly category: string;
  readonly location: string;
  readonly priceLabel: string;
  readonly isFree: boolean;
  readonly endEstimated: boolean;
}

/** Wydarzenia z zakresu dat — odpowiedź dla widoku kalendarza. */
export interface CalendarPayload {
  readonly events: readonly CalendarEventPayload[];
}

/** Wynik przełączenia polubienia odpowiedzi na forum. */
export interface ReplyLikePayload {
  readonly replyId: number;
  readonly liked: boolean;
  readonly likeCount: number;
}

/** Pakiet ogłoszeń w formularzu dodawania — limity i podsumowanie. */
export interface ListingPackagePayload {
  readonly id: number;
  readonly name: string;
  readonly priceLabel: string;
  readonly isPremium: boolean;
  readonly badgeLabel: string;
  readonly maxCategories: number;
  readonly maxPhotos: number;
  readonly maxDescriptionChars: number;
  readonly durationDays: number;
  readonly highlightDays: number;
  readonly features: readonly string[];
}

/** Kategoria ogłoszeń w formularzu dodawania. */
export interface ListingCategoryPayload {
  readonly id: number;
  readonly name: string;
  readonly availableInFreePackage: boolean;
}

/** Stan początkowy kreatora ogłoszenia — także po odrzuceniu formularza. */
export interface ListingWizardInitialPayload {
  readonly packageId: number;
  readonly location: string;
  readonly title: string;
  readonly description: string;
  readonly categoryIds: readonly number[];
}
