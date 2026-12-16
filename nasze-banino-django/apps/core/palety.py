"""Paleta klas wyglądu, które można wybrać z panelu administratora.

Problem, który to rozwiązuje (znalazł go przegląd wyglądu 2026-08-01): część klas
Tailwinda jest **wpisana w bazie**, a nie w szablonie — kolor plakietki kategorii
wiadomości, kolor kafelka działu forum, tło kreacji reklamowej. Tailwind buduje
arkusz z tego, co widzi w plikach, więc takich klas w arkuszu po prostu nie było.
Skutek na ekranie: kwadraty działów forum były niewidoczne (biała ikona na
przezroczystym tle), a baner „Apteka Zdrowie" nie miał zielonego tła.

Rozwiązanie ma dwa końce i oba są tutaj:

1. **Paleta idzie do Tailwinda.** `tools/zbuduj_palete.py` zapisuje z niej plik,
   który `portal.css` wciąga przez `@source` — więc każda barwa z palety trafia
   do arkusza, choćby nikt jej jeszcze nie użył.
2. **Paleta idzie do panelu.** Pola koloru mają z niej listę wyboru, a pola
   złożone (kreacje reklamowe) — walidator sprawdzający klasę wobec **gotowego
   arkusza**. Administrator nie zapisze wyglądu, który nic nie zrobi.

Dokładanie barwy: dopisz ją tutaj, uruchom `tools/zbuduj_palete.py` i przebuduj
arkusz (`npm run build:css` w `frontend/`).
"""

from __future__ import annotations

#: Barwy tła do wyboru w panelu. Nazwa dla człowieka → klasa Tailwind.
#:
#: 🔴 Zestaw jest **zamknięty i wywiedziony z marki** (rozkaz Szymona z 2026-08-03:
#: portal ma nie wyglądać na złożony przez sztuczną inteligencję, „oczywiście
#: zachowując brand kolorowy"). Stały tu 24 domyślne odcienie Tailwinda — niebieski,
#: fiołkowy, różowy, żółty, trawiasty — i to one dawały ten wygląd: plakietka każdej
#: kategorii w innej barwie, żadna z nich z czerwieni ani granatu portalu.
#:
#: Nowa zasada: **jedna barwa nasycona i tylko jedna** — czerwień portalu, zostawiona
#: dla tego, co pilne i bieżące. Wszystko inne to głębokie, przygaszone tony o tej
#: samej jasności, więc razem czytają się jak wybrana paleta, a nie jak konfetti.
#: Dokładanie barwy: pilnuj tej zasady, inaczej tęcza wraca tylnymi drzwiami.
#:
#: Wszystkie tony są dostatecznie ciemne, żeby stał na nich biały tekst i biała ikona.
TLA: tuple[tuple[str, str], ...] = (
    ("bg-[#D0021B]", "Czerwień portalu"),
    ("bg-[#8A0413]", "Czerwień wytrawiona"),
    ("bg-[#0A1628]", "Granat portalu"),
    ("bg-[#1a1a2e]", "Granat nocny"),
    ("bg-[#14526B]", "Morska głębia"),
    ("bg-[#1B5E4B]", "Butelkowa zieleń"),
    ("bg-[#8A4B10]", "Palona ochra"),
    ("bg-[#3F3A5C]", "Śliwka"),
    ("bg-[#3A4653]", "Grafit"),
)

#: Barwy tekstu do wyboru w kreacjach reklamowych.
#:
#: Każda jest rozjaśnieniem jednego z tonów tła — dzięki temu tekst pomocniczy
#: w kreacji trzyma się barwy kreacji, a nie wpada w losowy pastel.
TEKSTY: tuple[tuple[str, str], ...] = (
    ("text-white", "Biały"),
    ("text-gray-300", "Jasnoszary"),
    ("text-gray-400", "Szary"),
    ("text-[#F3C6CB]", "Różany"),
    ("text-[#BBD3DE]", "Mgła morska"),
    ("text-[#C3DCD2]", "Mgła zielona"),
    ("text-[#E8D3B8]", "Piaskowy"),
    ("text-[#CFC9DE]", "Liliowy"),
)

