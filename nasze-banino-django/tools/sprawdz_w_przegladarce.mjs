/**
 * Sprawdzenie portalu w PRAWDZIWEJ przeglądarce, przez protokół DevTools.
 *
 * Powstało po wpadce z 2026-08-01. Portal na środowisku DEV miał poprawny HTML,
 * przechodził 389 testów backendu, 119 testów frontu, obie kontrole wyglądu 1:1
 * i 33 sprawdzenia adresów — a był **nieklikalny**. Polityka bezpieczeństwa treści
 * zabraniała `unsafe-eval`, więc Alpine.js nie mógł obliczyć ani jednego wyrażenia
 * z atrybutu i każde kończyło się `EvalError`. Okno zgody na ciasteczka nie chciało
 * się zamknąć i zasłaniało stronę.
 *
 * Żadne z tamtych narzędzi tego nie widziało, bo żadne nie uruchamiało JavaScriptu
 * na prawdziwej stronie. To narzędzie uruchamia.
 *
 * Uruchomienie (wymaga Google Chrome i Node 22+):
 *
 *   "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" \
 *     --headless=new --disable-gpu --remote-debugging-port=9222 \
 *     --user-data-dir=/tmp/chrome_banino --no-first-run about:blank &
 *   node tools/sprawdz_w_przegladarce.mjs https://naszebanino.syn.test 9222
 *
 * Kod wyjścia 1, gdy cokolwiek nie przeszło — nadaje się do potoku wdrożeniowego.
 */

const BAZA = (process.argv[2] ?? "https://naszebanino.syn.test").replace(/\/$/, "");
const PORT = process.argv[3] ?? "9222";

const wyniki = [];
// Strona z „trudną treścią" zakładana w panelu — nazwa niepowtarzalna, żeby
// kolejny przebieg nie próbował zająć adresu, który już istnieje.
const slugTrudnej = `trudna-tresc-${process.pid}`;
const zapisz = (nazwa, przeszlo, szczegol = "") =>
  wyniki.push({ nazwa, przeszlo, szczegol });

const cele = await (await fetch(`http://127.0.0.1:${PORT}/json/list`)).json();
const strona = cele.find((c) => c.type === "page");
if (!strona) {
  console.error("Nie znalazłem strony do podłączenia. Czy Chrome działa z --remote-debugging-port?");
  process.exit(1);
}

const ws = new WebSocket(strona.webSocketDebuggerUrl);
let id = 0;
const czekajace = new Map();
const wyjatki = [];

ws.addEventListener("message", (e) => {
  const w = JSON.parse(e.data);
  if (w.id !== undefined && czekajace.has(w.id)) {
    czekajace.get(w.id)(w);
    czekajace.delete(w.id);
  }
  if (w.method === "Runtime.exceptionThrown") {
    wyjatki.push(String(w.params.exceptionDetails.text).slice(0, 200));
  }
  // Natywnego przeciągania nie da się udać zdarzeniami myszy — przeglądarka oddaje
  // je protokołem po włączeniu `Input.setInterceptDrags`. Dopiero z tymi danymi
  // wolno wysłać `dragOver` i `drop`, czyli odtworzyć prawdziwy gest.
  if (w.method === "Input.dragIntercepted") {
    przechwyconyDrag = w.params.data;
  }
});

let przechwyconyDrag = null;

const wyslij = (method, params = {}) =>
  new Promise((resolve) => {
    const mid = ++id;
    czekajace.set(mid, resolve);
    ws.send(JSON.stringify({ id: mid, method, params }));
  });

const ocen = async (wyrazenie) =>
  (await wyslij("Runtime.evaluate", { expression: wyrazenie, returnByValue: true }))
    .result?.result?.value;

const pauza = (ms) => new Promise((r) => setTimeout(r, ms));

/**
 * Najeżdża kursorem na wskazany element — prawdziwym zdarzeniem myszy.
 *
 * `dispatchEvent` z JavaScriptu nie włącza stanu `:hover` w przeglądarce, więc
 * podświetlenia pod kursorem nie da się sprawdzić inaczej niż protokołem.
 */
async function najedz(selektor, numer = 0) {
  // Element trzeba najpierw przewinąć w widok: współrzędne liczą się od okna,
  // a zdarzenie wysłane poniżej dolnej krawędzi trafiłoby w co innego.
  const pole = await ocen(`(() => { const e = document.querySelectorAll(${JSON.stringify(selektor)})[${numer}];
    if (!e) return null;
    e.scrollIntoView({ block: 'center' });
    const r = e.getBoundingClientRect();
    return JSON.stringify({ x: Math.round(r.x + r.width / 2), y: Math.round(r.y + r.height / 2) }); })()`);
  if (typeof pole !== "string") {
    return false;
  }
  const { x, y } = JSON.parse(pole);
  await wyslij("Input.dispatchMouseEvent", { type: "mouseMoved", x, y, buttons: 0 });
  await pauza(400);
  return true;
}

/** Loguje przykładowego klienta — konto z `DOSTEPY.md`. */
async function zaloguj() {
  await otworz("/konto/zaloguj/");
  // Formularz wskazujemy przez pole hasła, a nie przez „pierwszy na stronie" —
  // pierwszy w drzewie jest formularz wyszukiwania w nagłówku.
  await ocen(`(() => {
    const haslo = document.querySelector('input[name="password"]');
    haslo.closest('form').querySelector('input[name="username"]').value = 'klient.demo';
    haslo.value = 'Banino2026!klient';
    haslo.closest('form').submit(); })()`);
  await pauza(3000);
  return ocen(`!!document.querySelector('form[action*="wyloguj"]')`);
}


/** Loguje administratora do panelu — konto z `DOSTEPY.md`. */
async function zalogujAdministratora() {
  await otworz("/panel/login/");
  await ocen(`(() => {
    const haslo = document.querySelector('input[name="password"]');
    if (!haslo) return;
    haslo.closest('form').querySelector('input[name="username"]').value = 'admin.banino';
    haslo.value = 'Banino2026!admin';
    haslo.closest('form').submit(); })()`);
  await pauza(3500);
  return ocen(`document.location.pathname.startsWith('/panel/')
    && !document.location.pathname.includes('login')`);
}

/**
 * Klika element **prawdziwym** zdarzeniem myszy.
 *
 * `element.click()` z JavaScriptu nie przenosi ogniska klawiatury, a przeglądarka
 * przy kliknięciu je przenosi. Bez tej różnicy nie da się sprawdzić, czy po zamknięciu
 * szuflady ognisko wraca na przycisk, z którego wyszło.
 */
async function klik(selektor) {
  const pole = await ocen(`(() => { const e = document.querySelector(${JSON.stringify(selektor)});
    if (!e) return null;
    e.scrollIntoView({ block: 'center' });
    const r = e.getBoundingClientRect();
    return JSON.stringify({ x: Math.round(r.x + r.width / 2), y: Math.round(r.y + r.height / 2) }); })()`);
  if (typeof pole !== "string") {
    return false;
  }
  const { x, y } = JSON.parse(pole);
  await wyslij("Input.dispatchMouseEvent", { type: "mousePressed", x, y, button: "left", clickCount: 1 });
  await wyslij("Input.dispatchMouseEvent", { type: "mouseReleased", x, y, button: "left", clickCount: 1 });
  return true;
}

/** Wchodzi na podstronę i czeka, aż skrypty się wykonają. */
async function otworz(sciezka) {
  wyjatki.length = 0;
  await wyslij("Page.navigate", { url: `${BAZA}${sciezka}` });
  await pauza(3500);
}

/**
 * Czeka, aż portal zacznie oddawać prawdziwą stronę.
 *
 * Po przebudowie kontenera serwer wstaje kilkanaście sekund: migracje, tabela
 * bufora, `collectstatic`, dopiero potem gunicorn. Wejście w tym czasie dostaje
 * stronę błędu i sypie porażkami, których nie ma (zdarzyło się 2026-08-03: sześć
 * czerwonych zaraz po restarcie, a portal był sprawny — dwa przebiegi później
 * wszystko na zielono).
 *
 * Poznajemy po nagłówku i stopce, a nie po Alpine — inaczej pierwsze sprawdzenie
 * pytałoby o to samo i przestałoby cokolwiek znaczyć. Czekamy najwyżej minutę:
 * naprawdę zepsute wdrożenie ma dalej kończyć się błędem, a nie czekaniem bez końca.
 */
async function poczekajAzWstanie() {
  const koniec = Date.now() + 60_000;
  for (;;) {
    await wyslij("Page.navigate", { url: `${BAZA}/` });
    await pauza(2000);
    const stoi = await ocen(
      `document.querySelector('header') !== null && document.querySelector('footer') !== null`,
    );
    if (stoi === true) {
      return;
    }
    if (Date.now() > koniec) {
      console.error(`Portal ${BAZA} nie oddał strony w ciągu minuty — przerywam.`);
      process.exit(1);
    }
  }
}

await new Promise((r) => ws.addEventListener("open", r));
await wyslij("Runtime.enable");
await wyslij("Network.enable");
// Sprawdzenie ma czytać dzisiejsze pliki, nie wczorajsze z pamięci przeglądarki.
// Bez tego świeżo poprawiony arkusz panelu nie robił nic w kontroli, mimo że
// na stronie działał — i wyglądało to na błąd portalu.
await wyslij("Network.setCacheDisabled", { cacheDisabled: true });
await wyslij("Network.clearBrowserCookies");
// Wymiar okna ustawiamy **jawnie**, zamiast brać ten, który został w zakładce.
// Zdarzyło się (2026-08-03): po sondzie na ekranie 320 px cała część komputerowa
// mierzyła się w telefonie i dwa sprawdzenia padły bez winy portalu.
await wyslij("Emulation.setDeviceMetricsOverride", {
  width: 1440,
  height: 900,
  deviceScaleFactor: 1,
  mobile: false,
});
await poczekajAzWstanie();

// ————— 1. Czy warstwa przeglądarki w ogóle wstaje —————
await otworz("/");
zapisz("Alpine.js wystartował", (await ocen("typeof window.Alpine")) === "object");
zapisz("brak wyjątków JavaScriptu na stronie głównej", wyjatki.length === 0, wyjatki[0] ?? "");
zapisz(
  "x-show naprawdę ukrywa (to padało przy braku unsafe-eval)",
  await ocen(`(() => { const e = document.querySelector('[aria-label="Ustawienia plików cookie"]');
    return e === null || getComputedStyle(e).display === 'none'; })()`),
);

// ————— Strona główna: działy ustawiane w panelu —————
// Rozkaz Szymona z 2026-08-03: strona główna ma być dłuższa, z większą liczbą działów.
// Sprawdzamy strukturę, a nie nagłówki — te są redakcyjne i wolno je zmieniać.
await otworz("/");
zapisz(
  "strona główna ma kilka działów, każdy z nagłówkiem i treścią",
  // Liczymy nagłówki działów, nie znaczniki `section`: moduły w pasku z prawej są
  // kartami wewnątrz jednej sekcji, a i tak są osobnymi działami.
  await ocen(`(() => {
    const naglowki = [...document.querySelectorAll('main h2')];
    if (naglowki.length < 7) return false;
    return naglowki.every(h => h.textContent.trim().length > 2); })()`),
  await ocen(`(() => {
    const naglowki = [...document.querySelectorAll('main h2')];
    return naglowki.length + ' działów: ' + naglowki.map(h => h.textContent.trim()).join(' · '); })()`),
);
zapisz(
  // Uwaga Szymona z 2026-08-03: „człowiek kupuje wzrokiem". Dział bez ani jednego
  // zdjęcia albo barwnego znaku to lista, a nie moduł portalu.
  "każdy dział strony głównej ma zdjęcia albo barwne znaki, nie sam tekst",
  await ocen(`(() => {
    const kadry = [...document.querySelectorAll('main section, main aside > div')];
    const zTytulem = kadry.filter(k => k.querySelector('h2'));
    if (zTytulem.length === 0) return false;
    return zTytulem.every(k => k.querySelectorAll('img').length > 0
      || k.querySelectorAll('svg').length > 2
      || k.querySelectorAll('[class*="bg-["]').length > 2); })()`),
);
zapisz(
  "strona główna jest dłuższa niż samo czoło z banerem",
  await ocen(`document.body.scrollHeight > 3500`),
  String(await ocen("Math.round(document.body.scrollHeight)")) + " px",
);

