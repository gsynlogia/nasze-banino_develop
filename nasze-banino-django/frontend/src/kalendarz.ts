/**
 * Siatka kalendarza imprez — osobny pakiet, wczytywany tylko na tej podstronie.
 *
 * FullCalendar w wersji standardowej (licencja MIT): miesiąc, tydzień i spis.
 * Wersja z linią czasu jest płatna, więc linię czasu portal rysuje sam, na
 * serwerze — patrz `apps/events/services.py`.
 *
 * Wydarzenia przychodzą z `events:dane` zawężone **przez serwer** do widocznego
 * zakresu dat i wybranej kategorii. Przeglądarka nie trzyma całego kalendarza
 * i niczego nie przesiewa u siebie.
 */

import { Calendar } from "@fullcalendar/core";
import type { EventInput } from "@fullcalendar/core";
import plLocale from "@fullcalendar/core/locales/pl";
import dayGridPlugin from "@fullcalendar/daygrid";
import listPlugin from "@fullcalendar/list";
import timeGridPlugin from "@fullcalendar/timegrid";

import { getJson, hasExactKeys, isFiniteInteger, isRecord } from "./modules/http";
import type { CalendarEventPayload, CalendarPayload } from "./types/api";

/** Klucze kontraktu `CalendarEventPayload` — muszą zgadzać się z `api_contracts.py`. */
export const CALENDAR_EVENT_KEYS = [
  "id",
  "title",
  "start",
  "end",
  "url",
  "category",
  "location",
  "priceLabel",
  "isFree",
  "endEstimated",
] as const;

/** Klucze kontraktu `CalendarPayload`. */
export const CALENDAR_KEYS = ["events"] as const;

/** Kolory pasków: wstęp wolny na zielono, płatny w granacie portalu. */
const KOLOR_WOLNY = "#059669";
const KOLOR_PLATNY = "#0A1628";

/** Strażnik typu jednego wydarzenia. */
export function isCalendarEventPayload(value: unknown): value is CalendarEventPayload {
  if (!isRecord(value) || !hasExactKeys(value, CALENDAR_EVENT_KEYS)) {
    return false;
  }
  const { id, title, start, end, url, category, location, priceLabel, isFree, endEstimated } =
    value;
  return (
    isFiniteInteger(id) &&
    typeof title === "string" &&
    typeof start === "string" &&
    typeof end === "string" &&
    typeof url === "string" &&
    typeof category === "string" &&
    typeof location === "string" &&
    typeof priceLabel === "string" &&
    typeof isFree === "boolean" &&
    typeof endEstimated === "boolean"
  );
}

/** Strażnik typu całej odpowiedzi. */
export function isCalendarPayload(value: unknown): value is CalendarPayload {
  if (!isRecord(value) || !hasExactKeys(value, CALENDAR_KEYS)) {
    return false;
  }
  const { events } = value;
  return Array.isArray(events) && events.every(isCalendarEventPayload);
}

/** Przekłada wydarzenie portalu na wydarzenie FullCalendara. */
export function doWydarzeniaKalendarza(dane: CalendarEventPayload): EventInput {
  return {
    id: String(dane.id),
    title: dane.title,
    start: dane.start,
    end: dane.end,
    url: dane.url,
    backgroundColor: dane.isFree ? KOLOR_WOLNY : KOLOR_PLATNY,
    borderColor: dane.isFree ? KOLOR_WOLNY : KOLOR_PLATNY,
    extendedProps: {
      miejsce: dane.location,
      cena: dane.priceLabel,
      kategoria: dane.category,
      koniecSzacowany: dane.endEstimated,
    },
  };
}

/** Buduje adres zapytania o wydarzenia z widocznego zakresu dat. */
export function adresDanych(bazowy: string, od: Date, do_: Date, kategoria: string): string {
  const parametry = new URLSearchParams({
    od: dataISO(od),
    do: dataISO(do_),
  });
  if (kategoria !== "") {
    parametry.set("kategoria", kategoria);
  }
  return `${bazowy}?${parametry.toString()}`;
}

/** Data w formacie RRRR-MM-DD w czasie lokalnym.
 *
 * `toISOString` przelicza na czas uniwersalny, więc pierwszy dzień miesiąca
 * o północy cofnąłby się na ostatni dzień miesiąca poprzedniego i kalendarz
 * pytałby o zły zakres.
 */
function dataISO(moment: Date): string {
  const miesiac = String(moment.getMonth() + 1).padStart(2, "0");
  const dzien = String(moment.getDate()).padStart(2, "0");
  return `${moment.getFullYear()}-${miesiac}-${dzien}`;
}

/** Pierwszy dzień okresu podanego jako `RRRR-MM`, albo dziś.
 *
 * Rok jest w wartości filtra świadomie: „Grudzień 2026" i „Grudzień 2027" to dwa
 * różne okresy i muszą prowadzić do dwóch różnych miesięcy kalendarza.
 */
export function dataStartowa(okres: string): Date {
  const [rokTekst, miesiacTekst] = okres.split("-");
  const rok = Number.parseInt(rokTekst ?? "", 10);
  const miesiac = Number.parseInt(miesiacTekst ?? "", 10);
  if (!Number.isInteger(rok) || !Number.isInteger(miesiac) || miesiac < 1 || miesiac > 12) {
    return new Date();
  }
  return new Date(rok, miesiac - 1, 1);
}

/** Podpis wywołania zwrotnego FullCalendara, które podaje wydarzenia. */
type ZrodloWydarzen = (
  info: { start: Date; end: Date },
  sukces: (wydarzenia: EventInput[]) => void,
  blad: (powod: Error) => void,
) => void;

