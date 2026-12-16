/**
 * Kreator dodawania ogłoszenia — odpowiednik komponentu `AddListingPage`.
 *
 * Pokazuje limity wybranego pakietu, blokuje kategorie zastrzeżone dla pakietów
 * płatnych i liczy kwotę do zapłaty. Limity są **egzekwowane po stronie
 * serwera** — tutaj chodzi tylko o to, żeby klient nie dowiedział się
 * o przekroczeniu dopiero po wysłaniu formularza.
 */

import type {
  ListingCategoryPayload,
  ListingPackagePayload,
  ListingWizardInitialPayload,
} from "../types/api";
import { hasExactKeys, isFiniteInteger, isRecord } from "./http";

export const PACKAGE_KEYS = [
  "id",
  "name",
  "priceLabel",
  "isPremium",
  "badgeLabel",
  "maxCategories",
  "maxPhotos",
  "maxDescriptionChars",
  "durationDays",
  "highlightDays",
  "features",
] as const;

export const CATEGORY_KEYS = ["id", "name", "availableInFreePackage"] as const;

export const INITIAL_KEYS = [
  "packageId",
  "location",
  "title",
  "description",
  "categoryIds",
] as const;

/** Strażnik typu pakietu — sprawdza, że dane mają dokładnie kształt kontraktu. */
export function isListingPackagePayload(value: unknown): value is ListingPackagePayload {
  if (!isRecord(value) || !hasExactKeys(value, PACKAGE_KEYS)) {
    return false;
  }
  return (
    isFiniteInteger(value.id) &&
    typeof value.name === "string" &&
    typeof value.priceLabel === "string" &&
    typeof value.isPremium === "boolean" &&
    typeof value.badgeLabel === "string" &&
    isFiniteInteger(value.maxCategories) &&
    isFiniteInteger(value.maxPhotos) &&
    isFiniteInteger(value.maxDescriptionChars) &&
    isFiniteInteger(value.durationDays) &&
    isFiniteInteger(value.highlightDays) &&
    Array.isArray(value.features) &&
    value.features.every((line) => typeof line === "string")
  );
}

/** Strażnik typu kategorii. */
export function isListingCategoryPayload(value: unknown): value is ListingCategoryPayload {
  if (!isRecord(value) || !hasExactKeys(value, CATEGORY_KEYS)) {
    return false;
  }
  return (
    isFiniteInteger(value.id) &&
    typeof value.name === "string" &&
    typeof value.availableInFreePackage === "boolean"
  );
}

/** Strażnik typu stanu początkowego kreatora. */
export function isListingWizardInitialPayload(
  value: unknown,
): value is ListingWizardInitialPayload {
  if (!isRecord(value) || !hasExactKeys(value, INITIAL_KEYS)) {
    return false;
  }
  return (
    isFiniteInteger(value.packageId) &&
    typeof value.location === "string" &&
    typeof value.title === "string" &&
    typeof value.description === "string" &&
    Array.isArray(value.categoryIds) &&
    value.categoryIds.every(isFiniteInteger)
  );
}

/** Czyta jeden wpis z elementu `json_script` i zawęża go strażnikiem typu. */
export function readPayload<T>(
  elementId: string,
  guard: (value: unknown) => value is T,
  root: ParentNode = document,
): T | null {
  const node = root.querySelector(`#${elementId}`);
  if (node === null || node.textContent === null) {
    return null;
  }
  let parsed: unknown;
  try {
    parsed = JSON.parse(node.textContent);
  } catch {
    return null;
  }
  return guard(parsed) ? parsed : null;
}

/** Czyta listę wpisów z elementu `json_script` i zawęża ją strażnikiem typu. */
export function readPayloadList<T>(
  elementId: string,
  guard: (value: unknown) => value is T,
  root: ParentNode = document,
): readonly T[] {
  const node = root.querySelector(`#${elementId}`);
  if (node === null || node.textContent === null) {
    return [];
  }
  let parsed: unknown;
  try {
    parsed = JSON.parse(node.textContent);
  } catch {
    return [];
  }
  if (!Array.isArray(parsed)) {
    return [];
  }
  return parsed.filter(guard);
}