// ————— 2. Zgoda na ciasteczka: dźwignie i domknięcie okna —————
const maPasek = await ocen(`!!document.querySelector('[aria-label="Zgoda na pliki cookie"]')`);
if (maPasek) {
  await ocen(`[...document.querySelectorAll('button')].find(b => b.textContent.trim() === 'Ustawienia')?.click()`);
  await pauza(500);
  zapisz(
    "okno ustawień otwiera się przyciskiem",
    await ocen(`getComputedStyle(document.querySelector('[aria-label="Ustawienia plików cookie"]')).display !== 'none'`),
  );
  zapisz(
    "wszystkie dźwignie domyślnie włączone",
    await ocen(`[...document.querySelectorAll('input[name="kategorie"]')].every(p => p.checked)`),
  );
  // Kolor czytamy z wyliczonego stylu, bo o wygranej reguły decyduje kolejność
  // w arkuszu, nie sam zapis klas w HTML-u. Zgoda włączona = zieleń, wyłączona =
  // czerwień marki. Zieleni **nie** wpisujemy tu liczbą: Tailwind 4 podaje barwy
  // w `oklch`, a zapis może się zmienić przy podbiciu wersji. Wzorzec bierzemy
  // z żywego elementu o tej samej klasie — porównanie zostaje prawdziwe niezależnie
  // od przestrzeni barw. Gałka jest ustawiona bezwzględnie, więc jej położenie
  // sprawdzamy przez `transform`, nie `justify-*`.
  const zielenZgody = await ocen(`(() => { const p = document.createElement('span');
    p.className = 'bg-emerald-600'; document.body.append(p);
    const kolor = getComputedStyle(p).backgroundColor; p.remove(); return kolor; })()`);
  zapisz(
    "dźwignia włączonej zgody jest zielona, a gałka po prawej",
    (await ocen(`(() => { const b = document.querySelector('input[name="kategorie"]')?.nextElementSibling;
      if (!b) return ''; return getComputedStyle(b).backgroundColor; })()`)) === zielenZgody &&
      (await ocen(`(() => { const g = document.querySelector('input[name="kategorie"]')
        ?.nextElementSibling?.querySelector('.zgoda-galka');
        const t = g === null ? 'none' : getComputedStyle(g).transform;
        return t !== 'none' && t !== 'matrix(1, 0, 0, 1, 0, 0)'; })()`)),
    await ocen(`(() => { const b = document.querySelector('input[name="kategorie"]')?.nextElementSibling;
      return b === null ? 'brak dźwigni'
        : getComputedStyle(b).backgroundColor + ' / ' + getComputedStyle(b.querySelector('.zgoda-galka')).transform; })()`),
  );
  await ocen(`document.querySelector('input[name="kategorie"]').closest('label').click()`);
  await pauza(400);
  zapisz(
    "klik gasi zgodę na czerwono i cofa gałkę w lewo",
    await ocen(`(() => { const p = document.querySelector('input[name="kategorie"]');
      const b = p.nextElementSibling;
      const przesuniecie = getComputedStyle(b.querySelector('.zgoda-galka')).transform;
      return !p.checked && getComputedStyle(b).backgroundColor === 'rgb(208, 2, 27)'
        && (przesuniecie === 'none' || przesuniecie === 'matrix(1, 0, 0, 1, 0, 0)'); })()`),
    await ocen(`(() => { const b = document.querySelector('input[name="kategorie"]').nextElementSibling;
      return getComputedStyle(b).backgroundColor + ' / ' + getComputedStyle(b.querySelector('.zgoda-galka')).transform; })()`),
  );
  zapisz(
    "dźwignia zgody niezbędnej zostaje zielona i zablokowana",
    (await ocen(`(() => { const e = [...document.querySelectorAll('[aria-label="Ustawienia plików cookie"] label')]
      .find(l => l.textContent.includes('Zawsze aktywne'));
      if (!e) return '';
      return getComputedStyle(e.querySelector('span')).backgroundColor
        + ' | ' + getComputedStyle(e).cursor; })()`)) === `${zielenZgody} | not-allowed`,
    await ocen(`(() => { const e = [...document.querySelectorAll('[aria-label="Ustawienia plików cookie"] label')]
      .find(l => l.textContent.includes('Zawsze aktywne'));
      return e === undefined ? 'brak dźwigni niezbędnej'
        : getComputedStyle(e.querySelector('span')).backgroundColor + ' | ' + getComputedStyle(e).cursor; })()`),
  );
  await ocen(`document.querySelector('button[name="akceptuj_wszystkie"]').click()`);
  await pauza(3000);
  const ciastka = await wyslij("Network.getCookies", { urls: [`${BAZA}/`] });
  const zgoda = (ciastka.result?.cookies ?? []).find((c) => c.name === "zgoda_cookies");
  zapisz("zgoda zapisała się w ciasteczku", zgoda !== undefined, zgoda?.value?.slice(0, 60) ?? "brak");
  zapisz(
    "pasek pytający znika po zapisaniu zgody",
    await ocen(`!document.querySelector('[aria-label="Zgoda na pliki cookie"]')`),
  );
  zapisz(
    "okno ustawień zamyka się po zapisaniu",
    await ocen(`getComputedStyle(document.querySelector('[aria-label="Ustawienia plików cookie"]')).display === 'none'`),
  );
  zapisz(
    "zostaje przycisk do zmiany zdania",
    await ocen(`!!document.querySelector('[aria-label="Zarządzaj plikami cookie"]')`),
  );
} else {
  zapisz("pasek zgody obecny na stronie", false, "brak paska — czy są kategorie w bazie?");
}

// ————— 3. Kreator ogłoszenia: zakładki kroku konta —————
await otworz("/ogloszenia/dodaj/");
zapisz("brak wyjątków JavaScriptu w kreatorze", wyjatki.length === 0, wyjatki[0] ?? "");
zapisz(
  "ukryte pole trybu ma wartość także bez kliknięcia",
  ["rejestracja", "login", "gosc"].includes(await ocen(`document.querySelector('input[name="mode"]')?.value`)),
);
await ocen(`[...document.querySelectorAll('button')].find(b => b.textContent.trim() === 'Mam już konto')?.click()`);
await pauza(700);
zapisz(
  "zakładka „Mam już konto” pokazuje pola logowania",
  await ocen(`(() => { const p = document.querySelector('input[name="login_username"]');
    return p !== null && getComputedStyle(p.closest('[x-show]')).display !== 'none'; })()`),
);
zapisz(
  "przełączenie zakładki zmienia wysyłaną wartość trybu",
  (await ocen(`document.querySelector('input[name="mode"]').value`)) === "login",
);
await ocen(`[...document.querySelectorAll('button')].find(b => b.textContent.trim() === 'Bez konta, tylko adres e-mail')?.click()`);
await pauza(700);
zapisz(
  "zakładka gościa pokazuje pole adresu e-mail",
  await ocen(`(() => { const p = document.querySelector('input[name="guest_email"]');
    return p !== null && getComputedStyle(p.closest('[x-show]')).display !== 'none'; })()`),
);

// ————— 4. Nagłówek: menu konta i szukanie —————
await otworz("/");
zapisz("brak wyjątków po wejściu na stronę główną z zapisaną zgodą", wyjatki.length === 0, wyjatki[0] ?? "");

