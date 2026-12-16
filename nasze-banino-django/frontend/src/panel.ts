/**
 * Panel administratora: kolejność ustawiana przeciąganiem wiersza.
 *
 * Rozkaz Szymona z 2026-08-02: kolejność ma się przestawiać przeciąganiem, a nie
 * wpisywaniem numeru w pole i zapisywaniem całego formularza.
 *
 * Działa na natywnym mechanizmie przeciągania przeglądarki (`draggable`), bez
 * dodatkowej biblioteki. Po upuszczeniu wiersza wysyłamy serwerowi listę
 * identyfikatorów w nowej kolejności — numerowanie jest jego robotą, bo tylko on
 * może zrobić to w jednej transakcji.
 */

import { csrfToken } from "./modules/http";
import { initPamiecMenu } from "./panel-menu";

/** Wiersz listy w panelu wraz z identyfikatorem rekordu. */
interface Wiersz {
  element: HTMLTableRowElement;
  id: string;
}

/** Czyta identyfikator rekordu z pola wyboru wiersza. */
function identyfikator(wiersz: HTMLTableRowElement): string | null {
  const pole = wiersz.querySelector<HTMLInputElement>('input[name="_selected_action"]');
  return pole?.value ?? null;
}

/** Zbiera wiersze listy, które da się przestawiać. */
export function wiersze(tabela: HTMLTableElement): Wiersz[] {
  const zebrane: Wiersz[] = [];
  for (const wiersz of tabela.querySelectorAll<HTMLTableRowElement>("tbody tr")) {
    const id = identyfikator(wiersz);
    if (id !== null) {
      zebrane.push({ element: wiersz, id });
    }
  }
  return zebrane;
}

/** Wysyła nową kolejność na serwer. */
export async function zapiszKolejnosc(adres: string, kolejnosc: string[]): Promise<boolean> {
  const odpowiedz = await fetch(adres, {
    method: "POST",
    headers: {
      "X-CSRFToken": csrfToken(),
      "X-Requested-With": "fetch",
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ kolejnosc }),
    credentials: "same-origin",
  });
  return odpowiedz.ok;
}

/** Podłącza przeciąganie do listy w panelu. */
export function initPrzeciaganie(root: ParentNode): void {
  const tabela = root.querySelector<HTMLTableElement>("#result_list");
  const adres = root.querySelector<HTMLElement>("[data-adres-kolejnosci]")?.dataset[
    "adresKolejnosci"
  ];
  if (tabela === null || adres === undefined || adres === "") {
    return;
  }

  let ciagniety: HTMLTableRowElement | null = null;

  for (const { element } of wiersze(tabela)) {
    element.draggable = true;
    element.classList.add("panel-wiersz-przeciagany");
    element.addEventListener("dragstart", () => {
      ciagniety = element;
      element.classList.add("panel-w-ruchu");
    });
    element.addEventListener("dragend", () => {
      element.classList.remove("panel-w-ruchu");
      ciagniety = null;
      void zapiszKolejnosc(
        adres,
        wiersze(tabela).map((wiersz) => wiersz.id),
      ).then((udane) => {
        tabela.classList.toggle("panel-kolejnosc-zapisana", udane);
        tabela.classList.toggle("panel-kolejnosc-bledna", !udane);
      });
    });
    element.addEventListener("dragover", (zdarzenie: DragEvent) => {
      zdarzenie.preventDefault();
      if (ciagniety === null || ciagniety === element) {
        return;
      }
      const pole = element.getBoundingClientRect();
      const ponizejSrodka = zdarzenie.clientY > pole.top + pole.height / 2;
      element.parentElement?.insertBefore(
        ciagniety,
        ponizejSrodka ? element.nextSibling : element,
      );
    });
  }
}


/* ── Okno potwierdzenia usunięcia wiersza ──────────────────────────────────────────
 *
 * Pytanie Szymona z 2026-08-02: „czy jak użyję tego śmietnika, to pojawi się model
 * z rozmytym tłem z pytaniem, czy to usunąć". Wcześniej kliknięcie kosza po cichu
 * zaznaczało wiersz do usunięcia — bez pytania.
 *
 * Okno stawiamy na natywnym `<dialog>`: sam pilnuje ogniska klawiatury, zamyka się
 * Escape'em i ma `::backdrop`, które arkusz rozmywa. Mniej kodu niż własne okno,
 * a obsługa z klawiatury lepsza.
 */

/** Zaznacza wiersz do usunięcia — to samo, co robił klik w kosz bez pytania. */
function zaznaczDoUsuniecia(etykieta: HTMLElement): void {
  const pole = etykieta.querySelector<HTMLInputElement>('input[type="checkbox"]');
  if (pole === null) {
    return;
  }
  pole.checked = true;
  pole.dispatchEvent(new Event("change", { bubbles: true }));
  etykieta.closest("tr")?.classList.add("panel-wiersz-do-usuniecia");
}