#: Barwa działu portalu — jedno miejsce dla seedera i dla migracji danych.
#:
#: Dobrana tak, żeby w obrębie jednej listy (działy wiadomości, działy forum) żadna
#: barwa się nie powtarzała, a całość dalej trzymała się palety marki. Bez tej tablicy
#: migracja przepisywałaby barwy po starej wartości i dwa różne działy dostawałyby
#: ten sam ton — bo stary żółty i stary pomarańczowy prowadzą do jednej ochry.
DZIALY: dict[str, str] = {
    "Inwestycje": "bg-[#14526B]",
    "Infrastruktura": "bg-[#14526B]",
    "Kultura": "bg-[#3F3A5C]",
    "Edukacja": "bg-[#3F3A5C]",
    "Sport": "bg-[#8A0413]",
    "Oświata": "bg-[#1B5E4B]",
    "Sąsiedzi": "bg-[#1B5E4B]",
    "Komunikacja": "bg-[#8A4B10]",
    "Gastronomia": "bg-[#8A4B10]",
    "Bezpieczeństwo": "bg-[#3A4653]",
    "Ogłoszenia": "bg-[#3A4653]",
}

#: Stare klasy → ich odpowiednik w palecie marki.
#:
#: Trzyma to migracja danych `core.0027` **oraz** seeder, więc jedno źródło prawdy.
#: Klasa spoza palety nie trafia do arkusza (Tailwind widzi tylko `klasy-palety.txt`),
#: więc rekord z nią miałby przezroczyste tło — dlatego przepisanie jest konieczne,
#: a nie kosmetyczne.
ZAMIENNIKI: dict[str, str] = {
    "bg-blue-600": "bg-[#14526B]",
    "bg-blue-700": "bg-[#14526B]",
    "bg-sky-600": "bg-[#14526B]",
    "bg-teal-700": "bg-[#14526B]",
    "bg-emerald-600": "bg-[#1B5E4B]",
    "bg-emerald-700": "bg-[#1B5E4B]",
    "bg-green-600": "bg-[#1B5E4B]",
    "bg-green-700": "bg-[#1B5E4B]",
    "bg-amber-600": "bg-[#8A4B10]",
    "bg-yellow-500": "bg-[#8A4B10]",
    "bg-yellow-600": "bg-[#8A4B10]",
    "bg-orange-500": "bg-[#8A4B10]",
    "bg-orange-600": "bg-[#8A4B10]",
    "bg-red-600": "bg-[#8A0413]",
    "bg-red-700": "bg-[#8A0413]",
    "bg-purple-600": "bg-[#3F3A5C]",
    "bg-purple-700": "bg-[#3F3A5C]",
    "bg-violet-700": "bg-[#3F3A5C]",
    "bg-pink-600": "bg-[#3F3A5C]",
    "bg-slate-700": "bg-[#3A4653]",
    "bg-gray-700": "bg-[#3A4653]",
    "text-blue-200": "text-[#BBD3DE]",
    "text-blue-300": "text-[#BBD3DE]",
    "text-green-200": "text-[#C3DCD2]",
    "text-green-300": "text-[#C3DCD2]",
    # 🔴 `text-green-700` **nie** ma tu wpisu i to jest świadome: to ciemna zieleń
    # do napisu na białym przycisku kreacji, a nie rozjaśnienie na ciemne tło.
    # Zamiana na mgłę zrobiłaby biały napis na białym tle.
    "text-orange-100": "text-[#E8D3B8]",
    "text-orange-200": "text-[#E8D3B8]",
    "text-yellow-100": "text-[#E8D3B8]",
    "text-red-200": "text-[#F3C6CB]",
    "text-violet-200": "text-[#CFC9DE]",
}


def na_palete_marki(wartosc: str) -> str:
    """Przepisuje ciąg klas na paletę marki, zostawiając klasy nienależące do palety.

    Pole kreacji reklamowej trzyma kilka klas naraz („text-4xl mb-2 bg-red-700"),
    więc podmieniamy wyraz po wyrazie — rozmiar i margines mają zostać nietknięte.
    """
    return " ".join(ZAMIENNIKI.get(wyraz, wyraz) for wyraz in wartosc.split())

#: Wszystkie klasy palety — do zapisania w pliku, który czyta Tailwind.
def klasy_palety() -> tuple[str, ...]:
    """Zwraca wszystkie klasy palety, bez powtórzeń, w stałej kolejności."""
    return tuple(dict.fromkeys([klasa for klasa, _ in TLA] + [klasa for klasa, _ in TEKSTY]))
