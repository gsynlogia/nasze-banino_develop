"""Research w sieci i pisanie tekstu — Gemini z wyszukiwaniem Google.

Rozkaz Szymona z 2026-08-04: asystent ma **nie cytować** znalezionych wiadomości.
Ma przeczytać temat na jednej stronie, znaleźć to samo u innego redaktora, sprawdzić,
czy relacje się zgadzają, „może jeszcze gdzieś wyszukać to na trzeciej popularnej
stronie" — i dopiero wtedy napisać **własny** artykuł.

Dlatego dwa niezmienniki, oba wymuszone w kodzie, nie w prośbie do modelu:

1. **Co najmniej dwa niezależne źródła na temat.** Model dostaje polecenie, żeby podał
   adresy, z których korzystał; propozycja z jednym źródłem jest odrzucana tutaj,
   po fakcie. Prośba w poleceniu to za mało — model bywa uprzejmy i zgadza się, że ma
   dwa, mając jedno.
2. **Cudzy tekst nie przechodzi.** Model pisze po polsku od zera, a odpowiedź wraca
   jako JSON o zamkniętym kształcie — nie ma miejsca, w które dałoby się wkleić akapit
   ze strony źródłowej bez przepisania.

🔴 Praca idzie **dwoma zapytaniami**, i nie jest to ozdoba architektury. Gemini nie
pozwala łączyć narzędzia `google_search` z wymuszonym kształtem odpowiedzi — zwraca
wtedy błąd 400 („Tool use with a response mime type: 'application/json' is
unsupported"). Zmierzone na żywym API 2026-08-04. Dlatego:

1. **Research** — zapytanie z wyszukiwaniem w sieci, odpowiedź zwykłym tekstem: jakie
   są tematy, jakie fakty się potwierdziły i który serwis co potwierdził.
2. **Pisanie** — zapytanie bez narzędzi, z wymuszonym kształtem odpowiedzi: z notatek
   z researchu powstają gotowe artykuły.

Rozdział wychodzi na dobre: adresy odwiedzonych stron bierzemy z `groundingMetadata`
pierwszego zapytania, więc mamy zapis **po stronie Google**, co naprawdę otwarto —
a nie samą deklarację modelu.
"""

from __future__ import annotations

import base64
import json
import logging
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from .konfiguracja import Konfiguracja

#: Najmniejsza liczba niezależnych źródeł, przy której temat wchodzi do portalu.
MINIMUM_ZRODEL = 2

#: Domena w dowolnym zapisie: goły adres albo nazwa w nawiasie.
DOMENA = re.compile(r"\b((?:[a-z0-9-]+\.)+[a-z]{2,})\b")

#: Końcówki plików, które wyglądają jak domena, a nią nie są („a.html" w adresie).
NIE_DOMENY = frozenset(
    {"html", "htm", "php", "aspx", "asp", "jsp", "jpg", "jpeg", "png", "webp", "pdf", "xml"}
)

#: Czas na odpowiedź. Research z wyszukiwaniem trwa dłużej niż zwykłe zapytanie.
LIMIT_CZASU = 180

dziennik = logging.getLogger(__name__)

ADRES = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

#: Kształt odpowiedzi. `propertyOrdering` pilnuje, żeby model pisał tytuł przed treścią —
#: inaczej zdarza mu się dopisać tytuł do już napisanego tekstu i wychodzi nie o tym.
SCHEMAT: dict[str, Any] = {
    "type": "object",
    "properties": {
        "artykuly": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "tytul": {"type": "string"},
                    "zajawka": {"type": "string"},
                    "akapity": {"type": "array", "items": {"type": "string"}},
                    "kategoria": {"type": "string"},
                    "zrodla": {"type": "array", "items": {"type": "string"}},
                    "miejsce": {"type": "string"},
                    "szerokosc": {"type": "number"},
                    "dlugosc": {"type": "number"},
                    "opis_grafiki": {"type": "string"},
                },
                "required": ["tytul", "zajawka", "akapity", "kategoria", "zrodla"],
                "propertyOrdering": [
                    "tytul",
                    "zajawka",
                    "akapity",
                    "kategoria",
                    "zrodla",
                    "miejsce",
                    "szerokosc",
                    "dlugosc",
                    "opis_grafiki",
                ],
            },
        }
    },
    "required": ["artykuly"],
}


class BladAsystenta(RuntimeError):
    """Research albo pisanie nie doszło do skutku. Wiadomość jest dla człowieka."""


