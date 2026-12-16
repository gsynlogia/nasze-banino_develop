"""Od zamówienia do artykułu w kolejce zatwierdzania.

Tu spotyka się wszystko: research (`gemini.py`), grafika (`obrazy.py`), odsiewanie
powtórzeń i zapis do portalu. Kolejność jest istotna i każdy krok ma swój powód.

🔴 **Artykuł asystenta nigdy nie trafia od razu na portal.** Powstaje jako
**nieopublikowany** i czeka, aż redaktor go przeczyta i wypuści przyciskiem
„opublikowane" w panelu. Artykuł redakcyjny nie idzie kolejką zatwierdzania treści od
klientów (ta jest dla ogłoszeń, wątków i ocen) — jego bramką jest publikacja. Tekst
napisany maszynowo tym bardziej ma przejść przez człowieka: research może trafić na
plotkę powtórzoną przez dwa serwisy.

🔴 **Powtórzenia odsiewamy dwa razy.** Raz przed researchem — model dostaje listę
tytułów, które portal już ma, żeby ich nie brał. Raz po researchu — porównujemy tytuły
znakowo, bo model potrafi napisać „Remont ulicy Lipowej" tam, gdzie portal ma już
„Remont ul. Lipowej: objazd przez Miszewo". To dokładnie sytuacja, o której mówił
Szymon: „wejdę za dwa dni, a ponieważ na Baninie nic się nie działo, okaże się, że trzy
najnowsze artykuły to te, co już opisywaliśmy".
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.news.models import Article, ArticleParagraph, ArticlePin, ArticleSection, Category

from . import gemini, obrazy
from .konfiguracja import Konfiguracja, odczytaj
from .models import (
    CZAS_PORZUCENIA,
    AsystentZajety,
    GeneratedArticle,
    ImageVerdict,
    StanZadania,
    ZadanieAsystenta,
)

#: Od tego podobieństwa tytułów uznajemy, że to ten sam temat.
#:
#: 🔴 Próg jest **wysoki świadomie**, a nie na wyczucie. Zmierzone przypadki graniczne:
#: „Remont ul. Lipowej" wobec „Remont ul. Polnej" wychodzi 0,50, a „Budowa kanalizacji
#: na Polnej" wobec „…na Słonecznej" 0,67 — obie pary to **różne** tematy i muszą przejść.
#: Przy niższym progu asystent po cichu odrzucałby prawdziwe artykuły, a Szymon nie
#: dostałby treści i nie wiedziałby dlaczego.
#:
#: Kierunek pomyłki wybrany świadomie: przepuszczony bliźniak jest tańszy niż zgubiony
#: artykuł. Każdy wpis asystenta jest nieopublikowany i redaktor go czyta, więc zbędny
#: usuwa jednym kliknięciem. Odrzucone tytuły i tak pokazujemy w panelu — nic nie ginie
#: bez śladu.
PROG_PODOBIENSTWA = 0.75

#: Ile ostatnich tytułów podajemy modelowi jako „to już mamy". Więcej nie ma sensu:
#: research i tak dotyczy ostatnich tygodni.
ILE_TYTULOW_DO_POROWNANIA = 60

#: Słowa, które nic nie wnoszą do porównania tytułów.
SZUM = {
    "w", "we", "z", "ze", "na", "do", "od", "i", "oraz", "a", "o", "po", "przez",
    "dla", "przy", "the", "banino", "banina", "baninie", "gmina", "gminy", "gminie",
    "ul", "ulica", "ulicy", "nowy", "nowa", "nowe",
}


def uprosc(tytul: str) -> set[str]:
    """Zamienia tytuł na zbiór znaczących słów — bez ogonków, odmian i szumu.

    Bez uproszczenia porównanie znakowe potyka się o każdy przypadek gramatyczny.
    Skracamy słowa do pięciu liter, bo w polszczyźnie różnica między „remontu"
    i „remont" siedzi na końcu.
    """
    bez_ogonkow = "".join(
        znak
        for znak in unicodedata.normalize("NFKD", tytul.lower())
        if not unicodedata.combining(znak)
    )
    slowa = re.findall(r"[a-z0-9]+", bez_ogonkow)
    return {slowo[:5] for slowo in slowa if slowo not in SZUM and len(slowo) > 2}


def podobne(pierwszy: str, drugi: str) -> float:
    """Podobieństwo dwóch tytułów w skali 0–1 — po wspólnych słowach znaczących.

    Dzielimy przez **krótszy** zbiór, nie przez sumę: tytuł „Remont ul. Lipowej"
    zawiera się w „Remont ul. Lipowej: objazd przez Miszewo do końca sierpnia" i to jest
    ten sam temat, choć drugi ma trzy razy więcej słów.

    Porównania znak po znaku tu **nie ma** i to jest decyzja z pomiaru: dawało 0,73 dla
    „Remont ul. Lipowej" wobec „Remont ul. Polnej", bo wspólny przedrostek przeważał
    nad nazwą ulicy, czyli nad jedyną rzeczą, która te tematy rozróżnia.
    """
    a, b = uprosc(pierwszy), uprosc(drugi)
    if not a or not b:
        return 0.0
    return len(a & b) / min(len(a), len(b))


def czy_powtorzenie(tytul: str, istniejace: list[str]) -> str:
    """Zwraca tytuł, który już jest w portalu i mówi o tym samym — albo pusty tekst."""
    for stary in istniejace:
        if podobne(tytul, stary) >= PROG_PODOBIENSTWA:
            return stary
    return ""


@dataclass
class Wynik:
    """Co asystent zrobił — do pokazania w panelu i do zapisu w dzienniku."""

    artykuly: list[Article]
    #: Tytuł artykułu → serwisy, które temat potwierdziły. Do dziennika i do panelu:
    #: przy tekście napisanym maszynowo pytanie „kto to potwierdził" pada zawsze.
    potwierdzenia: dict[str, list[str]]
    pominiete: list[tuple[str, str]]
    bez_potwierdzenia: list[str]
    serwisy: list[str]
    ostrzezenia: list[str]


def tytuly_w_portalu(dzial: str) -> list[str]:
    """Tytuły, które portal ma w tym dziale — materiał do porównań."""
    return list(
        Article.objects.filter(section=dzial)
        .order_by("-published_at")
        .values_list("title", flat=True)[:ILE_TYTULOW_DO_POROWNANIA]
    )


def _kategoria(nazwa: str, dzial: str) -> Category:
    """Dopasowuje kategorię z portalu do nazwy podanej przez asystenta.

    Nowej nie zakłada: zestaw działów jest decyzją redakcji, nie modelu. Gdy nazwa nie
    pasuje do niczego, bierzemy pierwszą kategorię z listy — artykuł i tak przechodzi
    przez zatwierdzanie, więc redaktor poprawi dział jednym kliknięciem.
    """
    kategorie = list(Category.objects.all())
    if not kategorie:
        raise gemini.BladAsystenta(
            "Portal nie ma ani jednej kategorii artykułów — najpierw dodaj kategorie."
        )
    szukane = uprosc(nazwa)
    for kategoria in kategorie:
        if szukane and szukane & uprosc(kategoria.name):
            return kategoria
    if dzial == ArticleSection.SPORT:
        for kategoria in kategorie:
            if "sport" in kategoria.name.lower():
                return kategoria
    return kategorie[0]


def _zapisz(
    propozycja: gemini.Propozycja,
    *,
    dzial: str,
    autor: str,
    konfiguracja: Konfiguracja,
    generator_grafiki: object = obrazy.wygeneruj,
    recenzent_grafiki: object = gemini.ocen_grafike,
) -> tuple[Article, list[str], tuple[str, str]]:
    """Zakłada artykuł z propozycji.

    Zwraca artykuł, ostrzeżenia dla redaktora i ocenę grafiki (stan, uwagi).
    """
    ostrzezenia: list[str] = []
    with transaction.atomic():
        artykul = Article.objects.create(
            section=dzial,
            category=_kategoria(propozycja.kategoria, dzial),
            title=propozycja.tytul,
            excerpt=propozycja.zajawka,
            author=autor,
            # Nieopublikowany — czeka na przeczytanie przez redaktora. Ten niezmiennik
            # pilnuje test i nie wolno go obejść „na chwilę".
            is_published=False,
            published_at=timezone.now(),
        )
        for numer, akapit in enumerate(propozycja.akapity):
            ArticleParagraph.objects.create(article=artykul, order=numer, text=akapit)

        if propozycja.ma_wspolrzedne:
            ArticlePin.objects.create(
                article=artykul,
                order=0,
                label=propozycja.miejsce or propozycja.tytul,
                latitude=propozycja.szerokosc,
                longitude=propozycja.dlugosc,
            )

    # Grafika po zapisie i **poza transakcją**: zapytanie do fal.ai trwa kilkanaście
    # sekund, a artykuł ma powstać nawet wtedy, gdy grafiki nie będzie.
    ocena = (ImageVerdict.NOT_CHECKED, "")
    if konfiguracja.gotowy_do_grafiki and propozycja.opis_grafiki:
        try:
            plik = generator_grafiki(  # type: ignore[operator]
                opis=propozycja.opis_grafiki,
                konfiguracja=konfiguracja,
                nazwa_pliku=f"{artykul.slug}.jpg",
            )
            # 🔴 Ocena **przed** zapisem, na surowych bajtach. Generator obrazów nie umie
            # pisać: na ilustracji do przebudowy ulicy stanął znak „STO" zamiast „STOP"
            # (wskazał to Szymon 2026-08-05). Człowiek patrzy na kadr, nie na litery —
            # model tekstowy czyta obraz i taką rzecz wyłapuje.
            plik.seek(0)
            # Ocena idzie na obrazie **bez** naszego dolnego paska z oznaczeniem AI.
            # Z paskiem model zgłaszał nasz własny wymagany napis jako „ślad generowania"
            # i odrzucał każdą grafikę (zmierzone na DEV 2026-08-05).
            nadaje_sie, uwagi = recenzent_grafiki(  # type: ignore[operator]
                obraz=obrazy.bez_paska_oznaczenia(plik.read()),
                tytul=propozycja.tytul,
                konfiguracja=konfiguracja,
            )
            plik.seek(0)
            ocena = (
                ImageVerdict.SUITABLE if nadaje_sie else ImageVerdict.UNSUITABLE,
                uwagi,
            )
            if not nadaje_sie:
                ostrzezenia.append(f"Grafika artykułu {artykul.title!r} do wymiany: {uwagi}")
            # Przypisanie, nie `image.save(...)`: to drugie omija `pre_save` pola,
            # czyli konwersję na WebP (zmierzone lokalnie 2026-08-04 — grafiki
            # asystenta były jedynymi obrazami portalu zapisanymi jako JPEG).
            artykul.image = plik
            # 🔴 Oznaczenie idzie razem z obrazem, w tym samym zapisie. Gdyby ustawiał
            # je redaktor z ręki, portal wystawiłby maszynową ilustrację bez wymaganej
            # informacji za każdym razem, gdy ktoś o polu zapomni.
            artykul.obraz_ai = True
            artykul.obraz_autor = konfiguracja.model_obrazu
            artykul.obraz_licencja = "grafika wygenerowana na zamówienie redakcji"
            artykul.save(update_fields=["image", "obraz_ai", "obraz_autor", "obraz_licencja"])
        except obrazy.BladGrafiki as blad:
            ostrzezenia.append(f"Artykuł {artykul.title!r} bez grafiki: {blad}")
    elif not konfiguracja.gotowy_do_grafiki:
        ostrzezenia.append("Grafik nie generowano — brak ASYSTENT_FAL_KLUCZ w .env.")
    return artykul, ostrzezenia, ocena


def posprzataj_porzucone() -> int:
    """Zamyka zamówienia „w toku", których wątek już nie żyje. Zwraca ich liczbę.

    Wątek asystenta jest demonem — restart kontenera ubija go w połowie i zostawia wpis
    w toku, który trzyma blokadę. Sprzątamy przed każdym nowym zamówieniem, bo to jedyny
    moment, w którym ktoś na to czeka.
    """
    granica = timezone.now() - CZAS_PORZUCENIA
    # Znak życia z pierwszeństwem nad chwilą zamówienia: żyjący, długi przebieg co jakiś
    # czas się odzywa, więc nie zostanie uznany za porzucony i blokada się pod nim nie
    # zwolni. Wpis bez ani jednego znaku życia oceniamy po `created_at`.
    return ZadanieAsystenta.objects.filter(
        Q(znak_zycia_at__lt=granica)
        | Q(znak_zycia_at__isnull=True, created_at__lt=granica),
        stan=StanZadania.W_TOKU,
    ).update(
        stan=StanZadania.BLAD,
        zakonczone_at=timezone.now(),
        komunikat=(
            "Zamówienie przerwane — praca w tle nie zgłosiła wyniku w wyznaczonym czasie. "
            "Najczęstsza przyczyna to restart serwera w trakcie researchu. Zamów ponownie."
        ),
    )


def zamowienie_w_toku() -> ZadanieAsystenta | None:
    """Zamówienie, które właśnie pracuje — albo nic. Panel pokazuje z tego licznik."""
    return ZadanieAsystenta.objects.filter(stan=StanZadania.W_TOKU).first()


def zapisz_zamowienie(*, dzial: str, ile: int, autor: str, zlecil: object) -> ZadanieAsystenta:
    """Zapisuje zamówienie w stanie „w toku", jeszcze przed pracą.

    Dzięki temu panel od razu pokazuje, że coś się dzieje, a zamówienie nie ginie, gdyby
    proces padł w trakcie researchu.

    🔴 Tu też stoi brama: **naraz pracuje jedno zamówienie**. Pilnuje tego warunkowy
    indeks unikalny w bazie, a nie sprawdzenie „czy coś już pracuje" — sprawdzenie
    przegrywa wyścig, bo dwa procesy mogą je wykonać jednocześnie i oba zobaczyć, że
    wolno. Baza odrzuca drugi wpis niezależnie od tego, kto pyta i z którego procesu.
    """
    posprzataj_porzucone()
    try:
        # `atomic` wokół zapisu jest konieczny: bez niego złamany warunek unieważnia
        # całą transakcję żądania i następne zapytanie kończy się „current transaction
        # is aborted" zamiast czytelnym komunikatem.
        with transaction.atomic():
            return ZadanieAsystenta.objects.create(
                dzial=dzial,
                zamowione=ile,
                autor=autor,
                zlecil=zlecil if zlecil else None,
                stan=StanZadania.W_TOKU,
            )
    except IntegrityError as blad:
        trwa = zamowienie_w_toku()
        if trwa is None:
            # Naruszenie spójności z innego powodu (np. usunięte konto zlecającego).
            # Komunikat „asystent pracuje" byłby wtedy nieprawdą i zatarłby przyczynę.
            raise
        kto = getattr(trwa.zlecil, "username", "")
        raise AsystentZajety(
            "Asystent pracuje już nad innym zamówieniem"
            + (f" (zlecone przez {kto})" if kto else "")
            + ". Poczekaj na wynik i zamów ponownie — dwa przebiegi naraz opisałyby "
            "to samo zdarzenie dwa razy."
        ) from blad


def wykonaj(
    *,
    dzial: str,
    ile: int,
    autor: str,
    zlecil: object = None,
    konfiguracja: Konfiguracja | None = None,
    badacz: object = gemini.zbadaj_i_napisz,
    generator_grafiki: object = obrazy.wygeneruj,
    recenzent_grafiki: object = gemini.ocen_grafike,
    saldo: object = obrazy.read_balance,
    zadanie: ZadanieAsystenta | None = None,
) -> Wynik:
    """Zamawia, sprawdza i zapisuje artykuły. Domyka też wpis w dzienniku.

    `zadanie` podaje wywołujący, gdy wpis już istnieje (praca w tle zapisuje go przed
    uruchomieniem wątku). Bez niego wpis powstaje tutaj — tak działa wywołanie z powłoki.
    """
    ustawienia = konfiguracja or odczytaj()
    istniejace = tytuly_w_portalu(dzial)
    kategorie = [kategoria.name for kategoria in Category.objects.all()]

    if zadanie is None:
        zadanie = zapisz_zamowienie(dzial=dzial, ile=ile, autor=autor, zlecil=zlecil)
    # 🔴 Koszt liczymy jako **różnicę salda** u dostawcy, nie z tabeli cen w kodzie.
    # Tabela cen starzeje się w ciszy: dostawca zmienia stawkę, a panel dalej pokazuje
    # starą liczbę i nikt tego nie zauważa. Różnica salda jest tym, co naprawdę pobrano.
    saldo_przed = saldo(ustawienia)  # type: ignore[operator]
    try:
        # Prosimy o więcej niż potrzeba: część propozycji odpadnie na powtórzeniach
        # albo na braku drugiego źródła, a wtedy zamówienie „trzy" dałoby jeden wpis.
        propozycje, serwisy = badacz(  # type: ignore[operator]
            dzial=dzial,
            konfiguracja=ustawienia,
            ile=min(ile + 2, 12),
            kategorie=kategorie,
            tytuly_juz_w_portalu=istniejace,
        )
    except gemini.BladAsystenta as blad:
        zadanie.stan = StanZadania.BLAD
        zadanie.komunikat = str(blad)
        zadanie.save()
        raise

    artykuly: list[Article] = []
    potwierdzenia: dict[str, list[str]] = {}
    pominiete: list[tuple[str, str]] = []
    bez_potwierdzenia: list[str] = []
    ostrzezenia: list[str] = []
    # Tytuły napisane w tym przebiegu też liczą się jako „już mamy": research potrafi
    # przynieść ten sam temat dwa razy, opisany innymi słowami.
    napisane_teraz: list[str] = []

    for propozycja in propozycje:
        if len(artykuly) >= ile:
            break
        if not propozycja.dosc_zrodel:
            bez_potwierdzenia.append(propozycja.tytul)
            continue
        # Stan portalu czytamy **przed każdym zapisem**, nie raz na cały przebieg.
        # Research trwa minuty i w tym czasie treść mogła się pojawić: redaktor dopisał
        # artykuł z ręki albo — gdyby blokada padła razem z procesem — inny przebieg
        # zapisał ten sam temat. Jedno zapytanie na wpis to tania cena za pewność.
        znane = tytuly_w_portalu(dzial) + napisane_teraz
        powtorzenie = czy_powtorzenie(propozycja.tytul, znane)
        if powtorzenie:
            pominiete.append((propozycja.tytul, powtorzenie))
            continue
        artykul, uwagi, ocena = _zapisz(
            propozycja,
            dzial=dzial,
            autor=autor,
            konfiguracja=ustawienia,
            generator_grafiki=generator_grafiki,
            recenzent_grafiki=recenzent_grafiki,
        )
        # Ślad maszynowego pochodzenia powstaje razem z artykułem, nie później. Bez tego
        # nie da się odpowiedzieć na pytanie „które teksty napisał model" — a Szymon
        # postawił je wprost 2026-08-05.
        GeneratedArticle.objects.create(
            article=artykul,
            task=zadanie,
            text_model=ustawienia.model_gemini,
            image_model=ustawienia.model_obrazu if artykul.image else "",
            image_verdict=ocena[0],
            image_note=ocena[1],
        )
        artykuly.append(artykul)
        # Znak życia po każdym wpisie: dzięki temu długi przebieg nie zostanie uznany
        # za porzucony i blokada nie zwolni się pod żyjącym wątkiem.
        zadanie.daj_znak_zycia()
        potwierdzenia[artykul.title] = propozycja.gospodarze()
        napisane_teraz.append(propozycja.tytul)
        ostrzezenia.extend(uwagi)

    saldo_po = saldo(ustawienia)  # type: ignore[operator]
    if saldo_przed is not None and saldo_po is not None:
        zadanie.cost_usd = max(Decimal("0"), saldo_przed - saldo_po)
        zadanie.balance_usd = saldo_po
        if artykuly:
            # Koszt dzielimy równo: dostawca nie podaje rozbicia na pojedyncze zapytania,
            # a wszystkie artykuły w przebiegu powstały z takiej samej pracy.
            na_artykul = (zadanie.cost_usd / len(artykuly)).quantize(Decimal("0.0001"))
            GeneratedArticle.objects.filter(
                article__in=artykuly
            ).update(cost_usd=na_artykul)
    zadanie.powstale = len(artykuly)
    zadanie.pominiete = len(pominiete)
    zadanie.odrzucone_zrodla = len(bez_potwierdzenia)
    # Metadane wyszukiwania bywają puste (zmierzone na DEV 2026-08-04), a dziennik bez
    # ani jednego źródła przestaje odpowiadać na pytanie „skąd to się wzięło". Wtedy
    # zapisujemy serwisy, które potwierdziły poszczególne artykuły.
    z_researchu = list(dict.fromkeys(serwisy)) or list(
        dict.fromkeys(serwis for lista in potwierdzenia.values() for serwis in lista)
    )
    zadanie.serwisy = "\n".join(z_researchu)
    zadanie.tytuly = "\n".join(
        f"{artykul.title} — potwierdzone przez: "
        + ", ".join(potwierdzenia.get(artykul.title, [])) 
        for artykul in artykuly
    )
    zadanie.stan = StanZadania.GOTOWE if artykuly else StanZadania.PUSTE
    # Ostrzeżenia trafiają do komunikatu, bo panel jest jedynym wejściem i wynik funkcji
    # nikt tam nie czyta. Bez tego nieudana grafika artykułu była całkowicie cicha.
    if ostrzezenia:
        zadanie.komunikat = "\n".join(ostrzezenia)[:2000]
    # 🔴 Zapisujemy tylko wtedy, gdy to zamówienie nadal jest nasze. Gdy sprzątanie
    # uznało je w międzyczasie za porzucone i zamknęło jako błąd, pełny zapis z pamięci
    # wątku przestawiłby je z powrotem na „gotowe" i zatarł prawdziwą przyczynę.
    aktualny = (
        ZadanieAsystenta.objects.filter(pk=zadanie.pk)
        .values_list("stan", flat=True)
        .first()
    )
    if aktualny == StanZadania.W_TOKU:
        zadanie.save()

    return Wynik(
        artykuly=artykuly,
        potwierdzenia=potwierdzenia,
        pominiete=pominiete,
        bez_potwierdzenia=bez_potwierdzenia,
        serwisy=list(dict.fromkeys(serwisy)),
        ostrzezenia=ostrzezenia,
    )
