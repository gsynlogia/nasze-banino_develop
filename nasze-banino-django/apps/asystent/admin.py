"""Panel: dziennik pracy asystenta — tylko do czytania."""

from __future__ import annotations

from django.contrib import admin
from django.http import HttpRequest
from unfold.admin import ModelAdmin

from .models import ZadanieAsystenta


@admin.register(ZadanieAsystenta)
class ZadanieAsystentaAdmin(ModelAdmin):
    """Zapis tego, co asystent zrobił. Nie do edycji — to dziennik, nie treść.

    Dziennik odpowiada na pytanie „skąd wziął się ten artykuł", które przy tekście
    napisanym maszynowo pada zawsze. Dlatego wpisów nie da się dodać ani zmienić z ręki:
    zapis, którym można pokręcić, nie jest dowodem na nic.
    """

    list_display = ("created_at", "dzial", "zamowione", "powstale", "pominiete", "stan", "zlecil")
    list_filter = ("dzial", "stan")
    search_fields = ("tytuly", "serwisy", "komunikat", "autor")
    readonly_fields = (
        "created_at",
        "updated_at",
        "dzial",
        "zamowione",
        "powstale",
        "pominiete",
        "odrzucone_zrodla",
        "stan",
        "autor",
        "zlecil",
        "serwisy",
        "tytuly",
        "komunikat",
    )

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: object = None) -> bool:
        return False