@dataclass
class Propozycja:
    """Jeden artykuł zaproponowany przez asystenta, przed zapisem do portalu."""

    tytul: str
    zajawka: str
    akapity: list[str]
    kategoria: str
    zrodla: list[str] = field(default_factory=list)
    miejsce: str = ""
    szerokosc: float | None = None
    dlugosc: float | None = None
    opis_grafiki: str = ""

    @property
    def ma_wspolrzedne(self) -> bool:
        """Czy da się postawić pinezkę na mapie."""
        return self.szerokosc is not None and self.dlugosc is not None

    @property
    def dosc_zrodel(self) -> bool:
        """Czy temat potwierdziły co najmniej dwa różne serwisy."""
        return len(self.gospodarze()) >= MINIMUM_ZRODEL

    def gospodarze(self) -> list[str]:
        """Nazwy serwisów ze źródeł — bez powtórzeń.

        Liczymy **serwisy**, nie adresy: trzy podstrony tego samego portalu to jedno
        źródło, a Szymon prosił właśnie o potwierdzenie u innego redaktora.

        🔴 Domeny wyłuskujemy **wyrażeniem**, nie cięciem po ukośnikach. Model nie zawsze
        podaje czysty adres: na DEV wróciło „kaszuby24 (zukowo.pl)" i
        „expresskaszubski.pl (dziennikbaltycki.pl)" (zmierzone 2026-08-04). Przy cięciu
        po ukośnikach cały taki napis stawał się „serwisem", więc dwa wpisy o tym samym
        portalu policzyłyby się jako dwa potwierdzenia.
        """
        nazwy: list[str] = []
        for zapis in self.zrodla:
            oczyszczony = zapis.strip().lower()
            # Pełny odnośnik ma gospodarza w jednym, pewnym miejscu — bierzemy go
            # wprost, zamiast szukać wyrażeniem w całej ścieżce (tam trafia się
            # na „a.html", które wygląda jak domena).
            if oczyszczony.startswith(("http://", "https://")):
                znalezione = [urlsplit(oczyszczony).netloc.split(":")[0]]
            else:
                znalezione = [
                    domena
                    for domena in DOMENA.findall(oczyszczony)
                    if domena.rsplit(".", 1)[-1] not in NIE_DOMENY
                ]
            for domena in znalezione:
                czysta = domena.removeprefix("www.")
                if czysta and czysta not in nazwy:
                    nazwy.append(czysta)
        return nazwy


def _polecenie_researchu(
    dzial: str,
    konfiguracja: Konfiguracja,
    ile: int,
    tytuly_juz_w_portalu: list[str],
) -> str:
    """Polecenie pierwszego zapytania: przeszukaj sieć i zbierz potwierdzone fakty."""
    czego = (
        "wydarzeń i wyników sportowych"
        if dzial == "sport"
        else "spraw lokalnych: inwestycji, komunikacji, oświaty, bezpieczeństwa i kultury"
    )
    # Podpowiadamy wyszukiwaniu składnię `site:` — grounding Google respektuje ją
    # znacznie lepiej niż samą listę adresów w zdaniu. Nie jest to twarde ograniczenie
    # (tego API nie ma), więc dodatkowo pilnujemy jakości progiem dwóch serwisów.
    zrodla = "\n".join(f"- site:{adres}" for adres in konfiguracja.zrodla)
    istniejace = "\n".join(f"- {tytul}" for tytul in tytuly_juz_w_portalu) or "- (brak)"
    return f"""Pracujesz dla lokalnego portalu informacyjnego. Obszar redakcji:
{konfiguracja.opis_obszaru}.

Zadanie: przeszukaj sieć i znajdź {ile} najnowszych, prawdziwych tematów z zakresu
{czego}, dotyczących tego obszaru. Jeszcze **nie pisz artykułów** — zbierz materiał.

Szukaj w pierwszej kolejności w tych serwisach — użyj do tego zapytań z operatorem
`site:`, po jednym serwisie na zapytanie:
{zrodla}

Dopiero gdy w nich nic nie ma, szukaj szerzej w polskich serwisach lokalnych.

Dla każdego tematu:
1. Znajdź go w **co najmniej dwóch różnych serwisach**. Temat z jednego miejsca odrzuć.
2. Sprawdź, czy relacje się zgadzają. Sprzeczne liczby, daty albo nazwy oznaczają temat
   niepewny — odrzuć go i weź następny.
3. Wypisz: tytuł tematu, potwierdzone fakty (co, gdzie, kiedy, kto odpowiada, liczby),
   adresy albo nazwy serwisów, które temat potwierdziły, oraz — jeżeli temat dotyczy
   konkretnego miejsca — nazwę tego miejsca i jego współrzędne, jeśli je znasz.

Pomiń tematy, które portal już opisał:
{istniejace}

Pomiń też wszystko starsze niż 30 dni.

Odpowiedz zwykłym tekstem, temat po temacie. Nie zmyślaj — jeżeli znalazłeś mniej
tematów, niż proszono, napisz tylko te, które naprawdę masz."""


