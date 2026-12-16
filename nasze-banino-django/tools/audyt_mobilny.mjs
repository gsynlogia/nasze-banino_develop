/**
 * Audyt czytelności na telefonie — w prawdziwej przeglądarce, strona po stronie.
 *
 * Powstało po wpadce z belką reklamową (2026-08-03): baner „Pizzeria Bella Banino"
 * miał wysokość wpisaną na sztywno i przycinanie, więc na telefonie nazwa firmy była
 * ucięta w połowie liter, a „Dowóz GRATIS od 40 zł" nie było widać wcale. Szymon
 * zauważył to na ekranie, a żadne z narzędzi tego nie widziało — bo żadne nie mierzyło
 * **czy treść mieści się w swoim pudełku**.
 *
 * Narzędzie szuka pięciu rzeczy, każdej pomiarem, a nie na oko:
 *
 *  1. treść ucięta przez przycinanie (`overflow: hidden` przy treści wyższej lub
 *     szerszej niż pudełko) — dokładnie przypadek belki reklamowej,
 *  2. element wychodzący za prawą krawędź ekranu,
 *  3. napis mniejszy niż 11 px po przeliczeniu — na telefonie nieczytelny,
 *  4. element klikalny mniejszy niż 24 px w którymkolwiek wymiarze — tyle wymaga
 *     WCAG 2.5.8 (Target Size Minimum), a palcem trudno trafić w mniejszy,
 *  5. napis nachodzący na inny napis.
 *
 * Świadome ucięcia (`line-clamp` w zajawkach, tor przewijania pilnych wiadomości,
 * pudełka z własnym przewijaniem) są pomijane — one przycinają celowo.
 *
 * Uruchomienie (Chrome z otwartym portem protokołu):
 *   node tools/audyt_mobilny.mjs https://naszebanino.syn.test 9222 [szerokość]
 *
 * Kod wyjścia 1, gdy cokolwiek znaleziono — nadaje się do potoku wdrożeniowego.
 */

const BAZA = (process.argv[2] ?? "https://naszebanino.syn.test").replace(/\/$/, "");
const PORT = process.argv[3] ?? "9222";
const SZEROKOSC = Number(process.argv[4] ?? 390);

const cele = await (await fetch(`http://127.0.0.1:${PORT}/json/list`)).json();
const strona = cele.find((c) => c.type === "page");
if (!strona) {
  console.error("Nie znalazłem strony do podłączenia. Czy Chrome działa z --remote-debugging-port?");
  process.exit(1);
}
const ws = new WebSocket(strona.webSocketDebuggerUrl);
let id = 0;
const czekajace = new Map();
ws.addEventListener("message", (e) => {
  const w = JSON.parse(e.data);
  if (w.id !== undefined && czekajace.has(w.id)) {
    czekajace.get(w.id)(w);
    czekajace.delete(w.id);
  }
});
const wyslij = (metoda, params = {}) =>
  new Promise((r) => {
    const mid = ++id;
    czekajace.set(mid, r);
    ws.send(JSON.stringify({ id: mid, method: metoda, params }));
  });
const ocen = async (wyrazenie) =>
  (await wyslij("Runtime.evaluate", { expression: wyrazenie, returnByValue: true })).result?.result
    ?.value;
const pauza = (ms) => new Promise((r) => setTimeout(r, ms));

