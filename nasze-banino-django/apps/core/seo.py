"""SEO portalu: tytuły podstron, opisy, adresy kanoniczne i dane strukturalne.

Rozkaz Szymona z 2026-08-01: każda podstrona ma własny tytuł, składany dynamicznie
z tego, co na niej jest — ogłoszenie z tytułu, ceny i miejscowości, artykuł z nagłówka
i działu. Wszystko edytowalne z panelu.

Sposób: rejestr `SEKCJE` opisuje, jakie sekcje portalu istnieją i jakich pól używa
każda z nich. Seeder zakłada z tego rekordy `SeoTemplate`, a redakcja zmienia w panelu
**treść** wzorców. Kod nie zawiera ani jednego gotowego tytułu — zawiera tylko dane.

Dwie rzeczy pilnowane tu osobno, bo obie potrafią zaszkodzić w wynikach wyszukiwania:

- **Unikalność.** Dwie podstrony o identycznym tytule konkurują ze sobą i wyszukiwarka
  wybiera jedną. Dlatego wzorce dokładają do tytułu to, co dany wpis wyróżnia,
  a test `test_seo.py` sprawdza, że tytuły faktycznie się nie powtarzają.
- **Adres kanoniczny.** Ta sama treść pod dwoma adresami (z `www` i bez, z parametrami
  sortowania i bez) to duplikat. Kanonikal wskazuje jeden, właściwy adres.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from django.http import HttpRequest
from django.utils.html import strip_tags

#: Parametry adresu, które **zmieniają treść** strony i dlatego zostają w kanonikalu.
#: Wszystkie pozostałe (sortowanie, otwarty panel filtrów, znaczniki kampanii) są
#: obcinane — inaczej ta sama lista ogłoszeń miałaby dziesiątki adresów kanonicznych.
PARAMETRY_KANONICZNE = ("page", "kategoria", "q")


@dataclass(frozen=True, slots=True)
class Sekcja:
    """Opis jednej sekcji portalu na potrzeby wzorców SEO."""

    key: str
    label: str
    title_pattern: str
    description_pattern: str = ""
    placeholders: tuple[str, ...] = field(default_factory=tuple)


#: Rejestr sekcji. Dodanie sekcji tutaj i uruchomienie seedera daje nowy, edytowalny
#: wzorzec w panelu. Wzorce poniżej to wartości **startowe**, nie ostateczne.
SEKCJE: tuple[Sekcja, ...] = (
    Sekcja(
        key="home",
        label="Strona główna",
        title_pattern="{portal} — {haslo}",
        description_pattern="{opis_portalu}",
        placeholders=("portal", "haslo", "opis_portalu"),
    ),
    Sekcja(
        key="news-list",
        label="Wiadomości — lista",
        title_pattern="Wiadomości z Banina i gminy Żukowo",
        description_pattern=(
            "Najnowsze wiadomości z Banina i gminy Żukowo. {liczba} artykułów o tym, "
            "co dzieje się obok."
        ),
        placeholders=("liczba", "portal"),
    ),
    Sekcja(
        key="news-detail",
        label="Wiadomości — artykuł",
        title_pattern="{tytul} — {kategoria}",
        description_pattern="{zajawka}",
        placeholders=("tytul", "kategoria", "zajawka", "data", "autor"),
    ),
    Sekcja(
        key="sport-list",
        label="Sport — lista",
        title_pattern="Sport w Baninie — wyniki i relacje",
        description_pattern="Relacje z meczów, tabela ligowa i terminarz drużyn z Banina.",
        placeholders=("liczba",),
    ),
    Sekcja(
        key="sport-detail",
        label="Sport — artykuł",
        title_pattern="{tytul} — sport",
        description_pattern="{zajawka}",
        placeholders=("tytul", "kategoria", "zajawka", "data"),
    ),
    Sekcja(
        key="events-list",
        label="Kalendarz wydarzeń",
        title_pattern="Kalendarz wydarzeń — Banino i gmina Żukowo",
        description_pattern="{liczba} nadchodzących wydarzeń w Baninie i okolicy.",
        placeholders=("liczba",),
    ),
    Sekcja(
        key="events-detail",
        label="Wydarzenie",
        title_pattern="{tytul} — {data} — {miejsce}",
        description_pattern="{opis}",
        placeholders=("tytul", "data", "miejsce", "opis", "kategoria"),
    ),
    Sekcja(
        key="directory-list",
        label="Firmy i usługi — katalog",
        title_pattern="Firmy i usługi w Baninie — katalog lokalny",
        description_pattern=(
            "{liczba} firm i usług z Banina oraz gminy Żukowo, z opiniami mieszkańców."
        ),
        placeholders=("liczba",),
    ),
    Sekcja(
        key="directory-detail",
        label="Firma — wizytówka",
        title_pattern="{nazwa} — {kategoria} w {miejscowosc}",
        description_pattern="{opis}",
        placeholders=("nazwa", "kategoria", "miejscowosc", "opis", "ocena"),
    ),
    Sekcja(
        key="listings-list",
        label="Ogłoszenia — lista",
        title_pattern="Ogłoszenia z Banina i gminy Żukowo",
        description_pattern=(
            "{liczba} aktualnych ogłoszeń od mieszkańców Banina i gminy Żukowo. "
            "Dodaj własne bezpłatnie."
        ),
        placeholders=("liczba", "kategoria"),
    ),
    Sekcja(
        key="listings-detail",
        label="Ogłoszenie",
        title_pattern="{tytul} — {cena} — {miejscowosc}",
        description_pattern="{opis}",
        placeholders=("tytul", "cena", "miejscowosc", "kategoria", "opis", "data"),
    ),
    Sekcja(
        key="listings-create",
        label="Dodawanie ogłoszenia",
        title_pattern="Dodaj bezpłatne ogłoszenie",
        description_pattern=(
            "Wystaw ogłoszenie w Baninie bez zakładania konta. Wystarczy adres e-mail."
        ),
    ),
    Sekcja(
        key="forum-list",
        label="Forum — lista wątków",
        title_pattern="Forum mieszkańców Banina",
        description_pattern="{liczba} wątków o sprawach Banina i gminy Żukowo.",
        placeholders=("liczba", "kategoria"),
    ),
    Sekcja(
        key="forum-detail",
        label="Forum — wątek",
        title_pattern="{tytul} — forum {kategoria}",
        description_pattern="{opis}",
        placeholders=("tytul", "kategoria", "opis", "odpowiedzi", "autor"),
    ),
    Sekcja(
        key="gallery-list",
        label="Galeria — albumy",
        title_pattern="Galeria zdjęć z Banina",
        description_pattern="{liczba} albumów ze zdjęciami z Banina i gminy Żukowo.",
        placeholders=("liczba",),
    ),
    Sekcja(
        key="gallery-detail",
        label="Galeria — album",
        title_pattern="{tytul} — galeria zdjęć",
        description_pattern="{opis}",
        placeholders=("tytul", "opis", "liczba", "data"),
    ),
    Sekcja(
        key="search",
        label="Wyniki wyszukiwania",
        title_pattern="Szukasz „{fraza}” — wyniki",
        description_pattern="Wyniki wyszukiwania frazy „{fraza}” w portalu {portal}.",
        placeholders=("fraza", "liczba", "portal"),
    ),
    Sekcja(
        key="info-page",
        label="Strona informacyjna",
        title_pattern="{tytul}",
        description_pattern="{zajawka}",
        placeholders=("tytul", "zajawka"),
    ),
    Sekcja(
        key="accounts",
        label="Panel klienta i logowanie",
        title_pattern="{tytul}",
        description_pattern="",
        placeholders=("tytul",),
    ),
)

SEKCJE_PO_KLUCZU: dict[str, Sekcja] = {sekcja.key: sekcja for sekcja in SEKCJE}


def skroc(tekst: str, maks: int) -> str:
    """Skraca tekst na granicy słowa i dokłada wielokropek.

    Ucinanie w połowie wyrazu wygląda w wynikach wyszukiwania na błąd, więc cofamy
    się do ostatniej spacji. Tekst krótszy od limitu wraca bez zmian.
    """
    tekst = re.sub(r"\s+", " ", strip_tags(tekst)).strip()
    if len(tekst) <= maks:
        return tekst
    uciety = tekst[: maks - 1]
    spacja = uciety.rfind(" ")
    if spacja > maks // 2:
        uciety = uciety[:spacja]
    return f"{uciety.rstrip('.,;:-')}…"


class BrakującePole(dict):
    """Słownik, który zamiast wyjątku zwraca pusty tekst dla nieznanego pola.

    Wzorce są edytowane przez człowieka w panelu. Literówka w nazwie pola nie może
    wywalić strony błędem serwera — najwyżej zostawia w tytule puste miejsce, które
    i tak sprzątamy przy składaniu.
    """

    def __missing__(self, key: str) -> str:
        return ""


def wypelnij(wzorzec: str, dane: dict[str, object]) -> str:
    """Podstawia dane we wzorzec i sprząta po pustych polach.

    Puste pole zostawia po sobie zbędne separatory („Tytuł —  — Banino”), więc po
    podstawieniu zwijamy powtórzone myślniki, kreski pionowe i spacje.
    """
    tekst = wzorzec.format_map(BrakującePole({k: ("" if v is None else str(v)) for k, v in dane.items()}))
    tekst = re.sub(r"\s*[—–|]\s*(?=[—–|])", "", tekst)
    tekst = re.sub(r"^\s*[—–|]\s*|\s*[—–|]\s*$", "", tekst)
    return re.sub(r"\s{2,}", " ", tekst).strip()


@dataclass(frozen=True, slots=True)
class DaneSeo:
    """Gotowe dane SEO jednej podstrony — wprost do szablonu."""

    title: str
    description: str
    canonical: str
    robots: str
    og_type: str = "website"
    image_url: str = ""
    structured_data: str = ""


def adres_bazowy(request: HttpRequest) -> str:
    """Adres portalu bez ukośnika na końcu — z konfiguracji albo z żądania."""
    from .models import SeoSettings

    ustawiony = SeoSettings.load().canonical_base_url.strip().rstrip("/")
    if ustawiony:
        return ustawiony
    schemat = "https" if request.is_secure() else "http"
    return f"{schemat}://{request.get_host()}"


def kanonikal(request: HttpRequest) -> str:
    """Buduje adres kanoniczny bieżącej podstrony.

    Z parametrów adresu zostawiamy wyłącznie te, które naprawdę zmieniają treść
    (`PARAMETRY_KANONICZNE`). Reszta — sortowanie, otwarty panel filtrów, znaczniki
    kampanii reklamowych — jest obcinana, żeby wyszukiwarka nie widziała kilkunastu
    adresów prowadzących do tej samej listy.
    """
    zachowane = [
        (nazwa, wartosc)
        for nazwa in PARAMETRY_KANONICZNE
        for wartosc in request.GET.getlist(nazwa)
        # `page=1` prowadzi do tej samej treści co adres bez parametru, więc jego
        # zachowanie tworzyłoby dwa adresy kanoniczne jednej listy.
        if wartosc and not (nazwa == "page" and wartosc in {"1", "0", ""})
    ]
    adres = f"{adres_bazowy(request)}{request.path}"
    if not zachowane:
        return adres
    from urllib.parse import urlencode

    return f"{adres}?{urlencode(zachowane)}"


def zbuduj(
    request: HttpRequest,
    klucz: str,
    dane: dict[str, object] | None = None,
    *,
    og_type: str = "website",
    image_url: str = "",
    structured_data: str = "",
) -> DaneSeo:
    """Składa dane SEO dla podstrony o podanym kluczu sekcji.

    Wzorce bierzemy z bazy (edytowalne), a gdy sekcja nie ma jeszcze rekordu —
    z rejestru w tym pliku. Dzięki temu świeżo dodana sekcja działa przed
    uruchomieniem seedera, tylko bez możliwości edycji.
    """
    from .models import SeoSettings, SeoTemplate
    from .services import site_settings

    config = SeoSettings.load()
    portal = site_settings()
    dane_pelne: dict[str, object] = {
        "portal": portal.site_name,
        "haslo": portal.site_tagline,
        "opis_portalu": portal.meta_description,
        **(dane or {}),
    }

    wzorzec = SeoTemplate.objects.filter(key=klucz).first()
    sekcja = SEKCJE_PO_KLUCZU.get(klucz)
    wzorzec_tytulu = wzorzec.title_pattern if wzorzec else (sekcja.title_pattern if sekcja else "{tytul}")
    wzorzec_opisu = (
        wzorzec.description_pattern if wzorzec else (sekcja.description_pattern if sekcja else "")
    )

    tytul_sekcji = wypelnij(wzorzec_tytulu, dane_pelne)
    if klucz == "home":
        # Strona główna ma własny wzorzec i nie dokłada nazwy portalu po raz drugi.
        tytul = wypelnij(config.home_title, dane_pelne) or tytul_sekcji
    else:
        tytul = wypelnij(config.title_pattern, {**dane_pelne, "tytul": tytul_sekcji})

    opis = wypelnij(wzorzec_opisu, dane_pelne) or config.default_description

    return DaneSeo(
        title=skroc(tytul, config.title_max_length),
        description=skroc(opis, config.description_max_length),
        canonical=kanonikal(request),
        robots="noindex, nofollow" if config.noindex else "index, follow",
        og_type=og_type,
        image_url=image_url or (config.share_image.url if config.share_image else ""),
        structured_data=structured_data,
    )