def _polecenie_pisania(
    dzial: str,
    konfiguracja: Konfiguracja,
    ile: int,
    kategorie: list[str],
    tytuly_juz_w_portalu: list[str],
    notatki: str,
) -> str:
    """Polecenie drugiego zapytania: z notatek zrób gotowe artykuły."""
    istniejace = "\n".join(f"- {tytul}" for tytul in tytuly_juz_w_portalu) or "- (brak)"
    return f"""Jesteś redaktorem lokalnego portalu informacyjnego. Obszar redakcji:
{konfiguracja.opis_obszaru}.

Poniżej są notatki z researchu — tematy i fakty potwierdzone w kilku serwisach:

<notatki>
{notatki}
</notatki>

Zadanie: napisz na ich podstawie do {ile} **własnych** artykułów po polsku.

Zasady:
1. Pisz **od zera, własnymi słowami**. Nie przepisuj zdań z notatek. Nie cytuj.
   Nie pisz „jak informuje…", „według portalu…".
2. Bierz tylko fakty, które w notatkach są opisane jako potwierdzone. Nie dopisuj
   niczego od siebie: żadnych nazw, kwot, terminów ani nazwisk, których w notatkach nie ma.
3. Temat, który w notatkach ma tylko jedno źródło, **pomiń w całości**.
4. Nie powtarzaj tematów, które portal już opisał:
{istniejace}

Forma każdego artykułu:
- tytul: konkretny, do 110 znaków, bez wykrzykników i bez wielkich liter na krzyk,
- zajawka: 1–2 zdania, do 300 znaków, streszczenie faktu, nie zachęta,
- akapity: 3–5 akapitów po 2–4 zdania, zwykły tekst bez znaczników HTML,
- kategoria: jedna z: {", ".join(kategorie)},
- zrodla: adresy albo nazwy serwisów, które ten temat potwierdziły — przepisz je
  z notatek (muszą być co najmniej dwa różne serwisy),
- miejsce: nazwa miejsca zdarzenia, jeżeli temat dotyczy konkretnego punktu
  (droga, skrzyżowanie, budynek, obiekt); w innym razie pusty tekst,
- szerokosc i dlugosc: współrzędne tego miejsca, jeżeli je znasz; w innym razie pomiń,
- opis_grafiki: krótki opis zdjęcia, które ilustrowałoby ten artykuł, po angielsku,
  w stylu prasowej fotografii dokumentalnej, bez twarzy konkretnych osób i bez napisów.

Zwróć wyłącznie dane w podanym kształcie."""


