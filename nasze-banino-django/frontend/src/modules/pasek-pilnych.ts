/**
 * Pasek pilnych wiadomości — stałe tempo przesuwania, niezależne od liczby nagłówków.
 *
 * Uwaga Szymona z 2026-08-04: „czemu te wszystkie informacje idą tak bardzo szybko?
 * Ty przyspieszyłeś to przesunięcie?". Nie przyspieszyłam — czas animacji stał
 * niezmiennie na 45 s. Przyspieszyło **samo**, dwa razy:
 *
 *  1. 2026-08-02, przy naprawie przeskoku: tor dostawał wcześniej szerokość kadru
 *     (662 px zamiast prawdziwych 3992 px), więc w 45 s przejeżdżał 331 px, czyli
 *     7 px/s — i wracał skokiem. Po naprawie te same 45 s musiały pokryć całą grupę
 *     nagłówków, czyli dziesięć razy dłuższą drogę.
 *  2. 2026-08-04, po dołożeniu ośmiu wiadomości do treści startowej: grupa nagłówków
 *     wzrosła z 1996 do 3223 px, a czas został ten sam — więc jeszcze o 61 % szybciej.
 *
 * Sedno usterki: **przy stałym czasie tempo zależy od tego, ile jest treści.** Każdy
 * dopisany nagłówek przyspieszał pasek. Redakcja nie ma powodu o tym myśleć.
 *
 * Dlatego czas liczymy z szerokości: `czas = szerokość grupy / TEMPO`. Tempo jest
 * stałą i to ona jest tu prawdziwym ustawieniem. Przy dwóch nagłówkach i przy
 * dwudziestu litery przesuwają się z tą samą prędkością.
 */

/** Prędkość przesuwania w pikselach na sekundę. */
export const TEMPO = 30;

/** Najkrótszy i najdłuższy dopuszczalny obieg — zabezpieczenie przed skrajnościami. */
export const NAJKROTSZY_OBIEG = 20;
export const NAJDLUZSZY_OBIEG = 600;

/**
 * Czas jednego obiegu dla grupy nagłówków o podanej szerokości.
 *
 * Animacja przesuwa tor o połowę jego szerokości, a połowa toru to dokładnie jedna
 * grupa — dlatego liczymy z szerokości grupy, nie całego toru.
 */
export function czasObiegu(szerokoscGrupy: number): number {
  if (!Number.isFinite(szerokoscGrupy) || szerokoscGrupy <= 0) {
    return NAJKROTSZY_OBIEG;
  }
  const czas = szerokoscGrupy / TEMPO;
  return Math.min(NAJDLUZSZY_OBIEG, Math.max(NAJKROTSZY_OBIEG, czas));
}

/** Ustawia czas animacji na jednym pasku. Zwraca ustawiony czas w sekundach. */
export function ustawTempo(tor: HTMLElement): number {
  const grupa = tor.querySelector<HTMLElement>(".ticker-group");
  if (grupa === null) {
    return 0;
  }
  const czas = czasObiegu(grupa.getBoundingClientRect().width);
  tor.style.setProperty("--ticker-czas", `${czas.toFixed(2)}s`);
  return czas;
}

/**
 * Podłącza stałe tempo do paska na stronie.
 *
 * Przeliczamy też po zmianie szerokości okna i po wczytaniu krojów pisma: nagłówki
 * pisane zapasowym krojem są innej szerokości, więc czas policzony przed wczytaniem
 * Outfita byłby o kilka procent obok.
 */
export function initPasekPilnych(root: ParentNode = document): void {
  const tory = [...root.querySelectorAll<HTMLElement>(".ticker-track")];
  if (tory.length === 0) {
    return;
  }
  const przelicz = (): void => {
    for (const tor of tory) {
      ustawTempo(tor);
    }
  };
  przelicz();

  const okno = document.defaultView;
  if (okno === null) {
    return;
  }
  let oczekujace = 0;
  okno.addEventListener("resize", () => {
    // Zmiana szerokości okna sypie zdarzeniami — liczymy raz, po jej zakończeniu.
    okno.clearTimeout(oczekujace);
    oczekujace = okno.setTimeout(przelicz, 200);
  });
  void document.fonts?.ready.then(przelicz);
}
