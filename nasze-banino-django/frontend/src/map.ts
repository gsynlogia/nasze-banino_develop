/**
 * Mapy portalu — osobny pakiet, wczytywany tylko tam, gdzie mapa naprawdę jest.
 *
 * 🔴 **Warstwa niezależna od dostawcy.** Ten plik nie wie, czyje są kafle ani kto
 * rozpoznaje adresy: bierze adresy z atrybutów `data-map-*`, które wypełnia serwer
 * z konfiguracji w panelu. Zmiana dostawcy map to zmiana ustawień, nie kodu.
 * Nazwy są ogólne („map"), żeby przy przyszłej zmianie dało się je znaleźć jednym
 * szukaniem — rozkaz Szymona z 2026-08-02.
 *
 * Silnikiem rysowania jest Leaflet (licencja BSD-2, wolno komercyjnie).
 *
 * Pineska jest **naszą** ikoną Lucide wstawioną jako `divIcon`, a nie obrazkiem
 * Leafletu: tamten wymaga dowożenia plików PNG spod ścieżki biblioteki, a portal
 * ma jeden zestaw ikon i to z niego korzystamy.
 */

import L from "leaflet";

import { getJson, hasExactKeys, isRecord } from "./modules/http";
import type { MapPlacePayload, MapSearchPayload } from "./types/api";

/** Klucze kontraktu — muszą zgadzać się z `api_contracts.py`. */
export const MAP_PLACE_KEYS = ["label", "latitude", "longitude"] as const;
export const MAP_SEARCH_KEYS = ["results"] as const;

/** Adres wyszukiwarki miejsc po stronie portalu. */
const ADRES_SZUKANIA = "/api/map/search/";

/** Ile czekamy po ostatnim znaku, zanim zapytamy o podpowiedzi. */
const ZWLOKA_PODPOWIEDZI_MS = 350;

/** Kształt pineski — ikona `map-pin` z zestawu portalu. */
const PINESKA = `<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 24 24"
  fill="#D0021B" stroke="#ffffff" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"
  aria-hidden="true"><path d="M20 10c0 4.993-5.539 10.193-7.399 11.799a1 1 0 0 1-1.202 0C9.539 20.193 4 14.993 4 10a8 8 0 0 1 16 0"/><circle cx="12" cy="10" r="3" fill="#ffffff"/></svg>`;

/** Strażnik typu jednego miejsca. */
export function isMapPlacePayload(value: unknown): value is MapPlacePayload {
  if (!isRecord(value) || !hasExactKeys(value, MAP_PLACE_KEYS)) {
    return false;
  }
  const { label, latitude, longitude } = value;
  return (
    typeof label === "string" && typeof latitude === "string" && typeof longitude === "string"
  );
}

/** Strażnik typu odpowiedzi wyszukiwarki. */
export function isMapSearchPayload(value: unknown): value is MapSearchPayload {
  if (!isRecord(value) || !hasExactKeys(value, MAP_SEARCH_KEYS)) {
    return false;
  }
  const { results } = value;
  return Array.isArray(results) && results.every(isMapPlacePayload);
}

/** Czyta liczbę z atrybutu. Wartość nieliczbowa daje `null`, a nie `NaN`. */
export function wspolrzedna(surowa: string | undefined): number | null {
  if (surowa === undefined || surowa.trim() === "") {
    return null;
  }
  const liczba = Number.parseFloat(surowa);
  return Number.isFinite(liczba) ? liczba : null;
}

/** Tworzy pineskę Leafletu z ikony portalu. */
function pineska(): L.DivIcon {
  return L.divIcon({
    html: PINESKA,
    className: "map-pineska",
    iconSize: [32, 32],
    iconAnchor: [16, 30],
    popupAnchor: [0, -28],
  });
}

/** Jeden punkt na mapie artykułu — tak, jak przychodzi z serwera. */
export interface PunktMapy {
  lat: number;
  lng: number;
  podpis: string;
  obraz: string;
}

/** Strażnik typu jednego punktu. Dane z atrybutu HTML są tak samo obce jak z sieci. */
export function isPunktMapy(wartosc: unknown): wartosc is PunktMapy {
  if (!isRecord(wartosc) || !hasExactKeys(wartosc, ["lat", "lng", "podpis", "obraz"])) {
    return false;
  }
  const { lat, lng, podpis, obraz } = wartosc;
  return (
    typeof lat === "number" &&
    Number.isFinite(lat) &&
    typeof lng === "number" &&
    Number.isFinite(lng) &&
    typeof podpis === "string" &&
    typeof obraz === "string"
  );
}

/**
 * Czyta punkty z atrybutu `data-map-punkty`.
 *
 * Pusta tablica znaczy „rysuj mapę po staremu, z jednego punktu w atrybutach".
 * Dane niezgodne z kształtem odrzucamy w całości: pół mapy z połową pinezek byłoby
 * gorsze od mapy, która się nie pojawia.
 */
