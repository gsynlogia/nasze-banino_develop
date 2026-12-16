"""Znacznik szablonu wstawiający treść redakcyjną na stronę.

Szablony nie używają `|safe` na polach z bazy — nigdy. Zamiast tego jest jeden filtr,
który **czyści treść przy każdym wyświetleniu** i dopiero wtedy oznacza ją jako
bezpieczną. Czyszczenie zostaje więc zrobione dwa razy: przy zapisie (model) i przy
odczycie (tutaj). To nie zapas z niedopatrzenia — treść mogła trafić do bazy przed
wprowadzeniem edytora, migracją albo wprost z powłoki, a strona ma być bezpieczna
niezależnie od tego, jak treść tam weszła.
"""

from __future__ import annotations

from django import template
from django.utils.safestring import SafeString

from ..tresc_html import na_html, na_tekst

register = template.Library()


@register.filter(name="tresc")
def tresc(surowa: str | None) -> SafeString:
    """Treść redakcyjna jako bezpieczny HTML. Zwykły tekst dostaje akapity."""
    return na_html(surowa or "")


@register.filter(name="tresc_tekst")
def tresc_tekst(surowa: str | None) -> str:
    """Ta sama treść bez znaczników — do opisów dla wyszukiwarek i podglądów."""
    return na_tekst(surowa or "")