/** Wybrane zdjęcie wraz z adresem podglądu. */
interface PhotoPreview {
  readonly name: string;
  readonly url: string;
}

/** Stan kreatora widziany przez szablon. */
interface ListingWizardState {
  packages: readonly ListingPackagePayload[];
  categories: readonly ListingCategoryPayload[];
  selectedPackageId: number;
  selectedCategoryIds: number[];
  title: string;
  description: string;
  photos: PhotoPreview[];
  location: string;
  selectedPackage(): ListingPackagePayload | null;
  isLocked(category: ListingCategoryPayload): boolean;
  isChosen(category: ListingCategoryPayload): boolean;
  choosePackage(id: number): void;
  toggleCategory(category: ListingCategoryPayload): void;
  readPhotos(input: HTMLInputElement): void;
  removePhoto(input: HTMLInputElement, position: number): void;
  freeSlots(): number;
  maxPhotos(): number;
  maxCharacters(): number;
  maxCategories(): number;
  durationLabel(): string;
  packageLabel(): string;
  amountLabel(): string;
  isPaid(): boolean;
  titleSummary(): string;
  categorySummary(): string;
  canSubmit(): boolean;
  submitLabel(): string;
}

/** Skraca tytuł do podsumowania — 22 znaki, tak jak w szablonie. */
export function shortenTitle(title: string): string {
  if (title.length === 0) {
    return "—";
  }
  return title.length > 22 ? `${title.slice(0, 22)}…` : title;
}

/**
 * Przelicza listę plików na podglądy.
 *
 * Adresy `blob:` żyją tylko na tej stronie i nie wychodzą na serwer — wysyłane
 * są same pliki z pola formularza.
 */
function buildPreviews(files: readonly File[]): PhotoPreview[] {
  return files.map((file) => ({ name: file.name, url: URL.createObjectURL(file) }));
}

