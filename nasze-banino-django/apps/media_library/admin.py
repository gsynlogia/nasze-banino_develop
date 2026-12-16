"""Panel biblioteki mediów: foldery z plikami w wierszach.

Pliki redaguje się **w folderze**, nie osobno: album wypełnia się hurtem, a przechodzenie
do oddzielnego formularza po każdy plik zniechęcałoby do wgrywania. Osobna lista plików
zostaje do szukania po tytule.

Hasło udostępnienia jest widoczne (rozkaz Szymona: „ja chcę to hasło tak naprawdę widzieć"),
a przy pustym polu panel proponuje gotowe. Powód i kompromis opisuje `models.py`.
"""

from __future__ import annotations

from django.contrib import admin
from django.http import HttpRequest
from django.utils.html import format_html
from unfold.admin import ModelAdmin, TabularInline

from apps.core.kolejnosc import PrzeciaganieWierszyMixin, SortowalnyAdminMixin

from .models import MediaFile, MediaFolder, losowe_haslo


class MediaFileInline(PrzeciaganieWierszyMixin, TabularInline):
    """Pliki folderu, przestawiane przeciąganiem."""

    model = MediaFile
    extra = 1
    fields = ("order", "file", "title", "alt_text")


@admin.register(MediaFolder)
class MediaFolderAdmin(SortowalnyAdminMixin, ModelAdmin):
    list_display = ("name", "parent", "dostep_opis", "liczba_plikow", "order")
    list_filter = ("access", "parent")
    search_fields = ("name", "description")
    autocomplete_fields = ("parent",)
    inlines = (MediaFileInline,)
    readonly_fields = ("podpowiedz_hasla", "adres_folderu")
    fieldsets = (
        (None, {"fields": ("name", "parent", "description", "order")}),
        (
            "Dostęp",
            {
                "fields": ("access", "share_password", "podpowiedz_hasla", "adres_folderu"),
                "description": (
                    "Nowy folder jest domyślnie prywatny — udostępnia się go świadomie. "
                    "🔴 Dostęp dziedziczy się w dół i wygrywa ostrzejszy: folder publiczny "
                    "wewnątrz prywatnego jest prywatny. Pliki biblioteki nie mają adresu "
                    "w katalogu mediów portalu — wychodzą tylko przez stronę, która "
                    "sprawdza dostęp."
                ),
            },
        ),
    )

    @admin.display(description="dostęp wypadkowy")
    def dostep_opis(self, obj: MediaFolder) -> str:
        """Poziom, który naprawdę obowiązuje — z uwzględnieniem folderów nadrzędnych."""
        wypadkowy = obj.dostep_wypadkowy
        nazwa = dict(MediaFolder._meta.get_field("access").choices or ())[wypadkowy]
        if wypadkowy == obj.access:
            return str(nazwa)
        # Gdy poziom bierze się z folderu nadrzędnego, trzeba to powiedzieć wprost —
        # inaczej redaktor widzi „publiczny" i myśli, że udostępnił, a nie udostępnił.
        return f"{nazwa} (z folderu nadrzędnego)"

    @admin.display(description="plików")
    def liczba_plikow(self, obj: MediaFolder) -> int:
        return obj.files.count()

    @admin.display(description="propozycja hasła")
    def podpowiedz_hasla(self, obj: MediaFolder | None) -> str:
        """Gotowe hasło do skopiowania, gdy pole jest puste."""
        if obj is not None and obj.share_password:
            return "Hasło jest ustawione — widzisz je w polu obok."
        return format_html(
            "Możesz użyć: <code>{}</code> — skopiuj do pola obok i zapisz.", losowe_haslo()
        )

    @admin.display(description="adres do wysłania")
    def adres_folderu(self, obj: MediaFolder | None) -> str:
        if obj is None or obj.pk is None:
            return "Adres pojawi się po zapisaniu folderu."
        return obj.get_absolute_url()

    def save_model(
        self, request: HttpRequest, obj: MediaFolder, form: object, change: bool
    ) -> None:
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)


@admin.register(MediaFile)
class MediaFileAdmin(SortowalnyAdminMixin, ModelAdmin):
    """Osobna lista plików — do szukania po tytule, nie do codziennego wgrywania."""

    list_display = ("nazwa_widoczna", "folder", "rodzaj", "rozmiar_kb", "order")
    list_filter = ("folder",)
    search_fields = ("title", "alt_text", "file")
    autocomplete_fields = ("folder",)

    def save_model(self, request: HttpRequest, obj: MediaFile, form: object, change: bool) -> None:
        if not change:
            obj.uploaded_by = request.user
        super().save_model(request, obj, form, change)
