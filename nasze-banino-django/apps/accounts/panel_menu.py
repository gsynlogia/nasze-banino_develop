"""Zapamiętywanie rozwiniętych sekcji bocznego menu — osobno dla każdego konta.

Rozkaz Szymona z 2026-08-05: „jak je rozwinę, to chciałbym, aby było pamiętane, co jest
rozwinięte per użytkownik".

Trzy części, każda w swoim miejscu:

· model `PanelPreferences` trzyma stan przy koncie,
· ten widok przyjmuje jedną zmianę i zwraca nowy stan,
· nadpisany szablon `unfold/helpers/app_list.html` **renderuje** stan od razu, więc menu
  nie mruga: nie ma chwili, w której sekcja jest zwinięta, zanim przeglądarka dowie się,
  że miała być rozwinięta.

Kontrakt jest jawny po obu stronach: kształt żądania i odpowiedzi opisuje `MenuSectionState`
w `frontend/src/panel-menu.ts`, a tu pilnuje go `_read_payload`. Nieznane pole albo zły typ
kończy się odmową, nie domysłem.
"""

from __future__ import annotations

import json
from typing import Any

from django.contrib.admin import AdminSite
from django.core.exceptions import PermissionDenied
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.views.generic import View

from apps.core.panel_nawigacja import NAWIGACJA

from .models import PanelPreferences

#: Tytuły sekcji, które wolno zapisać. Lista bierze się z definicji menu, więc nie da się
#: wpisać do bazy sekcji, której nie ma — a pole JSON przyjęłoby dowolny napis.
KNOWN_SECTIONS: frozenset[str] = frozenset(
    grupa["title"] for grupa in NAWIGACJA if isinstance(grupa.get("title"), str)
)


class MenuSectionView(View):
    """Zapisuje, czy jedna sekcja menu jest rozwinięta. Odpowiada nowym stanem."""

    #: Unfold podaje ten argument każdemu widokowi z `SITE_VIEWS`; `as_view` przyjmuje
    #: tylko nazwy, które są już atrybutami klasy.
    admin_site: AdminSite | None = None

    http_method_names = ("post",)

    def post(self, request: HttpRequest, *args: object, **kwargs: object) -> HttpResponse:
        # Bramka jest tu, a nie w dekoratorze poziomu: preferencje ustawia **każde** konto
        # panelu dla siebie, więc wystarczy sprawdzić, że to konto panelu.
        if not (request.user.is_authenticated and request.user.is_staff and request.user.is_active):
            raise PermissionDenied("Preferencje panelu ustawia zalogowane konto panelu.")

        title, open_it = self._read_payload(request)
        if title is None:
            return JsonResponse({"blad": "Nieznana sekcja menu."}, status=400)

        preferences, _ = PanelPreferences.objects.get_or_create(user=request.user)
        sections = preferences.toggle_section(title, open_it=open_it)
        return JsonResponse({"sekcje": sections})

    def _read_payload(self, request: HttpRequest) -> tuple[str | None, bool]:
        """Czyta żądanie do znanego kształtu. Nieznana sekcja daje `None`."""
        try:
            dane = json.loads(request.body.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return None, False
        if not isinstance(dane, dict):
            return None, False
        title = dane.get("sekcja")
        open_it = dane.get("rozwinieta")
        if not isinstance(title, str) or not isinstance(open_it, bool):
            return None, False
        if title not in KNOWN_SECTIONS:
            return None, False
        return title, open_it


def open_menu_sections(request: HttpRequest) -> dict[str, Any]:
    """Procesor kontekstu: które sekcje menu ma rozwinięte to konto.

    Szablon menu potrzebuje tego **przy renderowaniu**, a nie po wczytaniu strony — inaczej
    sekcje mrugałyby przy każdym przejściu. Dla konta bez zapisanych preferencji zwracamy
    pustą listę i wtedy zostaje domyślne zachowanie Unfolda: otwarta ta sekcja, w której
    właśnie jesteś.
    """
    uzytkownik = getattr(request, "user", None)
    if uzytkownik is None or not uzytkownik.is_authenticated or not uzytkownik.is_staff:
        return {"otwarte_sekcje_menu": []}
    preferences = PanelPreferences.objects.filter(user=uzytkownik).first()
    return {"otwarte_sekcje_menu": preferences.open_sections if preferences else []}
