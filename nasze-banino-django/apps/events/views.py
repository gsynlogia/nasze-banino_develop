"""Widoki kalendarza imprez."""

from __future__ import annotations

from datetime import date
from typing import Any

from django.contrib import messages
from django.db.models import QuerySet
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.generic import DetailView, ListView, View

from apps.banners.mixins import BannerSlotsMixin
from apps.core.api_contracts import CalendarEventPayload, CalendarPayload
from apps.core.features import Feature
from apps.core.moderacja import oznacz_nowa_tresc
from apps.core.mixins import (
    ClientRequiredMixin,
    ConfirmedEmailRequiredMixin,
    FeatureRequiredMixin,
    SeoMixin,
)
from apps.core.wejscie import liczba_calkowita

from .forms import EventSubmissionForm
from .models import Event, EventCategory
from .services import linia_czasu

MONTH_NAMES: tuple[str, ...] = (
    "Styczeń",
    "Luty",
    "Marzec",
    "Kwiecień",
    "Maj",
    "Czerwiec",
    "Lipiec",
    "Sierpień",
    "Wrzesień",
    "Październik",
    "Listopad",
    "Grudzień",
)


#: Tryby widoku kalendarza. Wybór jedzie w adresie, więc widok da się podać linkiem
#: i odtworzyć w teście — tak samo jak filtry.
WIDOK_LISTA = "lista"
WIDOK_KALENDARZ = "kalendarz"
WIDOK_LINIA = "linia"
WIDOKI: tuple[tuple[str, str, str], ...] = (
    (WIDOK_LISTA, "Lista", "list"),
    (WIDOK_KALENDARZ, "Kalendarz", "calendar"),
    (WIDOK_LINIA, "Linia czasu", "clock"),
)


class EventListView(SeoMixin, FeatureRequiredMixin, BannerSlotsMixin, ListView):
    """Kalendarz wydarzeń: lista, siatka miesiąca albo linia czasu.

    Filtr miesiąca i kategorii zawęża bazę, a nie kod po pobraniu wyników — ten
    sam zestaw wydarzeń zasila wszystkie trzy widoki.
    """

    seo_key = "events-list"

    def seo_data(self) -> dict[str, object]:
        return {"liczba": self.get_queryset().count()}

    required_feature = Feature.EVENTS
    rectangle_variant = 1
    show_half_page = True
    template_name = "events/event_list.html"
    context_object_name = "events"

    def get_queryset(self) -> QuerySet[Event]:
        queryset = Event.objects.published().select_related("category")
        okres = self.okres_z_adresu()
        if okres is not None:
            rok, miesiac = okres
            queryset = queryset.filter(starts_at__year=rok, starts_at__month=miesiac)
        category_slug = self.request.GET.get("kategoria", "")
        if category_slug:
            queryset = queryset.filter(category__slug=category_slug)
        return queryset

    def okres_z_adresu(self) -> tuple[int, int] | None:
        """Rok i miesiąc z parametru `miesiac` w formacie `RRRR-MM`.

        Rok jest w parametrze świadomie: filtr wypisuje „Grudzień 2026"
        i „Grudzień 2027" jako dwie różne pozycje, a wcześniej zawężenie szło
        po samym numerze miesiąca — więc oba odnośniki dawały ten sam wynik
        z obu roczników naraz. Znalazł to przegląd end-to-end 2026-08-01.

        Wartość nie do odczytania (również `²`, którego `int()` nie przyjmuje,
        choć `str.isdigit()` mówi „cyfra") znaczy „bez zawężenia".
        """
        surowe = self.request.GET.get("miesiac", "")
        rok_tekst, _, miesiac_tekst = surowe.partition("-")
        rok = liczba_calkowita(rok_tekst, od=2000, do=2100)
        miesiac = liczba_calkowita(miesiac_tekst, od=1, do=12)
        if rok is None or miesiac is None:
            return None
        return rok, miesiac

    def aktywny_widok(self) -> str:
        """Tryb widoku z adresu. Nieznana wartość wraca do listy."""
        zadany = self.request.GET.get("widok", WIDOK_LISTA)
        znane = {klucz for klucz, _, _ in WIDOKI}
        return zadany if zadany in znane else WIDOK_LISTA

    def get_context_data(self, **kwargs: object) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["categories"] = list(EventCategory.objects.all())
        context["active_month"] = self.request.GET.get("miesiac", "")
        context["active_category"] = self.request.GET.get("kategoria", "")
        widok = self.aktywny_widok()
        context["active_view"] = widok
        context["view_options"] = [
            {
                "key": klucz,
                "label": etykieta,
                "icon": ikona,
                "querystring": self._adres(widok=klucz),
                "is_active": klucz == widok,
            }
            for klucz, etykieta, ikona in WIDOKI
        ]
        # Linia czasu liczy się na serwerze, więc działa też bez JavaScriptu.
        # Siatka miesiąca jest w przeglądarce (FullCalendar) i bierze dane
        # z osobnego adresu — dlatego nie ma po co jej tu przygotowywać.
        context["timeline_days"] = (
            linia_czasu(list(self.get_queryset())) if widok == WIDOK_LINIA else []
        )
        context["calendar_data_url"] = reverse("events:dane")
        # Miesiące budowane z wydarzeń w bazie — pusty miesiąc nie zaśmieca filtra.
        used_months = sorted(
            {
                (timezone.localtime(event.starts_at).year, timezone.localtime(event.starts_at).month)
                for event in Event.objects.published()
            }
        )
        aktywny_okres = self.request.GET.get("miesiac", "")
        context["months"] = [
            {
                "value": f"{year}-{month:02d}",
                "label": f"{MONTH_NAMES[month - 1]} {year}",
                "querystring": self._adres(miesiac=f"{year}-{month:02d}"),
                "is_active": aktywny_okres == f"{year}-{month:02d}",
            }
            for year, month in used_months
        ]
        context["all_months_querystring"] = self._adres(miesiac="")
        context["category_options"] = [
            {
                "slug": kategoria.slug,
                "name": kategoria.name,
                "querystring": self._adres(kategoria=kategoria.slug),
                "is_active": kategoria.slug == context["active_category"],
            }
            for kategoria in context["categories"]
        ]
        context["all_categories_querystring"] = self._adres(kategoria="")
        return context

    def _adres(self, **zmiany: str) -> str:
        """Adres tej samej listy ze zmienionym jednym parametrem.

        Reszta filtrów jedzie dalej — przełączenie widoku nie ma czyścić
        wybranego miesiąca, a wybór miesiąca nie ma wyrzucać z widoku kalendarza.
        Puste ustawienie usuwa parametr.
        """
        parametry = self.request.GET.copy()
        for nazwa, wartosc in zmiany.items():
            if wartosc:
                parametry[nazwa] = wartosc
            else:
                parametry.pop(nazwa, None)
        zapytanie = parametry.urlencode()
        return f"{self.request.path}?{zapytanie}" if zapytanie else self.request.path


