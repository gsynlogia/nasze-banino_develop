"""Ekran „Moje konto" w panelu — imię, nazwisko i zmiana hasła.

Rozkaz Szymona z 2026-08-04: „jeżeli mam użytkownika admin.banino, powinien mieć
możliwość wprowadzić imię i nazwisko tego użytkownika w ustawieniach oraz zmiany hasła,
więc jeżeli tego nie ma, to dorób".

Osobny ekran, a nie edycja własnego rekordu na liście kont, z dwóch powodów:

1. Ekran listy kont wymaga uprawnień do modelu użytkownika. Moderator ma ich nie mieć,
   a swoje imię i hasło zmieniać musi — inaczej nie da się nadać komuś dostępu bez
   dawania mu prawa do grzebania w cudzych kontach.
2. Zmiana hasła przez formularz Django (`SetPasswordForm`) sprawdza siłę hasła
   wszystkimi walidatorami z ustawień. Ustawienie hasła polem w liście kont tego
   nie robi.

Po zmianie hasła utrzymujemy sesję (`update_session_auth_hash`) — bez tego zmiana
własnego hasła wyrzuca z panelu w pół pracy.
"""

from __future__ import annotations

from typing import Any

from django import forms
from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.forms import SetPasswordForm
from django.core.exceptions import PermissionDenied
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from django.urls import reverse
from django.views.generic import TemplateView
from unfold.views import UnfoldSiteViewMixin

from .models import User


class DaneKontaForm(forms.ModelForm):
    """Dane własne konta panelu. Bez pól, które decydują o uprawnieniach."""

    class Meta:
        model = User
        fields = ("first_name", "last_name", "display_name", "email", "phone")
        labels = {
            "first_name": "Imię",
            "last_name": "Nazwisko",
            "display_name": "Podpis pod artykułami",
        }
        help_texts = {
            "display_name": (
                "To ten podpis wybiera asystent AI jako autora artykułu. Puste pole "
                "zostawia imię i nazwisko, a gdy i tych nie ma — nazwę konta."
            ),
        }


class MojeKontoView(UnfoldSiteViewMixin, TemplateView):
    """Własne dane i hasło. Dostępne dla **każdego** konta panelu, dla siebie."""

    title = "Moje konto"
    template_name = "admin/moje_konto.html"
    #: Bez wymogu uprawnienia do modelu: ekran dotyczy **własnego** konta, więc nie
    #: może zależeć od prawa do grzebania w cudzych. Kto wchodzi, rozstrzyga `dispatch`.
    permission_required = ()

    def dispatch(self, request: HttpRequest, *args: object, **kwargs: object) -> HttpResponse:
        # Ekran dotyczy własnego konta, więc wystarcza wejście do panelu. Klienta tu
        # nie ma z definicji — panel klienta jest osobnym światem.
        if not request.user.is_authenticated or not request.user.is_portal_staff:
            raise PermissionDenied("Ten ekran jest dla kont panelu.")
        return super().dispatch(request, *args, **kwargs)  # type: ignore[misc]

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context.setdefault("formularz_danych", DaneKontaForm(instance=self.request.user))
        context.setdefault("formularz_hasla", SetPasswordForm(user=self.request.user))
        context["title"] = self.title
        context["poziom"] = self.request.user.get_rola_panelu_display()
        return context

    def post(self, request: HttpRequest, *args: object, **kwargs: object) -> HttpResponse:
        if "zapisz_dane" in request.POST:
            return self._zapisz_dane(request)
        if "zmien_haslo" in request.POST:
            return self._zmien_haslo(request)
        return HttpResponseRedirect(reverse("admin:moje-konto"))

    def _zapisz_dane(self, request: HttpRequest) -> HttpResponse:
        formularz = DaneKontaForm(request.POST, instance=request.user)
        if not formularz.is_valid():
            return self.render_to_response(
                self.get_context_data(formularz_danych=formularz)
            )
        formularz.save()
        messages.success(request, "Dane konta zapisane.")
        return HttpResponseRedirect(reverse("admin:moje-konto"))

    def _zmien_haslo(self, request: HttpRequest) -> HttpResponse:
        formularz = SetPasswordForm(user=request.user, data=request.POST)
        if not formularz.is_valid():
            return self.render_to_response(
                self.get_context_data(formularz_hasla=formularz)
            )
        formularz.save()
        # Bez tego zmiana własnego hasła unieważnia sesję i wyrzuca z panelu.
        update_session_auth_hash(request, formularz.user)
        messages.success(request, "Hasło zmienione. Sesja została utrzymana.")
        return HttpResponseRedirect(reverse("admin:moje-konto"))
