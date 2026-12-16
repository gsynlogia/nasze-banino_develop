/**
 * Szuflada menu na telefonie — wysuwa się z prawej krawędzi.
 *
 * Rozkaz Szymona z 2026-08-03: „na wersji mobilnej menu ma się rozwijać z prawej
 * strony do lewej, jak kliknę w burger menu, w sposób animowany", i ma to nie być
 * „taka standardowa wersja, która jest obecna teraz na każdej stronie internetowej".
 * Wcześniej menu opadało w dół pod nagłówkiem — czyli dokładnie to, co robi każdy
 * gotowy szablon.
 *
 * Sam ruch robi arkusz (`portal.css`, klasy `menu-*`). Tutaj mieszka to, czego
 * przejściem się nie da: blokada przewijania strony pod szufladą, pułapka ogniska
 * klawiatury, powrót ogniska na przycisk po zamknięciu i zamykanie gestem
 * przesunięcia w prawo. To są rzeczy, których „standardowa wersja" zwykle nie ma —
 * i to one decydują, czy da się z tego korzystać jedną ręką i z klawiatury.
 */

/** Po tylu pikselach przesunięcia palcem w prawo szuflada się zamyka. */
export const PROG_PRZESUNIECIA = 60;

/** Elementy, na które da się ustawić ognisko klawiatury wewnątrz szuflady. */
const OGNISKOWALNE = [
  "a[href]",
  "button:not(:disabled)",
  "input:not(:disabled)",
  "select:not(:disabled)",
  "textarea:not(:disabled)",
].join(", ");

/**
 * Zwraca elementy szuflady, po których krąży ognisko klawiatury.
 *
 * Bez odsiewania niewidocznych: zawartość szuflady składa serwer, więc albo pozycja
 * w niej jest, albo jej nie ma. Zamkniętej szuflady to nie dotyczy — ma `inert`
 * i `visibility: hidden`, czyli przeglądarka sama wyjmuje ją z kolejki tabulatora.
 */
export function ogniskowalne(panel: HTMLElement): HTMLElement[] {
  return [...panel.querySelectorAll<HTMLElement>(OGNISKOWALNE)];
}

/**
 * Przesuwa ognisko w kółko wewnątrz szuflady.
 *
 * Bez tego klawisz tabulacji wychodzi z otwartej szuflady na stronę pod nią —
 * czytnik ekranu czyta wtedy treść, której nie widać.
 */
export function pilnujOgniska(panel: HTMLElement, zdarzenie: KeyboardEvent): void {
  if (zdarzenie.key !== "Tab") {
    return;
  }
  const pola = ogniskowalne(panel);
  if (pola.length === 0) {
    return;
  }
  const pierwsze = pola[0];
  const ostatnie = pola[pola.length - 1];
  if (pierwsze === undefined || ostatnie === undefined) {
    return;
  }
  const aktywny = document.activeElement;
  if (zdarzenie.shiftKey && (aktywny === pierwsze || !panel.contains(aktywny))) {
    zdarzenie.preventDefault();
    ostatnie.focus();
    return;
  }
  if (!zdarzenie.shiftKey && aktywny === ostatnie) {
    zdarzenie.preventDefault();
    pierwsze.focus();
  }
}

/**
 * Wykonuje działanie po najbliższym przerysowaniu strony.
 *
 * Potrzebne wszędzie tam, gdzie coś ma się stać dopiero wtedy, gdy przeglądarka
 * zastosuje świeżo dołożoną klasę. Bez okna (środowisko testowe bez rysowania)
 * działanie idzie od razu — inaczej nigdy by się nie wykonało.
 */
export function poRysowaniu(dokument: Document, dzialanie: () => void): void {
  const okno = dokument.defaultView;
  if (okno === null || typeof okno.requestAnimationFrame !== "function") {
    dzialanie();
    return;
  }
  okno.requestAnimationFrame(() => {
    dzialanie();
  });
}