export function odczytajPunkty(surowe: string | undefined): PunktMapy[] {
  if (surowe === undefined || surowe.trim() === "") {
    return [];
  }
  let odczytane: unknown;
  try {
    odczytane = JSON.parse(surowe);
  } catch {
    return [];
  }
  if (!Array.isArray(odczytane) || !odczytane.every(isPunktMapy)) {
    return [];
  }
  return odczytane;
}

/** Treść dymka: podpis, a pod nim zdjęcie, jeżeli pinezka je ma. */
function dymek(punkt: PunktMapy): string {
  const podpis = document.createElement("div");
  podpis.className = "map-dymek-podpis";
  // `textContent`, nie `innerHTML`: podpis pochodzi z bazy i mógłby nieść znaczniki.
  podpis.textContent = punkt.podpis;
  const kadr = document.createElement("div");
  kadr.append(podpis);
  if (punkt.obraz !== "") {
    const obraz = document.createElement("img");
    obraz.src = punkt.obraz;
    obraz.alt = punkt.podpis;
    obraz.className = "map-dymek-obraz";
    kadr.append(obraz);
  }
  return kadr.innerHTML;
}

/** Buduje mapę w podanym kadrze. Zwraca `null`, gdy kadr nie ma współrzędnych. */
export function zbudujMape(kadr: HTMLElement): L.Map | null {
  const kafle = kadr.dataset["mapTiles"] ?? "";
  if (kafle === "") {
    return null;
  }
  const przyblizenie = wspolrzedna(kadr.dataset["mapZoom"]) ?? 15;
  const punkty = odczytajPunkty(kadr.dataset["mapPunkty"]);

  // Wiele pinezek — mapa artykułu. Kadr dopasowujemy do wszystkich punktów, żeby
  // żaden nie został za krawędzią.
  if (punkty.length > 0) {
    const mapa = L.map(kadr, { scrollWheelZoom: false });
    L.tileLayer(kafle, {
      attribution: kadr.dataset["mapAttribution"] ?? "",
      maxZoom: wspolrzedna(kadr.dataset["mapMaxZoom"]) ?? 19,
    }).addTo(mapa);
    const wspolrzedne: [number, number][] = [];
    for (const punkt of punkty) {
      const znacznik = L.marker([punkt.lat, punkt.lng], { icon: pineska() }).addTo(mapa);
      znacznik.bindPopup(dymek(punkt));
      wspolrzedne.push([punkt.lat, punkt.lng]);
    }
    if (wspolrzedne.length === 1) {
      mapa.setView(wspolrzedne[0] as [number, number], przyblizenie);
    } else {
      mapa.fitBounds(L.latLngBounds(wspolrzedne), { padding: [32, 32] });
    }
    return mapa;
  }

  const szerokosc = wspolrzedna(kadr.dataset["mapLatitude"]);
  const dlugosc = wspolrzedna(kadr.dataset["mapLongitude"]);
  if (szerokosc === null || dlugosc === null) {
    return null;
  }
  const mapa = L.map(kadr, { scrollWheelZoom: false }).setView(
    [szerokosc, dlugosc],
    przyblizenie,
  );
  L.tileLayer(kafle, {
    attribution: kadr.dataset["mapAttribution"] ?? "",
    maxZoom: wspolrzedna(kadr.dataset["mapMaxZoom"]) ?? 19,
  }).addTo(mapa);

  const znacznik = L.marker([szerokosc, dlugosc], { icon: pineska() }).addTo(mapa);
  const podpis = kadr.dataset["mapLabel"] ?? "";
  if (podpis !== "") {
    znacznik.bindPopup(podpis);
  }
  return mapa;
}

/** Przesuwa mapę na wskazany punkt z animacją i przestawia pineskę. */
export function przeniesNa(
  mapa: L.Map,
  znacznik: L.Marker,
  szerokosc: number,
  dlugosc: number,
  przyblizenie: number,
): void {
  znacznik.setLatLng([szerokosc, dlugosc]);
  // `flyTo` dojeżdża płynnie zamiast przeskakiwać — o to prosił Szymon:
  // po wybraniu adresu mapa ma „najechać" na punkt, a nie zmienić się w mgnieniu.
  mapa.flyTo([szerokosc, dlugosc], przyblizenie, { duration: 1.1 });
}

/** Stan pola adresu z podpowiedziami. */
interface PoleAdresu {
  pole: HTMLInputElement;
  lista: HTMLElement;
  szerokosc: HTMLInputElement | null;
  dlugosc: HTMLInputElement | null;
  mapa: L.Map | null;
  znacznik: L.Marker | null;
  przyblizenie: number;
}

/** Czyści listę podpowiedzi. */
function schowajPodpowiedzi(stan: PoleAdresu): void {
  stan.lista.replaceChildren();
  stan.lista.hidden = true;
}

