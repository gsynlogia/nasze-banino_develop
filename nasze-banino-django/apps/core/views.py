"""Strona główna, strony informacyjne, newsletter i dane pogodowe dla przeglądarki."""

from __future__ import annotations

from typing import Any

from django.contrib import messages
from django.db.models import QuerySet
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.generic import DetailView, TemplateView, View

from apps.banners.mixins import BannerSlotsMixin
from apps.news.models import Article, ArticleSection

from .api_contracts import (
    AccessibilityPayload,
    MapPlacePayload,
    MapSearchPayload,
    WeatherPayload,
)
from .bloki_strony import zbierz
from .consent import store_consent
from .dostepnosc import odczytaj, zastosuj_zmiane
from .dostepnosc import zapisz as zapisz_dostepnosc
from .maps import geocode
from .mixins import FeatureRequiredMixin, SeoMixin
from .features import Feature
from .forms import NewsletterForm
from .models import CookieCategory, InfoPage, NewsletterSubscriber
from .services import is_enabled
from .weather import current_weather


def safe_next_url(request: HttpRequest) -> str:
    """Adres powrotu z formularza, ograniczony do tego serwisu.

    Wspólny dla wszystkich formularzy, które wracają tam, skąd je wysłano
    (stopka z newsletterem, pasek zgody na ciasteczka). Bez tego sprawdzenia
    pole `next` jest otwartym przekierowaniem: wystarczy podstawić obcy adres,
    żeby wysłać czytelnika na dowolną stronę z zaufanym odnośnikiem w tle.
    """
    target = request.POST.get("next", "")
    if target and url_has_allowed_host_and_scheme(
        target, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return target
    return reverse("core:home")


class HomeView(SeoMixin, BannerSlotsMixin, TemplateView):
    """Strona główna: wyróżnione wiadomości, wydarzenia i najnowsze ogłoszenia."""

    seo_key = "home"

    template_name = "core/home.html"
    leaderboard_count = 2

    def get_context_data(self, **kwargs: object) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        enabled = self.request.features

        news = (
            Article.objects.na_listach()
            .filter(section=ArticleSection.NEWS)
            .select_related("category")
            if enabled[Feature.NEWS]
            else Article.objects.none()
        )
        # Czoło strony: **cztery wyróżnione artykuły** (rozkaz Szymona z 2026-08-03).
        # Najnowszy z wyróżnionych dostaje duże zdjęcie, trzy następne stoją obok
        # jako miniatury. Kolejność bierze się z daty publikacji (`Meta.ordering`),
        # więc redakcja decyduje datą, a nie ustawianiem czegokolwiek osobno.
        #
        # Gdy nikt nic nie wyróżnił, na czoło idzie po prostu najnowsza wiadomość
        # i miniatur nie ma — lepiej pokazać jedną rzecz porządnie niż dobierać
        # do niej sąsiadów, których nikt nie wskazał.
        wyroznione = list(news.filter(is_hot=True)[:4])
        context["hero_article"] = wyroznione[0] if wyroznione else news.first()
        context["hot_articles"] = wyroznione[1:]
        # Reszta strony głównej to **działy z panelu** (`apps/core/bloki_strony.py`).
        # Wcześniej każda sekcja była wpisana w szablon razem z nagłówkiem i liczbą
        # kafelków, więc redakcja nie mogła ani przestawić kolejności, ani wyłączyć
        # działu, ani pokazać w nim więcej pozycji.
        # Czoło i dział wiadomości nie mogą pokazywać tego samego — przekazujemy
        # dalej identyfikatory artykułów, które już stoją na górze.
        context["bloki"] = zbierz(enabled, frozenset(a.pk for a in wyroznione))
        return context


def weather_endpoint(request: HttpRequest) -> JsonResponse:
    """Zwraca aktualną pogodę dla widżetu w nagłówku.

    Wyłączona funkcjonalność zwraca `{"available": false}` — front nie dostaje
    żadnego pola, którego nie zna, a widżet po prostu się nie pokazuje.
    """
    if not is_enabled(Feature.WEATHER):
        payload = WeatherPayload(
            available=False, temperature=None, windSpeed=None, icon="", label="", condition=""
        )
        return JsonResponse(payload.to_dict())
    reading = current_weather()
    payload = WeatherPayload(
        available=True,
        temperature=reading.temperature,
        windSpeed=reading.wind_speed,
        icon=reading.icon,
        label=reading.label,
        condition=reading.condition,
    )
    return JsonResponse(payload.to_dict())


class InfoPageView(SeoMixin, DetailView):
    """Strona informacyjna portalu — treść z panelu, nie z szablonu."""

    seo_key = "info-page"
    seo_og_type = "article"

    def seo_data(self) -> dict[str, object]:
        return {"tytul": self.object.title, "zajawka": self.object.lead}

    template_name = "core/info_page.html"
    context_object_name = "page"

    def get_queryset(self) -> QuerySet[InfoPage]:
        return InfoPage.objects.published()

    def get_context_data(self, **kwargs: object) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["crumbs"] = [
            {"label": "Strona główna", "url": reverse("core:home")},
            {"label": self.object.title, "url": None},
        ]
        return context


class NewsletterSubscribeView(View):
    """Zapis na newsletter ze stopki.

    Powtórny zapis tego samego adresu nie jest błędem — kończy się tym samym
    komunikatem co pierwszy, żeby formularz nie zdradzał, kto jest już zapisany.
    """

    def post(self, request: HttpRequest) -> HttpResponse:
        form = NewsletterForm(request.POST)
        if form.is_valid():
            NewsletterSubscriber.objects.update_or_create(
                email=form.cleaned_data["email"], defaults={"is_active": True}
            )
            messages.success(request, "Dziękujemy. Adres został dopisany do newslettera.")
        else:
            messages.error(request, "Podaj poprawny adres e-mail.")
        return redirect(safe_next_url(request))


class DostepnoscView(FeatureRequiredMixin, View):
    """Zapis ustawień dostępności czytania: rozmiar tekstu, kontrast, motyw.

    Pod flagą funkcjonalności, tak jak każdy inny widok portalu: po wyłączeniu
    panelu w panelu administratora adres zapisu odpowiada 404, a nie przyjmuje
    ustawień, których i tak nie ma czym zmienić.

    Dwie drogi, jedna logika. Zwykły formularz dostaje przekierowanie tam, skąd
    przyszedł — to droga bez JavaScriptu i ona jest podstawowa. Zapytanie
    oznaczone jako wysłane skryptem dostaje w odpowiedzi rozstrzygnięty stan,
    więc przeglądarka przełącza wygląd bez przeładowania strony i **nie liczy**
    kroku skali sama.
    """

    required_feature = Feature.ACCESSIBILITY

    def post(self, request: HttpRequest) -> HttpResponse:
        ustawienia = zastosuj_zmiane(odczytaj(request), request.POST.dict())
        if request.headers.get("X-Requested-With") == "fetch":
            payload = AccessibilityPayload(
                skala=ustawienia.skala, kontrast=ustawienia.kontrast, motyw=ustawienia.motyw
            )
            response: HttpResponse = JsonResponse(payload.to_dict())
        else:
            response = redirect(safe_next_url(request))
        zapisz_dostepnosc(response, ustawienia, secure=request.is_secure())
        return response


class MapSearchView(FeatureRequiredMixin, View):
    """Podpowiedzi adresu dla pól formularzy — pośrednik do wyszukiwarki miejsc.

    Pośrednik, a nie zapytanie wprost z przeglądarki, z trzech powodów: zasady
    korzystania z darmowej usługi wymagają identyfikującego się nadawcy i niskiego
    tempa zapytań, adresy IP czytelników nie mają po co wychodzić na zewnątrz,
    a odpowiedzi da się buforować po naszej stronie.

    Zapytanie krótsze niż trzy znaki dostaje pustą listę, a nie błąd — pole
    podpowiedzi odpytuje serwer przy każdym naciśnięciu klawisza.
    """

    required_feature = Feature.MAPS

    def get(self, request: HttpRequest) -> HttpResponse:
        miejsca = geocode(request.GET.get("q", ""))
        payload = MapSearchPayload(
            results=[
                MapPlacePayload(
                    label=miejsce.label,
                    latitude=str(miejsce.latitude),
                    longitude=str(miejsce.longitude),
                )
                for miejsce in miejsca
            ]
        )
        return JsonResponse(payload.to_dict())


class CookieConsentView(View):
    """Zapis wyboru w sprawie plików cookie.

    Zwykły POST z przekierowaniem, więc zgoda działa także przy wyłączonym
    JavaScripcie — a to jest ta jedna rzecz na stronie, która musi działać zawsze.
    """

    def post(self, request: HttpRequest) -> HttpResponse:
        categories = list(CookieCategory.objects.filter(is_active=True))
        accepted = self._accepted_from(request, categories)
        response = redirect(safe_next_url(request))
        store_consent(response, accepted, secure=request.is_secure())
        return response

    @staticmethod
    def _accepted_from(request: HttpRequest, categories: list[CookieCategory]) -> set[str]:
        """Ustala dopuszczone kategorie na podstawie wciśniętego przycisku.

        Klucze bierzemy **z bazy**, nie z przesłanych danych. Dzięki temu nie da się
        zapisać zgody na kategorię, której portal nie zna, ani odznaczyć kategorii
        niezbędnej przez podmianę formularza.
        """
        known = {category.key for category in categories}
        required = {category.key for category in categories if category.is_required}
        if "akceptuj_wszystkie" in request.POST:
            return known
        if "tylko_niezbedne" in request.POST:
            return required
        chosen = set(request.POST.getlist("kategorie")) & known
        return chosen | required
