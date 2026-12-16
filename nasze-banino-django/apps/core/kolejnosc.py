"""Zmiana kolejności w panelu przez przeciąganie wierszy.

Rozkaz Szymona z 2026-08-02: „jak masz jakąś kolejność czegokolwiek w panelu
admina, to to ma być drag and drop". Wcześniej trzeba było wpisać numer w pole,
zapisać i sprawdzić, co z tego wyszło.

Jak to działa: mixin dokłada liście w panelu skrypt i własny adres zapisu.
Przeglądarka po upuszczeniu wiersza wysyła nową kolejność identyfikatorów,
a serwer przepisuje pole `order` w jednej transakcji.

Bezpieczeństwo: adres zapisu wymaga zalogowanego konta z prawem edycji **tego**
modelu i tokenu CSRF — sprawdza to sam `ModelAdmin`, bo trasa żyje wewnątrz jego
zestawu adresów.
"""

from __future__ import annotations

import json
from typing import Any

from django.db import transaction
from django.http import HttpRequest, HttpResponse, HttpResponseBadRequest, JsonResponse
from django.urls import URLPattern, path


class SortowalnyAdminMixin:
    """Dokłada liście panelu przeciąganie wierszy zamiast pola z numerem.

    Model musi mieć pole liczbowe `order`. Mixin idzie **przed** `ModelAdmin`.
    """

    #: Pole, w którym trzymana jest kolejność.
    pole_kolejnosci = "order"

    #: Lista panelu z dołożonym adresem zapisu kolejności.
    change_list_template = "admin/kolejnosc_changelist.html"

    def get_urls(self) -> list[URLPattern]:
        """Dokłada adres zapisu kolejności do adresów tego modelu."""
        wlasne = [
            path(
                "kolejnosc/",
                self.admin_site.admin_view(self.zapisz_kolejnosc),  # type: ignore[attr-defined]
                name=f"{self.model._meta.app_label}_{self.model._meta.model_name}_kolejnosc",  # type: ignore[attr-defined]
            )
        ]
        return wlasne + super().get_urls()  # type: ignore[misc]

    def changelist_view(
        self, request: HttpRequest, extra_context: dict[str, Any] | None = None
    ) -> HttpResponse:
        """Podaje szablonowi adres zapisu i nazwę pola kolejności."""
        kontekst = extra_context or {}
        kontekst["adres_kolejnosci"] = request.path.rstrip("/") + "/kolejnosc/"
        return super().changelist_view(request, kontekst)  # type: ignore[misc]

    def zapisz_kolejnosc(self, request: HttpRequest) -> HttpResponse:
        """Przyjmuje nową kolejność identyfikatorów i przepisuje pole `order`.

        Zapis idzie jedną transakcją: albo przestawia się cała lista, albo nic.
        Inaczej przerwane żądanie zostawiłoby dwa wiersze z tym samym numerem.
        """
        if request.method != "POST":
            return HttpResponseBadRequest("Kolejność zapisuje się metodą POST.")
        try:
            dane = json.loads(request.body.decode("utf-8"))
            identyfikatory = [int(wartosc) for wartosc in dane["kolejnosc"]]
        except (ValueError, KeyError, TypeError):
            return HttpResponseBadRequest("Oczekiwano listy identyfikatorów w polu „kolejnosc”.")

        model = self.model  # type: ignore[attr-defined]
        istniejace = set(
            model._default_manager.filter(pk__in=identyfikatory).values_list("pk", flat=True)
        )
        # Identyfikator spoza tabeli to nie jest pomyłka do przemilczenia —
        # oznacza, że przeglądarka wysłała coś, czego nie ma.
        if set(identyfikatory) != istniejace:
            return HttpResponseBadRequest("Lista zawiera pozycje, których nie ma w tabeli.")

        with transaction.atomic():
            for numer, klucz in enumerate(identyfikatory, start=1):
                model._default_manager.filter(pk=klucz).update(
                    **{self.pole_kolejnosci: numer}
                )
        return JsonResponse({"zapisano": len(identyfikatory)})


class PrzeciaganieWierszyMixin:
    """Kolejność wierszy formularza (inline) ustawiana przeciąganiem, nie liczbą.

    Silnik przeciągania daje unfold — wystarczy podać `ordering_field`, a on rysuje
    uchwyt i przestawia numery w polach `order`. Zapis idzie razem z formularzem, bo
    wiersze mogą jeszcze nie istnieć w bazie i nie ma czego zapisywać osobno. Tym różni
    się to od listy w panelu (`SortowalnyAdminMixin`), gdzie rekordy już istnieją
    i kolejność zapisuje się od razu po upuszczeniu.

    🔴 **`hide_ordering_field` musi zostać wyłączone.** Unfold rysuje uchwyt **w środku**
    komórki z polem kolejności, więc schowanie tej komórki chowa razem z liczbą sam
    uchwyt — i przeciąganie przestaje być możliwe. Sprawdzone w przeglądarce 2026-08-02:
    uchwyt miał wtedy zerową szerokość i nie dawał się złapać. Dlatego komórka zostaje,
    a znika z niej samo pole liczbowe — robi to arkusz `panel/panel.css`.
    """

    ordering_field = "order"
    hide_ordering_field = False
