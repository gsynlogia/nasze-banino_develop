/**
 * Edytor treści w panelu administratora.
 *
 * Rozkaz Szymona z 2026-08-02: pogrubienie ma się robić przyciskiem, a nie wpisywaniem
 * znaczników z pamięci. Silnikiem jest Quill 2 (licencja BSD-3, wolno komercyjnie),
 * wbudowany w pakiet portalu — nie ściągamy niczego z cudzego serwera, bo polityka
 * bezpieczeństwa treści na to nie pozwala i słusznie.
 *
 * 🔴 **Pasek narzędzi jest wąski celowo.** Nie ma rozmiaru czcionki, nie ma czcionek,
 * nie ma wyrównania, nie ma wstawiania obrazków ani filmów. Wszystkie te rzeczy albo
 * psują widok na telefonie, albo wprowadzają treść z zewnętrznego serwera. To, czego
 * nie ma na pasku, i tak zostałoby ucięte przy zapisie (`apps/core/tresc_html.py`) —
 * pasek jest tylko po to, żeby redaktor nie tracił czasu na formatowanie, które i tak
 * zniknie.
 *
 * Zwykłe `<textarea>` zostaje pod spodem i to ono jest wysyłane z formularzem. Edytor
 * przy każdej zmianie przepisuje do niego treść. Dzięki temu panel działa także wtedy,
 * gdy skrypty nie wstaną — wtedy redaktor pisze w zwykłym polu.
 */

import Quill from "quill";

/** Barwy do wyboru — paleta portalu plus czerń i biel. Bez pełnej kostki barw:
 *  dowolna barwa z tęczy w treści portalu wygląda jak awaria, nie jak wyróżnienie. */
const BARWY: readonly string[] = [
  "#0A1628",
  "#D0021B",
  "#1565C0",
  "#047857",
  "#B45309",
  "#6B7280",
  "#FFFFFF",
];

/** Układ paska narzędzi. Każda pozycja to znany Quillowi format. */
const PASEK: readonly unknown[] = [
  [{ header: [2, 3, 4, false] }],
  ["bold", "italic", "underline", "strike"],
  [{ color: BARWY }, { background: BARWY }],
  [{ list: "ordered" }, { list: "bullet" }],
  ["blockquote", "link"],
  ["clean"],
];

/** Klasa znacznika, którym oznaczamy pole już obsłużone. */
const OBSLUZONE = "edytor-gotowy";

/** Czy w treści jest cokolwiek poza pustym akapitem Quilla. */
export function maTresc(html: string): boolean {
  const bezPustych = html.replace(/<p>(\s|&nbsp;|<br\s*\/?>)*<\/p>/gi, "").trim();
  return bezPustych !== "";
}

/**
 * Treść z edytora gotowa do wysłania w formularzu.
 *
 * Quill dla pustego pola zwraca `<p><br></p>` — czyli „coś". Gdyby to poszło do bazy,
 * pole nieobowiązkowe przestałoby być puste, a strona pokazywałaby pusty akapit.
 */
export function trescDoWyslania(html: string): string {
  return maTresc(html) ? html : "";
}

/** Buduje edytor nad jednym polem tekstowym. Zwraca `false`, gdy nie ma z czego. */
export function zbudujEdytor(pole: HTMLTextAreaElement): boolean {
  if (pole.classList.contains(OBSLUZONE)) {
    return false;
  }
  pole.classList.add(OBSLUZONE);

  const kadr = document.createElement("div");
  kadr.className = "edytor-kadr";
  // Pole tekstowe zostaje w drzewie, tylko schowane: to ono jedzie z formularzem.
  pole.hidden = true;
  pole.parentElement?.insertBefore(kadr, pole);

  const edytor = new Quill(kadr, {
    theme: "snow",
    modules: { toolbar: PASEK },
    placeholder: "Treść…",
  });
  // `dangerouslyPasteHTML` brzmi groźnie i jest to nazwa uczciwa: wkładamy tu HTML
  // bez pytania. Wolno, bo treść pochodzi z naszej bazy, a do bazy wchodzi wyłącznie
  // przez `oczysc()` — czyli już bez skryptów i bez zdarzeń.
  edytor.clipboard.dangerouslyPasteHTML(pole.value);

  const przepisz = (): void => {
    pole.value = trescDoWyslania(edytor.getSemanticHTML());
  };
  edytor.on("text-change", przepisz);
  // Wysłanie formularza skrótem klawiszowym nie wywołuje `text-change`, więc
  // przepisujemy jeszcze raz w chwili wysyłki.
  pole.form?.addEventListener("submit", przepisz);
  return true;
}

/** Zakłada edytory na wszystkich polach oznaczonych w panelu. */
export function initEdytory(root: ParentNode): number {
  let ile = 0;
  for (const pole of root.querySelectorAll<HTMLTextAreaElement>("textarea[data-edytor]")) {
    if (zbudujEdytor(pole)) {
      ile += 1;
    }
  }
  return ile;
}

document.addEventListener("DOMContentLoaded", () => {
  initEdytory(document);
  // Wiersze dokładane w formularzu („dodaj kolejny") pojawiają się później, więc
  // patrzymy na zmiany w drzewie. Bez tego nowy akapit artykułu miałby surowe pole.
  new MutationObserver(() => {
    initEdytory(document);
  }).observe(document.body, { childList: true, subtree: true });
});
