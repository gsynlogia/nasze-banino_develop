"""Przechodzi portal link po linku i sprawdza, czy każdy odpowiada.

Po co, skoro są testy: testy wchodzą tam, gdzie ktoś je napisał. To narzędzie
wchodzi **wszędzie, dokąd prowadzi jakikolwiek odnośnik na stronie** — razem
z odnośnikami z parametrami (`?kategoria=kultura`, `?widok=linia&miesiac=2026-08`),
bo to one najczęściej są nieprzetestowane, a to w nich siedzą filtry.

Powstało 2026-08-02 po zgłoszeniu Szymona, że część adresów z parametrami zwraca
błąd. Sposób działania:

1. rusza ze strony głównej i z listy adresów startowych,
2. z każdej odwiedzonej strony wyciąga wszystkie `href` prowadzące do portalu,
3. każdy adres odwiedza dokładnie raz i zapisuje kod odpowiedzi,
4. całość powtarza jako **zalogowany klient**, bo część odnośników widać dopiero
   po zalogowaniu (panel klienta, moje ogłoszenia).

Kod wyjścia 1, gdy cokolwiek odpowie inaczej niż 200 albo przekierowaniem.

Uruchomienie (przy działającym serwerze):

    .venv/bin/python tools/sprawdz_linki.py
    .venv/bin/python tools/sprawdz_linki.py https://naszebanino.synlogia.dev
"""

from __future__ import annotations

import re
import sys
from html import unescape
from urllib.parse import urljoin, urlsplit

import requests
import urllib3

BAZA = (sys.argv[1] if len(sys.argv) > 1 else "https://naszebanino.syn.test").rstrip("/")
LOGIN = "klient.demo"
HASLO = "Banino2026!klient"

#: Adresy, od których zaczynamy — nie każdy dział linkuje do każdego.
START = (
    "/",
    "/aktualnosci/",
    "/sport/",
    "/wydarzenia/",
    "/firmy/",
    "/ogloszenia/",
    "/forum/",
    "/galeria/",
    "/szukaj/?q=Banino",
    "/konto/zaloguj/",
    "/konto/rejestracja/",
)

#: Adresów nie odwiedzamy: wylogowanie ubiłoby sesję, a pliki to nie strony.
POMIJANE = re.compile(r"(wyloguj|\.ics$|/panel/logout)")

#: Górna granica, żeby narzędzie nie chodziło w nieskończoność po stronicowaniu.
#: Osiągnięcie limitu jest **wypisywane**, a nie przemilczane.
LIMIT_ADRESOW = 400

ODNOSNIK = re.compile(r'href="([^"#]+)"')


def wewnetrzny(adres: str) -> str | None:
    """Zwraca ścieżkę z parametrami, jeśli adres prowadzi do tego portalu."""
    if adres.startswith(("mailto:", "tel:", "javascript:", "data:")):
        return None
    pelny = urljoin(f"{BAZA}/", unescape(adres))
    czesci = urlsplit(pelny)
    if f"{czesci.scheme}://{czesci.netloc}" != BAZA:
        return None
    sciezka = czesci.path or "/"
    return f"{sciezka}?{czesci.query}" if czesci.query else sciezka


def zaloguj(sesja: requests.Session) -> bool:
    """Loguje przykładowego klienta. Zwraca `False`, gdy się nie udało."""
    strona = sesja.get(f"{BAZA}/konto/zaloguj/", verify=False, timeout=15)
    token = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', strona.text)
    if token is None:
        return False
    odpowiedz = sesja.post(
        f"{BAZA}/konto/zaloguj/",
        data={
            "csrfmiddlewaretoken": token.group(1),
            "username": LOGIN,
            "password": HASLO,
        },
        headers={"Referer": f"{BAZA}/konto/zaloguj/"},
        verify=False,
        timeout=15,
        allow_redirects=False,
    )
    return odpowiedz.status_code == 302


def przejdz(sesja: requests.Session, etykieta: str) -> list[tuple[str, int]]:
    """Odwiedza portal wszerz i zwraca listę adresów z kodami odpowiedzi."""
    do_odwiedzenia = list(START)
    odwiedzone: dict[str, int] = {}
    zle: list[tuple[str, int]] = []
    ucieto = False

    while do_odwiedzenia:
        adres = do_odwiedzenia.pop(0)
        if adres in odwiedzone or POMIJANE.search(adres):
            continue
        if len(odwiedzone) >= LIMIT_ADRESOW:
            ucieto = True
            break
        try:
            odpowiedz = sesja.get(
                f"{BAZA}{adres}", verify=False, timeout=25, allow_redirects=False
            )
        except requests.RequestException as blad:
            odwiedzone[adres] = 0
            zle.append((adres, 0))
            print(f"  BŁĄD  {adres} — {blad.__class__.__name__}")
            continue

        odwiedzone[adres] = odpowiedz.status_code
        if odpowiedz.status_code >= 400:
            zle.append((adres, odpowiedz.status_code))
            print(f"  {odpowiedz.status_code}   {adres}")

        if odpowiedz.status_code == 200 and "text/html" in odpowiedz.headers.get(
            "Content-Type", ""
        ):
            for surowy in ODNOSNIK.findall(odpowiedz.text):
                cel = wewnetrzny(surowy)
                if cel is not None and cel not in odwiedzone:
                    do_odwiedzenia.append(cel)

    print(f"{etykieta}: sprawdzono {len(odwiedzone)} adresów, błędnych {len(zle)}")
    if ucieto:
        print(
            f"  UWAGA: zatrzymano na {LIMIT_ADRESOW} adresach — "
            f"{len(do_odwiedzenia)} czekało w kolejce i NIE zostało sprawdzonych."
        )
    return zle


def main() -> int:
    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

    print(f"Portal: {BAZA}\n")
    gosc = requests.Session()
    zle_goscia = przejdz(gosc, "Bez logowania")

    klient = requests.Session()
    if not zaloguj(klient):
        print("Nie udało się zalogować konta klienta — pomijam przebieg zalogowany.")
        return 1 if zle_goscia else 0
    print()
    zle_klienta = przejdz(klient, "Zalogowany klient")

    wszystkie = zle_goscia + zle_klienta
    print(f"\nRAZEM błędnych adresów: {len(wszystkie)}")
    return 1 if wszystkie else 0


if __name__ == "__main__":
    sys.exit(main())