/** Kod wykonywany na stronie. Zwraca listę znalezisk jako tekst JSON. */
const BADANIE = `(() => {
  const MIN_PISMO = 11;
  // WCAG 2.5.8 (Target Size Minimum) mówi o 24×24 px. Poniżej tego zgłaszamy;
  // wyżej to już kwestia wygody, nie dostępności.
  const MIN_DOTYK = 24;
  const znaleziska = [];
  const ekran = document.documentElement.clientWidth;

  const opis = (e) => {
    const klasa = typeof e.className === 'string' ? e.className.split(/\\s+/).slice(0, 3).join('.') : '';
    const tekst = (e.textContent || '').replace(/\\s+/g, ' ').trim().slice(0, 42);
    return e.tagName.toLowerCase() + (klasa ? '.' + klasa : '') + (tekst ? ' „' + tekst + '"' : '');
  };
  const widoczny = (e, s) => {
    const r = e.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'
      && Number(s.opacity) > 0.05;
  };
  // Miejsca, które celowo wychodzą poza pudełko albo poza ekran:
  //  · tor pilnych wiadomości — przesuwana wstęga, z definicji szersza niż ekran,
  //  · tekst tylko dla czytników ekranu (klasa sr-only) — pudełko 1×1 px to jego
  //    sposób działania, nie usterka,
  //  · mapa i kalendarz — rysują własne warstwy poza kadrem,
  //  · treść redakcyjna (klasa tresc) — ma własne pudełka z przewijaniem.
  const POZA_AUDYTEM = '.ticker-track, .ticker-group, .sr-only, .tresc, .fc, .leaflet-container';
  const celowe = (e, s) => {
    if (e.matches(POZA_AUDYTEM) || e.closest(POZA_AUDYTEM)) return true;
    // Kadr paska pilnych wiadomości przycina celowo — w środku jedzie wstęga
    // szersza niż ekran i to jest cała jego robota.
    if (e.querySelector('.ticker-track')) return true;
    if (s.webkitLineClamp && s.webkitLineClamp !== 'none') return true;
    // Skrócenie wielokropkiem widać na ekranie i to jest jego sens — czytelnik wie,
    // że napis jest dłuższy. Pasek na linii czasu ma do tego pełną nazwę w podpowiedzi.
    if (s.textOverflow === 'ellipsis') return true;
    if (/(auto|scroll)/.test(s.overflowX + s.overflowY)) return true;
    return false;
  };

  const wszystkie = [...document.querySelectorAll('body *')];

  for (const e of wszystkie) {
    const s = getComputedStyle(e);
    if (!widoczny(e, s)) continue;
    if (celowe(e, s)) continue;
    const r = e.getBoundingClientRect();

    // 1. Treść ucięta przycinaniem.
    const przycina = /(hidden|clip)/.test(s.overflowY) || /(hidden|clip)/.test(s.overflowX);
    if (przycina) {
      const nadwyzkaY = e.scrollHeight - e.clientHeight;
      const nadwyzkaX = e.scrollWidth - e.clientWidth;
      if ((nadwyzkaY > 2 || nadwyzkaX > 2) && (e.textContent || '').trim()) {
        znaleziska.push({ rodzaj: 'ucieta-tresc', el: opis(e),
          szczegol: 'nadwyżka ' + Math.round(nadwyzkaX) + '×' + Math.round(nadwyzkaY) + ' px, pudełko '
            + Math.round(e.clientWidth) + '×' + Math.round(e.clientHeight) });
      }
    }

    // 2. Wyjście za prawą krawędź ekranu. Element w pudełku z przewijaniem
    //    w poziomie wychodzi poza ekran celowo — po to jest to przewijanie
    //    (paski filtrów w kalendarzu, tabela ligowa).
    let wPrzewijaku = false;
    for (let rodzic = e.parentElement; rodzic && rodzic !== document.body; rodzic = rodzic.parentElement) {
      if (/(auto|scroll)/.test(getComputedStyle(rodzic).overflowX)) { wPrzewijaku = true; break; }
    }
    if (!wPrzewijaku && r.right > ekran + 1 && r.width < ekran * 3 && s.position !== 'fixed') {
      znaleziska.push({ rodzaj: 'wystaje-w-bok', el: opis(e),
        szczegol: 'prawa krawędź ' + Math.round(r.right) + ' przy ekranie ' + ekran });
    }

    // 3. Za małe pismo — liczymy tylko elementy z własnym tekstem.
    const maWlasnyTekst = [...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim());
    if (maWlasnyTekst) {
      const px = parseFloat(s.fontSize);
      if (px > 0 && px < MIN_PISMO) {
        znaleziska.push({ rodzaj: 'za-male-pismo', el: opis(e), szczegol: px.toFixed(1) + ' px' });
      }
    }

    // 4. Za mały element klikalny — z dwoma wyjątkami, które WCAG 2.5.8 podaje wprost:
    //    · pole wyboru w etykiecie: klikalna jest cała etykieta, więc ona jest celem,
    //    · odnośnik wpleciony w zdanie: nie da się go powiększyć bez rozerwania zdania.
    const klikalny = e.matches('a[href], button:not(:disabled), input[type=checkbox], input[type=radio], summary');
    if (klikalny) {
      const etykieta = e.closest('label');
      const cel = etykieta !== null ? etykieta.getBoundingClientRect() : r;
      const rodzic = e.parentElement;
      const wZdaniu = e.matches('a[href]') && rodzic !== null
        && rodzic.textContent.trim().length > (e.textContent || '').trim().length + 3;
      if (!wZdaniu && (cel.width < MIN_DOTYK || cel.height < MIN_DOTYK)) {
        znaleziska.push({ rodzaj: 'maly-cel-dotyku', el: opis(e),
          szczegol: Math.round(cel.width) + '×' + Math.round(cel.height) + ' px'
            + (etykieta !== null ? ' (etykieta)' : '') });
      }
    }
  }

  // 5. Napisy nachodzące na siebie. Bierzemy liście z tekstem i sprawdzamy przecięcia
  //    tylko między elementami, z których żaden nie jest przodkiem drugiego.
  const napisy = wszystkie.filter((e) => {
    const s = getComputedStyle(e);
    if (!widoczny(e, s)) return false;
    if (celowe(e, s)) return false;
    if (s.position === 'absolute' || s.position === 'fixed') return false;
    // Element wpleciony w zdanie i złamany na dwie linijki ma prostokąt będący sumą
    // linijek — taki prostokąt nachodzi na sąsiada, choć litery się nie stykają.
    // Do porównania bierzemy tylko elementy zajmujące jedną linijkę.
    if (e.getClientRects().length !== 1) return false;
    return [...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim());
  }).slice(0, 400);
  for (let i = 0; i < napisy.length; i += 1) {
    for (let j = i + 1; j < napisy.length; j += 1) {
      const a = napisy[i], b = napisy[j];
      if (a.contains(b) || b.contains(a)) continue;
      const ra = a.getBoundingClientRect(), rb = b.getBoundingClientRect();
      const wspolneX = Math.min(ra.right, rb.right) - Math.max(ra.left, rb.left);
      const wspolneY = Math.min(ra.bottom, rb.bottom) - Math.max(ra.top, rb.top);
      if (wspolneX > 6 && wspolneY > 6) {
        znaleziska.push({ rodzaj: 'napisy-na-sobie', el: opis(a),
          szczegol: 'nachodzi na ' + opis(b) + ' na ' + Math.round(wspolneX) + '×' + Math.round(wspolneY) + ' px' });
      }
    }
  }

  return JSON.stringify(znaleziska);
})()`;