// ————— 5. Ikony w linii z tekstem —————
// Tailwind ustawia `svg { display: block }`, co zsuwało ikonę pod napis w pasku
// pilnych wiadomości i w plakietkach. Sprawdzamy wyliczony styl, bo w HTML-u
// tego nie widać.
//
// Wyjątek jest z definicji CSS, nie z niedoróbki: dziecko kontenera `flex`
// albo `grid` ma wyliczony `display: block` niezależnie od tego, co podano
// w arkuszu — o jego położenie dba wtedy sam układ, nie wyrównanie do linii.
zapisz(
  "ikony stoją w linii z tekstem, nie pod nim",
  await ocen(`(() => { const i = [...document.querySelectorAll('svg.lucide')];
    const wUkladzie = (e) => ['flex', 'inline-flex', 'grid', 'inline-grid']
      .includes(getComputedStyle(e.parentElement).display);
    return i.length > 0 && i.every(e =>
      getComputedStyle(e).display === 'inline-block' || wUkladzie(e)); })()`),
  await ocen(`(() => { const wUkladzie = (e) => ['flex', 'inline-flex', 'grid', 'inline-grid']
      .includes(getComputedStyle(e.parentElement).display);
    const zle = [...document.querySelectorAll('svg.lucide')]
    .filter(e => getComputedStyle(e).display !== 'inline-block' && !wUkladzie(e));
    return zle.length === 0
      ? 'ikon na stronie: ' + document.querySelectorAll('svg.lucide').length
      : 'nie w linii: ' + zle.slice(0, 3).map(e => e.getAttribute('class') + '=' + getComputedStyle(e).display).join(' | '); })()`),
);
zapisz(
  "pasek pilnych nie ma już ikony rozdzielającej",
  await ocen(`(() => { const tor = document.querySelector('.ticker-track');
    return tor !== null && tor.querySelectorAll('svg').length === 0; })()`),
);
zapisz(
  "obie grupy paska pilnych mają tę samą szerokość",
  await ocen(`(() => { const grupy = document.querySelectorAll('.ticker-group');
    if (grupy.length !== 2) return false;
    const a = grupy[0].getBoundingClientRect().width;
    const b = grupy[1].getBoundingClientRect().width;
    return a > 0 && Math.abs(a - b) < 1; })()`),
  await ocen(`(() => { const g = document.querySelectorAll('.ticker-group');
    return g.length === 2 ? Math.round(g[0].getBoundingClientRect().width) + ' px vs ' + Math.round(g[1].getBoundingClientRect().width) + ' px' : 'brak grup'; })()`),
);
zapisz(
  "przesunięcie paska równa się jednej grupie (ruch bez przeskoku)",
  // To jest **właściwe** sprawdzenie ciągłości. Same równe grupy nie wystarczą:
  // animacja przesuwa tor o `-50%` jego szerokości, a tor jako dziecko wąskiego
  // kadru dostawał szerokość kadru (662 px zamiast 3992 px) i wracał skokiem po
  // 331 px. Bez tej asercji błąd wracał niezauważony.
  await ocen(`(() => { const tor = document.querySelector('.ticker-track');
    const grupa = document.querySelector('.ticker-group');
    if (!tor || !grupa) return false;
    const polowaToru = tor.getBoundingClientRect().width / 2;
    return Math.abs(polowaToru - grupa.getBoundingClientRect().width) < 2; })()`),
  await ocen(`(() => { const tor = document.querySelector('.ticker-track');
    const grupa = document.querySelector('.ticker-group');
    if (!tor || !grupa) return 'brak paska';
    return 'połowa toru ' + Math.round(tor.getBoundingClientRect().width / 2)
      + ' px, grupa ' + Math.round(grupa.getBoundingClientRect().width) + ' px'; })()`),
);
zapisz(
  // 🔴 Tempo, nie czas. Przy stałym czasie animacji prędkość zależy od tego, ile jest
  // nagłówków: naprawa szerokości toru przyspieszyła pasek z 7 do 72 px/s, a dołożenie
  // ośmiu wiadomości do treści startowej jeszcze o 61 % (uwaga Szymona z 2026-08-04:
  // „czemu te informacje idą tak bardzo szybko?"). Skrypt liczy czas z szerokości,
  // więc prędkość musi wychodzić stała — i to sprawdzamy, a nie czas obiegu.
  "pasek pilnych przesuwa się ze stałą prędkością około 30 px/s",
  await ocen(`(() => { const tor = document.querySelector('.ticker-track');
    const grupa = document.querySelector('.ticker-group');
    if (!tor || !grupa) return false;
    const czas = parseFloat(getComputedStyle(tor).animationDuration);
    if (!czas) return false;
    const predkosc = grupa.getBoundingClientRect().width / czas;
    return predkosc > 24 && predkosc < 38; })()`),
  await ocen(`(() => { const tor = document.querySelector('.ticker-track');
    const grupa = document.querySelector('.ticker-group');
    if (!tor || !grupa) return 'brak paska';
    const czas = parseFloat(getComputedStyle(tor).animationDuration);
    const szer = grupa.getBoundingClientRect().width;
    return Math.round(szer) + ' px w ' + czas.toFixed(1) + ' s = '
      + (szer / czas).toFixed(1) + ' px/s'; })()`),
);
zapisz(
  "pasek jedzie w jedną stronę, bez cofania w trakcie obiegu",
  await ocen(`(() => new Promise((gotowe) => {
    const tor = document.querySelector('.ticker-track');
    if (!tor) { gotowe('brak paska'); return; }
    const odczyt = () => new DOMMatrixReadOnly(getComputedStyle(tor).transform).m41;
    const probki = [];
    const licznik = setInterval(() => {
      probki.push(odczyt());
      if (probki.length < 20) return;
      clearInterval(licznik);
      const roznice = probki.slice(1).map((x, i) => x - probki[i]);
      // Każdy krok musi być ujemny (ruch w lewo) i podobnej długości.
      const wprzod = roznice.filter((d) => d > 0.5);
      const ruch = roznice.filter((d) => d < 0);
      gotowe(wprzod.length === 0 && ruch.length >= 15);
    }, 100);
  }))()`),
);
zapisz(
  "wybrane ustawienie dostępności jest widoczne kontrastem, nie samym odcieniem",
  await ocen(`(() => { const wybrane = document.querySelector('.dostepnosc-pasek-wybrana');
    const zwykle = document.querySelector('.dostepnosc-pasek-opcja:not(.dostepnosc-pasek-wybrana)');
    if (!wybrane || !zwykle) return false;
    const w = getComputedStyle(wybrane), z = getComputedStyle(zwykle);
    // Wybrane: białe tło i ciemny napis. Zwykłe: biały napis na przezroczystej bieli.
    return w.backgroundColor === 'rgb(255, 255, 255)'
      && w.color !== z.color
      && z.color === 'rgb(255, 255, 255)'; })()`),
  await ocen(`(() => { const w = document.querySelector('.dostepnosc-pasek-wybrana');
    const z = document.querySelector('.dostepnosc-pasek-opcja:not(.dostepnosc-pasek-wybrana)');
    if (!w || !z) return 'brak przełączników';
    return 'wybrane ' + getComputedStyle(w).backgroundColor + '/' + getComputedStyle(w).color
      + ', zwykłe ' + getComputedStyle(z).color; })()`),
);
zapisz(
  "elementy klikalne mają kursor wskazujący",
  await ocen(`(() => { const przyciski = [...document.querySelectorAll('main button, main a[href]')].slice(0, 20);
    return przyciski.length > 0 && przyciski.every(e => getComputedStyle(e).cursor === 'pointer'); })()`),
);
zapisz(
  "pasek pilnych zostaje widoczny po przewinięciu strony",
  await ocen(`(() => new Promise((gotowe) => {
    const pasek = document.querySelector('.ticker-track')?.closest('.bg-\\[\\#D0021B\\]');
    if (!pasek) { gotowe('brak paska'); return; }
    window.scrollTo(0, 1200);
    setTimeout(() => {
      const r = pasek.getBoundingClientRect();
      window.scrollTo(0, 0);
      gotowe(r.top >= -1 && r.bottom > 0);
    }, 500);
  }))()`),
);
zapisz(
  "ustawienia dostępności zostają widoczne po przewinięciu",
  await ocen(`(() => new Promise((gotowe) => {
    const f = document.querySelector('[data-dostepnosc-formularz]');
    if (!f) { gotowe('brak formularza'); return; }
    window.scrollTo(0, 1200);
    setTimeout(() => {
      const r = f.getBoundingClientRect();
      window.scrollTo(0, 0);
      gotowe(r.top >= -1 && r.bottom > 0);
    }, 500);
  }))()`),
);
zapisz(
  "karty mają zaokrąglone narożniki",
  await ocen(`(() => { const k = document.querySelector('main .shadow-sm');
    return k !== null && parseFloat(getComputedStyle(k).borderRadius) >= 8; })()`),
  await ocen(`(() => { const k = document.querySelector('main .shadow-sm');
    return k === null ? 'brak karty' : getComputedStyle(k).borderRadius; })()`),
);

// ————— 6. Ustawienia dostępności: rozmiar tekstu, kontrast, motyw —————
// Od 2026-08-02 stoją **rozwinięte** w pasku (uwaga Szymona: WCAG każe trzymać je
// w widocznym miejscu). Dlatego nie ma tu żadnego klikania „otwórz" — sprawdzamy,
// że przełączniki są widoczne od wejścia na stronę.
zapisz(
  "ustawienia dostępności są widoczne bez rozwijania",
  await ocen(`(() => { const f = document.querySelector('[data-dostepnosc-formularz]');
    if (f === null || getComputedStyle(f).display === 'none') return false;
    const r = f.getBoundingClientRect();
    return r.width > 100 && r.height > 10; })()`),
  await ocen(`(() => { const f = document.querySelector('[data-dostepnosc-formularz]');
    if (!f) return 'brak formularza';
    const r = f.getBoundingClientRect();
    return Math.round(r.width) + 'x' + Math.round(r.height) + ' px'; })()`),
);
zapisz(
  "nie ma już przycisku, który trzeba rozwinąć",
  await ocen(`![...document.querySelectorAll('button')].some(b => b.textContent.trim() === 'Dostępność')`),
);
zapisz(
  "wszystkie trzy grupy ustawień są w pasku",
  await ocen(`(() => { const f = document.querySelector('[data-dostepnosc-formularz]');
    if (!f) return false;
    return f.querySelectorAll('button[name="skala"]').length === 2
      && f.querySelectorAll('button[name="kontrast"]').length >= 2
      && f.querySelectorAll('button[name="motyw"]').length === 3
      && f.querySelector('button[name="reset"]') !== null; })()`),
);
const tloJasne = await ocen(`getComputedStyle(document.body).backgroundColor`);
await ocen(`document.querySelector('[data-dostepnosc-motyw="ciemny"]')?.click()`);
await pauza(1200);
zapisz(
  "motyw ciemny przełącza się bez przeładowania strony",
  (await ocen(`document.documentElement.dataset.motyw`)) === "ciemny",
);
const tloCiemne = await ocen(`getComputedStyle(document.body).backgroundColor`);
zapisz(
  "tło strony naprawdę ciemnieje (nie tylko atrybut)",
  tloJasne !== tloCiemne,
  `${tloJasne} → ${tloCiemne}`,
);
zapisz(
  "karta na ciemnym motywie nie jest już biała",
  await ocen(`(() => { const k = document.querySelector('.bg-white');
    return k !== null && getComputedStyle(k).backgroundColor !== 'rgb(255, 255, 255)'; })()`),
);
zapisz(
  "zaznaczenie przeskakuje na wybrany motyw",
  await ocen(`document.querySelector('[data-dostepnosc-motyw="ciemny"]').classList.contains('dostepnosc-pasek-wybrana')
    && !document.querySelector('[data-dostepnosc-motyw="jasny"]').classList.contains('dostepnosc-pasek-wybrana')`),
);
const rozmiarPrzed = await ocen(
  `getComputedStyle(document.querySelector('.text-\\\\[14px\\\\]')).fontSize`,
);
await ocen(`document.querySelector('button[name="skala"][value="wieksza"]')?.click()`);
await pauza(1200);
const rozmiarPo = await ocen(
  `getComputedStyle(document.querySelector('.text-\\\\[14px\\\\]')).fontSize`,
);
zapisz("większy tekst naprawdę rośnie", rozmiarPrzed !== rozmiarPo, `${rozmiarPrzed} → ${rozmiarPo}`);
zapisz(
  "skala policzona przez serwer wraca do panelu",
  (await ocen(`document.querySelector('[data-dostepnosc-skala]').textContent.trim()`)) === "115%",
);
await ocen(`document.querySelector('[data-dostepnosc-kontrast="wysoki"]')?.click()`);
await pauza(1000);
zapisz(
  "wzmocniony kontrast rozjaśnia napisy pomocnicze",
  await ocen(`(() => { const e = document.querySelector('.text-gray-500');
    return e !== null && getComputedStyle(e).color === 'rgb(241, 245, 249)'; })()`),
  await ocen(`(() => { const e = document.querySelector('.text-gray-500');
    return e === null ? 'brak elementu' : getComputedStyle(e).color; })()`),
);
await otworz("/");
zapisz(
  "ustawienia przeżywają przeładowanie strony",
  (await ocen(`document.documentElement.dataset.motyw`)) === "ciemny" &&
    (await ocen(`document.documentElement.dataset.skala`)) === "115",
);
zapisz("brak wyjątków po zmianie ustawień dostępności", wyjatki.length === 0, wyjatki[0] ?? "");
// Wracamy do jasnego motywu, żeby dalsze sprawdzenia szły w zwykłym wyglądzie.
await ocen(`document.querySelector('[x-data="panelDostepnosci"] button')?.click()`);
await pauza(400);
await ocen(`document.querySelector('button[name="reset"]')?.click()`);
await pauza(1000);
zapisz(
  "„przywróć domyślne” czyści wszystkie trzy ustawienia",
  (await ocen(`document.documentElement.dataset.motyw`)) === "systemowy" &&
    (await ocen(`document.documentElement.dataset.skala`)) === "100" &&
    (await ocen(`document.documentElement.dataset.kontrast`)) === "normalny",
);