/** Tworzy okno pytania. Jedno na stronę — wystarcza, bo pytamy o jeden wiersz. */
function zbudujOkno(): HTMLDialogElement {
  const okno = document.createElement("dialog");
  okno.className = "panel-pytanie";
  okno.dataset["panelPytanie"] = "";
  okno.innerHTML = `
    <form method="dialog" class="panel-pytanie-wnetrze">
      <p class="panel-pytanie-tytul">Usunąć ten wiersz?</p>
      <p class="panel-pytanie-tresc" data-panel-pytanie-opis></p>
      <div class="panel-pytanie-przyciski">
        <button type="submit" value="anuluj" class="panel-pytanie-przycisk panel-pytanie-anuluj">
          Zostaw
        </button>
        <button type="submit" value="usun" class="panel-pytanie-przycisk panel-pytanie-usun" data-panel-pytanie-usun>
          Usuń
        </button>
      </div>
    </form>`;
  document.body.append(okno);
  return okno;
}

/** Zwraca okno pytania, zakładając je przy pierwszym użyciu. */
export function oknoPytania(): HTMLDialogElement {
  const istniejace = document.querySelector<HTMLDialogElement>("[data-panel-pytanie]");
  return istniejace ?? zbudujOkno();
}

/**
 * Zamienia zawartość pola na czysty tekst.
 *
 * Pola z edytorem trzymają HTML, więc bez tego w oknie pytania stawał surowy zapis
 * („<p>Zakończenie&nbsp;prac…") zamiast zdania — uwaga Szymona z 2026-08-03.
 *
 * `DOMParser` niczego nie uruchamia i nie pobiera. Wstawienie tego samego HTML-u do
 * dokumentu przez `innerHTML` byłoby groźne: `<img onerror>` wykonałby się od razu.
 */
export function naTekst(wartosc: string): string {
  if (!wartosc.includes("<") && !wartosc.includes("&")) {
    return wartosc.replace(/\s+/g, " ").trim();
  }
  const dokument = new DOMParser().parseFromString(wartosc, "text/html");
  // Kod skryptu i arkusza też jest tekstem węzła — bez tego wpadłby do opisu.
  for (const wezel of dokument.body.querySelectorAll("script, style")) {
    wezel.remove();
  }
  // `\s` w JavaScripcie obejmuje też twardą spację, więc `&nbsp;` znika razem z resztą.
  return (dokument.body.textContent ?? "").replace(/\s+/g, " ").trim();
}

/** Krótki opis wiersza, żeby było widać, o co pytamy. */
export function opisWiersza(etykieta: HTMLElement): string {
  const wiersz = etykieta.closest("tr");
  if (wiersz === null) {
    return "";
  }
  const tekst = [...wiersz.querySelectorAll<HTMLInputElement | HTMLTextAreaElement>("input[type='text'], textarea")]
    .map((pole) => naTekst(pole.value))
    .find((wartosc) => wartosc !== "");
  if (tekst === undefined) {
    return "";
  }
  return tekst.length > 160 ? `${tekst.slice(0, 160).trimEnd()}…` : tekst;
}

/** Podłącza pytanie do koszy w wierszach formularza. */
export function initPytanieOUsuniecie(root: ParentNode): void {
  for (const etykieta of root.querySelectorAll<HTMLElement>("td.delete label")) {
    if (etykieta.dataset["panelPytanieGotowe"] !== undefined) {
      continue;
    }
    etykieta.dataset["panelPytanieGotowe"] = "";
    etykieta.addEventListener("click", (zdarzenie: MouseEvent) => {
      // Kliknięcie etykiety przeglądarka przekazuje dalej do pola wyboru, więc to samo
      // zdarzenie wraca tu drugi raz — już **po** przestawieniu zaznaczenia. Bez tego
      // warunku odznaczanie wiersza otwierało pytanie o jego usunięcie.
      if (zdarzenie.target instanceof HTMLInputElement) {
        return;
      }
      const pole = etykieta.querySelector<HTMLInputElement>('input[type="checkbox"]');
      // Odznaczanie („zostaw jednak") nie wymaga pytania — pytamy tylko o usunięcie.
      if (pole === null || pole.checked) {
        return;
      }
      zdarzenie.preventDefault();
      const okno = oknoPytania();
      const opis = okno.querySelector<HTMLElement>("[data-panel-pytanie-opis]");
      if (opis !== null) {
        const tekst = opisWiersza(etykieta);
        opis.textContent =
          tekst === ""
            ? "Wiersz zostanie usunięty po zapisaniu formularza."
            : `„${tekst}" zostanie usunięty po zapisaniu formularza.`;
      }
      okno.addEventListener(
        "close",
        () => {
          if (okno.returnValue === "usun") {
            zaznaczDoUsuniecia(etykieta);
          }
        },
        { once: true },
      );
      okno.returnValue = "";
      okno.showModal();
    });
  }
}

