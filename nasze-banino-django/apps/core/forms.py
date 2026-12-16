"""Wspólna stylistyka formularzy.

Klasy Tailwind dokładamy w jednym miejscu, a nie przy każdym polu w każdym
szablonie. Zmiana wyglądu pól to zmiana w jednym pliku.
"""

from __future__ import annotations

from django import forms

TEXT_CLASSES = (
    "w-full border border-gray-200 px-3 py-2.5 text-[14px] "
    "focus:outline-none focus:border-[#D0021B] transition-colors"
)
# Na telefonie pole wyboru ma 24 px, na komputerze zostaje 16 px z projektu.
# WCAG 2.5.8 wymaga celu 24×24; 16 px to cel, w który palcem trafia się na drugi
# raz — audyt telefonu (`tools/audyt_mobilny.mjs`) zgłaszał to na formularzu
# zgłoszenia wydarzenia, gdzie etykieta stoi nad polem, a nie obejmuje go.
CHECKBOX_CLASSES = "w-6 h-6 md:w-4 md:h-4 accent-[#D0021B]"
CHECKBOX_LIST_CLASSES = "space-y-1.5 text-[14px]"


class StyledFormMixin:
    """Nakłada spójne klasy na widgety formularza."""

    def style_fields(self) -> None:
        """Dokłada klasy do wszystkich pól. Wołane z `__init__` formularza."""
        for field in self.fields.values():  # type: ignore[attr-defined]
            widget = field.widget
            if isinstance(widget, forms.CheckboxInput):
                widget.attrs.setdefault("class", CHECKBOX_CLASSES)
            elif isinstance(widget, (forms.CheckboxSelectMultiple, forms.RadioSelect)):
                widget.attrs.setdefault("class", CHECKBOX_LIST_CLASSES)
            elif isinstance(widget, forms.HiddenInput):
                continue
            else:
                widget.attrs.setdefault("class", TEXT_CLASSES)


class NewsletterForm(forms.Form):
    """Zapis na newsletter ze stopki — jedno pole, jedna walidacja."""

    email = forms.EmailField(label="Adres e-mail", max_length=254)

    def clean_email(self) -> str:
        return self.cleaned_data["email"].strip().lower()
