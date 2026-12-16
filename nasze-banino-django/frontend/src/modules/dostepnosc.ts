/**
 * Panel dostępności czytania: rozmiar tekstu, kontrast, motyw.
 *
 * Formularz w szablonie działa sam — zwykły POST i przekierowanie. Ten komponent
 * przechwytuje wysłanie tylko po to, żeby strona się nie przeładowywała: wysyła to
 * samo zapytanie w tle, a wynik wpisuje w atrybuty `<html>`.
 *
 * Nowej skali **nie liczymy** tutaj. Serwer zna listę kroków i zwraca wartość
 * rozstrzygniętą — inaczej ta sama lista musiałaby żyć w dwóch miejscach.
 */

import type { AccessibilityPayload } from "../types/api";
import { hasExactKeys, isRecord, postForm } from "./http";

/** Klucze kontraktu `AccessibilityPayload` — muszą zgadzać się z `api_contracts.py`. */
export const ACCESSIBILITY_KEYS = ["skala", "kontrast", "motyw"] as const;

/** Klasa zaznaczonej opcji. Ta sama nazwa jest w szablonie i w arkuszu. */
const KLASA_WYBRANA = "dostepnosc-pasek-wybrana";

/** Strażnik typu: odpowiedź serwera ma dokładnie kształt kontraktu. */
export function isAccessibilityPayload(value: unknown): value is AccessibilityPayload {
  if (!isRecord(value) || !hasExactKeys(value, ACCESSIBILITY_KEYS)) {
    return false;
  }
  const { skala, kontrast, motyw } = value;
  return (
    typeof skala === "string" && typeof kontrast === "string" && typeof motyw === "string"
  );
}

/** Przenosi zaznaczenie na przycisk o podanej wartości. */
function zaznacz(formularz: HTMLElement, atrybut: string, wartosc: string): void {
  for (const przycisk of formularz.querySelectorAll<HTMLElement>(`[${atrybut}]`)) {
    przycisk.classList.toggle(KLASA_WYBRANA, przycisk.getAttribute(atrybut) === wartosc);
  }
}

/**
 * Wpisuje ustawienia do dokumentu: atrybuty `<html>` i stan przycisków w panelu.
 *
 * Atrybuty są tym samym, co wysyła serwer w pierwszym żądaniu, więc wygląd po
 * kliknięciu i wygląd po odświeżeniu strony są nie do rozróżnienia.
 */
export function zastosujDostepnosc(
  ustawienia: AccessibilityPayload,
  formularz: HTMLElement,
  korzen: HTMLElement = document.documentElement,
): void {
  korzen.dataset["skala"] = ustawienia.skala;
  korzen.dataset["kontrast"] = ustawienia.kontrast;
  korzen.dataset["motyw"] = ustawienia.motyw;

  const podpisSkali = formularz.querySelector<HTMLElement>("[data-dostepnosc-skala]");
  if (podpisSkali !== null) {
    podpisSkali.textContent = `${ustawienia.skala}%`;
  }
  zaznacz(formularz, "data-dostepnosc-kontrast", ustawienia.kontrast);
  zaznacz(formularz, "data-dostepnosc-motyw", ustawienia.motyw);
}

/** Stan komponentu Alpine `panelDostepnosci`. */
export interface PanelDostepnosci {
  zapisz(event: Event): Promise<void>;
}

/** Tworzy komponent Alpine dla panelu dostępności. */
export function createAccessibilityPanel(): PanelDostepnosci {
  return {
    async zapisz(event: Event): Promise<void> {
      const formularz = event.target;
      if (!(formularz instanceof HTMLFormElement)) {
        return;
      }
      // Przycisk, którym wysłano formularz, nosi zmianę (`name="motyw" value="ciemny"`).
      // Bez niego serwer nie wie, o co chodziło — dlatego bez `submitter` zostawiamy
      // formularz w spokoju i pozwalamy mu pójść zwykłą drogą.
      const submitter = event instanceof SubmitEvent ? event.submitter : null;
      if (submitter === null) {
        formularz.submit();
        return;
      }
      try {
        const odpowiedz = await postForm(formularz.action, new FormData(formularz, submitter));
        if (isAccessibilityPayload(odpowiedz)) {
          zastosujDostepnosc(odpowiedz, formularz);
        }
      } catch {
        // Zapytanie w tle padło — wysyłamy formularz zwykłą drogą, żeby ustawienie
        // mimo wszystko zostało zapisane. Dostępność nie może zależeć od tego,
        // czy jedno zapytanie w tle się udało.
        formularz.submit();
      }
    },
  };
}
