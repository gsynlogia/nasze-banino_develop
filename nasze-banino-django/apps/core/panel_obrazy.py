"""Obrazy w panelu: podgląd miniatury i pola pochodzenia w formularzu.

Powstało z uwagi Szymona z 2026-08-04: „na przykład, gdy mam image preview, tego nie
widzę. Jeżeli wygenerowałeś obraz i go gdzieś wydałeś, to on tutaj jeszcze powinien być
widoczny". Formularz pokazywał samą nazwę pliku — a decyzja „publikować czy nie" zależy
od tego, jak grafika wygląda, nie jak się nazywa.

Mixin jest wspólny dla artykułów i galerii, bo pytanie jest w obu miejscach to samo.
"""

from __future__ import annotations

from typing import Any

from django.contrib import admin
from django.db import models
from django.utils.html import format_html

#: Pola pochodzenia obrazu w kolejności, w jakiej mają stać w formularzu.
#: Jedna definicja, żeby dodanie pola nie wymagało obchodzenia wszystkich paneli.
POLA_POCHODZENIA: tuple[str, ...] = (
    "obraz_ai",
    "obraz_autor",
    "obraz_zrodlo",
    "obraz_licencja",
)

#: Opis sekcji pochodzenia. Tłumaczy, po co te pola są — bez tego wyglądają na
#: nieobowiązkową biurokrację i zostają puste.
OPIS_POCHODZENIA = (
    "Wypełnij, gdy obraz nie jest własnym zdjęciem redakcji. Obraz wygenerowany przez AI "
    "musi być oznaczony — wymaga tego art. 50 rozporządzenia (UE) 2024/1689, stosowany od "
    "2 sierpnia 2026. Przy obrazie cudzym wpisz autora, adres źródła i podstawę użycia; "
    "jeśli regulamin serwisu zabrania przenoszenia grafik, obrazu nie używamy w ogóle."
)


class PodgladObrazuAdminMixin:
    """Dokłada do formularza miniaturę obrazu jako pole tylko do czytania.

    Model musi mieć pole obrazu o nazwie z `pole_obrazu` (domyślnie `image`) i może
    mieć `image_url` — wtedy podgląd bierzemy z `display_image`, czyli dokładnie z tego
    adresu, którego użyje portal. Dzięki temu podgląd w panelu i obraz na stronie nie
    mogą się rozjechać.
    """

    #: Nazwa pola z plikiem obrazu w modelu.
    pole_obrazu: str = "image"

    @admin.display(description="podgląd obrazu")
    def podglad_obrazu(self, obiekt: models.Model | None) -> str:
        """Miniatura przypisanego obrazu albo wyjaśnienie, czego brakuje."""
        if obiekt is None or obiekt.pk is None:
            return "Podgląd pojawi się po zapisaniu."
        adres = getattr(obiekt, "display_image", "") or getattr(
            getattr(obiekt, self.pole_obrazu, None), "url", ""
        )
        if not adres:
            return "Brak obrazu."
        opis = getattr(obiekt, "seo_alt", "") or "podgląd obrazu"
        podpis = getattr(obiekt, "podpis_obrazu", "")
        # `format_html` samo escapuje wartości — adres i opis idą z bazy, więc nie
        # wolno ich wstawiać zwykłym składaniem tekstu.
        obraz = format_html(
            # Bez `loading="lazy"`: pole stoi nisko w formularzu, a obraz ma być gotowy
            # w chwili, gdy redaktor do niego dojedzie. Jeden mały plik nic nie kosztuje.
            '<img src="{}" alt="{}" class="podglad-obrazu">', adres, opis
        )
        if not podpis:
            return obraz
        return format_html(
            '{}<span class="podglad-obrazu-opis">Podpis na portalu: {}</span>', obraz, podpis
        )

    def get_readonly_fields(self, request: Any, obj: models.Model | None = None) -> tuple[str, ...]:
        """Dokłada podgląd do pól tylko do czytania, zachowując te z panelu."""
        istniejace = tuple(super().get_readonly_fields(request, obj))  # type: ignore[misc]
        if "podglad_obrazu" in istniejace:
            return istniejace
        return istniejace + ("podglad_obrazu",)
