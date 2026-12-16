"""Decyzja o publikacji ogłoszenia — w jednym miejscu dla wszystkich dróg dojścia.

Ogłoszenie może dotrzeć do publikacji czterema drogami: bezpłatny pakiet w kreatorze,
zapłacone zamówienie, kliknięcie w link potwierdzający adres e-mail i zatwierdzenie
w panelu administratora. Gdyby każda z nich sama rozstrzygała, czy wolno już
publikować, wystarczyłby jeden pominięty warunek, żeby ogłoszenie niepotwierdzonego
gościa trafiło na portal.
"""

from __future__ import annotations

from django.db.models import QuerySet

from apps.core.moderacja import StatusModeracji

from .models import Listing, ListingStatus


def is_payment_required(listing: Listing) -> bool:
    """Czy pakiet ogłoszenia wymaga zapłaty przed publikacją."""
    package = listing.package
    return package.is_premium and package.price > 0


def _ustaw_status(listing: Listing, status: str) -> str:
    """Zapisuje stan tylko wtedy, gdy naprawdę się zmienia."""
    if listing.status != status:
        listing.status = status
        listing.save(update_fields=["status", "updated_at"])
    return status


def finalize_listing(listing: Listing) -> str:
    """Ustawia stan ogłoszenia po spełnieniu kolejnego warunku i zwraca ten stan.

    Kolejność warunków jest istotna:

    1. **adres e-mail** — nie prowadzimy do bramki płatniczej kogoś, kto podał adres,
       którego jeszcze nie potwierdził,
    2. **opłata** — pakiet płatny musi być opłacony,
    3. **zatwierdzenie w panelu** — dopiero decyzja administratora wystawia ogłoszenie
       na portal (rozkaz Szymona z 2026-08-02).

    Zatwierdzanie jest na końcu świadomie: administrator ocenia treść, która jest już
    kompletna i opłacona, i nie oglądamy w kolejce ogłoszeń, których autor porzucił
    w połowie. Ogłoszenie odrzucone po opłaceniu widać w panelu razem z zamówieniem,
    więc decyzja o zwrocie zostaje przy człowieku, a nie przy automacie.
    """
    if not listing.owner.email_confirmed:
        return _ustaw_status(listing, ListingStatus.AWAITING_EMAIL)

    # Import miejscowy: płatności zależą od ogłoszeń, więc zależność w drugą stronę
    # na poziomie modułu zamknęłaby się w pętlę.
    from apps.payments.models import PaymentStatus

    already_paid = listing.payments.filter(status=PaymentStatus.PAID).exists()
    if is_payment_required(listing) and not already_paid:
        return _ustaw_status(listing, ListingStatus.AWAITING_PAYMENT)

    if listing.moderation_status == StatusModeracji.ODRZUCONE:
        return _ustaw_status(listing, ListingStatus.REJECTED)
    if listing.moderation_status == StatusModeracji.NOWE:
        return _ustaw_status(listing, ListingStatus.AWAITING_REVIEW)

    listing.publish()
    return ListingStatus.PUBLISHED


def listings_awaiting_email(user_id: int) -> QuerySet[Listing]:
    """Ogłoszenia wstrzymane do potwierdzenia adresu przez danego właściciela."""
    return Listing.objects.filter(
        owner_id=user_id, status=ListingStatus.AWAITING_EMAIL
    ).select_related("package", "owner")


def release_after_email_confirmation(user_id: int) -> list[Listing]:
    """Odblokowuje ogłoszenia wstrzymane do potwierdzenia adresu.

    Zwraca te, które faktycznie zmieniły stan — widok pokazuje z tego komunikat,
    więc lista musi odpowiadać rzeczywistości, a nie zamiarowi.
    """
    released: list[Listing] = []
    for listing in listings_awaiting_email(user_id):
        if finalize_listing(listing) != ListingStatus.AWAITING_EMAIL:
            released.append(listing)
    return released
