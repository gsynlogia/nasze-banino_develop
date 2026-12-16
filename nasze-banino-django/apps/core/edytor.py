"""Edytor treści w panelu administratora — widget i wspólne zachowanie modeli.

Rozkaz Szymona z 2026-08-02: pola treści w panelu mają mieć edytor, w którym pogrubienie
robi się przyciskiem, a nie wpisywaniem znaczników z pamięci.

Podział zadań jest tu istotny:

* **widget** (`EdytorTresci`) dokłada do zwykłego `<textarea>` znacznik `data-edytor`
  i pakiet przeglądarkowy. Zwykłe pole tekstowe zostaje pod spodem, więc formularz
  wysyła się i **działa nawet wtedy, gdy skrypty nie wstaną**,
* **model** (`TrescHtmlMixin`) czyści treść przy zapisie — czyli w jednym miejscu dla
  panelu, seedera, komend i powłoki. Gdyby czyszczenie siedziało tylko w formularzu
  panelu, wystarczyłby jeden zapis z innej strony, żeby do bazy weszło cokolwiek.

Które pola dostają edytor, a które **nie** — i dlaczego:

* dostają: treść artykułu, strony informacyjnej, opis firmy, opis wydarzenia,
  wprowadzenie i opis w dokumentacji, instrukcja przelewu,
* nie dostają: opis dla wyszukiwarek, lista miejscowości (po jednej w wierszu),
  dopiski do `robots.txt`, fragmenty kodu w dokumentacji, treści pisane przez klientów
  (komentarze, wątki, oceny). W każdym z tych miejsc HTML zepsułby funkcję pola —
  wyszukiwarka pokazałaby znaczniki dosłownie, a `robots.txt` przestałby być plikiem
  tekstowym.
"""

from __future__ import annotations

from typing import Any, ClassVar

from django import forms
from django.db import models

from .tresc_html import oczysc


class EdytorTresci(forms.Textarea):
    """Pole treści z edytorem w panelu.

    Pod spodem zostaje `<textarea>` z prawdziwą wartością — to on jest wysyłany. Edytor
    tylko nakłada się na niego w przeglądarce i przy każdej zmianie przepisuje treść
    z powrotem do pola. Dzięki temu wyłączony JavaScript nie odbiera możliwości edycji,
    a formularz nie zależy od biblioteki.
    """

    class Media:
        css = {"all": ("dist/edytor.css",)}
        js = ("dist/edytor.js",)

    def __init__(self, attrs: dict[str, Any] | None = None) -> None:
        polaczone: dict[str, Any] = {
            "data-edytor": "",
            # Wysokość dla stanu bez skryptów; z edytorem i tak rośnie z treścią.
            "rows": 12,
        }
        if attrs:
            polaczone.update(attrs)
        super().__init__(polaczone)


class TrescHtmlMixin(models.Model):
    """Model, którego wskazane pola trzymają oczyszczony HTML.

    `pola_html` wymienia pola treści. Czyszczenie idzie przy każdym zapisie, także
    częściowym (`update_fields`) — wtedy tylko dla pól, które faktycznie się zapisują,
    żeby nie odczytywać i nie nadpisywać reszty.
    """

    pola_html: ClassVar[tuple[str, ...]] = ()

    class Meta:
        abstract = True

    def save(self, *args: object, **kwargs: object) -> None:
        zapisywane = kwargs.get("update_fields")
        for nazwa in self.pola_html:
            if zapisywane is not None and nazwa not in zapisywane:
                continue
            wartosc = getattr(self, nazwa, "")
            if isinstance(wartosc, str):
                setattr(self, nazwa, oczysc(wartosc))
        super().save(*args, **kwargs)


class EdytorAdminMixin:
    """Dokłada edytor do wszystkich pól treści danego modelu.

    Listy pól nie powtarzamy w panelu — bierzemy ją z modelu (`pola_html`). Dzięki temu
    jest jedno źródło prawdy: dopisanie pola do `pola_html` włącza i czyszczenie przy
    zapisie, i edytor w panelu. Pilnuje tego test: każdy model z `pola_html` musi mieć
    ekran (albo wiersz formularza) z tym miksem.
    """

    def formfield_for_dbfield(
        self, db_field: models.Field, request: object, **kwargs: object
    ) -> Any:
        pola = getattr(getattr(self, "model", None), "pola_html", ())
        if db_field.name in pola:
            kwargs["widget"] = EdytorTresci
        return super().formfield_for_dbfield(db_field, request, **kwargs)  # type: ignore[misc]
