"""Formularz zgłoszenia wydarzenia przez mieszkańca."""

from __future__ import annotations

from django import forms

from apps.core.forms import StyledFormMixin

from .models import Event


class EventSubmissionForm(StyledFormMixin, forms.ModelForm):
    """Zgłoszenie wydarzenia. Publikacja wymaga zatwierdzenia przez redakcję."""

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        self.style_fields()

    class Meta:
        model = Event
        fields = (
            "title",
            "category",
            "starts_at",
            "location",
            "latitude",
            "longitude",
            "description",
            "organizer",
            "contact",
            "is_free",
            "price_label",
        )
        labels = {
            "title": "Nazwa wydarzenia",
            "category": "Kategoria",
            "starts_at": "Data i godzina",
            "location": "Miejsce",
            "description": "Opis",
            "organizer": "Organizator",
            "contact": "Kontakt",
            "is_free": "Wstęp wolny",
            "price_label": "Opis ceny",
        }
        widgets = {
            "starts_at": forms.DateTimeInput(attrs={"type": "datetime-local"}),
            # Pole adresu odpytuje wyszukiwarkę miejsc; podpowiedź wpisuje
            # współrzędne do pól ukrytych. Bez wybrania podpowiedzi zostaje sam
            # tekst — wydarzenie zapisze się, tylko bez mapy.
            "location": forms.TextInput(
                attrs={
                    "data-map-pole-adresu": "",
                    "autocomplete": "off",
                    "placeholder": "np. Rynek 1, Banino",
                }
            ),
            "latitude": forms.HiddenInput(attrs={"data-map-pole-szerokosc": ""}),
            "longitude": forms.HiddenInput(attrs={"data-map-pole-dlugosc": ""}),
        }

    def clean_description(self) -> str:
        description = self.cleaned_data["description"].strip()
        if len(description) < 30:
            raise forms.ValidationError("Opis musi mieć co najmniej 30 znaków.")
        return description