/** Buduje stan kreatora. */
export function createListingWizard(
  packages: readonly ListingPackagePayload[],
  categories: readonly ListingCategoryPayload[],
  initial: ListingWizardInitialPayload,
): ListingWizardState {
  return {
    packages,
    categories,
    selectedPackageId: initial.packageId,
    selectedCategoryIds: [...initial.categoryIds],
    title: initial.title,
    description: initial.description,
    photos: [],
    location: initial.location,
    selectedPackage(): ListingPackagePayload | null {
      return this.packages.find((item) => item.id === this.selectedPackageId) ?? null;
    },
    isLocked(category: ListingCategoryPayload): boolean {
      const active = this.selectedPackage();
      if (active === null || active.isPremium) {
        return false;
      }
      return !category.availableInFreePackage;
    },
    isChosen(category: ListingCategoryPayload): boolean {
      return this.selectedCategoryIds.includes(category.id);
    },
    choosePackage(id: number): void {
      this.selectedPackageId = id;
      const active = this.selectedPackage();
      if (active === null) {
        return;
      }
      // Zmiana pakietu na tańszy odcina kategorie i nadmiar wyborów, których
      // nowy pakiet nie obejmuje — inaczej podsumowanie kłamałoby, a serwer
      // odrzuciłby wysyłkę bez wyjaśnienia.
      this.selectedCategoryIds = this.selectedCategoryIds
        .filter((categoryId) => {
          const category = this.categories.find((item) => item.id === categoryId);
          return category !== undefined && !this.isLocked(category);
        })
        .slice(0, active.maxCategories);
    },
    toggleCategory(category: ListingCategoryPayload): void {
      if (this.isLocked(category)) {
        // Kategoria zastrzeżona przełącza na pierwszy pakiet płatny — tak jak
        // kliknięcie kafelka „Premium” w szablonie.
        const paid = this.packages.find((item) => item.isPremium);
        if (paid === undefined) {
          return;
        }
        this.choosePackage(paid.id);
        this.selectedCategoryIds = [...this.selectedCategoryIds, category.id];
        return;
      }
      if (this.isChosen(category)) {
        this.selectedCategoryIds = this.selectedCategoryIds.filter((id) => id !== category.id);
        return;
      }
      this.selectedCategoryIds = [...this.selectedCategoryIds, category.id];
    },
    readPhotos(input: HTMLInputElement): void {
      const files = Array.from(input.files ?? []);
      this.photos = buildPreviews(files);
    },
    removePhoto(input: HTMLInputElement, position: number): void {
      const files = Array.from(input.files ?? []);
      const kept = files.filter((_, index) => index !== position);
      // Pola plików nie da się zmodyfikować wprost — trzeba podstawić nową listę
      // przez `DataTransfer`. W środowisku bez tego API zostaje sama lista podglądów.
      if (typeof DataTransfer === "function") {
        const transfer = new DataTransfer();
        kept.forEach((file) => transfer.items.add(file));
        input.files = transfer.files;
      }
      this.photos = this.photos.filter((_, index) => index !== position);
    },
    freeSlots(): number {
      return Math.max(0, this.maxPhotos() - this.photos.length);
    },
    maxPhotos(): number {
      return this.selectedPackage()?.maxPhotos ?? 0;
    },
    maxCharacters(): number {
      return this.selectedPackage()?.maxDescriptionChars ?? 0;
    },
    maxCategories(): number {
      return this.selectedPackage()?.maxCategories ?? 0;
    },
    durationLabel(): string {
      const active = this.selectedPackage();
      return active === null ? "—" : `${active.durationDays} dni`;
    },
    packageLabel(): string {
      const active = this.selectedPackage();
      if (active === null) {
        return "—";
      }
      return active.isPremium ? `${active.name} — ${active.priceLabel}` : active.name;
    },
    amountLabel(): string {
      return this.selectedPackage()?.priceLabel ?? "—";
    },
    isPaid(): boolean {
      return this.selectedPackage()?.isPremium ?? false;
    },
    titleSummary(): string {
      return shortenTitle(this.title);
    },
    categorySummary(): string {
      const chosen = this.categories.filter((item) => this.isChosen(item));
      if (chosen.length === 0) {
        return "—";
      }
      return chosen.map((item) => item.name).join(", ");
    },
    canSubmit(): boolean {
      return this.title.trim().length > 0 && this.selectedCategoryIds.length > 0;
    },
    submitLabel(): string {
      const active = this.selectedPackage();
      if (active !== null && active.isPremium) {
        return `Opublikuj i zapłać ${active.priceLabel} →`;
      }
      return "Opublikuj bezpłatnie";
    },
  };
}

/** Stan awaryjny, gdy szablon nie dołożył danych — kreator nie może wywalić strony. */
const EMPTY_INITIAL: ListingWizardInitialPayload = {
  packageId: 0,
  location: "",
  title: "",
  description: "",
  categoryIds: [],
};

/** Czyta dane wstrzyknięte przez szablon i buduje stan kreatora. */
export function listingWizardFromPage(root: ParentNode = document): ListingWizardState {
  const packages = readPayloadList("dane-pakietow", isListingPackagePayload, root);
  const categories = readPayloadList("dane-kategorii", isListingCategoryPayload, root);
  const initial =
    readPayload("dane-wstepne", isListingWizardInitialPayload, root) ?? EMPTY_INITIAL;
  const first = packages[0];
  const known = packages.some((item) => item.id === initial.packageId);
  const packageId = known ? initial.packageId : (first?.id ?? 0);
  return createListingWizard(packages, categories, { ...initial, packageId });
}