/**
 * Buduje źródło wydarzeń dla kalendarza: pyta serwer o widoczny zakres dat.
 *
 * Osobna funkcja, bo to jedyne miejsce w tym pliku, gdzie dane z sieci spotykają
 * się ze stroną — i jedyne, w którym rozjazd kontraktu musi skończyć się **błędem**,
 * a nie wpisaniem czegokolwiek do kalendarza.
 */
export function zrodloWydarzen(adres: string, kategoria: string): ZrodloWydarzen {
  return (info, sukces, blad) => {
    void getJson(adresDanych(adres, info.start, info.end, kategoria))
      .then((dane: unknown) => {
        if (!isCalendarPayload(dane)) {
          blad(new Error("Odpowiedź serwera nie ma kształtu kontraktu kalendarza."));
          return;
        }
        sukces(dane.events.map(doWydarzeniaKalendarza));
      })
      .catch((powod: unknown) => {
        blad(powod instanceof Error ? powod : new Error("Nie udało się wczytać wydarzeń."));
      });
  };
}

/** Uruchamia kalendarz w podanym miejscu strony. */
export function initKalendarz(root: ParentNode): void {
  const miejsce = root.querySelector<HTMLElement>("[data-kalendarz]");
  if (miejsce === null) {
    return;
  }
  const adres = miejsce.dataset["adres"] ?? "";
  const kategoria = miejsce.dataset["kategoria"] ?? "";
  if (adres === "") {
    return;
  }
  const zastepnik = miejsce.querySelector<HTMLElement>("[data-kalendarz-zastepnik]");

  const kalendarz = new Calendar(miejsce, {
    plugins: [dayGridPlugin, timeGridPlugin, listPlugin],
    locale: plLocale,
    initialView: "dayGridMonth",
    initialDate: dataStartowa(miejsce.dataset["miesiac"] ?? ""),
    // Pasek sterowania rysuje szablon portalu, nie FullCalendar — jego własny
    // używa kroju pisma wstawionego jako dane, którego polityka bezpieczeństwa
    // treści nie wpuszcza, więc strzałki byłyby pustymi kwadratami.
    headerToolbar: false,
    height: "auto",
    firstDay: 1,
    // Wydarzenia z zakresu, który właśnie widać. Zmiana miesiąca to nowe zapytanie.
    events: zrodloWydarzen(adres, kategoria),
    eventDidMount: (info) => {
      const miejsceWydarzenia = info.event.extendedProps["miejsce"];
      const cena = info.event.extendedProps["cena"];
      if (typeof miejsceWydarzenia === "string" && typeof cena === "string") {
        info.el.title = `${info.event.title} · ${miejsceWydarzenia} · ${cena}`;
      }
    },
  });

  if (zastepnik !== null) {
    zastepnik.remove();
  }
  podlaczPasek(kalendarz, miejsce);
  kalendarz.render();
}

/** Klasa wybranego przycisku widoku — ta sama nazwa w szablonie i w arkuszu. */
const KLASA_WYBRANY = "kalendarz-wybrany";

/** To, czego pasek sterowania potrzebuje od kalendarza — nic więcej.
 *
 * Węższy typ niż cała klasa `Calendar` po to, żeby dało się sprawdzić pasek bez
 * rysowania siatki: w teście wystarczy atrapa z tymi pięcioma metodami.
 */
export interface SterowanieKalendarzem {
  prev(): void;
  next(): void;
  today(): void;
  changeView(widok: string): void;
  setOption(
    nazwa: "datesSet",
    wartosc: (info: { view: { title: string; type: string } }) => void,
  ): void;
}

/**
 * Podłącza przyciski paska sterowania do kalendarza.
 *
 * Pasek jest w szablonie, żeby wyglądał jak resztą portalu i miał ikony Lucide.
 * Tytuł miesiąca wpisuje kalendarz — on jeden wie, jaki zakres właśnie pokazuje.
 */
export function podlaczPasek(kalendarz: SterowanieKalendarzem, miejsce: HTMLElement): void {
  const rama = miejsce.parentElement;
  if (rama === null) {
    return;
  }
  const nasluch = (selektor: string, akcja: () => void): void => {
    rama.querySelector<HTMLElement>(selektor)?.addEventListener("click", akcja);
  };
  nasluch("[data-kalendarz-poprzedni]", () => kalendarz.prev());
  nasluch("[data-kalendarz-nastepny]", () => kalendarz.next());
  nasluch("[data-kalendarz-dzis]", () => kalendarz.today());

  const przyciskiWidoku = [...rama.querySelectorAll<HTMLElement>("[data-kalendarz-widok]")];
  for (const przycisk of przyciskiWidoku) {
    przycisk.addEventListener("click", () => {
      const widok = przycisk.dataset["kalendarzWidok"];
      if (widok !== undefined) {
        kalendarz.changeView(widok);
      }
    });
  }

  const tytul = rama.querySelector<HTMLElement>("[data-kalendarz-tytul]");
  kalendarz.setOption("datesSet", (info) => {
    if (tytul !== null) {
      tytul.textContent = info.view.title;
    }
    for (const przycisk of przyciskiWidoku) {
      przycisk.classList.toggle(
        KLASA_WYBRANY,
        przycisk.dataset["kalendarzWidok"] === info.view.type,
      );
    }
  });
}

document.addEventListener("DOMContentLoaded", () => {
  initKalendarz(document);
});
