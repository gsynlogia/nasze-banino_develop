"""Widoki katalogu firm wraz z wystawianiem ocen."""

from __future__ import annotations

from typing import Any

from django.contrib import messages
from django.db.models import QuerySet
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.generic import DetailView, ListView, View

from apps.banners.mixins import BannerSlotsMixin

from apps.core.features import Feature
from apps.core.moderacja import RODZAJE_PO_KLUCZU, status_dla_nowej_tresci
from apps.core.mixins import (
    ClientRequiredMixin,
    ConfirmedEmailRequiredMixin,
    FeatureRequiredMixin,
    SeoMixin,
)
from apps.core.wejscie import liczba_calkowita

from .models import Business, BusinessCategory, BusinessReview


class BusinessListView(SeoMixin, FeatureRequiredMixin, ListView):
    """Katalog firm z filtrem branży i wyszukiwaniem po nazwie."""

    seo_key = "directory-list"

    def seo_data(self) -> dict[str, object]:
        return {"liczba": self.get_queryset().count()}

    required_feature = Feature.DIRECTORY
    template_name = "directory/business_list.html"
    context_object_name = "businesses"

    def get_queryset(self) -> QuerySet[Business]:
        queryset = Business.objects.filter(is_published=True).select_related("category")
        category_slug = self.request.GET.get("branza", "")
        if category_slug:
            queryset = queryset.filter(category__slug=category_slug)
        query = self.request.GET.get("q", "").strip()
        if query:
            queryset = queryset.filter(name__icontains=query)
        return queryset

    def get_context_data(self, **kwargs: object) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["categories"] = list(BusinessCategory.objects.all())
        context["active_category"] = self.request.GET.get("branza", "")
        context["query"] = self.request.GET.get("q", "").strip()
        return context


class BusinessDetailView(SeoMixin, FeatureRequiredMixin, BannerSlotsMixin, DetailView):
    """Wizytówka firmy z godzinami otwarcia, znacznikami oferty i ocenami."""

    seo_key = "directory-detail"

    def seo_data(self) -> dict[str, object]:
        firma = self.object
        return {
            "nazwa": firma.name,
            "kategoria": getattr(firma.category, "name", ""),
            "miejscowosc": firma.address,
            "opis": firma.description,
            "ocena": f"{firma.rating_average:.1f}" if firma.rating_count else "",
        }

    def seo_structured_data(self) -> str:
        from apps.core.dane_strukturalne import firma_jsonld

        return firma_jsonld(self.request, self.object)

    required_feature = Feature.DIRECTORY
    rectangle_variant = 1
    template_name = "directory/business_detail.html"
    context_object_name = "business"

    def get_queryset(self) -> QuerySet[Business]:
        return (
            Business.objects.filter(is_published=True)
            .select_related("category")
            .prefetch_related("opening_hours", "tags")
        )

    def get_context_data(self, **kwargs: object) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        business: Business = self.object
        user = self.request.user
        ocenianie_wlaczone = self.request.features[Feature.BUSINESS_RATINGS]
        klient = user.is_authenticated and user.is_client
        # Potwierdzony adres jest warunkiem publikacji, pilnuje tego
        # `ConfirmedEmailRequiredMixin` w widoku zapisu. Bez tego samego warunku
        # tutaj gwiazdki wyglądałyby na czynne, a zapis kończyłby się odrzuceniem.
        context["can_rate"] = ocenianie_wlaczone and klient and user.email_confirmed
        context["rate_needs_confirmation"] = ocenianie_wlaczone and klient and not user.email_confirmed
        context["rate_login_url"] = (
            f"{reverse('accounts:login')}?next={self.request.path}"
            if ocenianie_wlaczone and not user.is_authenticated
            else ""
        )
        context["user_review"] = (
            BusinessReview.objects.filter(business=business, author=user).first()
            if user.is_authenticated
            else None
        )
        # Tylko zatwierdzone opinie. Niezatwierdzona nie liczy się też do średniej
        # (patrz `Business.rating_average`), więc lista i ocena mówią to samo.
        context["reviews"] = list(
            business.reviews.zaakceptowane().select_related("author")[:20]
        )
        context["crumbs"] = [
            {"label": "Strona główna", "url": reverse("core:home")},
            {"label": "Firmy i usługi", "url": reverse("directory:list")},
            {"label": business.name, "url": None},
        ]
        return context


class BusinessRateView(
    FeatureRequiredMixin, ClientRequiredMixin, ConfirmedEmailRequiredMixin, View
):
    """Zapisuje ocenę firmy. Jedno konto może ocenić firmę tylko raz."""

    required_feature = Feature.BUSINESS_RATINGS

    def post(self, request: HttpRequest, slug: str) -> HttpResponse:
        business = get_object_or_404(Business, slug=slug, is_published=True)
        # `str.isdigit()` mówi „cyfra" także o znakach, których `int()` nie
        # przyjmuje (np. `²`) — wcześniej taka ocena kończyła się błędem 500
        # zamiast odrzuceniem. Liczbę czyta więc `liczba_calkowita`.
        ocena = liczba_calkowita(request.POST.get("score", ""), od=1, do=5)
        if ocena is None:
            messages.error(request, "Ocena musi być liczbą od 1 do 5.")
            return redirect(business.get_absolute_url())
        # Poprawiona ocena wraca do kolejki: zmieniona treść komentarza nie była
        # oglądana przez nikogo, więc nie może jechać na portal na starej decyzji.
        opinia, _ = BusinessReview.objects.update_or_create(
            business=business,
            author=request.user,
            defaults={
                "score": ocena,
                "comment": request.POST.get("comment", "").strip()[:1000],
                "moderation_status": status_dla_nowej_tresci(
                    RODZAJE_PO_KLUCZU["ocena"]
                ),
                "moderation_decided_at": None,
                "moderation_decided_by": None,
                "moderation_reason": "",
            },
        )
        if opinia.czeka_na_decyzje:
            messages.success(
                request,
                "Dziękujemy za ocenę. Pokaże się po zatwierdzeniu przez redakcję.",
            )
        else:
            messages.success(request, "Dziękujemy za ocenę.")
        return HttpResponseRedirect(business.get_absolute_url())
