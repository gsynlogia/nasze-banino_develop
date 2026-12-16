"""Obsługa potwierdzania adresu e-mail.

Wysyłka i limit częstotliwości siedzą tutaj, a nie w widoku, bo o link prosi się
z trzech miejsc: po rejestracji, po dodaniu ogłoszenia jako gość i z przycisku
„wyślij ponownie". Trzy kopie tej samej logiki oznaczałyby trzy różne limity.
"""

from __future__ import annotations

from django.core.cache import cache
from django.http import HttpRequest

from apps.core.mail import absolute_url, send_transactional

from .models import EmailConfirmation, User

#: Najkrótszy odstęp między dwoma mailami do tego samego konta.
RESEND_COOLDOWN_SECONDS = 120


def cooldown_key(user_id: int) -> str:
    """Klucz blokady ponownej wysyłki — osobny dla każdego konta."""
    return f"accounts:confirmation-cooldown:{user_id}"


def is_resend_blocked(user_id: int) -> bool:
    """Czy dla tego konta trwa jeszcze blokada ponownej wysyłki.

    Świadomie nie zwracamy „ile sekund zostało" — pamięć podręczna nie podaje
    pozostałego czasu, więc taka funkcja musiałaby zmyślać liczbę.
    """
    return cache.get(cooldown_key(user_id)) is not None


def send_email_confirmation(request: HttpRequest, user: User) -> bool:
    """Wystawia link i wysyła mail. Zwraca, czy wiadomość faktycznie poszła.

    Limit częstotliwości obowiązuje **bez wyjątków**. Był tu wcześniej przełącznik
    pomijający go „bo mail jest częścią właśnie zakończonego procesu" — i to była
    dziura: publiczny kreator ogłoszeń pozwalał tym sposobem wypchnąć dowolną liczbę
    wiadomości na cudzy adres. Świeżo założone konto nie ma jeszcze wpisu blokady,
    więc pierwsza wiadomość i tak wychodzi natychmiast.
    """
    if user.email_confirmed:
        return False
    if is_resend_blocked(user.pk):
        return False

    confirmation, token = EmailConfirmation.issue(user)
    link = absolute_url(request, "accounts:confirm_email", token=token)
    sent = send_transactional(
        subject="Potwierdź swój adres e-mail",
        recipient=user.email,
        template_base="potwierdz_email",
        context={
            "user": user,
            "link": link,
            "expires_at": confirmation.expires_at,
            "is_guest": user.is_guest,
        },
    )
    if sent:
        cache.set(cooldown_key(user.pk), True, RESEND_COOLDOWN_SECONDS)
    return bool(sent)
