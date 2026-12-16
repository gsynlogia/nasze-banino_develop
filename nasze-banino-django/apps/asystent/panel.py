"""Ekran asystenta AI w panelu administratora.

Rozkaz Szymona z 2026-08-04: „powinienem mieć przycisk stwórz 2 najnowsze, stwórz
3 najnowsze, i powinienem mieć jeszcze pole rozwijane, i wtedy sobie tam wybieram 2, 3,
5 najnowszych". Dlatego są **oba**: szybkie przyciski na najczęstsze liczby i lista
wyboru, gdy chce się innej.

Rozbudowa z 2026-08-05 („serce tego całego portalu, jeżeli chodzi o artykuły"):

· decyzja redakcji wprost z kolejki — „zaakceptuj od razu" albo „odrzuć do poprawy",
· osobna lista odrzuconych, żeby tekst do poprawy nie ginął z widoku,
· tabela materiałów napisanych maszynowo, z filtrem działu i kosztem każdego wpisu,
· saldo u dostawcy grafik, bo generowanie jest płatne,
· **wyszukiwarka po stronie serwera** — filtruje zapytaniem do bazy, nie ukrywaniem
  wierszy w przeglądarce. Ukrywanie działa tylko na tym, co już zostało wysłane, więc
  przy dziesięciu ostatnich wpisach nie znalazłoby niczego starszego.

Autor artykułu to konto panelu, nie nazwa wpisana z palca: „wybierz nazwy użytkownika
zalogowanego". Lista podpowiada konta administracyjne, a domyślnie wybrane jest konto,
które właśnie klika. Podpis bierzemy z `public_name`, więc redaktor ustawia go sobie sam
na ekranie „Moje konto".

Uprawnienia: ekran wymaga poziomu administratora. Moderator (poziom niżej) ma zatwierdzać
treść, nie zamawiać nową — a gdy Szymon zdecyduje inaczej, zmienia się jeden dekorator,
nie widok.
"""

from __future__ import annotations

from typing import Any

from decimal import Decimal

from django.contrib import messages
from django.core.cache import cache
from django.db.models import Q, QuerySet
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.views.generic import TemplateView
from unfold.views import UnfoldSiteViewMixin

from apps.accounts.models import RolaPanelu, User
from apps.accounts.uprawnienia import wymaga_poziomu
from apps.news.models import Article, ArticleSection, ReviewState

from .konfiguracja import Konfiguracja, odczytaj
from .models import AsystentZajety, GeneratedArticle, StanZadania, ZadanieAsystenta
from .obrazy import read_balance
from .usluga import zamowienie_w_toku
from .w_tle import zlec_w_tle

#: Ile wpisów wolno zamówić naraz. Górna granica jest po to, żeby jedno kliknięcie
#: nie zamawiało dwudziestu artykułów i nie wyczerpało budżetu na researchu.
DOZWOLONE_LICZBY: tuple[int, ...] = (1, 2, 3, 5, 8)

#: Działy, w których asystent pracuje. Rozkaz Szymona: „robimy wiadomości i sport,
#: nic więcej". Galeria i forum świadomie zostają poza zakresem.
DZIALY: tuple[tuple[str, str], ...] = (
    (ArticleSection.NEWS, "Wiadomości"),
    (ArticleSection.SPORT, "Sport"),
)

#: Szerokości pasków w szkielecie „coś tu powstaje". Nierówne świadomie: równe paski
#: wyglądają jak element ozdobny, a nie jak miejsce po tytułach różnej długości.
SZEROKOSCI_SZKIELETU: tuple[str, ...] = ("82%", "64%", "74%", "58%", "88%")

#: Ile wierszy pokazujemy w każdej z list. Ekran ma być czytelny, a nie kompletny —
#: do przeglądania całości jest lista artykułów w panelu.
LIMIT_LISTY = 12

#: Do ilu znaków skracamy tytuł na listach panelu (z wielokropkiem).
#:
#: Siedemdziesiąt, bo przy tej długości najdłuższe tytuły asystenta mieszczą się w jednej
#: linii na ekranie laptopa, a krótsze nie tracą sensu. Pełny tytuł zostaje w podpowiedzi.
DLUGOSC_TYTULU = 70

#: Klucz i czas życia salda w pamięci podręcznej.
#:
#: 🔴 Saldo jest zapytaniem do **cudzego** serwera, a ekran odświeża się co 6 sekund
#: w trakcie pracy. Bez pamięci podręcznej każde odświeżenie kazałoby redaktorowi czekać
#: na fal.ai, a chwilowa awaria po ich stronie zamieniłaby się w wolno wstający panel.
#: Pięć minut wystarczy: saldo zmienia się tylko wtedy, gdy sami zamówimy grafikę.
KLUCZ_SALDA = "asystent:saldo-fal"
CZAS_SALDA = 300


def saldo_z_pamieci(konfiguracja: Konfiguracja) -> Decimal | None:
    """Saldo u dostawcy grafik, pytane najwyżej raz na `CZAS_SALDA` sekund."""
    zapisane = cache.get(KLUCZ_SALDA)
    if zapisane is not None:
        return zapisane
    swieze = read_balance(konfiguracja)
    if swieze is not None:
        cache.set(KLUCZ_SALDA, swieze, CZAS_SALDA)
    return swieze


