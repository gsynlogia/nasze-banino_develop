/**
 * Zapamiętywanie rozwiniętych sekcji bocznego menu panelu.
 *
 * Rozkaz Szymona z 2026-08-05: „jak je rozwinę, to chciałbym, aby było pamiętane, co jest
 * rozwinięte per użytkownik".
 *
 * Podział pracy: **stan renderuje serwer** (nadpisany szablon `unfold/helpers/app_list.html`
 * czyta preferencje konta), a ten moduł tylko zgłasza zmianę. Dzięki temu menu nie mruga —
 * nie ma chwili, w której sekcja jest zwinięta, zanim przeglądarka dowie się, że miała być
 * rozwinięta.
 *
 * Kontrakt danych jest jawny po obu stronach: te same pola opisuje `_read_payload`
 * w `apps/accounts/panel_menu.py`. Odpowiedź niezgodną z kształtem odrzucamy — lepiej nic
 * nie zrobić niż działać na domysłach.
 */

import { csrfToken } from "./modules/http";

/** Żądanie zapisu jednej sekcji. */
export interface MenuSectionRequest {
  /** Tytuł sekcji, dokładnie taki jak w menu. */
  sekcja: string;
  /** Czy sekcja ma zostać zapamiętana jako rozwinięta. */
  rozwinieta: boolean;
}

/** Odpowiedź serwera: pełny nowy stan, nie różnica. */
export interface MenuSectionResponse {
  sekcje: string[];
}

/** Adres punktu zapisu. Jeden, więc trzymamy go tutaj, a nie w każdym wywołaniu. */
export const MENU_ENDPOINT = "/panel/menu-sekcje/";

/** Nazwa atrybutu z tytułem sekcji, dokładana w nadpisanym szablonie menu. */
const SECTION_ATTRIBUTE = "data-menu-sekcja";

/** Nazwa atrybutu ze stanem sekcji, wiązana przez Alpine. */
const OPEN_ATTRIBUTE = "data-menu-otwarta";

/** Strażnik kontraktu odpowiedzi — bez niego `sekcje` mogłoby być czymkolwiek. */
export function isMenuSectionResponse(wartosc: unknown): wartosc is MenuSectionResponse {
  if (typeof wartosc !== "object" || wartosc === null) {
    return false;
  }
  const klucze = Object.keys(wartosc);
  if (klucze.length !== 1 || klucze[0] !== "sekcje") {
    return false;
  }
  const { sekcje } = wartosc as { sekcje: unknown };
  return Array.isArray(sekcje) && sekcje.every((wpis) => typeof wpis === "string");
}

/** Zgłasza serwerowi zmianę jednej sekcji. Zwraca nowy stan albo `null` przy awarii. */
export async function zapiszSekcje(
  zadanie: MenuSectionRequest,
  pobierz: typeof fetch = fetch,
  dokument: Document = document,
): Promise<string[] | null> {
  try {
    const odpowiedz = await pobierz(MENU_ENDPOINT, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken(dokument) },
      body: JSON.stringify(zadanie),
    });
    if (!odpowiedz.ok) {
      return null;
    }
    const dane: unknown = await odpowiedz.json();
    return isMenuSectionResponse(dane) ? dane.sekcje : null;
  } catch {
    // Awaria zapisu nie może zepsuć klikania w menu: sekcja i tak zwinie się na ekranie,
    // tylko nie zostanie zapamiętana do następnego wejścia.
    return null;
  }
}

/**
 * Podłącza zapis do nagłówków sekcji menu.
 *
 * Nasłuch stoi na całym dokumencie, a nie na każdym nagłówku osobno: Alpine przestawia
 * `data-menu-otwarta` po swojej stronie, a delegacja zdarzeń działa też wtedy, gdy menu
 * zostanie przerysowane.
 *
 * Stan czytamy **po** przerysowaniu przez Alpine, dlatego zapytanie wychodzi w następnej
 * klatce — w chwili kliknięcia atrybut ma jeszcze starą wartość.
 */
export function initPamiecMenu(dokument: Document = document, pobierz: typeof fetch = fetch): void {
  dokument.addEventListener("click", (zdarzenie) => {
    const cel = zdarzenie.target;
    if (!(cel instanceof Element)) {
      return;
    }
    const naglowek = cel.closest(`[${SECTION_ATTRIBUTE}]`);
    if (naglowek === null) {
      return;
    }
    const sekcja = naglowek.getAttribute(SECTION_ATTRIBUTE);
    if (sekcja === null || sekcja === "") {
      return;
    }
    requestAnimationFrame(() => {
      void zapiszSekcje(
        { sekcja, rozwinieta: naglowek.getAttribute(OPEN_ATTRIBUTE) === "true" },
        pobierz,
        dokument,
      );
    });
  });
}
