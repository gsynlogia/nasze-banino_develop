"""Kolejna zatwierdzania w panelu administratora — jedno miejsce na wszystkie treści.

Rozkaz Szymona z 2026-08-02: treści od klientów mają być widoczne w panelu „w formie
ikonki powiadomienia, którą mogę sobie rozwinąć", z filtrowaniem i wyszukiwarką,
a stany to nowe / zaakceptowane / odrzucone.

Trzy części:

* `ModeracjaAdminMixin` — dokładany do ekranów treści moderowanej. Daje akcje grupowe
  i pilnuje, żeby treść założona **w panelu** była od razu zatwierdzona: tworzy ją ten
  sam człowiek, który by ją zatwierdzał, więc kolejka do siebie samego byłaby absurdem.
* `ModeracjaView` — strona kolejki pod `/panel/moderacja/`.
* `dane_dzwonka` — licznik i skrót listy do dzwonka w nagłówku panelu.
"""

from __future__ import annotations

from typing import Any

from django.contrib import admin, messages
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from django.urls import reverse
from django.views.generic import TemplateView
from unfold.views import UnfoldSiteViewMixin

from .moderacja import (
    LIMIT_DZWONKA,
    LIMIT_KOLEJKI,
    RODZAJE,
    ModerowanaTresc,
    StatusModeracji,
    liczba_czekajacych,
    znajdz,
    zbierz,
)


class ModeracjaAdminMixin:
    """Wspólne zachowanie ekranów panelu dla treści wymagającej zatwierdzenia."""

    actions = ("zatwierdz_tresc", "odrzuc_tresc")

    @admin.action(description="Zatwierdź — dopuść na portal")
    def zatwierdz_tresc(self, request: HttpRequest, queryset: object) -> None:
        zmienione = sum(1 for obiekt in queryset if obiekt.zaakceptuj(request.user))
        self.message_user(  # type: ignore[attr-defined]
            request, f"Zatwierdzono {zmienione} pozycji."
        )

    @admin.action(description="Odrzuć — zatrzymaj poza portalem")
    def odrzuc_tresc(self, request: HttpRequest, queryset: object) -> None:
        zmienione = sum(1 for obiekt in queryset if obiekt.odrzuc(request.user))
        self.message_user(  # type: ignore[attr-defined]
            request,
            f"Odrzucono {zmienione} pozycji. Powód dopisz w formularzu pozycji, "
            "jeśli autor ma go zobaczyć.",
        )

    def save_model(
        self, request: HttpRequest, obj: ModerowanaTresc, form: object, change: bool
    ) -> None:
        """Treść założona w panelu jest zatwierdzona od razu.

        Bez tego redaktor dodający wydarzenie z panelu musiałby jeszcze zatwierdzić
        sam siebie, a wpis czekałby w kolejce zamiast pokazać się na portalu.
        """
        if not change and obj.moderation_status == StatusModeracji.NOWE:
            obj.moderation_status = StatusModeracji.ZAAKCEPTOWANE
            obj.moderation_decided_at = None
            obj.moderation_decided_by = request.user
        super().save_model(request, obj, form, change)  # type: ignore[misc]


#: Wybór stanu na stronie kolejki. Pusta wartość = wszystkie, o co prosił Szymon.
FILTRY_STANU: tuple[tuple[str, str], ...] = (
    ("", "Wszystkie"),
    (StatusModeracji.NOWE.value, "Nowe"),
    (StatusModeracji.ZAAKCEPTOWANE.value, "Zaakceptowane"),
    (StatusModeracji.ODRZUCONE.value, "Odrzucone"),
)


def _oczyszczony_stan(surowy: str) -> str:
    """Stan z adresu sprowadzony do jednej z dozwolonych wartości.

    Wartość przychodzi z paska adresu, więc nie wolno jej wstawić do zapytania bez
    sprawdzenia — nieznany stan traktujemy jak „wszystkie".
    """
    dozwolone = {wartosc for wartosc, _ in FILTRY_STANU}
    return surowy if surowy in dozwolone else ""


def _oczyszczony_rodzaj(surowy: str) -> str:
    """Rodzaj treści z adresu sprowadzony do jednej z zarejestrowanych wartości."""
    return surowy if surowy in {rodzaj.klucz for rodzaj in RODZAJE} else ""