class EventCalendarDataView(FeatureRequiredMixin, View):
    """Wydarzenia z podanego zakresu dat jako JSON — dla siatki kalendarza.

    Zakres, kategorię i miesiąc zawęża zapytanie do bazy. Przeglądarka pyta
    o widoczny wycinek kalendarza i dostaje wyłącznie jego wydarzenia; nie ma
    wczytywania całego kalendarza i przesiewania na miejscu.

    Data spoza wzoru ISO kończy się odpowiedzią 400, a nie cichym zignorowaniem:
    inaczej pomyłka w adresie oznaczałaby kalendarz pokazujący nie ten zakres,
    o który proszono.
    """

    required_feature = Feature.EVENTS

    def get(self, request: HttpRequest) -> HttpResponse:
        try:
            od = self._data(request.GET.get("od", ""))
            do = self._data(request.GET.get("do", ""))
        except ValueError:
            return JsonResponse({"blad": "Zakres dat musi być w formacie RRRR-MM-DD."}, status=400)

        queryset = Event.objects.published().select_related("category")
        if od is not None:
            queryset = queryset.filter(starts_at__date__gte=od)
        if do is not None:
            queryset = queryset.filter(starts_at__date__lte=do)
        kategoria = request.GET.get("kategoria", "")
        if kategoria:
            queryset = queryset.filter(category__slug=kategoria)

        payload = CalendarPayload(
            events=[self._wydarzenie(item) for item in queryset]
        )
        return JsonResponse(payload.to_dict())

    @staticmethod
    def _data(surowa: str) -> date | None:
        """Czyta datę w formacie ISO. Puste pole znaczy „bez ograniczenia”."""
        if not surowa:
            return None
        return date.fromisoformat(surowa)

    @staticmethod
    def _wydarzenie(item: Event) -> CalendarEventPayload:
        return CalendarEventPayload(
            id=item.pk,
            title=item.title,
            start=timezone.localtime(item.starts_at).isoformat(),
            end=timezone.localtime(item.koniec).isoformat(),
            url=item.get_absolute_url(),
            category=getattr(item.category, "name", ""),
            location=item.location,
            priceLabel=item.price_label,
            isFree=item.is_free,
            endEstimated=not item.ma_wpisany_koniec,
        )