await new Promise((r) => ws.addEventListener("open", r));
await wyslij("Runtime.enable");
await wyslij("Page.enable");
await wyslij("Network.enable");
await wyslij("Network.setCacheDisabled", { cacheDisabled: true });
await wyslij("Emulation.setDeviceMetricsOverride", {
  width: SZEROKOSC,
  height: 844,
  deviceScaleFactor: 1,
  mobile: true,
});

const otworz = async (adres, czekaj = 2600) => {
  await wyslij("Page.navigate", { url: adres });
  await pauza(czekaj);
};

// Zgoda na ciasteczka zasłania stronę — przyjmujemy ją raz, jak każdy użytkownik.
await otworz(`${BAZA}/`, 3000);
await ocen(`document.querySelector('button[name="akceptuj_wszystkie"]')?.click()`);
await pauza(1800);

/** Zbiera adresy z podanych stron zasiewu — audyt ma objąć też podstrony szczegółów. */
const ZASIEW = [
  "/",
  "/wiadomosci/",
  "/sport/",
  "/firmy/",
  "/ogloszenia/",
  "/wydarzenia/",
  "/forum/",
  "/galeria/",
  "/szukaj/?q=banino",
  "/konto/zaloguj/",
  "/konto/rejestracja/",
  "/ogloszenia/dodaj/",
  "/wydarzenia/?widok=siatka",
  "/wydarzenia/?widok=linia",
];

const adresy = new Set(ZASIEW.map((s) => BAZA + s));
for (const zasiew of ZASIEW.slice(0, 9)) {
  await otworz(BAZA + zasiew);
  const zebrane = await ocen(`JSON.stringify([...document.querySelectorAll('main a[href]')]
    .map(a => a.href)
    .filter(h => h.startsWith(${JSON.stringify(BAZA)}))
    .filter(h => !h.includes('#') && !h.includes('wyloguj'))
    .slice(0, 60))`);
  for (const adres of JSON.parse(zebrane ?? "[]")) {
    adresy.add(adres);
  }
}

