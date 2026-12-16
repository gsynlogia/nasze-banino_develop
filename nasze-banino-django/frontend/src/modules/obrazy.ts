/**
 * Zastępnik obrazka, którego nie da się wyświetlić.
 *
 * Brak zdjęcia rozstrzyga serwer — jeśli w bazie nie ma adresu, szablon od razu
 * rysuje zastępnik. Tutaj chodzi o drugi przypadek: adres jest, ale plik nie
 * przychodzi — został usunięty z dysku, zewnętrzny serwis go zdjął, sieć padła.
 * Bez tego przeglądarka zostawia w układzie strony połamaną ikonkę albo dziurę.
 *
 * Dlaczego to jest w bundlu, a nie w atrybucie `onerror`: polityka bezpieczeństwa
 * treści portalu nie dopuszcza kodu w atrybutach, więc `onerror` nigdy by się nie
 * wykonał. Zdarzenie `error` obrazka **nie bąbelkuje**, dlatego nasłuch zakładamy
 * na każdym obrazku osobno, a nie raz na dokumencie.
 */

/** Ukrywa obrazek i pokazuje leżący obok niego zastępnik. */
function pokazZastepnik(obraz: HTMLImageElement): void {
  const zastepnik = obraz.parentElement?.querySelector<HTMLElement>("[data-obraz-zastepczy]");
  if (zastepnik === null || zastepnik === undefined) {
    return;
  }
  obraz.hidden = true;
  zastepnik.hidden = false;
}

/**
 * Podłącza zastępniki do obrazków w podanym fragmencie strony.
 *
 * Wywoływane po wczytaniu strony i po każdej podmianie fragmentu przez HTMX —
 * podpowiedzi wyszukiwania też mają miniatury.
 */
export function initObrazZastepczy(root: ParentNode): void {
  for (const obraz of root.querySelectorAll<HTMLImageElement>("img[data-obraz]")) {
    // Obrazek mógł się nie wczytać, zanim skrypt doszedł do głosu. `complete`
    // z zerową szerokością to dokładnie ten przypadek — zdarzenie już nie przyjdzie.
    if (obraz.complete && obraz.naturalWidth === 0) {
      pokazZastepnik(obraz);
      continue;
    }
    obraz.addEventListener("error", () => pokazZastepnik(obraz), { once: true });
  }
}