document.addEventListener("DOMContentLoaded", () => {
  initPamiecMenu(document);
  initPrzeciaganie(document);
  initPytanieOUsuniecie(document);
  initPodgladObrazu(document);
  // Wiersze dokładane w formularzu („dodaj kolejny") pojawiają się później.
  new MutationObserver(() => {
    initPytanieOUsuniecie(document);
    initPodgladObrazu(document);
  }).observe(document.body, { childList: true, subtree: true });
});

/**
 * Duży podgląd obrazu w oknie modalnym.
 *
 * Uwaga Szymona z 2026-08-05: „po kliknięciu on powinien się pojawić w dużym modalu.
 * Oczywiście, model ma przysłaniać również wszystko poprzez rozmycie. Mam widzieć sam
 * modal z tym zdjęciem."
 *
 * Dlaczego rodzime `<dialog>` z `showModal()`, a nie własna warstwa: przeglądarka sama
 * przenosi ognisko klawiatury do okna, zamyka je klawiszem Escape, blokuje przewijanie
 * strony pod nim i wyłącza z dostępu wszystko poza oknem. Własna warstwa musiałaby to
 * wszystko odtworzyć — i zwykle odtwarza źle.
 *
 * Rozmycie tła robi `::backdrop` w arkuszu panelu. To jedyne miejsce, w którym da się
 * rozmyć **całą** stronę bez dotykania jej układu: filtr założony na `<body>` tworzy nowy
 * kontekst nakładania i wyrzuciłby samo okno razem z resztą.
 */
function zbudujOknoObrazu(): HTMLDialogElement {
  const okno = document.createElement("dialog");
  okno.className = "panel-obraz";
  okno.dataset["panelObraz"] = "";
  okno.innerHTML = `
    <button type="button" class="panel-obraz-zamknij" data-panel-obraz-zamknij aria-label="Zamknij podgląd">×</button>
    <img class="panel-obraz-plik" data-panel-obraz-plik alt="">
    <p class="panel-obraz-opis" data-panel-obraz-opis></p>`;
  // Kliknięcie w tło zamyka okno — tak jak w oknie pytania i w szufladzie menu.
  // Sprawdzamy sam `<dialog>`, bo tło modalnego okna to jego własna powierzchnia.
  okno.addEventListener("click", (zdarzenie) => {
    const cel = zdarzenie.target;
    if (cel === okno || (cel instanceof Element && cel.hasAttribute("data-panel-obraz-zamknij"))) {
      okno.close();
    }
  });
  document.body.append(okno);
  return okno;
}

/** Zwraca okno podglądu obrazu, zakładając je przy pierwszym użyciu. */
export function oknoObrazu(): HTMLDialogElement {
  const istniejace = document.querySelector<HTMLDialogElement>("[data-panel-obraz]");
  return istniejace ?? zbudujOknoObrazu();
}

/** Otwiera duży podgląd dla wskazanej miniatury. */
export function pokazObraz(miniatura: HTMLImageElement): void {
  const okno = oknoObrazu();
  const duzy = okno.querySelector<HTMLImageElement>("[data-panel-obraz-plik]");
  const opis = okno.querySelector<HTMLElement>("[data-panel-obraz-opis]");
  if (duzy === null || opis === null) {
    return;
  }
  duzy.src = miniatura.currentSrc || miniatura.src;
  // `alt` przepisujemy z miniatury: opis obrazu jest ten sam, a okno bez opisu byłoby
  // dla czytnika ekranu pustym prostokątem.
  duzy.alt = miniatura.alt;
  // `textContent`, nigdy `innerHTML`: opis pochodzi z bazy i mógłby nieść znaczniki.
  opis.textContent = miniatura.alt;
  okno.showModal();
}

/**
 * Podłącza duży podgląd do miniatur obrazów w formularzach panelu.
 *
 * Miniatura zostaje `<img>`, a klikalność dokładamy przyciskiem wokół niej. Sam
 * `<img>` z nasłuchem nie jest dostępny z klawiatury: nie łapie ogniska i nie reaguje
 * na Enter, więc podgląd istniałby tylko dla myszy.
 */
export function initPodgladObrazu(root: ParentNode): void {
  for (const miniatura of root.querySelectorAll<HTMLImageElement>("img.podglad-obrazu")) {
    if (miniatura.dataset["panelObrazPodlaczony"] === "1") {
      continue;
    }
    miniatura.dataset["panelObrazPodlaczony"] = "1";
    const przycisk = document.createElement("button");
    przycisk.type = "button";
    przycisk.className = "panel-obraz-otwieracz";
    przycisk.title = "Pokaż w powiększeniu";
    przycisk.setAttribute("aria-label", "Pokaż zdjęcie w powiększeniu");
    miniatura.replaceWith(przycisk);
    przycisk.append(miniatura);
    przycisk.addEventListener("click", () => {
      pokazObraz(miniatura);
    });
  }
}
