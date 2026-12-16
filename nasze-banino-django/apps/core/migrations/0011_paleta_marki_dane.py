"""Przepisuje barwy zapisane w bazie na paletę marki.

Paleta w panelu miała 24 domyślne odcienie Tailwinda i to z nich brały się barwy
plakietek kategorii, kafelków forum i kreacji reklamowych — niebieski, fiołkowy,
różowy, żółty, żaden z czerwieni ani granatu portalu. Rozkaz Szymona z 2026-08-03:
portal ma nie wyglądać na złożony przez sztuczną inteligencję, przy zachowaniu barw
marki. Nowa paleta jest w `apps/core/palety.py`.

Migracja jest **konieczna, nie kosmetyczna**: Tailwind buduje arkusz z klas, które
widzi w plikach. Klasa spoza palety znika z arkusza, więc rekord z nią miałby
przezroczyste tło — dokładnie ta wpadka, która kiedyś zabrała zielone tło banerowi
apteki.

Przepisujemy pola, które trzymają **barwę** (tło plakietki, tło kafelka, tło i tekst
pomocniczy kreacji, klasę kwadratu z ikoną). Pola z parą „ciemny napis na białym
przycisku" (`cta_class`, `note_class`, `body_class`) zostają nietknięte: tam barwa
należy do reklamodawcy, a nie do wyglądu portalu, i zamiana zrobiłaby biały napis
na białym tle.

Migracja jest odwracalna — wstecz nie zgadujemy pierwotnego odcienia (kilka starych
klas prowadzi do jednej nowej), więc krok wstecz nic nie zmienia i mówi o tym wprost.
"""

from __future__ import annotations

from django.db import migrations

from apps.core.palety import DZIALY, na_palete_marki

#: Model → pola, w których siedzi barwa z palety.
POLA: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("news", "Category", ("badge_class",)),
    ("forum", "ForumCategory", ("color_class",)),
    (
        "banners",
        "Banner",
        ("background_class", "text_class", "accent_class", "icon_class"),
    ),
)

#: Modele, w których barwę wybiera **nazwa działu**, a nie stara wartość.
DZIALOWE: tuple[tuple[str, str, str], ...] = (
    ("news", "Category", "badge_class"),
    ("forum", "ForumCategory", "color_class"),
)


def na_marke(apps, schema_editor) -> None:
    """Przepisuje wszystkie zapisane barwy na paletę marki."""
    for etykieta, nazwa, pola in POLA:
        model = apps.get_model(etykieta, nazwa)
        for rekord in model.objects.all():
            zmienione = []
            for pole in pola:
                stara = getattr(rekord, pole)
                nowa = na_palete_marki(stara)
                if nowa != stara:
                    setattr(rekord, pole, nowa)
                    zmienione.append(pole)
            if zmienione:
                rekord.save(update_fields=zmienione)

    # Działy dostają barwę z tablicy działów. Bez tego dwa różne działy wychodzą
    # w tym samym tonie: stary żółty i stary pomarańczowy prowadzą do jednej ochry.
    # Dział dodany przez administratora zostaje z barwą przepisaną wyżej.
    for etykieta, nazwa, pole in DZIALOWE:
        model = apps.get_model(etykieta, nazwa)
        for rekord in model.objects.all():
            zamierzona = DZIALY.get(rekord.name)
            if zamierzona is not None and getattr(rekord, pole) != zamierzona:
                setattr(rekord, pole, zamierzona)
                rekord.save(update_fields=[pole])


def wstecz(apps, schema_editor) -> None:
    """Krok wstecz nic nie robi — z jednej nowej barwy nie da się odtworzyć starej."""


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0010_pomoc_do_pola_tresci"),
        ("news", "0006_paleta_marki"),
        ("forum", "0006_paleta_marki"),
        ("banners", "0007_paleta_marki"),
    ]

    operations = [migrations.RunPython(na_marke, wstecz)]