/** Stan komponentu Alpine `menuMobilne`. */
export interface MenuMobilne {
  otwarte: boolean;
  przesuniecie: number;
  otworz(): void;
  zamknij(): void;
  przelacz(): void;
  naKlawisz(zdarzenie: KeyboardEvent): void;
  dotkniecieStart(zdarzenie: TouchEvent): void;
  dotkniecieRuch(zdarzenie: TouchEvent): void;
  dotkniecieKoniec(): void;
}

/**
 * Tworzy komponent Alpine dla szuflady.
 *
 * `dokument` i `cialo` są parametrami, żeby test mógł podstawić własne — a nie
 * dlatego, że portal kiedykolwiek podaje inne.
 */
export function createMenuMobilne(
  dokument: Document = document,
  cialo: HTMLElement = document.body,
): MenuMobilne {
  let startX = 0;
  let wracaDo: HTMLElement | null = null;

  const panel = (): HTMLElement | null => dokument.querySelector<HTMLElement>("[data-menu-panel]");

  return {
    otwarte: false,
    /** Ile palec przeciągnął szufladę w prawo — arkusz czyta to jako `--menu-przesuniecie`. */
    przesuniecie: 0,

    otworz(): void {
      // Zapamiętujemy, skąd przyszło ognisko, żeby po zamknięciu wróciło na przycisk.
      wracaDo = dokument.activeElement instanceof HTMLElement ? dokument.activeElement : null;
      this.otwarte = true;
      this.przesuniecie = 0;
      // Strona pod szufladą nie ma się przewijać razem z nią.
      cialo.classList.add("menu-otwarte");
      // 🔴 Ognisko ustawiamy **po** przerysowaniu, nie od razu. Zamknięta szuflada ma
      // `visibility: hidden`, a `focus()` na czymś niewidocznym nie robi nic — klasę
      // otwarcia dokłada dopiero Alpine, po tym jak ta metoda się skończy. Wersja
      // natychmiastowa przechodziła lokalnie i padała na serwerze (2026-08-03),
      // czyli była wyścigiem, nie działającym kodem.
      // `preventScroll` też jest istotne: bez niego przeglądarka dojeżdża do elementu,
      // który dopiero wjeżdża, i strona pod szufladą skacze w trakcie animacji.
      poRysowaniu(dokument, () => {
        const kadr = panel();
        if (kadr !== null) {
          ogniskowalne(kadr)[0]?.focus({ preventScroll: true });
        }
      });
    },

    zamknij(): void {
      if (!this.otwarte) {
        return;
      }
      this.otwarte = false;
      this.przesuniecie = 0;
      cialo.classList.remove("menu-otwarte");
      wracaDo?.focus();
      wracaDo = null;
    },

    przelacz(): void {
      if (this.otwarte) {
        this.zamknij();
      } else {
        this.otworz();
      }
    },

    naKlawisz(zdarzenie: KeyboardEvent): void {
      if (!this.otwarte) {
        return;
      }
      if (zdarzenie.key === "Escape") {
        this.zamknij();
        return;
      }
      const kadr = panel();
      if (kadr !== null) {
        pilnujOgniska(kadr, zdarzenie);
      }
    },

    dotkniecieStart(zdarzenie: TouchEvent): void {
      startX = zdarzenie.touches[0]?.clientX ?? 0;
      this.przesuniecie = 0;
    },

    /** W trakcie przesuwania szuflada idzie za palcem — ale tylko w prawo. */
    dotkniecieRuch(zdarzenie: TouchEvent): void {
      const teraz = zdarzenie.touches[0]?.clientX ?? startX;
      this.przesuniecie = Math.max(0, teraz - startX);
    },

    dotkniecieKoniec(): void {
      if (this.przesuniecie >= PROG_PRZESUNIECIA) {
        this.zamknij();
        return;
      }
      // Za krótki gest — szuflada wraca na miejsce, zamiast zostać przekrzywiona.
      this.przesuniecie = 0;
    },
  };
}
