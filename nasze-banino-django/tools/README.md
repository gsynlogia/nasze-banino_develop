# Narzędzia kontroli portalu

Nie są częścią aplikacji — uruchamia się je ręcznie, przy działającym serwerze
deweloperskim pod adresem `https://naszebanino.syn.test`.

Portal jest w całości w Django. Szablon React, z którego przenoszono wygląd,
został usunięty 2026-08-02 razem z dwoma skryptami, które porównywały klasy
Tailwind widok po widoku (`porownaj_wyglad.py`, `porownaj_wyglad_stany.py`).
Ich rolę przejmuje kontrola w prawdziwej przeglądarce: tamte czytały HTML i nie
uruchamiały JavaScriptu, więc raz przepuściły portal, którego w ogóle nie dało się
kliknąć. Archiwalna kopia szablonu leży w `Banino community website design.zip`
w katalogu głównym projektu.

## 🔴 Kontrola w prawdziwej przeglądarce — `sprawdz_w_przegladarce.mjs`

Wchodzi na stronę Chrome'em i klika. To jedyna kontrola, która widzi to, co widzi
człowiek: wyliczony styl, działający JavaScript, prawdziwy `:hover`.

```bash
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" \
  --headless=new --disable-gpu --remote-debugging-port=9222 \
  --user-data-dir=/tmp/chrome_banino --no-first-run about:blank &
node tools/sprawdz_w_przegladarce.mjs https://naszebanino.syn.test 9222
# albo na wdrożonym środowisku:
node tools/sprawdz_w_przegladarce.mjs https://naszebanino.synlogia.dev 9222
```

Sprawdza (kod wyjścia 1 przy pierwszej wpadce):

- czy Alpine wstaje i czy nie ma wyjątków JavaScriptu na żadnej z odwiedzanych stron,
- czy `x-show` naprawdę ukrywa, czy dźwignie zgody na ciasteczka **przesuwają się**
  i mają czytelne kolory (zielona = zgoda, czerwona = odmowa) i czy zapisują wybór,
- czy zakładki w kreatorze ogłoszenia przełączają treść i wysyłaną wartość trybu,
- czy ikony stoją **w linii z tekstem** (to widać tylko po wyliczonym styl(u), nie w HTML-u),
- panel dostępności: czy motyw ciemny przełącza się bez przeładowania, czy **tło naprawdę
  ciemnieje**, czy większy tekst naprawdę rośnie, czy ustawienia przeżywają odświeżenie
  strony i czy „przywróć domyślne" czyści wszystkie trzy,
- kalendarz: czy siatka FullCalendara się rysuje, czy wydarzenia z bazy na niej są, czy
  zmiana miesiąca dociąga dane, czy paski linii czasu mają niezerową szerokość,
- gwiazdki oceny: czy najechanie **prawdziwym kursorem** (przez `Input.dispatchMouseEvent`,
  bo `dispatchEvent` z JavaScriptu nie włącza stanu `:hover`) podświetla gwiazdki, i czy
  bez konta prowadzą do logowania,
- tabele: czy narożniki należą do karty, a nie do każdej komórki osobno,
- czy zepsuty adres obrazka odsłania zastępnik,
- mapy: czy kafle się wczytują, czy podpowiedzi adresu przychodzą i czy wybór zapisuje
  współrzędne w formularzu,
- **telefon** (390×844): czy któraś z 13 podstron nie wystaje w bok, czy przycisk
  dostępności jest widoczny i czy menu się rozwija.

Przy wpadce narzędzie wypisuje winowajcę — np. przy wystawaniu w bok podaje znacznik
i klasy elementu, który jest za szeroki.

Część sprawdzeń wymaga sesji zalogowanego klienta — skrypt loguje się sam danymi
z `DOSTEPY.md`.

**Zasada: każda zmiana w szablonach, w polityce CSP albo w `frontend/src/` kończy się
przebiegiem tego skryptu.** Sam zestaw testów jednostkowych tego nie zastąpi: 2026-08-01
przechodziło 389 testów backendu i 119 frontu, a portal był nieklikalny, bo polityka
bezpieczeństwa zabraniała Alpine `unsafe-eval`.

