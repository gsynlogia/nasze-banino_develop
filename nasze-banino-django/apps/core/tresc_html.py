"""Sprowadzanie treści z edytora do bezpiecznego, zawsze responsywnego HTML-a.

Rozkaz Szymona z 2026-08-02: w panelu ma być edytor „co widzisz, to dostaniesz",
ale **żadne formatowanie nie może zepsuć układu strony ani zaszkodzić czytelnikowi.**
Dlatego edytor w przeglądarce jest tylko wygodą — o tym, co naprawdę wchodzi na portal,
decyduje ten plik.

Trzy poziomy obrony, każdy potrzebny osobno:

1. **Wąska lista dozwolonych znaczników.** Nie ma `script`, `iframe`, `object`, `form`,
   `style`, nie ma zdarzeń (`onclick`) ani adresów `javascript:`. Czego nie ma na liście,
   nie ma na stronie — nawet gdyby ktoś wysłał to prosto żądaniem, obchodząc edytor.
2. **Brak rozmiarów i pozycjonowania.** Przepuszczamy wyłącznie barwę tekstu i tła.
   Szerokości, wysokości, marginesy, `position`, `float` i rozmiary czcionki są ucinane —
   to one psują widok na telefonie. Skalowanie zostaje po stronie arkusza portalu
   (`.tresc` w `portal.css`), gdzie jest policzone raz dla wszystkich treści.
3. **Odnośniki bez pułapki.** Każdy `a` dostaje `rel="nofollow noopener ugc"`, a adres
   musi być `http`, `https`, `mailto` albo `tel`.

Czyszczenie robi `nh3` (wiązanie do biblioteki Ammonia w Ruście, licencja MIT) — parser
HTML-a, nie wyrażenia regularne. Zgadywanie znaczników wyrażeniami regularnymi zawsze
kończy się obejściem.
"""

from __future__ import annotations

import re

import nh3
from django.utils.safestring import SafeString, mark_safe

#: Znaczniki dozwolone w treści redakcyjnej.
#:
#: Nagłówki zaczynamy od `h2`: `h1` na podstronie jest jeden i należy do tytułu treści,
#: więc drugi z edytora rozbijałby strukturę dokumentu dla wyszukiwarek.
DOZWOLONE_ZNACZNIKI: frozenset[str] = frozenset(
    {
        "p",
        "br",
        "strong",
        "b",
        "em",
        "i",
        "u",
        "s",
        "sub",
        "sup",
        "span",
        "a",
        "ul",
        "ol",
        "li",
        "h2",
        "h3",
        "h4",
        "blockquote",
        "code",
        "pre",
        "hr",
        "table",
        "thead",
        "tbody",
        "tr",
        "th",
        "td",
    }
)

#: Atrybuty dozwolone przy poszczególnych znacznikach.
DOZWOLONE_ATRYBUTY: dict[str, set[str]] = {
    "a": {"href", "title"},
    "span": {"style"},
    "p": {"style"},
    "th": {"style"},
    "td": {"style"},
    "li": {"style"},
    "strong": {"style"},
    "em": {"style"},
}

#: Schematy adresów dopuszczone w odnośnikach.
DOZWOLONE_SCHEMATY: frozenset[str] = frozenset({"http", "https", "mailto", "tel"})

#: Deklaracje stylu, które przepuszczamy. Tylko barwy — patrz punkt 2 w opisie modułu.
#: Odsiewaniem zajmuje się sam `nh3` (`filter_style_properties`), więc nie piszemy
#: własnego rozbierania atrybutu `style` — a to ono najczęściej bywa do obejścia.
DOZWOLONE_STYLE: frozenset[str] = frozenset({"color", "background-color"})

#: Znaczniki usuwane **razem z treścią**. Sama lista dozwolonych zdejmuje znacznik,
#: ale zostawia jego tekst — `<script>alert(1)</script>` zamieniałby się w widoczne
#: „alert(1)" w akapicie. Nie jest to groźne, ale nie ma prawa się pokazać.
ZNACZNIKI_Z_TRESCIA: frozenset[str] = frozenset(
    {"script", "style", "iframe", "object", "embed", "form", "template", "noscript"}
)


#: Puste `style=""`, które zostaje po odsianiu wszystkich deklaracji.
_PUSTY_STYL = re.compile(r'\s+style=""')


def oczysc(html: str) -> str:
    """Zwraca treść po odsianiu wszystkiego, co nie jest dozwolone.

    Wynik nadaje się do zapisania w bazie i do wstawienia na stronę. Puste wejście
    zwracamy bez zmian, żeby pole nieobowiązkowe zostało puste, a nie z `<p></p>`.
    """
    if not html or not html.strip():
        return ""
    oczyszczony = nh3.clean(
        html,
        tags=set(DOZWOLONE_ZNACZNIKI),
        clean_content_tags=set(ZNACZNIKI_Z_TRESCIA),
        attributes={klucz: set(wartosc) for klucz, wartosc in DOZWOLONE_ATRYBUTY.items()},
        filter_style_properties=set(DOZWOLONE_STYLE),
        url_schemes=set(DOZWOLONE_SCHEMATY),
        link_rel="nofollow noopener ugc",
        strip_comments=True,
    ).strip()
    # Gdy z całego stylu nie zostanie ani jedna dopuszczona deklaracja, `nh3` zostawia
    # puste `style=""`. Nic nie robi, ale nie ma po co zaśmiecać treści.
    return _PUSTY_STYL.sub("", oczyszczony)


#: Znaczniki blokowe. Ich obecność znaczy, że treść jest już HTML-em i nie trzeba
#: zamieniać przejść do nowego wiersza na akapity.
_BLOKOWE = re.compile(r"<(?:p|ul|ol|h2|h3|h4|blockquote|pre|table|hr)\b", re.IGNORECASE)


def na_html(surowa: str) -> SafeString:
    """Treść gotowa do wstawienia na stronę — z jednym miejscem na obie postacie.

    W bazie leżą obok siebie dwie postacie tej samej treści i obie muszą wyglądać
    dobrze:

    * **HTML z edytora** (redakcja) — wystarczy oczyścić,
    * **zwykły tekst** (starsze wpisy, opis wpisany przez mieszkańca w formularzu
      zgłoszenia) — trzeba jeszcze zamienić puste wiersze na akapity, inaczej cała
      treść zlepiłaby się w jeden blok.

    Rozpoznajemy to po obecności znacznika blokowego. Dzięki temu nie ma migracji
    przepisującej treści ani dwóch ścieżek w szablonach.
    """
    oczyszczona = oczysc(surowa)
    if not oczyszczona:
        return mark_safe("")
    if _BLOKOWE.search(oczyszczona):
        return mark_safe(oczyszczona)
    akapity = [
        blok.strip().replace("\n", "<br>")
        for blok in re.split(r"\n\s*\n", oczyszczona)
        if blok.strip()
    ]
    return mark_safe("".join(f"<p>{akapit}</p>" for akapit in akapity))


def na_tekst(surowa: str) -> str:
    """Sam tekst, bez znaczników — do opisów dla wyszukiwarek i do wyszukiwania.

    Opis w `<meta name="description">` ani w danych strukturalnych nie może zawierać
    znaczników: wyszukiwarka pokazałaby je dosłownie. Dlatego treść idzie tam tą
    drogą, a nie wprost z pola.
    """
    if not surowa:
        return ""
    bez_znacznikow = nh3.clean(surowa, tags=set(), attributes={})
    # `nh3` zostawia encje (`&amp;`), a tekst dla wyszukiwarki ma być czytelny.
    from html import unescape

    return " ".join(unescape(bez_znacznikow).split())