@method_decorator(wymaga_poziomu(RolaPanelu.ADMIN), name="dispatch")
class AsystentView(UnfoldSiteViewMixin, TemplateView):
    """Zamawianie artykułów, kolejka decyzji i przegląd tego, co napisał model."""

    title = "Asystent AI"
    template_name = "admin/asystent.html"
    #: Uprawnień do modeli tu nie sprawdzamy — bramką jest **poziom w panelu**
    #: (dekorator wyżej). Wymóg `news.add_article` zamknąłby ekran administratorowi
    #: założonemu z panelu, który dostaje poziom, a nie zestaw uprawnień do modeli.
    permission_required = ()

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        konfiguracja = odczytaj()
        praca = zamowienie_w_toku()
        fraza = self.request.GET.get("szukaj", "").strip()
        dzial = self.request.GET.get("dzial_ai", "")
        context.update(
            {
                "title": self.title,
                "dzialy": DZIALY,
                "liczby": DOZWOLONE_LICZBY,
                "DLUGOSC_TYTULU": DLUGOSC_TYTULU,
                "redaktorzy": User.objects.filter(is_staff=True).order_by("username"),
                "braki": konfiguracja.czego_brakuje(),
                "miejscowosci": konfiguracja.miejscowosci,
                "zrodla": konfiguracja.zrodla,
                "model_gemini": konfiguracja.model_gemini,
                "model_obrazu": konfiguracja.model_obrazu,
                "grafiki_dostepne": konfiguracja.gotowy_do_grafiki,
                # Saldo u dostawcy grafik: generowanie jest płatne, a puste konto
                # objawiłoby się inaczej dopiero brakiem zdjęcia bez wyjaśnienia.
                "saldo": saldo_z_pamieci(konfiguracja),
                "fraza": fraza,
                "dzial_ai": dzial,
                "dziennik": self._dziennik(fraza),
                "szkice": self._kolejka(fraza),
                "odrzucone": self._odrzucone(fraza),
                "materialy_ai": self._materialy_ai(fraza, dzial),
                "stany_opisane": self._stany_opisane(),
                # Dopóki coś się liczy, ekran odświeża się sam — inaczej trzeba by
                # zgadywać, kiedy zajrzeć po wynik. Podajemy całe zamówienie, a nie
                # samą liczbę: panel pokazuje z niego licznik sekund, dział i kto zlecił.
                "praca": praca,
                # Szkielety w miejscu, w którym pojawią się artykuły: tyle wierszy, ile
                # zamówiono. Szerokości liczymy tu, a nie filtrem w szablonie — szablon
                # nie ma pętli „powtórz n razy" i dorabianie do tego filtra byłoby
                # kodem bez innego zastosowania.
                "szkielety": [
                    SZEROKOSCI_SZKIELETU[numer % len(SZEROKOSCI_SZKIELETU)]
                    for numer in range(praca.zamowione if praca else 0)
                ],
            }
        )
        return context

    def _artykuly(self) -> QuerySet[Article]:
        """Wspólna baza zapytań o artykuły — z tym, co szablon i tak wyświetli."""
        return Article.objects.select_related("category", "generation").prefetch_related("pins")

    def _kolejka(self, fraza: str) -> QuerySet[Article]:
        """Artykuły czekające na decyzję. Odrzucone mają własną listę."""
        wynik = self._artykuly().filter(
            is_published=False, review_state=ReviewState.PENDING
        )
        return self._po_frazie(wynik, fraza).order_by("-created_at")[:LIMIT_LISTY]

    def _odrzucone(self, fraza: str) -> QuerySet[Article]:
        """Artykuły odrzucone do poprawy — zostają w widoku, żeby nie zginęły."""
        wynik = self._artykuly().filter(review_state=ReviewState.REJECTED)
        return self._po_frazie(wynik, fraza).order_by("-reviewed_at")[:LIMIT_LISTY]

    def _materialy_ai(self, fraza: str, dzial: str) -> QuerySet[GeneratedArticle]:
        """Wszystko, co napisał model — z kosztem i oceną grafiki."""
        wynik = GeneratedArticle.objects.select_related("article", "article__category")
        if dzial in {kod for kod, _ in DZIALY}:
            wynik = wynik.filter(article__section=dzial)
        if fraza:
            wynik = wynik.filter(
                Q(article__title__icontains=fraza)
                | Q(article__excerpt__icontains=fraza)
                | Q(text_model__icontains=fraza)
                | Q(image_note__icontains=fraza)
            )
        return wynik.order_by("-created_at")[:LIMIT_LISTY]

    def _dziennik(self, fraza: str) -> QuerySet[ZadanieAsystenta]:
        """Dziennik pracy, zawężony frazą po tytułach i serwisach."""
        wynik = ZadanieAsystenta.objects.select_related("zlecil")
        if fraza:
            wynik = wynik.filter(
                Q(tytuly__icontains=fraza)
                | Q(serwisy__icontains=fraza)
                | Q(komunikat__icontains=fraza)
                | Q(autor__icontains=fraza)
            )
        return wynik[:LIMIT_LISTY]

    def _po_frazie(self, zapytanie: QuerySet[Article], fraza: str) -> QuerySet[Article]:
        """Zawężenie listy artykułów frazą — po tytule, zajawce i autorze."""
        if not fraza:
            return zapytanie
        return zapytanie.filter(
            Q(title__icontains=fraza) | Q(excerpt__icontains=fraza) | Q(author__icontains=fraza)
        )

    def _stany_opisane(self) -> list[dict[str, str]]:
        """Legenda stanów dziennika: kod, nazwa i co dany stan znaczy.

        Szymon zapytał wprost, jakie stany istnieją i jakie mają barwy. Legenda w panelu
        odpowiada na to bez zaglądania w kod — i nie da się jej zapomnieć zaktualizować,
        bo bierze nazwy z modelu.
        """
        znaczenia = {
            StanZadania.W_TOKU: "Asystent właśnie pracuje. Kropka pulsuje, barwa pomarańczowa.",
            StanZadania.GOTOWE: "Powstał co najmniej jeden artykuł. Barwa zielona.",
            StanZadania.PUSTE: (
                "Research się udał, ale wszystko odpadło: albo temat już był w portalu, "
                "albo potwierdził go tylko jeden serwis. Barwa szara."
            ),
            StanZadania.BLAD: (
                "Zapytanie do modelu nie doszło, przebieg został przerwany albo padł "
                "w połowie. Powód stoi w kolumnie obok. Barwa czerwona."
            ),
        }
        return [
            {"kod": stan.value, "nazwa": stan.label, "opis": znaczenia[stan]}
            for stan in StanZadania
        ]

    def post(self, request: HttpRequest, *args: object, **kwargs: object) -> HttpResponse:
        powrot = HttpResponseRedirect(reverse("admin:asystent"))
        dzial = request.POST.get("dzial", "")
        if dzial not in {kod for kod, _ in DZIALY}:
            messages.error(request, "Nieznany dział.")
            return powrot

        # 🔴 Dwa pola, jedna liczba, i **kolejność ma znaczenie**. Szybki przycisk wysyła
        # swoją wartość polem `ile`, a lista wyboru osobnym polem `ile_z_listy`. Gdy oba
        # nazywały się `ile`, formularz wysyłał obie wartości i Django brało ostatnią —
        # klik w „2 najnowsze" zamawiał 3, bo tyle stało na liście (zmierzone na DEV
        # 2026-08-04). Pierwszeństwo ma przycisk, w który człowiek kliknął.
        surowa = request.POST.get("ile") or request.POST.get("ile_z_listy") or "0"
        try:
            ile = int(surowa)
        except ValueError:
            ile = 0
        if ile not in DOZWOLONE_LICZBY:
            messages.error(request, "Wybierz liczbę wpisów z listy.")
            return powrot

        braki = odczytaj().czego_brakuje()
        if braki:
            messages.error(
                request,
                "Asystent nie ma ustawień — brakuje w pliku .env: " + ", ".join(braki) + ".",
            )
            return powrot

        # 🔴 Praca idzie **w tle**. Research i grafiki trwają dłużej niż limit odpowiedzi
        # serwera; na DEV synchroniczne zamówienie zabiło proces roboczy gunicorna
        # i dało 500 na ekranie (zmierzone 2026-08-04).
        try:
            zlec_w_tle(
                dzial=dzial, ile=ile, autor=self._podpis_autora(request), zlecil=request.user
            )
        except AsystentZajety as zajety:
            # Nie błąd, tylko kolejka: ktoś (albo druga zakładka) już zamówił. Mówimy
            # to wprost, bo cichy brak reakcji na kliknięcie jest gorszy od odmowy.
            messages.warning(request, str(zajety))
            return powrot
        messages.success(
            request,
            f"Zamówienie przyjęte: {ile} "
            + ("wpis" if ile == 1 else "wpisy/wpisów")
            + ". Asystent pracuje w tle — research trwa zwykle od pół minuty do dwóch "
            "minut na wpis. Ekran odświeża się sam, a wynik pojawi się w dzienniku "
            "i na liście „Czeka na publikację”.",
        )
        return powrot

    def _podpis_autora(self, request: HttpRequest) -> str:
        """Podpis z wybranego konta panelu. Bez wyboru — konto, które kliknęło.

        Wybrane konto musi być kontem panelu. Bez tego sprawdzenia dałoby się podstawić
        w formularzu numer konta klienta i podpisać artykuł nazwiskiem mieszkańca.
        """
        wybrany = request.POST.get("autor", "")
        # `isdigit`, bo `filter(pk="abc")` podnosi ValueError i daje stronę 500 zamiast
        # komunikatu — wystarczyło podmienić `<option>` w przeglądarce (zmierzone 2026-08-05).
        if wybrany.isdigit():
            konto = User.objects.filter(pk=wybrany, is_staff=True).first()
            if konto is not None:
                return konto.public_name
        return request.user.public_name