## 🔴 Audyt czytelności na telefonie — `audyt_mobilny.mjs`

Chodzi po wszystkich podstronach (razem z panelem klienta — loguje się sam) i mierzy
**czy treść mieści się w swoim pudełku**. Powstało po wpadce z belką reklamową
z 2026-08-03: baner „Pizzeria Bella Banino" miał wysokość wpisaną na sztywno razem
z przycinaniem, więc nazwa firmy była ucięta w połowie liter, a „Dowóz GRATIS od 40 zł"
nie było widać wcale. Szymon zauważył to na ekranie — żadne narzędzie tego nie widziało,
bo żadne nie porównywało treści z pudełkiem.

```bash
node tools/audyt_mobilny.mjs https://naszebanino.syn.test 9222 390
# warto przejść kilka szerokości: 320, 360, 390, 414, 430
```

Szuka pięciu rzeczy, każdej pomiarem:

1. **treść ucięta przycinaniem** — `overflow: hidden` przy treści wyższej lub szerszej
   niż pudełko (przypadek belki reklamowej i tabeli ligowej),
2. **element wychodzący za prawą krawędź** ekranu,
3. **napis mniejszy niż 11 px** — na telefonie nieczytelny,
4. **cel dotyku mniejszy niż 24×24 px** (WCAG 2.5.8),
5. **napisy nachodzące na siebie**.

Pomija to, co przycina albo wychodzi **celowo**: tor pilnych wiadomości, tekst dla
czytników ekranu, skrócenia wielokropkiem i `line-clamp`, pudełka z własnym przewijaniem
(a także wszystko w takim pudełku — po to ono jest), pola wyboru w etykiecie (celem jest
etykieta) i odnośniki wplecione w zdanie (WCAG wyjmuje je z wymogu wprost).

Na końcu wypisuje **listę różnych znalezisk**, nie ich sumę: ten sam odnośnik w stopce
wraca na każdej podstronie, a do naprawy liczy się jedno miejsce w kodzie.

**Zasada: każda zmiana szablonu albo arkusza kończy się przebiegiem tego audytu na
co najmniej 320 i 390 px.** Kod wyjścia 1 przy pierwszym znalezisku.

## Kontrola wszystkich odnośników — `sprawdz_linki.py`

Przechodzi portal link po linku, razem z adresami z parametrami (`?kategoria=…&strona=…`),
osobno jako gość i jako zalogowany klient. Każdy kod ≥ 400 kończy przebieg błędem.

```bash
.venv/bin/python tools/sprawdz_linki.py https://naszebanino.syn.test
```

## Generator rejestrów ikon — `zbuduj_ikony.py`

Zapisuje **dwa** pliki:

- `apps/core/ikony_dane.py` — ikony Lucide z `frontend/node_modules/lucide-static/icons/`
  (do rejestru wchodzą tylko wymienione w `IKONY`, bo pełny zestaw to 2007 plików),
- `apps/core/marki_dane.py` — godła serwisów społecznościowych z `simple-icons`
  (licencja CC0). Lucide nie ma ikon marek, a kwadraty `fb`/`ig`/`yt`/`tw` w stopce
  nie wyglądały jak odnośniki. Godła są kształtem **pełnym**, nie kreską, więc mają
  osobny rejestr i osobny znacznik `{% ikona_marki %}`.

```bash
.venv/bin/python tools/zbuduj_ikony.py
```

Nazwa spoza zestawu Lucide kończy się błędem z listą nietrafionych nazw — nie da się
przez pomyłkę dodać ikony, której nie ma.

## Generator palety klas — `zbuduj_palete.py`

Zapisuje `frontend/src/klasy-palety.txt` z klas wybieranych w panelu administratora
(`apps/core/palety.py`). Bez tego pliku Tailwind nie widzi klas trzymanych w bazie
i wybrany w panelu kolor nie robi nic.

```bash
.venv/bin/python tools/zbuduj_palete.py
```