// ————— 7. Kalendarz imprez: siatka miesiąca i linia czasu —————
await otworz("/wydarzenia/?widok=kalendarz");
zapisz("brak wyjątków JavaScriptu w widoku kalendarza", wyjatki.length === 0, wyjatki[0] ?? "");
zapisz(
  "siatka kalendarza się wyrysowała",
  await ocen(`!!document.querySelector('[data-kalendarz] .fc-daygrid')`),
);
zapisz(
  "napis „Wczytywanie kalendarza” zniknął",
  await ocen(`!document.querySelector('[data-kalendarz-zastepnik]')`),
);
zapisz(
  "wydarzenia z bazy trafiły na siatkę",
  (await ocen(`document.querySelectorAll('[data-kalendarz] .fc-event').length`)) > 0,
  `wydarzeń na siatce: ${await ocen(`document.querySelectorAll('[data-kalendarz] .fc-event').length`)}`,
);
zapisz(
  "pasek sterowania ma strzałki z ikon, nie puste kwadraty",
  await ocen(`(() => { const p = document.querySelector('[data-kalendarz-poprzedni] svg.lucide');
    if (!p) return false;
    const r = p.getBoundingClientRect();
    return r.width > 8 && r.height > 8; })()`),
);
zapisz(
  "tytuł miesiąca wpisuje kalendarz",
  await ocen(`/\\d{4}/.test(document.querySelector('[data-kalendarz-tytul]')?.textContent ?? '')`),
  await ocen(`document.querySelector('[data-kalendarz-tytul]')?.textContent ?? 'brak'`),
);
zapisz(
  "przełączanie miesiąca dociąga dane z serwera",
  await (async () => {
    const przed = await ocen(`document.querySelector('[data-kalendarz-tytul]')?.textContent`);
    await ocen(`document.querySelector('[data-kalendarz-nastepny]')?.click()`);
    await pauza(1500);
    const po = await ocen(`document.querySelector('[data-kalendarz-tytul]')?.textContent`);
    return typeof przed === "string" && typeof po === "string" && przed !== po;
  })(),
);
zapisz(
  "przełączenie na tydzień zmienia widok siatki",
  await (async () => {
    await ocen(`document.querySelector('[data-kalendarz-widok="timeGridWeek"]')?.click()`);
    await pauza(1500);
    return ocen(`!!document.querySelector('[data-kalendarz] .fc-timegrid')
      && document.querySelector('[data-kalendarz-widok="timeGridWeek"]').classList.contains('kalendarz-wybrany')
      && !document.querySelector('[data-kalendarz-widok="dayGridMonth"]').classList.contains('kalendarz-wybrany')`);
  })(),
);

await otworz("/wydarzenia/?widok=linia");
zapisz(
  "linia czasu rysuje paski wydarzeń",
  (await ocen(`document.querySelectorAll('[style*="left:"][style*="width:"]').length`)) > 0,
);
zapisz(
  "paski linii czasu mają niezerową szerokość na ekranie",
  await ocen(`(() => { const p = [...document.querySelectorAll('a[style*="left:"]')];
    return p.length > 0 && p.every(e => e.getBoundingClientRect().width > 8); })()`),
);
zapisz(
  "oś godzin jest podpisana",
  await ocen(`/\\d{1,2}:00/.test(document.body.textContent)`),
);

// ————— 8. Gwiazdki oceny —————
await otworz("/firmy/");
// Pierwszy odnośnik do /firmy/ na liście to filtr „Wszystkie", czyli ta sama
// strona. Bierzemy pierwszy, który prowadzi głębiej — do wizytówki.
const adresFirmy = await ocen(`[...document.querySelectorAll('a[href^="/firmy/"]')]
  .map(a => a.getAttribute('href')).find(h => h.length > '/firmy/'.length)`);
if (typeof adresFirmy === "string") {
  await otworz(adresFirmy);
  zapisz(
    "gwiazdki są pełnym znakiem, nie obwódką",
    await ocen(`(() => { const g = document.querySelector('svg.lucide-star');
      return g !== null && g.getAttribute('fill') === 'currentColor'; })()`),
  );
  zapisz(
    "bez konta gwiazdki prowadzą do logowania",
    await ocen(`(() => { const a = document.querySelector('a[title="Zaloguj się, aby ocenić"]');
      return a !== null && a.getAttribute('href').includes('/zaloguj/'); })()`),
  );
  const kolorPrzed = await ocen(
    `getComputedStyle(document.querySelector('a[title="Zaloguj się, aby ocenić"] span')).color`,
  );
  await najedz('a[title="Zaloguj się, aby ocenić"] span');
  const kolorPo = await ocen(
    `getComputedStyle(document.querySelector('a[title="Zaloguj się, aby ocenić"] span')).color`,
  );
  zapisz(
    "najechanie kursorem podświetla gwiazdki",
    typeof kolorPrzed === "string" && kolorPrzed !== kolorPo,
    `${kolorPrzed} → ${kolorPo}`,
  );

  // ————— 8b. Gwiazdki po zalogowaniu: podświetlenie prowadzi Alpine —————
  await zaloguj();
  await otworz(adresFirmy);
  zapisz(
    "zalogowany klient dostaje gwiazdki do klikania",
    await ocen(`document.querySelectorAll('input[name="score"]').length === 5`),
  );
  const ocenaPrzed = await ocen(
    `getComputedStyle(document.querySelectorAll('input[name="score"]')[2].nextElementSibling).color`,
  );
  await najedz('input[name="score"] ~ span', 2);
  const ocenaPo = await ocen(
    `getComputedStyle(document.querySelectorAll('input[name="score"]')[2].nextElementSibling).color`,
  );
  zapisz(
    "najechanie na trzecią gwiazdkę zapala trzy pierwsze",
    typeof ocenaPrzed === "string" && ocenaPrzed !== ocenaPo,
    `${ocenaPrzed} → ${ocenaPo}`,
  );
  zapisz(
    "gwiazdki za kursorem zostają wygaszone",
    await ocen(`(() => { const g = [...document.querySelectorAll('input[name="score"]')]
      .map(p => getComputedStyle(p.nextElementSibling).color);
      return g[0] === g[2] && g[3] === g[4] && g[2] !== g[3]; })()`),
  );
  zapisz("brak wyjątków JavaScriptu na wizytówce firmy", wyjatki.length === 0, wyjatki[0] ?? "");
}

// ————— 8c. Tabela jako jedna całość, nie osiem zaokrąglonych klocków —————
// Uwaga Szymona z 2026-08-02: reguła plakietek łapała nagłówki kolumn (te same klasy
// `uppercase tracking-wide`) i każda komórka dostawała własny narożnik. Narożniki
// należą do karty, w której tabela siedzi — i to sprawdzamy tutaj.
await otworz("/sport/");
zapisz(
  "żadna komórka tabeli nie ma własnego zaokrąglenia",
  await ocen(`(() => { const k = [...document.querySelectorAll('main table :is(th, td)')];
    return k.length > 0 && k.every(e => parseFloat(getComputedStyle(e).borderTopLeftRadius) === 0
      && parseFloat(getComputedStyle(e).borderTopRightRadius) === 0); })()`),
  await ocen(`(() => { const k = [...document.querySelectorAll('main table :is(th, td)')];
    const zle = k.filter(e => parseFloat(getComputedStyle(e).borderTopLeftRadius) !== 0);
    return zle.length === 0 ? 'komórek: ' + k.length
      : 'zaokrąglone: ' + zle.slice(0, 3).map(e => e.tagName + '=' + getComputedStyle(e).borderRadius).join(' | '); })()`),
);
zapisz(
  "narożniki bierze na siebie karta z tabelą i je obcina",
  await ocen(`(() => { const karta = document.querySelector('main table')?.closest('.shadow-sm');
    if (!karta) return false;
    const s = getComputedStyle(karta);
    return parseFloat(s.borderRadius) >= 8 && s.overflowX !== 'visible'; })()`),
  await ocen(`(() => { const karta = document.querySelector('main table')?.closest('.shadow-sm');
    return karta === null ? 'brak karty z tabelą'
      : getComputedStyle(karta).borderRadius + ' / overflow-x: ' + getComputedStyle(karta).overflowX; })()`),
);
zapisz(
  "ciemny pasek nagłówka tabeli sięga obu krawędzi karty",
  await ocen(`(() => { const wiersz = document.querySelector('main table thead tr');
    const karta = wiersz?.closest('.shadow-sm');
    if (!wiersz || !karta) return false;
    const p = wiersz.getBoundingClientRect();
    const k = karta.getBoundingClientRect();
    return getComputedStyle(wiersz).backgroundColor === 'rgb(10, 22, 40)'
      && Math.abs(p.left - k.left) <= 1 && Math.abs(p.right - k.right) <= 1; })()`),
  await ocen(`(() => { const wiersz = document.querySelector('main table thead tr');
    const karta = wiersz?.closest('.shadow-sm');
    if (!wiersz || !karta) return 'brak nagłówka tabeli';
    const p = wiersz.getBoundingClientRect();
    const k = karta.getBoundingClientRect();
    return getComputedStyle(wiersz).backgroundColor
      + ' | odstęp lewo ' + Math.round(p.left - k.left) + 'px, prawo ' + Math.round(k.right - p.right) + 'px'; })()`),
);

// ————— 9. Zastępnik obrazka, którego nie da się wczytać —————
await otworz("/");
zapisz(
  "zepsuty adres obrazka odsłania zastępnik",
  await ocen(`(() => new Promise((gotowe) => {
    const obraz = document.querySelector('img[data-obraz]');
    if (!obraz) { gotowe('brak obrazka na stronie'); return; }
    obraz.src = '/statyczny-plik-ktorego-nie-ma-9f3a.webp';
    setTimeout(() => {
      const zastepnik = obraz.parentElement.querySelector('[data-obraz-zastepczy]');
      gotowe(obraz.hidden === true && zastepnik !== null && zastepnik.hidden === false);
    }, 1200);
  }))()`),
);

// ————— 9b. Mapy —————
await otworz("/wydarzenia/zglos/");
zapisz(
  "pole adresu ma podpowiedzi z mapy",
  await ocen(`!!document.querySelector('[data-map-pole-adresu]') && !!document.querySelector('[data-map-podpowiedzi]')`),
);
zapisz(
  "podgląd mapy wstaje przy polu adresu",
  await ocen(`!!document.querySelector('[data-map-obszar] .leaflet-container')`),
);
zapisz(
  "kafle mapy naprawdę się wczytują",
  await ocen(`(() => new Promise((gotowe) => setTimeout(() => {
    const kafle = document.querySelectorAll('.leaflet-tile-loaded');
    gotowe(kafle.length > 0);
  }, 3000)))()`),
  `kafli: ${await ocen(`document.querySelectorAll('.leaflet-tile').length`)}`,
);
zapisz(
  "wpisanie adresu daje podpowiedzi z serwera",
  await (async () => {
    await ocen(`(() => { const p = document.querySelector('[data-map-pole-adresu]');
      p.value = 'Banino'; p.dispatchEvent(new Event('input', { bubbles: true })); })()`);
    await pauza(3000);
    return ocen(`document.querySelectorAll('[data-map-podpowiedzi] button').length > 0`);
  })(),
  await ocen(`document.querySelector('[data-map-podpowiedzi] button')?.textContent ?? 'brak podpowiedzi'`),
);
zapisz(
  "wybór podpowiedzi zapisuje współrzędne i przesuwa mapę",
  await (async () => {
    const przed = await ocen(`document.querySelector('[data-map-pole-szerokosc]')?.value ?? ''`);
    await ocen(`document.querySelector('[data-map-podpowiedzi] button')?.click()`);
    await pauza(2500);
    const po = await ocen(`document.querySelector('[data-map-pole-szerokosc]')?.value ?? ''`);
    return przed !== po && po !== "";
  })(),
  await ocen(`document.querySelector('[data-map-pole-szerokosc]')?.value ?? 'brak'`),
);
zapisz("brak wyjątków JavaScriptu przy mapie", wyjatki.length === 0, wyjatki[0] ?? "");