/** Rysuje listę podpowiedzi pod polem adresu.
 *
 * Każdą pozycję budujemy elementami (`createElement` + `textContent`), a nie
 * sklejaniem znaczników: nazwa miejsca pochodzi z zewnętrznej usługi i nie ma
 * prawa trafić do strony jako HTML.
 */
function pokazPodpowiedzi(stan: PoleAdresu, miejsca: readonly MapPlacePayload[]): void {
  stan.lista.replaceChildren();
  if (miejsca.length === 0) {
    stan.lista.hidden = true;
    return;
  }
  for (const miejsce of miejsca) {
    const pozycja = document.createElement("button");
    pozycja.type = "button";
    pozycja.className =
      "w-full text-left px-3 py-2 text-[13px] hover:bg-red-50 border-b border-gray-100 last:border-0";
    pozycja.textContent = miejsce.label;
    pozycja.addEventListener("click", () => wybierz(stan, miejsce));
    stan.lista.append(pozycja);
  }
  stan.lista.hidden = false;
}

/** Zapisuje wybrane miejsce w formularzu i pokazuje je na mapie. */
function wybierz(stan: PoleAdresu, miejsce: MapPlacePayload): void {
  stan.pole.value = miejsce.label;
  if (stan.szerokosc !== null) {
    stan.szerokosc.value = miejsce.latitude;
  }
  if (stan.dlugosc !== null) {
    stan.dlugosc.value = miejsce.longitude;
  }
  const szerokosc = wspolrzedna(miejsce.latitude);
  const dlugosc = wspolrzedna(miejsce.longitude);
  if (stan.mapa !== null && stan.znacznik !== null && szerokosc !== null && dlugosc !== null) {
    przeniesNa(stan.mapa, stan.znacznik, szerokosc, dlugosc, stan.przyblizenie);
  }
  schowajPodpowiedzi(stan);
}

/** Podłącza podpowiedzi adresu do pola tekstowego. */
export function podlaczPoleAdresu(pole: HTMLInputElement, root: ParentNode): void {
  const lista = root.querySelector<HTMLElement>("[data-map-podpowiedzi]");
  if (lista === null) {
    return;
  }
  const kadr = root.querySelector<HTMLElement>("[data-map]");
  const mapa = kadr === null ? null : zbudujMape(kadr);
  // Pola na współrzędne szukamy w całym formularzu: wspólny szablon pól rysuje
  // pola ukryte osobno, poza obszarem mapy.
  const zakres: ParentNode = pole.form ?? root;
  const stan: PoleAdresu = {
    pole,
    lista,
    szerokosc: zakres.querySelector<HTMLInputElement>("[data-map-pole-szerokosc]"),
    dlugosc: zakres.querySelector<HTMLInputElement>("[data-map-pole-dlugosc]"),
    mapa,
    znacznik:
      mapa === null
        ? null
        : L.marker(mapa.getCenter(), { icon: pineska() }).addTo(mapa),
    przyblizenie: wspolrzedna(kadr?.dataset["mapZoom"]) ?? 16,
  };

  let odliczanie: ReturnType<typeof setTimeout> | null = null;
  pole.addEventListener("input", () => {
    if (odliczanie !== null) {
      clearTimeout(odliczanie);
    }
    // Zwłoka, żeby nie pytać usługi przy każdym naciśnięciu klawisza — darmowy
    // geokoder ma limity i portal ma je szanować.
    odliczanie = setTimeout(() => {
      void getJson(`${ADRES_SZUKANIA}?q=${encodeURIComponent(pole.value)}`)
        .then((dane: unknown) => {
          if (isMapSearchPayload(dane)) {
            pokazPodpowiedzi(stan, dane.results);
          }
        })
        .catch(() => {
          // Brak podpowiedzi nie może blokować pisania adresu z ręki.
          schowajPodpowiedzi(stan);
        });
    }, ZWLOKA_PODPOWIEDZI_MS);
  });

  pole.addEventListener("keydown", (zdarzenie: KeyboardEvent) => {
    if (zdarzenie.key === "Escape") {
      schowajPodpowiedzi(stan);
    }
  });
  document.addEventListener("click", (zdarzenie: Event) => {
    if (zdarzenie.target instanceof Node && !root.contains(zdarzenie.target)) {
      schowajPodpowiedzi(stan);
    }
  });
}

/** Uruchamia mapy i pola adresu w podanym fragmencie strony. */
export function initMapy(root: ParentNode): void {
  for (const pole of root.querySelectorAll<HTMLInputElement>("[data-map-pole-adresu]")) {
    const otoczenie = pole.closest<HTMLElement>("[data-map-obszar]");
    if (otoczenie !== null) {
      podlaczPoleAdresu(pole, otoczenie);
    }
  }
  // Mapy bez pola adresu — sama prezentacja punktu.
  for (const kadr of root.querySelectorAll<HTMLElement>("[data-map]")) {
    if (kadr.closest("[data-map-obszar]") === null) {
      zbudujMape(kadr);
    }
  }
}

document.addEventListener("DOMContentLoaded", () => {
  initMapy(document);
});