class EventDetailView(SeoMixin, FeatureRequiredMixin, BannerSlotsMixin, DetailView):
    """Szczegóły wydarzenia."""

    seo_key = "events-detail"
    seo_og_type = "article"

    def seo_data(self) -> dict[str, object]:
        wydarzenie = self.object
        return {
            "tytul": wydarzenie.title,
            "data": wydarzenie.starts_at.strftime("%d.%m.%Y"),
            "miejsce": wydarzenie.location,
            "opis": wydarzenie.description,
            "kategoria": getattr(wydarzenie.category, "name", ""),
        }

    def seo_structured_data(self) -> str:
        from apps.core.dane_strukturalne import wydarzenie_jsonld

        return wydarzenie_jsonld(self.request, self.object)

    required_feature = Feature.EVENTS
    rectangle_variant = 2
    template_name = "events/event_detail.html"
    context_object_name = "event"

    def get_queryset(self) -> QuerySet[Event]:
        return Event.objects.published().select_related("category")

    def get_context_data(self, **kwargs: object) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["other_events"] = list(
            Event.objects.published().exclude(pk=self.object.pk).select_related("category")[:4]
        )
        context["crumbs"] = [
            {"label": "Strona główna", "url": reverse("core:home")},
            {"label": "Kalendarz", "url": reverse("events:list")},
            {"label": self.object.title, "url": None},
        ]
        return context


class EventSubmitView(
    FeatureRequiredMixin, ClientRequiredMixin, ConfirmedEmailRequiredMixin, View
):
    """Zgłoszenie wydarzenia przez mieszkańca — trafia do redakcji, nie od razu na stronę."""

    required_feature = Feature.EVENTS
    template_name = "events/event_form.html"

    def get(self, request: HttpRequest) -> HttpResponse:
        return render(request, self.template_name, {"form": EventSubmissionForm()})

    def post(self, request: HttpRequest) -> HttpResponse:
        form = EventSubmissionForm(request.POST)
        if not form.is_valid():
            return render(request, self.template_name, {"form": form}, status=400)
        event = form.save(commit=False)
        event.is_published = False
        oznacz_nowa_tresc(event, "wydarzenie")
        event.save()
        messages.success(
            request, "Zgłoszenie przyjęte. Wydarzenie pojawi się po zatwierdzeniu przez redakcję."
        )
        return redirect("events:list")


def pole_ical(wartosc: str) -> str:
    """Zabezpiecza wartość pola pliku iCalendar (RFC 5545, punkt 3.3.11).

    Bez tego tytuł wydarzenia z przejściem do nowej linii **dopisywał własne pola**
    do pliku: `SUMMARY:Koncert\r\nLOCATION:gdzie indziej` podmieniało miejsce
    w kalendarzu czytelnika, choć na portalu widniało co innego. Znalazł to
    przegląd bezpieczeństwa 2026-08-01.

    Kolejność zamian ma znaczenie: odwrotny ukośnik musi pójść pierwszy, inaczej
    zamieniałby ukośniki dołożone przez kolejne reguły.
    """
    return (
        wartosc.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\r", "\\n")
        .replace("\n", "\\n")
    )


class EventCalendarFileView(FeatureRequiredMixin, DetailView):
    """Plik iCalendar dla jednego wydarzenia — przycisk „Dodaj do kalendarza”."""

    required_feature = Feature.EVENTS

    def get_queryset(self) -> QuerySet[Event]:
        return Event.objects.published()

    def render_to_response(self, context: dict[str, Any], **kwargs: object) -> HttpResponse:
        event: Event = self.object
        stamp = event.starts_at.strftime("%Y%m%dT%H%M%S")
        lines = [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "PRODID:-//Nasze Banino//Kalendarz imprez//PL",
            "BEGIN:VEVENT",
            f"UID:{event.slug}@naszebanino.pl",
            f"DTSTAMP:{stamp}",
            f"DTSTART:{stamp}",
            f"SUMMARY:{pole_ical(event.title)}",
            f"LOCATION:{pole_ical(event.location)}",
            f"DESCRIPTION:{pole_ical(event.description[:400])}",
            "END:VEVENT",
            "END:VCALENDAR",
        ]
        response = HttpResponse("\r\n".join(lines), content_type="text/calendar")
        response["Content-Disposition"] = f'attachment; filename="{event.slug}.ics"'
        return response