def _wyslij(adres: str, dane: dict[str, Any]) -> dict[str, Any]:
    """Jedno zapytanie HTTP. Wydzielone, żeby test podstawił własną odpowiedź."""
    zadanie = urllib.request.Request(
        adres,
        data=json.dumps(dane).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(zadanie, timeout=LIMIT_CZASU) as odpowiedz:
            return json.loads(odpowiedz.read().decode("utf-8"))
    except urllib.error.HTTPError as blad:
        tresc = blad.read().decode("utf-8", errors="replace")[:300]
        raise BladAsystenta(f"Gemini odpowiedział błędem {blad.code}: {tresc}") from blad
    except urllib.error.URLError as blad:
        raise BladAsystenta(f"Nie udało się połączyć z Gemini: {blad.reason}") from blad
    except json.JSONDecodeError as blad:
        raise BladAsystenta("Gemini zwrócił odpowiedź, której nie da się odczytać.") from blad


def _adresy_z_researchu(kandydat: dict[str, Any]) -> list[str]:
    """Adresy stron, które model naprawdę odwiedził.

    Bierzemy je z `groundingMetadata`, a nie z treści odpowiedzi: to zapis po stronie
    Google, czego szukano i co otwarto. Lista podana przez model w polu `zrodla` jest
    tylko jego deklaracją i sama nie wystarcza za dowód.
    """
    metadane = kandydat.get("groundingMetadata") or {}
    adresy: list[str] = []
    for fragment in metadane.get("groundingChunks") or []:
        strona = fragment.get("web") or {}
        adres = strona.get("uri") or ""
        tytul = strona.get("title") or ""
        # `uri` z Google jest przekierowaniem; nazwa serwisu siedzi w `title`.
        wybrany = tytul if tytul and "." in tytul else adres
        if wybrany:
            adresy.append(wybrany)
    return adresy


def _tekst(kandydat: dict[str, Any]) -> str:
    """Sklejony tekst odpowiedzi modelu."""
    return "".join(
        czesc.get("text", "") for czesc in (kandydat.get("content") or {}).get("parts") or []
    )


def _kandydat(odpowiedz: dict[str, Any]) -> dict[str, Any]:
    """Pierwsza odpowiedź modelu albo jasny błąd."""
    if "error" in odpowiedz:
        raise BladAsystenta(str(odpowiedz["error"].get("message", "nieznany błąd Gemini"))[:300])
    kandydaci = odpowiedz.get("candidates") or []
    if not kandydaci:
        raise BladAsystenta("Gemini nie zwrócił żadnej odpowiedzi.")
    return kandydaci[0]


def zbadaj_i_napisz(
    *,
    dzial: str,
    konfiguracja: Konfiguracja,
    ile: int,
    kategorie: list[str],
    tytuly_juz_w_portalu: list[str],
    wyslij: Any = _wyslij,
) -> tuple[list[Propozycja], list[str]]:
    """Zwraca propozycje artykułów i listę serwisów odwiedzonych w trakcie researchu.

    Propozycje **nie są** jeszcze artykułami: nie mają zdjęcia, nie są sprawdzone pod
    kątem powtórzeń i nie są zapisane. Tym zajmuje się `usluga.py`.
    """
    if not konfiguracja.gotowy_do_researchu:
        braki = ", ".join(konfiguracja.czego_brakuje())
        raise BladAsystenta(f"Asystent nie ma ustawień: brakuje {braki} w pliku .env.")

    adres = ADRES.format(model=konfiguracja.model_gemini) + f"?key={konfiguracja.klucz_gemini}"

    # ── 1. Research: wyszukiwanie w sieci, odpowiedź zwykłym tekstem ───────────────
    kandydat_researchu = _kandydat(
        wyslij(
            adres,
            {
                "contents": [
                    {
                        "role": "user",
                        "parts": [
                            {
                                "text": _polecenie_researchu(
                                    dzial, konfiguracja, ile, tytuly_juz_w_portalu
                                )
                            }
                        ],
                    }
                ],
                "tools": [{"google_search": {}}],
                # Niska temperatura: to etap zbierania faktów, nie pisania.
                "generationConfig": {"temperature": 0.2},
            },
        )
    )
    notatki = _tekst(kandydat_researchu).strip()
    odwiedzone = _adresy_z_researchu(kandydat_researchu)
    if not notatki:
        raise BladAsystenta("Research nie przyniósł żadnych tematów.")

    # ── 2. Pisanie: bez narzędzi, z wymuszonym kształtem odpowiedzi ────────────────
    kandydat_pisania = _kandydat(
        wyslij(
            adres,
            {
                "contents": [
                    {
                        "role": "user",
                        "parts": [
                            {
                                "text": _polecenie_pisania(
                                    dzial,
                                    konfiguracja,
                                    ile,
                                    kategorie,
                                    tytuly_juz_w_portalu,
                                    notatki,
                                )
                            }
                        ],
                    }
                ],
                "generationConfig": {
                    "temperature": 0.4,
                    "responseMimeType": "application/json",
                    "responseJsonSchema": SCHEMAT,
                },
            },
        )
    )
    try:
        wynik = json.loads(_tekst(kandydat_pisania))
    except json.JSONDecodeError as blad:
        raise BladAsystenta("Odpowiedź Gemini nie była poprawnym zestawem danych.") from blad
    propozycje: list[Propozycja] = []
    for wpis in wynik.get("artykuly") or []:
        akapity = [str(akapit).strip() for akapit in wpis.get("akapity") or [] if str(akapit).strip()]
        if not wpis.get("tytul") or not akapity:
            continue
        propozycje.append(
            Propozycja(
                tytul=str(wpis["tytul"]).strip()[:220],
                zajawka=str(wpis.get("zajawka", "")).strip()[:600],
                akapity=akapity,
                kategoria=str(wpis.get("kategoria", "")).strip(),
                zrodla=[str(adres) for adres in wpis.get("zrodla") or []],
                miejsce=str(wpis.get("miejsce", "")).strip(),
                szerokosc=wpis.get("szerokosc"),
                dlugosc=wpis.get("dlugosc"),
                opis_grafiki=str(wpis.get("opis_grafiki", "")).strip(),
            )
        )
    return propozycje, odwiedzone


#: Kształt oceny grafiki. Bez `tools`, więc schemat odpowiedzi jest dozwolony.
IMAGE_REVIEW_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "nadaje_sie": {"type": "boolean"},
        "uwagi": {"type": "string"},
    },
    "required": ["nadaje_sie", "uwagi"],
    "propertyOrdering": ["nadaje_sie", "uwagi"],
}

