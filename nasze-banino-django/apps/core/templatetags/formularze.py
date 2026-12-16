"""Drobne pomoce szablonów formularzy.

Django nie umie sprawdzić w szablonie, czy pole ma atrybut z myślnikiem w nazwie
(`{{ field.field.widget.attrs.data-map-pole-adresu }}` to dla silnika trzy odjęcia).
Stąd ten filtr — jedna linijka, dzięki której wspólny szablon pól potrafi rozpoznać
pole adresu i narysować je razem z mapą.
"""

from __future__ import annotations

from django import template
from django.forms import BoundField

register = template.Library()


@register.filter
def ma_atrybut(pole: BoundField, nazwa: str) -> bool:
    """Czy widget pola ma podany atrybut HTML."""
    return nazwa in getattr(pole.field.widget, "attrs", {})
