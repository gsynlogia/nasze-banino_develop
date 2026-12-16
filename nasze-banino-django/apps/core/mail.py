"""Wysyłka maili transakcyjnych portalu.

Jedno wejście dla całego portalu, żeby nadawca, tytuł i szablon nie rozjechały się
między miejscami wysyłki. Treść jest w szablonach (`templates/mail/`), a nie
wklejona w kod — tekst maila to treść, nie logika.

Backend ustawia konfiguracja Django: w środowisku lokalnym mail leci na konsolę,
na serwerze przez SMTP Postmarka. Kod wysyłający nie musi wiedzieć, który to.
"""

from __future__ import annotations

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.http import HttpRequest
from django.template.loader import render_to_string
from django.urls import reverse

from .services import site_settings


def absolute_url(request: HttpRequest, url_name: str, **kwargs: object) -> str:
    """Pełny adres z nazwy trasy — link w mailu musi zawierać domenę.

    Bierzemy go z bieżącego żądania, więc ten sam kod daje poprawny link i lokalnie,
    i na serwerze, bez drugiego pola konfiguracji, które można zapomnieć zmienić.
    """
    return request.build_absolute_uri(reverse(url_name, kwargs=kwargs))


def send_transactional(
    *,
    subject: str,
    recipient: str,
    template_base: str,
    context: dict[str, object],
) -> int:
    """Wysyła jeden mail w dwóch postaciach: tekstowej i HTML.

    Postać tekstowa nie jest ozdobą — bez niej filtry antyspamowe traktują wiadomość
    znacznie gorzej, a część czytników pokazałaby pustą treść.

    Zwraca liczbę wysłanych wiadomości, żeby wywołujący mógł to sprawdzić,
    a nie założyć.
    """
    portal = site_settings()
    full_context = {"site": portal, **context}
    text_body = render_to_string(f"mail/{template_base}.txt", full_context)
    html_body = render_to_string(f"mail/{template_base}.html", full_context)
    message = EmailMultiAlternatives(
        subject=f"{subject} — {portal.site_name}",
        body=text_body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[recipient],
    )
    message.attach_alternative(html_body, "text/html")
    return message.send()