#: Polecenie oceny. Wypunktowane, bo model pytany ogólnie („czy dobra?") odpowiada
#: uprzejmie „tak" na wszystko — a nam zależy na wyłapaniu konkretnych wad.
IMAGE_REVIEW_PROMPT = """Oceniasz zdjęcie jako redaktor portalu informacyjnego.
Artykuł ma tytuł: „{tytul}".

Odrzuć zdjęcie, gdy zachodzi choć jedna z tych rzeczy:
1. Widać napis, znak drogowy albo tablicę z **przekręconym** albo niepełnym tekstem
   (np. „STO" zamiast „STOP", zlepki liter bez znaczenia).
2. Widać znak firmowy, logo albo nazwę marki.
3. Anatomia człowieka jest zniekształcona (liczba palców, kończyn, twarz „rozmyta").
4. Zdjęcie nie ma nic wspólnego z tytułem artykułu.
5. Widać ślady generowania: powtórzone elementy, przedmioty przechodzące jeden w drugi.

Odpowiedz krótko i konkretnie: co jest nie tak i w którym miejscu obrazu.
Gdy zdjęcie jest w porządku, napisz jednym zdaniem, co przedstawia."""


def ocen_grafike(
    *,
    obraz: bytes,
    tytul: str,
    konfiguracja: Konfiguracja,
    wyslij: Any = _wyslij,
) -> tuple[bool, str]:
    """Pyta model, czy wygenerowana grafika nadaje się do publikacji.

    Zwraca `(czy_nadaje_sie, uwagi)`. Przy awarii zapytania zwraca `(True, "")` — brak
    oceny nie może zablokować artykułu, a redaktor i tak widzi zdjęcie w panelu przed
    publikacją.

    🔴 Powstało z wpadki wskazanej przez Szymona 2026-08-05: ilustracja do artykułu
    o przebudowie ulicy miała znak drogowy z napisem „STO" zamiast „STOP". Generator
    obrazów nie umie pisać, a człowiek patrzy na kadr, nie na litery. Model tekstowy
    czyta obraz i taką rzecz wyłapuje.
    """
    if not konfiguracja.gotowy_do_researchu:
        return True, ""
    adres = ADRES.format(model=konfiguracja.model_gemini) + f"?key={konfiguracja.klucz_gemini}"
    dane: dict[str, Any] = {
        "contents": [
            {
                "parts": [
                    {"text": IMAGE_REVIEW_PROMPT.format(tytul=tytul)},
                    {
                        "inline_data": {
                            "mime_type": "image/jpeg",
                            "data": base64.b64encode(obraz).decode("ascii"),
                        }
                    },
                ]
            }
        ],
        "generationConfig": {
            "responseMimeType": "application/json",
            "responseJsonSchema": IMAGE_REVIEW_SCHEMA,
            "temperature": 0.1,
        },
    }
    try:
        odpowiedz = wyslij(adres, dane)
        wynik = json.loads(_tekst(_kandydat(odpowiedz)))
    except (BladAsystenta, json.JSONDecodeError, KeyError, TypeError):
        dziennik.warning("Nie udało się ocenić grafiki", exc_info=True)
        return True, ""
    if not isinstance(wynik, dict) or not isinstance(wynik.get("nadaje_sie"), bool):
        return True, ""
    return bool(wynik["nadaje_sie"]), str(wynik.get("uwagi", ""))[:1000]
