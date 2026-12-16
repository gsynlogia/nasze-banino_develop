"""Zakłada działy strony głównej dla portalu, który już stoi.

Rozkaz Szymona z 2026-08-03: strona główna ma być dłuższa i zarządzalna z panelu.
Sekcje przenieśliśmy z szablonu do rekordów `BlokStronyGlownej`, więc portal bez tych
rekordów miałby stronę główną z samym czołem i banerami — puste miejsce zamiast treści.

Migracja jest więc **konieczna, nie kosmetyczna**. Ustawienia domyślne (nagłówek,
liczba pozycji, kolejność) są te same, co w seederze — jedno źródło prawdy siedzi
w rejestrze `apps/core/bloki_strony.py`, a nie w dwóch listach do ręcznego pilnowania.

Wstecz: usuwamy tylko te rekordy, które migracja zakłada. Dział dołożony potem
w panelu zostaje, bo nie jest nasz.
"""

from __future__ import annotations

from django.db import migrations

#: Kolejność działów na świeżo założonej stronie głównej. Wiadomości najpierw, potem
#: to, co dzieje się w okolicy, na końcu katalog firm i zdjęcia — tak jak układają
#: to lokalne portale, od informacji do usług.
KOLEJNOSC: tuple[str, ...] = (
    "wiadomosci",
    "wydarzenia",
    "najczesciej_czytane",
    "sport",
    "ogloszenia",
    "forum",
    "firmy",
    "galeria",
)


def zaloz(apps, schema_editor) -> None:
    """Zakłada brakujące działy, nie ruszając tych, które już są."""
    from apps.core.bloki_strony import RODZAJE

    Blok = apps.get_model("core", "BlokStronyGlownej")
    for pozycja, kod in enumerate(KOLEJNOSC):
        rodzaj = RODZAJE[kod]
        Blok.objects.get_or_create(
            rodzaj=kod,
            defaults={
                "naglowek": rodzaj.domyslny_naglowek,
                "liczba_pozycji": rodzaj.domyslna_liczba,
                "is_active": True,
                "order": pozycja,
            },
        )


def usun(apps, schema_editor) -> None:
    """Zdejmuje działy założone tą migracją."""
    Blok = apps.get_model("core", "BlokStronyGlownej")
    Blok.objects.filter(rodzaj__in=KOLEJNOSC).delete()


class Migration(migrations.Migration):
    dependencies = [("core", "0013_bloki_strony_glownej")]

    operations = [migrations.RunPython(zaloz, usun)]