// Panel klienta jest tylko po zalogowaniu, a Szymon korzysta z niego na telefonie
// tak samo jak z portalu — bez tego audyt pomijałby połowę tego, co widzi klient.
const PANEL_KLIENTA = [
  "/konto/",
  "/konto/ogloszenia/",
  "/konto/dane/",
];
await otworz(`${BAZA}/konto/zaloguj/`);
await ocen(`(() => { const haslo = document.querySelector('input[name="password"]');
  if (!haslo) return;
  haslo.closest('form').querySelector('input[name="username"]').value = 'klient.demo';
  haslo.value = 'Banino2026!klient';
  haslo.closest('form').submit(); })()`);
await pauza(3000);
const zalogowany = await ocen(`!!document.querySelector('form[action*="wyloguj"]')`);
if (zalogowany === true) {
  for (const sciezka of PANEL_KLIENTA) {
    adresy.add(BAZA + sciezka);
  }
} else {
  console.log("⚠ nie udało się zalogować klienta — panel klienta poza audytem\n");
}

const lista = [...adresy].slice(0, 64);
console.log(`Audyt na szerokości ${SZEROKOSC} px — ${lista.length} podstron`);
console.log(`Panel klienta: ${zalogowany === true ? "w audycie" : "POMINIĘTY"}\n`);

const wszystkieZnaleziska = [];
for (const adres of lista) {
  await otworz(adres);
  const wynik = await ocen(BADANIE);
  const znaleziska = JSON.parse(typeof wynik === "string" ? wynik : "[]");
  if (znaleziska.length > 0) {
    // Ten sam element powtarza się w siatce kafelków — pokazujemy raz, z liczbą.
    const zwiniete = new Map();
    for (const z of znaleziska) {
      const klucz = `${z.rodzaj}|${z.el}|${z.szczegol}`;
      zwiniete.set(klucz, (zwiniete.get(klucz) ?? 0) + 1);
    }
    console.log(`── ${adres.replace(BAZA, "") || "/"} — ${znaleziska.length}`);
    for (const [klucz, ile] of zwiniete) {
      const [rodzaj, el, szczegol] = klucz.split("|");
      console.log(`   ${rodzaj.padEnd(16)} ${el}  [${szczegol}]${ile > 1 ? ` ×${ile}` : ""}`);
    }
    wszystkieZnaleziska.push(...znaleziska.map((z) => ({ ...z, adres })));
  }
}

const poRodzaju = new Map();
for (const z of wszystkieZnaleziska) {
  poRodzaju.set(z.rodzaj, (poRodzaju.get(z.rodzaj) ?? 0) + 1);
}

// Zestawienie bez powtórzeń: ten sam element wraca na każdej podstronie (stopka,
// nagłówek), więc do naprawy liczy się lista **różnych** znalezisk, nie ich suma.
console.log("\n════ RÓŻNE ZNALEZISKA (do naprawy) ════");
const rozne = new Map();
for (const z of wszystkieZnaleziska) {
  const klucz = `${z.rodzaj}|${z.el}|${z.szczegol}`;
  const wpis = rozne.get(klucz) ?? { ...z, strony: new Set() };
  wpis.strony.add(z.adres.replace(BAZA, "") || "/");
  rozne.set(klucz, wpis);
}
const kolejnosc = ["ucieta-tresc", "wystaje-w-bok", "napisy-na-sobie", "za-male-pismo", "maly-cel-dotyku"];
for (const rodzaj of kolejnosc) {
  const wpisy = [...rozne.values()].filter((w) => w.rodzaj === rodzaj);
  if (wpisy.length === 0) continue;
  console.log(`\n${rodzaj} — ${wpisy.length} różnych:`);
  for (const w of wpisy) {
    const gdzie = w.strony.size > 3 ? `${w.strony.size} podstron` : [...w.strony].join(", ");
    console.log(`  · ${w.el}\n      [${w.szczegol}]  (${gdzie})`);
  }
}

console.log("\nRAZEM wystąpień:", wszystkieZnaleziska.length, "| różnych:", rozne.size);
for (const [rodzaj, ile] of [...poRodzaju].sort((a, b) => b[1] - a[1])) {
  console.log(`  ${rodzaj}: ${ile}`);
}

ws.close();
process.exit(wszystkieZnaleziska.length === 0 ? 0 : 1);