class ModeracjaView(UnfoldSiteViewMixin, TemplateView):
    """Strona kolejki zatwierdzania.

    Uprawnienie bierzemy z ogłoszeń (`listings.change_listing`), a nie zakładamy
    „każdy pracownik": kolejka pozwala wystawiać treść na portal, więc ma wymagać
    prawa do zmiany treści, nie samego wejścia do panelu.
    """

    title = "Zatwierdzanie treści"
    permission_required = ("listings.change_listing",)
    template_name = "admin/moderacja.html"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        stan = _oczyszczony_stan(self.request.GET.get("stan", ""))
        rodzaj = _oczyszczony_rodzaj(self.request.GET.get("rodzaj", ""))
        szukaj = self.request.GET.get("szukaj", "").strip()
        pozycje, razem = zbierz(status=stan, rodzaj=rodzaj, szukaj=szukaj)
        context.update(
            {
                "title": self.title,
                "pozycje": pozycje,
                "razem": razem,
                "ucieta": razem > len(pozycje),
                "limit": LIMIT_KOLEJKI,
                "stan": stan,
                "rodzaj": rodzaj,
                "szukaj": szukaj,
                "filtry_stanu": FILTRY_STANU,
                "rodzaje": RODZAJE,
                "czekajace": liczba_czekajacych(),
            }
        )
        return context

    def post(self, request: HttpRequest, *args: object, **kwargs: object) -> HttpResponse:
        """Podejmuje decyzję o jednej pozycji i wraca na tę samą listę.

        Rodzaj i identyfikator sprawdza `znajdz` — nieznany rodzaj albo obcy
        identyfikator kończy się komunikatem, nie wyjątkiem i nie decyzją o czymś
        innym, niż zamierzał administrator.
        """
        obiekt = znajdz(request.POST.get("rodzaj", ""), request.POST.get("id", ""))
        if obiekt is None:
            messages.error(request, "Nie znalazłem tej pozycji — mogła zostać usunięta.")
            return HttpResponseRedirect(self._adres_powrotu(request))

        decyzja = request.POST.get("decyzja", "")
        powod = request.POST.get("powod", "")
        if decyzja == "zatwierdz":
            zmienione = obiekt.zaakceptuj(request.user)
            komunikat = (
                "Zatwierdzone — treść jest na portalu."
                if zmienione
                else "Ta pozycja była już zatwierdzona."
            )
        elif decyzja == "odrzuc":
            zmienione = obiekt.odrzuc(request.user, powod)
            komunikat = (
                "Odrzucone — treść zostaje poza portalem."
                if zmienione
                else "Ta pozycja była już odrzucona."
            )
        else:
            messages.error(request, "Nieznana decyzja.")
            return HttpResponseRedirect(self._adres_powrotu(request))

        messages.success(request, komunikat)
        return HttpResponseRedirect(self._adres_powrotu(request))

    @staticmethod
    def _adres_powrotu(request: HttpRequest) -> str:
        """Adres listy razem z filtrami, żeby decyzja nie gubiła miejsca pracy.

        Filtry czytamy z **własnego pola formularza**, nie z nagłówka `Referer`:
        nagłówek pochodzi od przeglądarki i dałby się podstawić dowolnym adresem.
        """
        podstawa = reverse("admin:moderacja")
        pytanie = request.POST.get("powrot", "")
        if not pytanie:
            return podstawa
        stan = _oczyszczony_stan(request.POST.get("stan", ""))
        rodzaj = _oczyszczony_rodzaj(request.POST.get("rodzaj_filtra", ""))
        szukaj = request.POST.get("szukaj", "").strip()
        czesci = [
            f"{nazwa}={wartosc}"
            for nazwa, wartosc in (("stan", stan), ("rodzaj", rodzaj), ("szukaj", szukaj))
            if wartosc
        ]
        return f"{podstawa}?{'&'.join(czesci)}" if czesci else podstawa


def dane_dzwonka(request: HttpRequest) -> dict[str, object]:
    """Licznik i skrót kolejki do dzwonka w nagłówku panelu.

    Kontekst liczymy tylko na stronach panelu i tylko dla kont pracowniczych —
    inaczej każde żądanie portalu wykonywałoby sześć zapytań na nic.
    """
    uzytkownik = getattr(request, "user", None)
    if uzytkownik is None or not uzytkownik.is_authenticated or not uzytkownik.is_staff:
        return {}
    if not request.path.startswith("/panel/"):
        return {}
    czekajace = liczba_czekajacych()
    pozycje, _ = zbierz(status=StatusModeracji.NOWE.value, limit=LIMIT_DZWONKA)
    return {
        "moderacja_czekajace": czekajace,
        "moderacja_skrot": pozycje,
        "moderacja_adres": reverse("admin:moderacja"),
    }