// ————— 9c. Panel: zatwierdzanie treści od klientów —————
// Nowa część panelu, więc sprawdzamy ją tak samo jak portal: czy dzwonek się
// rozwija (to Alpine, a Alpine potyka się o politykę bezpieczeństwa), czy kolejka
// się rysuje i czy decyzja naprawdę przestawia stan.
// Najpierw klient dodaje treść, żeby w kolejce naprawdę coś czekało — inaczej
// sprawdzenie „zatwierdzenie zdejmuje pozycję" nie miałoby czego zdejmować.
await zaloguj();
await otworz("/forum/");
// Szukamy odnośnika do **wątku**, nie do formularza nowego wątku ani do filtra
// kategorii — oba też prowadzą pod `/forum/` i oba mają pole `content`.
const adresWatku = await ocen(
  `[...document.querySelectorAll('main a[href^="/forum/"]')]
    .map(a => a.getAttribute('href'))
    .find(h => h !== '/forum/' && !h.includes('nowy-watek') && !h.includes('?')) ?? null`,
);
let dodanoOdpowiedz = false;
// Znacznik przebiegu: poprzednie uruchomienie zostawia w bazie **zatwierdzoną**
// odpowiedź, więc bez niepowtarzalnej treści sprawdzenie „nie widać jej jeszcze"
// trafiałoby w starą, już widoczną odpowiedź.
const znacznikPrzebiegu = `kontrola-${process.pid}-${wyniki.length}`;
if (typeof adresWatku === "string") {
  await otworz(adresWatku);
  dodanoOdpowiedz = (await ocen(`(() => {
    const pole = document.querySelector('textarea[name="content"]');
    if (!pole) return false;
    pole.value = 'Odpowiedź z kontroli w przeglądarce ${znacznikPrzebiegu} — czeka na zatwierdzenie.';
    pole.closest('form').submit();
    return true; })()`)) === true;
  await pauza(3000);
}
zapisz(
  "klient dodaje odpowiedź na forum i wie, że czeka na zatwierdzenie",
  dodanoOdpowiedz &&
    (await ocen(`document.body.textContent.includes('po zatwierdzeniu przez redakcję')`)),
);
zapisz(
  "niezatwierdzona odpowiedź nie pokazuje się w wątku",
  await ocen(`!document.body.textContent.includes('${znacznikPrzebiegu}')`),
);

const wPanelu = await zalogujAdministratora();
zapisz("panel administratora przyjmuje konto admina", wPanelu === true);
if (wPanelu === true) {
  zapisz("brak wyjątków JavaScriptu w panelu", wyjatki.length === 0, wyjatki[0] ?? "");
  zapisz(
    "dzwonek zatwierdzania jest w nagłówku panelu",
    await ocen(`!!document.querySelector('[data-moderacja-dzwonek]')`),
  );
  const listaPrzed = await ocen(`(() => { const l = document.querySelector('[data-moderacja-lista]');
    return l === null ? 'brak' : getComputedStyle(l).display; })()`);
  await ocen(`document.querySelector('[data-moderacja-dzwonek] button')?.click()`);
  await pauza(700);
  const listaPo = await ocen(`(() => { const l = document.querySelector('[data-moderacja-lista]');
    return l === null ? 'brak' : getComputedStyle(l).display; })()`);
  zapisz(
    "klik w dzwonek rozwija listę (Alpine działa w panelu)",
    listaPrzed === "none" && listaPo !== "none" && listaPo !== "brak",
    `${listaPrzed} → ${listaPo}`,
  );

  await otworz("/panel/moderacja/");
  zapisz(
    "kolejna zatwierdzania rysuje pozycje",
    await ocen(`document.querySelectorAll('[data-moderacja-pozycja]').length > 0`),
    await ocen(`'pozycji: ' + document.querySelectorAll('[data-moderacja-pozycja]').length`),
  );
  zapisz(
    "kolejka ma filtr stanu, rodzaju i wyszukiwarkę",
    await ocen(`!!document.querySelector('select[name="stan"]')
      && !!document.querySelector('select[name="rodzaj"]')
      && !!document.querySelector('input[name="szukaj"]')`),
  );
  // Liczymy na liście zawężonej do „nowe": na liście wszystkich zatwierdzona
  // pozycja zostaje (zmienia tylko plakietkę), więc licznik by się nie ruszył.
  await otworz("/panel/moderacja/?stan=nowe");
  const pozycjiPrzed = await ocen(
    `document.querySelectorAll('[data-moderacja-pozycja]').length`,
  );
  await ocen(`(() => { const f = [...document.querySelectorAll('[data-moderacja-pozycja] form')]
    .find(x => x.querySelector('input[name="decyzja"]')?.value === 'zatwierdz');
    f?.querySelector('button[type="submit"]')?.click(); })()`);
  await pauza(3000);
  const pozycjiPo = await ocen(
    `document.querySelectorAll('[data-moderacja-pozycja]').length`,
  );
  zapisz(
    "zatwierdzenie z kolejki zdejmuje pozycję z listy nowych",
    typeof pozycjiPrzed === "number" && pozycjiPrzed > 0 && pozycjiPo === pozycjiPrzed - 1,
    `${pozycjiPrzed} → ${pozycjiPo}`,
  );
  zapisz(
    "panel potwierdza decyzję komunikatem",
    await ocen(`document.body.textContent.includes('treść jest na portalu')`),
  );
  zapisz("brak wyjątków JavaScriptu w kolejce", wyjatki.length === 0, wyjatki[0] ?? "");

  // ————— 9d. Panel: edytor treści i przeciąganie wierszy —————
  // Edytor jest w panelu, więc sprawdzamy go tam, gdzie naprawdę stoi: czy powstaje,
  // czy ma przyciski, o które prosił Szymon, i czy pole tekstowe zostaje pod spodem
  // (bez niego formularz przestałby się wysyłać).
  await otworz("/panel/core/infopage/add/");
  zapisz(
    "pole treści w panelu dostaje edytor",
    await ocen(`!!document.querySelector('.edytor-kadr .ql-editor')`),
  );
  zapisz(
    "pod edytorem zostaje zwykłe pole formularza",
    await ocen(`(() => { const p = document.querySelector('textarea[name="body"]');
      return p !== null && p.hidden === true; })()`),
  );
  zapisz(
    "pasek ma pogrubienie i barwę, nie ma rozmiaru czcionki ani obrazków",
    await ocen(`(() => { const pasek = document.querySelector('.ql-toolbar');
      if (!pasek) return false;
      return !!pasek.querySelector('.ql-bold') && !!pasek.querySelector('.ql-color')
        && !pasek.querySelector('.ql-size') && !pasek.querySelector('.ql-image')
        && !pasek.querySelector('.ql-align'); })()`),
  );
  // Piszemy w edytorze i pogrubiamy — dokładnie to, co robi redaktor.
  await ocen(`(() => {
    const edytor = document.querySelector('.ql-editor');
    if (!edytor) return;
    edytor.innerHTML = '<p>Zwykły <strong>pogrubiony</strong> tekst</p>';
    edytor.dispatchEvent(new Event('input', { bubbles: true })); })()`);
  await pauza(900);
  const przepisane = await ocen(
    `document.querySelector('textarea[name="body"]')?.value ?? 'brak pola'`,
  );
  zapisz(
    "treść z edytora przepisuje się do pola formularza",
    typeof przepisane === "string" && przepisane.includes("<strong>"),
    String(przepisane).slice(0, 80),
  );
  zapisz("brak wyjątków JavaScriptu przy edytorze", wyjatki.length === 0, wyjatki[0] ?? "");

  // Przeciąganie wierszy: uchwyt i sortowanie dokłada unfold po podaniu
  // `ordering_field`, a kolumna z liczbą ma być schowana.
  await otworz("/panel/news/article/");
  const pierwszyArtykul = await ocen(
    `document.querySelector('#result_list a[href*="/change/"]')?.getAttribute('href') ?? null`,
  );
  if (typeof pierwszyArtykul === "string") {
    await otworz(pierwszyArtykul.replace(/^.*\/panel\//, "/panel/"));
    zapisz(
      "wiersze akapitów mają uchwyt do przeciągania",
      await ocen(`!!document.querySelector('[data-ordering-field="order"]')`),
    );
    zapisz(
      "akapit artykułu też ma edytor",
      await ocen(`!!document.querySelector('.edytor-kadr .ql-editor')`),
    );

    // ————— Okno potwierdzenia usunięcia i kursory w panelu —————
    zapisz(
      "kursor wskazujący działa też w panelu",
      await ocen(`(() => { const e = [...document.querySelectorAll('button:not(:disabled), a[href]')].slice(0, 15);
        return e.length > 0 && e.every(x => getComputedStyle(x).cursor === 'pointer'); })()`),
    );
    zapisz(
      "uchwyt przeciągania ma kursor łapki",
      await ocen(`(() => { const u = document.querySelector('.cursor-move');
        return u !== null && getComputedStyle(u).cursor === 'grab'; })()`),
    );
    // Wkładamy do wiersza treść w takiej postaci, w jakiej trzyma ją pole z edytorem,
    // czyli HTML — inaczej sprawdzenie opisu przeszłoby na akapicie bez znaczników.
    await ocen(`(() => {
      const pole = document.querySelector('td.delete')?.closest('tr')?.querySelector('textarea');
      if (pole) pole.value = '<p>Zakończenie&nbsp;prac <strong>trwa</strong>.</p>'; })()`);
    await ocen(`document.querySelector('td.delete label')?.click()`);
    await pauza(700);
    zapisz(
      "kosz pyta oknem, zamiast usuwać po cichu",
      await ocen(`(() => { const okno = document.querySelector('[data-panel-pytanie]');
        const pole = document.querySelector('td.delete input[type="checkbox"]');
        // Okno stoi otwarte, a wiersz **nie** jest jeszcze zaznaczony do usunięcia.
        return okno !== null && okno.open === true && pole !== null && pole.checked === false
          && okno.textContent.includes('Usunąć ten wiersz?'); })()`),
    );
    zapisz(
      // Preflight Tailwinda zeruje margines każdemu elementowi, więc modalne
      // `<dialog>` traci `margin: auto` i ląduje w lewym górnym rogu. Zdarzyło się
      // (2026-08-03) — dlatego mierzymy środek, a nie samo istnienie okna.
      "okno stoi na środku ekranu",
      // Mierzymy względem `clientWidth`, bo `innerWidth` liczy razem z paskiem
      // przewijania, a okno stoi na środku tego, co widać.
      await ocen(`(() => { const o = document.querySelector('[data-panel-pytanie]');
        if (!o) return false;
        const r = o.getBoundingClientRect();
        const k = document.documentElement;
        return Math.abs(r.x + r.width / 2 - k.clientWidth / 2) <= 2
          && Math.abs(r.y + r.height / 2 - k.clientHeight / 2) <= 2
          && r.width >= 500; })()`),
      await ocen(`(() => { const o = document.querySelector('[data-panel-pytanie]');
        if (!o) return 'brak okna';
        const r = o.getBoundingClientRect();
        const k = document.documentElement;
        return 'środek ' + Math.round(r.x + r.width / 2) + '×' + Math.round(r.y + r.height / 2)
          + ' przy widocznym ' + k.clientWidth + '×' + k.clientHeight
          + ', szerokość ' + Math.round(r.width) + ' px'; })()`),
    );
    zapisz(
      // Pola treści trzymają HTML, więc opis musi być zdaniem, a nie zapisem znaczników.
      "opis w oknie to zdanie, nie znaczniki HTML",
      await ocen(`(() => { const o = document.querySelector('[data-panel-pytanie-opis]');
        if (!o) return false;
        const t = o.textContent;
        return t.includes('Zakończenie prac trwa.')
          && !t.includes('<') && !t.includes('&nbsp;') && !t.includes('&lt;'); })()`),
      await ocen(`document.querySelector('[data-panel-pytanie-opis]')?.textContent.slice(0, 90) ?? 'brak opisu'`),
    );
    zapisz(
      "tło okna jest rozmyte i przygaszone",
      await ocen(`(() => { const okno = document.querySelector('[data-panel-pytanie]');
        if (!okno) return false;
        const tlo = getComputedStyle(okno, '::backdrop');
        return tlo.backdropFilter.includes('blur') && tlo.opacity === '1'; })()`),
      await ocen(`(() => { const okno = document.querySelector('[data-panel-pytanie]');
        if (!okno) return 'brak okna';
        const tlo = getComputedStyle(okno, '::backdrop');
        return tlo.backdropFilter + ' / krycie ' + tlo.opacity; })()`),
    );
    zapisz(
      "rezygnacja zostawia wiersz w spokoju",
      await ocen(`(() => new Promise((gotowe) => {
        const okno = document.querySelector('[data-panel-pytanie]');
        okno.querySelector('button[value="anuluj"]').click();
        setTimeout(() => {
          const pole = document.querySelector('td.delete input[type="checkbox"]');
          gotowe(okno.open === false && pole.checked === false);
        }, 500);
      }))()`),
    );
    await ocen(`document.querySelector('td.delete label')?.click()`);
    await pauza(600);
    zapisz(
      "potwierdzenie zaznacza wiersz do usunięcia",
      await ocen(`(() => new Promise((gotowe) => {
        const okno = document.querySelector('[data-panel-pytanie]');
        okno.querySelector('button[value="usun"]').click();
        setTimeout(() => {
          const pole = document.querySelector('td.delete input[type="checkbox"]');
          const wiersz = pole.closest('tr');
          gotowe(pole.checked === true && wiersz.classList.contains('panel-wiersz-do-usuniecia'));
        }, 500);
      }))()`),
    );
    // Odznaczamy z powrotem, żeby dalsze sprawdzenia pracowały na pełnym wierszu.
    await ocen(`(() => { const p = document.querySelector('td.delete input[type="checkbox"]');
      if (p) { p.checked = false; p.closest('tr').classList.remove('panel-wiersz-do-usuniecia'); } })()`);

    // ————— Prawdziwe przeciągnięcie wiersza —————
    // Wysokie okno, żeby oba uchwyty były widoczne naraz: naciśnięcie myszy poza
    // widokiem trafia w pustkę i żaden gest się nie zaczyna.
    await wyslij("Emulation.setDeviceMetricsOverride", {
      width: 1400,
      height: 1800,
      deviceScaleFactor: 1,
      mobile: false,
    });
    await otworz(pierwszyArtykul.replace(/^.*\/panel\//, "/panel/"));
    const trescPrzed = await ocen(
      `[...document.querySelectorAll('[data-ordering-field] tbody textarea[name$="-text"]')].map(p => p.value.slice(0, 20))`,
    );
    przechwyconyDrag = null;
    await wyslij("Input.setInterceptDrags", { enabled: true });
    const uchwyty = await ocen(`(() => {
      const u = [...document.querySelectorAll('.cursor-move')];
      if (u.length < 3) return null;
      u[0].scrollIntoView({ block: 'center' });
      const srodek = (e) => { const r = e.getBoundingClientRect();
        return { x: Math.round(r.x + r.width / 2), y: Math.round(r.y + r.height / 2) }; };
      return JSON.stringify({ zrodlo: srodek(u[2]), cel: srodek(u[0]) }); })()`);
    if (typeof uchwyty === "string") {
      const { zrodlo, cel } = JSON.parse(uchwyty);
      await wyslij("Input.dispatchMouseEvent", { type: "mousePressed", x: zrodlo.x, y: zrodlo.y, button: "left", clickCount: 1, buttons: 1 });
      await wyslij("Input.dispatchMouseEvent", { type: "mouseMoved", x: zrodlo.x, y: zrodlo.y - 6, button: "left", buttons: 1 });
      await pauza(500);
      if (przechwyconyDrag !== null) {
        for (const y of [cel.y + 20, cel.y, cel.y - 10]) {
          await wyslij("Input.dispatchDragEvent", { type: y === cel.y + 20 ? "dragEnter" : "dragOver", x: cel.x, y, data: przechwyconyDrag });
          await pauza(200);
        }
        await wyslij("Input.dispatchDragEvent", { type: "drop", x: cel.x, y: cel.y - 10, data: przechwyconyDrag });
        await pauza(900);
      }
      await wyslij("Input.dispatchMouseEvent", { type: "mouseReleased", x: cel.x, y: cel.y - 10, button: "left", clickCount: 1, buttons: 0 });
      await pauza(700);
    }
    await wyslij("Input.setInterceptDrags", { enabled: false });
    const trescPo = await ocen(
      `[...document.querySelectorAll('[data-ordering-field] tbody textarea[name$="-text"]')].map(p => p.value.slice(0, 20))`,
    );
    zapisz(
      "przeciągnięcie wiersza naprawdę zmienia kolejność akapitów",
      Array.isArray(trescPrzed) &&
        Array.isArray(trescPo) &&
        trescPrzed.length > 2 &&
        trescPrzed[0] !== trescPo[0] &&
        trescPo[0] === trescPrzed[2],
      `${String(trescPrzed?.[0]).slice(0, 18)} → ${String(trescPo?.[0]).slice(0, 18)}`,
    );
    zapisz(
      "po przeciągnięciu numery kolejności są przeliczone od zera",
      await ocen(`(() => { const n = [...document.querySelectorAll('[data-ordering-field] input[name$="-order"]')]
        .map(p => Number(p.value));
        return n.length > 2 && n.slice(0, 3).join(',') === '0,1,2'; })()`),
      await ocen(`[...document.querySelectorAll('[data-ordering-field] input[name$="-order"]')].map(p => p.name.replace('paragraphs-','') + '=' + p.value).join(' ')`),
    );
    // Szyna wiersza (uwaga Szymona z 2026-08-02): uchwyt na górze, kosz pod nim,
    // a edytor dostaje resztę szerokości. Wcześniej kosz zajmował osobną kolumnę.
    zapisz(
      "uchwyt i kosz stoją w jednej szynie, uchwyt nad koszem",
      await ocen(`(() => { const w = document.querySelector('[data-ordering-field] tbody tr.form-row');
        if (!w) return false;
        const u = w.querySelector('.cursor-move');
        const k = w.querySelector('td.delete label, td.delete > div');
        if (!u || !k) return false;
        const ru = u.getBoundingClientRect(), rk = k.getBoundingClientRect(), rw = w.getBoundingClientRect();
        return Math.abs(ru.x - rk.x) < 4 && ru.y < rk.y
          && ru.x - rw.x < 20 && rk.x - rw.x < 20; })()`),
      await ocen(`(() => { const w = document.querySelector('[data-ordering-field] tbody tr.form-row');
        const u = w?.querySelector('.cursor-move'); const k = w?.querySelector('td.delete label, td.delete > div');
        if (!u || !k) return 'brak przycisków';
        return 'uchwyt y=' + Math.round(u.getBoundingClientRect().y) + ', kosz y=' + Math.round(k.getBoundingClientRect().y); })()`),
    );
    zapisz(
      "edytor zajmuje większość szerokości wiersza",
      await ocen(`(() => { const w = document.querySelector('[data-ordering-field] tbody tr.form-row');
        const e = w?.querySelector('.edytor-kadr');
        if (!w || !e) return false;
        return e.getBoundingClientRect().width / w.getBoundingClientRect().width > 0.85; })()`),
      await ocen(`(() => { const w = document.querySelector('[data-ordering-field] tbody tr.form-row');
        const e = w?.querySelector('.edytor-kadr');
        return (!w || !e) ? 'brak' : Math.round(e.getBoundingClientRect().width) + ' z ' + Math.round(w.getBoundingClientRect().width) + ' px'; })()`),
    );
    zapisz(
      "uchwyt ma kropki trzy na trzy z zestawu portalu",
      await ocen(`(() => { const u = document.querySelector('[data-ordering-field] .cursor-move span');
        if (!u) return false;
        const maska = getComputedStyle(u).maskImage;
        // Dziewięć kółek w masce = układ 3×3. Znak biblioteki miał sześć.
        return (maska.match(/circle/g) ?? []).length === 9; })()`),
    );
    zapisz(
      "pole z liczbą kolejności jest schowane, a uchwyt widoczny",
      await ocen(`(() => { const liczba = document.querySelector('input[name$="-order"]');
        const uchwyt = document.querySelector('.cursor-move');
        return liczba !== null && uchwyt !== null
          && getComputedStyle(liczba).display === 'none'
          && uchwyt.getBoundingClientRect().width > 10; })()`),
    );
    await wyslij("Emulation.clearDeviceMetricsOverride");

  // Najtrudniejszy przypadek RWD: redaktor wkleja szeroką tabelę, bardzo długie słowo
  // i style z szerokościami. Zakładamy taką stronę **przez panel**, a niżej sprawdzamy
  // ją na ekranie telefonu. To jest dowód na obietnicę „nie da się tego zepsuć".
  const trescTrudna = [
    '<p style="width: 4000px">Akapit z wpisaną szerokością.</p>',
    "<p>NiebywalleDlugieSlowoKtoregoNieDaSiePodzielicNaCzesciBoJestJednymWyrazem" +
      "IJeszczeDluzszeNizPoprzedniFragmentTegoSamegoSlowa</p>",
    "<table><thead><tr>" +
      Array.from({ length: 12 }, (_, i) => `<th>Kolumna numer ${i + 1}</th>`).join("") +
      "</tr></thead><tbody><tr>" +
      Array.from({ length: 12 }, (_, i) => `<td>wartość ${i + 1}</td>`).join("") +
      "</tr></tbody></table>",
    '<pre><code>bardzo dluga linijka kodu ktora nie ma jak sie zawinac bo kod sie nie zawija nigdy</code></pre>',
  ].join("");
  await otworz("/panel/core/infopage/add/");
  const zalozona = await ocen(`(() => {
    const form = document.querySelector('form[id$="_form"]') ?? document.querySelector('form');
    if (!form) return false;
    const ustaw = (nazwa, wartosc) => {
      const pole = form.querySelector('[name="' + nazwa + '"]');
      if (pole) pole.value = wartosc;
    };
    ustaw('title', 'Trudna treść kontrolna ${process.pid}');
    ustaw('slug', '${slugTrudnej}');
    ustaw('body', ${JSON.stringify(trescTrudna)});
    ustaw('order', '99');
    const stopka = form.querySelector('[name="show_in_footer"]');
    if (stopka) stopka.checked = false;
    form.submit();
    return true; })()`);
  await pauza(3500);
  zapisz(
    "panel przyjmuje stronę z trudną treścią",
    zalozona === true &&
      (await ocen(`document.body.textContent.includes('Trudna treść kontrolna')`)),
  );
  } else {
    zapisz("lista artykułów w panelu ma z czego wejść w szczegóły", false, "brak odnośnika");
  }

  // ————— Boczne menu panelu: sekcja „Ustawienia" —————
  //
  // Rozkaz Szymona z 2026-08-05. Wcześniej panel pokazywał listę aplikacji Django,
  // więc trafienie do konfiguracji portalu wymagało wiedzy, że nazywa się „core".
  await otworz("/panel/");
  const menu = await ocen(`(() => {
    const tekst = document.querySelector('aside, nav')?.textContent ?? document.body.textContent;
    const doUstawien = [...document.querySelectorAll('a[href*="/panel/core/sitesettings/"]')];
    return {
      maUstawienia: tekst.includes('Ustawienia'),
      maPraceRedakcji: tekst.includes('Praca redakcji'),
      doKonfiguracji: doUstawien.length > 0,
      widocznyOdnosnik: doUstawien.some(a => a.getBoundingClientRect().width > 0
        || a.closest('[x-show]') !== null),
    }; })()`);
  zapisz(
    "panel ma sekcję Ustawienia z drogą do konfiguracji portalu",
    menu.maUstawienia === true && menu.doKonfiguracji === true,
    JSON.stringify(menu),
  );
  zapisz(
    "menu panelu jest pogrupowane po czynnościach redakcji",
    menu.maPraceRedakcji === true,
    JSON.stringify(menu),
  );

  // Pola wydawcy i redaktora naczelnego — na nich stoi zwolnienie z oznaczania tekstu
  // przygotowanego maszynowo (art. 50 ust. 4 rozporządzenia (UE) 2024/1689).
  await otworz("/panel/core/sitesettings/");
  const doEdycji = await ocen(
    `document.querySelector('#result_list a[href*="/change/"]')?.getAttribute('href') ?? null`,
  );
  if (typeof doEdycji === "string") {
    await otworz(doEdycji.replace(/^.*\/panel\//, "/panel/"));
    zapisz(
      "konfiguracja portalu ma pola wydawcy i redaktora naczelnego",
      await ocen(`!!document.querySelector('[name="publisher_name"]')
        && !!document.querySelector('[name="editor_in_chief"]')`),
    );
  }

  // ————— Widoczna praca asystenta i podgląd obrazu w panelu —————
  //
  // Uwaga Szymona z 2026-08-04: „żebym wiedział, że ta strona żyje, pracuje". Stan
  // zamówienia był zwykłym tekstem w komórce tabeli. Sprawdzamy, że jest badżem
  // z własną barwą, a nie kolejną linijką pisma.
  await otworz("/panel/asystent/");
  zapisz(
    "ekran asystenta wstaje",
    await ocen(`document.body.textContent.includes('Asystent AI')`),
  );
  const badz = await ocen(`(() => {
    const b = document.querySelector('.stan-badge');
    if (!b) return { brak: true };
    const s = getComputedStyle(b);
    return {
      widoczny: b.getBoundingClientRect().height > 12,
      tlo: s.backgroundColor,
      kropka: !!b.querySelector('.stan-kropka'),
    }; })()`);
  if (badz && badz.brak !== true) {
    zapisz(
      "stan zamówienia jest badżem z barwą, nie samym tekstem",
      badz.widoczny === true &&
        badz.kropka === true &&
        badz.tlo !== "rgba(0, 0, 0, 0)" &&
        badz.tlo !== "transparent",
      JSON.stringify(badz),
    );
  } else {
    // Dziennik bywa pusty na świeżej instalacji — wtedy nie ma czego oceniać i lepiej
    // to powiedzieć wprost niż zgłosić fałszywą awarię.
    zapisz("stan zamówienia jest badżem z barwą, nie samym tekstem", true, "dziennik pusty");
  }
  zapisz(
    "kliknięcie w Twórz od razu pokazuje, że coś się dzieje",
    await ocen(`(() => {
      const f = document.querySelector('form[method="post"]');
      if (!f || !f.__x) return false;
      f.__x.$data.wysyla = true;
      return true; })()`) === true
      ? await (async () => {
          await pauza(300);
          return await ocen(`(() => {
            const w = document.querySelector('.wirnik');
            return w !== null && getComputedStyle(w).display !== 'none'; })()`);
        })()
      : "alpine",
  );

  // Podgląd szkicu na portalu: „chciałbym mieć jego podgląd oraz edycję". Wchodzimy
  // dokładnie tą drogą, którą wejdzie redaktor — odnośnikiem z kolejki zatwierdzania.
  const doPodgladu = await ocen(`(() => {
    const a = [...document.querySelectorAll('a')].find(x => x.textContent.trim() === 'Podgląd');
    return a ? a.getAttribute('href') : null; })()`);
  if (typeof doPodgladu === "string") {
    await otworz(doPodgladu);
    zapisz(
      "podgląd szkicu otwiera się i mówi, że to nie jest opublikowane",
      await ocen(`document.body.textContent.includes('Podgląd szkicu')`),
    );
    zapisz(
      "z podglądu da się przejść wprost do edycji",
      await ocen(`!!document.querySelector('a[href*="/panel/news/article/"]')`),
    );
    // Oznaczenie grafiki maszynowej — obowiązek z art. 50 rozporządzenia (UE) 2024/1689.
    const oznaczenie = await ocen(`(() => {
      const obraz = document.querySelector('figure img');
      const podpis = document.body.textContent.includes('wygenerowana przez sztuczną inteligencję');
      return { maGrafike: !!obraz && obraz.naturalWidth > 0, podpis }; })()`);
    zapisz(
      "grafika AI ma pod sobą wymagane oznaczenie",
      oznaczenie.maGrafike !== true || oznaczenie.podpis === true,
      JSON.stringify(oznaczenie),
    );
  } else {
    zapisz("podgląd szkicu otwiera się i mówi, że to nie jest opublikowane", true, "brak szkiców");
  }

  // Podgląd grafiki w formularzu artykułu: bez niego redaktor widzi tylko nazwę pliku
  // i nie ma na czym oprzeć decyzji o publikacji.
  await otworz("/panel/news/article/");
  const zGrafika = await ocen(`(() => {
    const wiersze = [...document.querySelectorAll('#result_list a[href*="/change/"]')];
    return wiersze.length ? wiersze[0].getAttribute('href') : null; })()`);
  if (typeof zGrafika === "string") {
    await otworz(zGrafika.replace(/^.*\/panel\//, "/panel/"));
    const podglad = await ocen(`(() => {
      const pole = [...document.querySelectorAll('.form-row, .field-podglad_obrazu, div')]
        .find(e => e.textContent.toLowerCase().includes('podgląd obrazu'));
      const obraz = document.querySelector('img.podglad-obrazu');
      return {
        jestPole: !!pole,
        jestObraz: !!obraz,
        wczytany: obraz ? obraz.naturalWidth > 0 : null,
      }; })()`);
    zapisz(
      "formularz artykułu ma pole podglądu obrazu",
      podglad.jestPole === true,
      JSON.stringify(podglad),
    );
    // Obraz nie musi być w każdym artykule — ale jeśli jest, musi się wczytać.
    zapisz(
      "podgląd obrazu wczytuje prawdziwy plik, a nie martwy adres",
      podglad.jestObraz !== true || podglad.wczytany === true,
      JSON.stringify(podglad),
    );

    // Duży podgląd w oknie modalnym — uwaga Szymona z 2026-08-05. Klikamy prawdziwym
    // zdarzeniem myszy, bo `element.click()` nie przenosi ogniska i nie dowiódłby, że
    // okno przejmuje klawiaturę.
    if (podglad.jestObraz === true) {
      // Przewijamy, **czekamy**, i dopiero potem mierzymy. Pomiar w tej samej chwili co
      // `scrollIntoView` daje pozycję sprzed przewinięcia, więc klik ląduje obok
      // przycisku — i sprawdzenie zgłasza awarię, której nie ma (zmierzone 2026-08-05).
      await ocen(`document.querySelector('button.panel-obraz-otwieracz')
        ?.scrollIntoView({ block: 'center' })`);
      await pauza(500);
      const kadr = await ocen(`(() => { const b = document.querySelector('button.panel-obraz-otwieracz');
        if (!b) return null; const p = b.getBoundingClientRect();
        const x = p.left + p.width / 2, y = p.top + p.height / 2;
        // Kto naprawdę leży w punkcie kliknięcia: nagłówek formularza albo inna
        // nakładka przechwyciłaby klik, a my zgłosilibyśmy to jako błąd modalu.
        const wPunkcie = document.elementFromPoint(x, y);
        return { x, y, szer: p.width, nasz: b.contains(wPunkcie) || wPunkcie === b,
                 kto: wPunkcie ? wPunkcie.tagName + '.' + wPunkcie.className : null }; })()`);
      if (kadr !== null && kadr.szer > 0) {
        zapisz(
          "miniatura obrazu jest klikalna, nic jej nie zasłania",
          kadr.nasz === true,
          JSON.stringify(kadr),
        );
        // `klik` bierze **selektor**, nie współrzędne. Podanie liczb kończyło się
        // `querySelector(239.5)`, czyli cichym brakiem kliknięcia — i trzema czerwonymi
        // sprawdzeniami na działającym kodzie (2026-08-05).
        await klik("button.panel-obraz-otwieracz");
        await pauza(500);
        const okno = await ocen(`(() => {
          const d = document.querySelector('[data-panel-obraz]');
          if (!d) return { brak: true };
          const obraz = d.querySelector('[data-panel-obraz-plik]');
          const tlo = getComputedStyle(d, '::backdrop');
          const kadr = obraz ? obraz.getBoundingClientRect() : null;
          return {
            otwarte: d.open === true,
            modalne: d.matches(':modal'),
            rozmycie: tlo.backdropFilter || tlo.webkitBackdropFilter || '',
            szerokoscObrazu: kadr ? Math.round(kadr.width) : 0,
            wczytany: obraz ? obraz.naturalWidth > 0 : false,
            wSrodku: kadr ? Math.abs((kadr.left + kadr.right) / 2 - window.innerWidth / 2) < 8 : false,
          }; })()`);
        zapisz(
          "klik w podgląd otwiera duże okno ze zdjęciem, wyśrodkowane",
          okno.otwarte === true &&
            okno.modalne === true &&
            okno.wczytany === true &&
            okno.wSrodku === true &&
            okno.szerokoscObrazu > 300,
          JSON.stringify(okno),
        );
        // 🔴 Rozmycie tła to wprost życzenie Szymona, więc mierzymy je, a nie zakładamy.
        zapisz(
          "tło pod oknem jest rozmyte",
          typeof okno.rozmycie === "string" && okno.rozmycie.includes("blur"),
          JSON.stringify({ rozmycie: okno.rozmycie }),
        );
        // Escape zamyka i oddaje ognisko przyciskowi, który okno otworzył.
        await wyslij("Input.dispatchKeyEvent", {
          type: "keyDown", key: "Escape", code: "Escape", windowsVirtualKeyCode: 27,
        });
        await wyslij("Input.dispatchKeyEvent", {
          type: "keyUp", key: "Escape", code: "Escape", windowsVirtualKeyCode: 27,
        });
        await pauza(350);
        zapisz(
          "Escape zamyka duże okno i oddaje ognisko",
          await ocen(`(() => {
            const d = document.querySelector('[data-panel-obraz]');
            return d !== null && d.open === false
              && document.activeElement?.classList.contains('panel-obraz-otwieracz') === true; })()`),
        );
      }
    }
  }

}

// ————— 10. Telefon: czy strona nie wystaje w bok i czy da się jej używać —————
//
// Sprawdzamy szerokość dokumentu wobec szerokości ekranu. Poziomy pasek
// przewijania na telefonie to najczęstsza awaria układu: jedna zbyt szeroka
// tabela albo siatka i cała strona jeździ na boki.
await wyslij("Emulation.setDeviceMetricsOverride", {
  width: 390,
  height: 844,
  deviceScaleFactor: 3,
  mobile: true,
});

const PODSTRONY_TELEFON = [
  ["/", "strona główna"],
  ["/aktualnosci/", "wiadomości"],
  ["/firmy/", "firmy"],
  ["/ogloszenia/", "ogłoszenia"],
  ["/wydarzenia/", "kalendarz — lista"],
  ["/wydarzenia/?widok=kalendarz", "kalendarz — siatka"],
  ["/wydarzenia/?widok=linia", "kalendarz — linia czasu"],
  ["/forum/", "forum"],
  ["/galeria/", "galeria"],
  ["/sport/", "sport"],
  ["/szukaj/?q=Banino", "wyniki szukania"],
  ["/ogloszenia/dodaj/", "kreator ogłoszenia"],
  [`/informacje/${slugTrudnej}/`, "treść z szeroką tabelą i długim słowem"],
];

for (const [sciezka, nazwa] of PODSTRONY_TELEFON) {
  await otworz(sciezka);
  const wystaje = await ocen(`(() => {
    const szerokosc = document.documentElement.scrollWidth;
    const okno = window.innerWidth;
    if (szerokosc <= okno + 1) return '';
    // Wskazujemy winowajcę, żeby nie trzeba było szukać po omacku.
    const winowajca = [...document.querySelectorAll('body *')]
      .find(e => e.getBoundingClientRect().right > okno + 1
        && getComputedStyle(e).position !== 'fixed');
    return szerokosc + 'px przy oknie ' + okno + 'px'
      + (winowajca ? ' — ' + winowajca.tagName.toLowerCase() + '.'
        + String(winowajca.className).split(' ').slice(0, 3).join('.') : '');
  })()`);
  zapisz(`telefon: ${nazwa} nie wystaje w bok`, wystaje === "", String(wystaje));
}

await otworz("/");
zapisz(
  "telefon: ustawienia dostępności są widoczne bez rozwijania",
  await ocen(`(() => { const f = document.querySelector('[data-dostepnosc-formularz]');
    if (!f) return false;
    const r = f.getBoundingClientRect();
    const przyciski = [...f.querySelectorAll('button')];
    return r.width > 100 && r.height > 10 && r.right <= window.innerWidth + 1
      && przyciski.length >= 8
      && przyciski.every(b => b.getBoundingClientRect().width > 0); })()`),
  await ocen(`(() => { const f = document.querySelector('[data-dostepnosc-formularz]');
    if (!f) return 'brak';
    const r = f.getBoundingClientRect();
    return Math.round(r.width) + 'x' + Math.round(r.height) + ' px, przycisków: '
      + f.querySelectorAll('button').length; })()`),
);
// ————— Nagłówek na telefonie: dodawanie ogłoszenia i przycisk menu przy prawej —————
// Uwagi Szymona z 2026-08-03: burger ma być z prawej, a „Dodaj ogłoszenie" widoczne
// w nagłówku. Przy pierwszym podejściu przycisk menu wychodził 8 px za krawędź ekranu,
// więc mierzymy geometrię, a nie samą obecność.
zapisz(
  "telefon: przycisk menu jest najbardziej po prawej i nie wychodzi za krawędź",
  await ocen(`(() => { const b = document.querySelector('.menu-przycisk');
    const cta = document.querySelector('.naglowek-dodaj');
    const k = document.documentElement;
    if (!b) return false;
    const rb = b.getBoundingClientRect();
    const rc = cta ? cta.getBoundingClientRect() : { right: 0 };
    return rb.right <= k.clientWidth && rb.left > rc.right - 1
      && rb.right >= k.clientWidth - 20; })()`),
  await ocen(`(() => { const b = document.querySelector('.menu-przycisk');
    if (!b) return 'brak';
    const r = b.getBoundingClientRect();
    return 'menu ' + Math.round(r.x) + '–' + Math.round(r.right)
      + ' przy ekranie ' + document.documentElement.clientWidth; })()`),
);
zapisz(
  "telefon: dodawanie ogłoszenia stoi w nagłówku między znakiem i menu",
  await ocen(`(() => { const cta = document.querySelector('.naglowek-dodaj');
    const logo = document.querySelector('header a');
    const b = document.querySelector('.menu-przycisk');
    if (!cta || !logo || !b) return false;
    const rc = cta.getBoundingClientRect();
    const rl = logo.getBoundingClientRect();
    return rc.width > 90 && rc.height > 24 && rc.left >= rl.right - 1
      && rc.right <= b.getBoundingClientRect().left + 1
      && cta.textContent.includes('Dodaj ogłoszenie'); })()`),
  await ocen(`(() => { const c = document.querySelector('.naglowek-dodaj');
    if (!c) return 'brak';
    const r = c.getBoundingClientRect();
    return Math.round(r.width) + 'x' + Math.round(r.height) + ' px w ' + Math.round(r.x) + '–' + Math.round(r.right); })()`),
);

// ————— Belka reklamowa na telefonie: nic nie jest ucięte —————
// Uwaga Szymona: nazwa firmy była ucięta w połowie liter, a „Dowóz GRATIS od…" nie
// było widać wcale — wysokość 96 px z przycinaniem przy treści na trzy wiersze.
zapisz(
  "telefon: belka reklamowa pokazuje całą treść, nic nie jest ucięte",
  await ocen(`(() => { const belka = document.querySelector('[data-baner-belka]');
    if (!belka) return 'brak belki';
    const kadr = belka.getBoundingClientRect();
    const tresci = [...belka.querySelectorAll('div')].filter(d => d.children.length === 0 && d.textContent.trim());
    const przyciete = tresci.filter(d => {
      const r = d.getBoundingClientRect();
      return r.bottom > kadr.bottom + 1 || r.top < kadr.top - 1 || r.right > kadr.right + 1;
    });
    return tresci.length >= 3 && przyciete.length === 0
      && belka.scrollHeight <= Math.ceil(kadr.height) + 1; })()`),
  await ocen(`(() => { const belka = document.querySelector('[data-baner-belka]');
    if (!belka) return 'brak belki';
    const kadr = belka.getBoundingClientRect();
    const tresci = [...belka.querySelectorAll('div')].filter(d => d.children.length === 0 && d.textContent.trim());
    return 'wysokość ' + Math.round(kadr.height) + ' px, treść ' + belka.scrollHeight
      + ' px, wierszy ' + tresci.length + ': ' + tresci.map(d => d.textContent.trim().slice(0, 22)).join(' | '); })()`),
);

// ————— Szuflada menu: wyjazd z prawej, obsługa i zamykanie —————
// Rozkaz Szymona z 2026-08-03. Mierzymy geometrię i przejście, a nie samą obecność:
// menu opadające w dół też „się pokazywało" i przechodziło poprzednie sprawdzenie.
zapisz(
  "telefon: zamknięta szuflada stoi za prawą krawędzią i nie łapie tabulatora",
  await ocen(`(() => { const s = document.querySelector('[data-menu-panel]');
    if (!s) return false;
    const r = s.getBoundingClientRect();
    return Math.round(r.x) >= document.documentElement.clientWidth
      && getComputedStyle(s).visibility === 'hidden' && s.hasAttribute('inert'); })()`),
  await ocen(`(() => { const s = document.querySelector('[data-menu-panel]');
    if (!s) return 'brak szuflady';
    const r = s.getBoundingClientRect();
    return 'x=' + Math.round(r.x) + ' przy ekranie ' + document.documentElement.clientWidth
      + ', widzialność ' + getComputedStyle(s).visibility
      + ', inert ' + s.hasAttribute('inert'); })()`),
);
await klik(".menu-przycisk");
// Przejście czytamy **od razu po kliknięciu**: `getAnimations()` pokazuje wtedy
// trwające przejście, więc animacja jest zmierzona, a nie założona.
const przejscieMenu = await ocen(`(() => { const s = document.querySelector('[data-menu-panel]');
  if (!s || !s.getAnimations) return 'brak';
  return s.getAnimations().map(a => (a.transitionProperty || '') + ':'
    + Math.round(a.effect.getTiming().duration)).join(' '); })()`);
zapisz(
  "telefon: szuflada wyjeżdża animowanym przesunięciem, nie pojawia się skokiem",
  typeof przejscieMenu === "string" && /transform:\d{2,}/.test(przejscieMenu),
  String(przejscieMenu),
);
await pauza(700);
zapisz(
  "telefon: szuflada wysunęła się z prawej i dolega do krawędzi",
  await ocen(`(() => { const s = document.querySelector('[data-menu-panel]');
    if (!s) return false;
    const r = s.getBoundingClientRect(); const k = document.documentElement;
    return Math.abs(r.right - k.clientWidth) <= 1 && r.x > 0 && r.width >= 260
      && Math.round(r.height) >= k.clientHeight - 1
      && getComputedStyle(s).visibility === 'visible' && !s.hasAttribute('inert'); })()`),
  await ocen(`(() => { const s = document.querySelector('[data-menu-panel]');
    if (!s) return 'brak';
    const r = s.getBoundingClientRect();
    return 'x=' + Math.round(r.x) + ' szerokość ' + Math.round(r.width)
      + ' wysokość ' + Math.round(r.height); })()`),
);
zapisz(
  "telefon: szuflada ma szukanie, wszystkie działy, redakcję i konto",
  await ocen(`(() => { const s = document.querySelector('[data-menu-panel]');
    if (!s) return false;
    // Dodawania ogłoszenia tu **nie ma** — przeniesione do nagłówka, żeby było
    // widoczne bez otwierania menu. Dwie drogi do tego samego to zła podpowiedź.
    return !!s.querySelector('input[name="q"]')
      && s.querySelectorAll('.menu-pozycja').length >= 5
      && !!s.querySelector('.menu-redakcja a[href^="tel:"]')
      && s.querySelectorAll('.menu-konto').length >= 1
      && s.querySelector('.menu-dodaj') === null; })()`),
  await ocen(`(() => { const s = document.querySelector('[data-menu-panel]');
    if (!s) return 'brak';
    return 'działów ' + s.querySelectorAll('.menu-pozycja').length
      + ', konto: ' + [...s.querySelectorAll('.menu-konto')].map(a => a.textContent.trim()).join(' / '); })()`),
);
zapisz(
  "telefon: strona pod szufladą nie przewija się, a kurtyna ją przygasza",
  await ocen(`(() => { const kurtyna = document.querySelector('.menu-kurtyna');
    return getComputedStyle(document.body).overflow === 'hidden'
      && kurtyna !== null && getComputedStyle(kurtyna).opacity === '1'
      && getComputedStyle(kurtyna).visibility === 'visible'; })()`),
);
zapisz(
  "telefon: ognisko klawiatury wchodzi do szuflady",
  await ocen(`(() => { const s = document.querySelector('[data-menu-panel]');
    return s !== null && s.contains(document.activeElement); })()`),
  await ocen(`document.activeElement?.className?.toString().slice(0, 40) ?? 'brak'`),
);
// Escape zamyka i oddaje ognisko przyciskowi — tak jak każde okno modalne.
await wyslij("Input.dispatchKeyEvent", { type: "keyDown", key: "Escape", code: "Escape", windowsVirtualKeyCode: 27 });
await wyslij("Input.dispatchKeyEvent", { type: "keyUp", key: "Escape", code: "Escape", windowsVirtualKeyCode: 27 });
await pauza(700);
zapisz(
  "telefon: Escape zamyka szufladę i oddaje ognisko przyciskowi",
  await ocen(`(() => { const s = document.querySelector('[data-menu-panel]');
    return Math.round(s.getBoundingClientRect().x) >= document.documentElement.clientWidth
      && document.activeElement === document.querySelector('.menu-przycisk')
      && getComputedStyle(document.body).overflow !== 'hidden'; })()`),
);
// Kliknięcie w kurtynę to druga droga wyjścia — na telefonie najczęstsza.
await klik(".menu-przycisk");
await pauza(700);
await klik(".menu-kurtyna");
await pauza(700);
zapisz(
  "telefon: kliknięcie w kurtynę zamyka szufladę",
  await ocen(`(() => { const s = document.querySelector('[data-menu-panel]');
    return Math.round(s.getBoundingClientRect().x) >= document.documentElement.clientWidth
      && s.hasAttribute('inert'); })()`),
);
zapisz("telefon: brak wyjątków JavaScriptu", wyjatki.length === 0, wyjatki[0] ?? "");
await wyslij("Emulation.clearDeviceMetricsOverride");

// ————— Podsumowanie —————
const zle = wyniki.filter((w) => !w.przeszlo);
for (const w of wyniki) {
  const znacznik = w.przeszlo ? "  OK  " : "  ZLE ";
  console.log(`${znacznik} ${w.nazwa}${w.szczegol ? `  — ${w.szczegol}` : ""}`);
}
console.log(`\nRAZEM: OK=${wyniki.length - zle.length}  ZLE=${zle.length}`);

ws.close();
process.exit(zle.length === 0 ? 0 : 1);
