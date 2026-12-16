"""Zatwierdzanie treści dodanych przez klientów — jedna warstwa dla całego portalu.

Rozkaz Szymona z 2026-08-02: **nic, co doda klient, nie pojawia się na portalu przed
decyzją administratora.** Bez tego wystarczy jedno ogłoszenie z reklamą obcego serwisu
albo jeden śmieciowy wątek, żeby portal przestał wyglądać jak portal firm i ogłoszeń.

Dlaczego jedna warstwa, a nie osobne rozwiązanie w każdej aplikacji: decyzję trzeba
podejmować w jednym miejscu w panelu, licznik nowych zgłoszeń liczy się przez wszystkie
rodzaje treści naraz, a każda kopia tej samej logiki to okazja do przepuszczenia czegoś
przez zapomniane sito.

Stan trzymamy **na samej treści**, nie w osobnej tabeli zgłoszeń. Osobna tabela
znaczyłaby dwa źródła prawdy o tym, czy coś wolno pokazać — a takie dwa źródła zawsze
w końcu się rozjeżdżają. Zestawienie do panelu składamy z tych samych rekordów
(`zbierz`), więc nie ma czego synchronizować.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING

from django.apps import apps
from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

if TYPE_CHECKING:  # pragma: no cover - tylko dla czytelności typów
    from django.contrib.auth.models import AbstractBaseUser


class StatusModeracji(models.TextChoices):
    """Trzy stany, o które prosił Szymon: nowe, zaakceptowane, odrzucone."""

    NOWE = "nowe", "Nowe — czeka na decyzję"
    ZAAKCEPTOWANE = "zaakceptowane", "Zaakceptowane"
    ODRZUCONE = "odrzucone", "Odrzucone"


class ModerowanaQuerySet(models.QuerySet):
    """Zapytania treści moderowanej. Jedna definicja „wolno pokazać" dla całego portalu.

    Bez tego każdy widok filtrowałby po swojemu i pierwszy zapomniany filtr wystawiłby
    niezatwierdzoną treść na portal.
    """

    def zaakceptowane(self) -> ModerowanaQuerySet:
        return self.filter(moderation_status=StatusModeracji.ZAAKCEPTOWANE)


class ModerowanaTresc(models.Model):
    """Treść, która czeka na decyzję administratora, zanim pokaże się na portalu.

    Domyślny stan to **NOWE** i to jest świadome: gdyby domyślną wartością było
    „zaakceptowane", jedna zapomniana linijka w nowym formularzu wystawiałaby treść
    klienta wprost na portal. Przy domyślnym „nowe" zapomnienie kończy się tym, że
    treść czeka w kolejce — czyli błąd jest widoczny, a nie groźny.

    Treść zakładana z panelu administratora jest zatwierdzana od razu (robi to
    `ModeracjaAdminMixin`), bo tworzy ją ten sam człowiek, który by ją zatwierdzał.
    """

    moderation_status = models.CharField(
        "stan zatwierdzenia",
        max_length=16,
        choices=StatusModeracji.choices,
        default=StatusModeracji.NOWE,
        db_index=True,
    )
    moderation_decided_at = models.DateTimeField("data decyzji", null=True, blank=True)
    moderation_decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="decyzję podjął",
    )
    moderation_reason = models.TextField(
        "powód odrzucenia",
        blank=True,
        help_text=(
            "Zapisujemy, żeby wiadomo było, czemu odrzucone. Przy ogłoszeniu treść "
            "widzi też jego autor w swoim panelu — warto pisać tak, żeby wiedział, "
            "co poprawić."
        ),
    )

    class Meta:
        abstract = True

    # ── stan ────────────────────────────────────────────────────────────────────

    @property
    def czeka_na_decyzje(self) -> bool:
        return self.moderation_status == StatusModeracji.NOWE

    @property
    def jest_zaakceptowana(self) -> bool:
        return self.moderation_status == StatusModeracji.ZAAKCEPTOWANE

    @property
    def jest_odrzucona(self) -> bool:
        return self.moderation_status == StatusModeracji.ODRZUCONE

    # ── decyzje ─────────────────────────────────────────────────────────────────

    def zaakceptuj(self, kto: AbstractBaseUser | None = None) -> bool:
        """Dopuszcza treść na portal. Zwraca, czy stan naprawdę się zmienił.

        Zwracamy wynik, a nie `None`, bo panel pokazuje z tego komunikat — a komunikat
        „zatwierdzono 5" przy dwóch faktycznych zmianach byłby nieprawdą.
        """
        if self.moderation_status == StatusModeracji.ZAAKCEPTOWANE:
            return False
        self._zapisz_decyzje(StatusModeracji.ZAAKCEPTOWANE, kto, "")
        self.po_akceptacji()
        return True

    def odrzuc(self, kto: AbstractBaseUser | None = None, powod: str = "") -> bool:
        """Zatrzymuje treść poza portalem. Zwraca, czy stan naprawdę się zmienił."""
        if self.moderation_status == StatusModeracji.ODRZUCONE:
            return False
        self._zapisz_decyzje(StatusModeracji.ODRZUCONE, kto, powod.strip())
        self.po_odrzuceniu()
        return True

    def _zapisz_decyzje(
        self, status: str, kto: AbstractBaseUser | None, powod: str
    ) -> None:
        self.moderation_status = status
        self.moderation_decided_at = timezone.now()
        self.moderation_decided_by = kto if kto is not None and kto.pk else None
        self.moderation_reason = powod
        self.save(
            update_fields=[
                "moderation_status",
                "moderation_decided_at",
                "moderation_decided_by",
                "moderation_reason",
            ]
        )

    def po_akceptacji(self) -> None:
        """Co ma się stać po dopuszczeniu treści. Domyślnie nic więcej nie trzeba."""

    def po_odrzuceniu(self) -> None:
        """Co ma się stać po odrzuceniu treści. Domyślnie nic więcej nie trzeba."""

    # ── opis dla kolejki w panelu ───────────────────────────────────────────────

    def moderacja_tytul(self) -> str:
        """Jednolinijkowy opis pozycji w kolejce."""
        return str(self)

    def moderacja_wyciag(self) -> str:
        """Początek treści — żeby dało się ocenić bez wchodzenia w szczegóły."""
        return ""

    def moderacja_autor(self) -> str:
        """Kto dodał. Podpis, nie login — w kolejce liczy się czytelność."""
        return ""

    def moderacja_adres_publiczny(self) -> str:
        """Adres na portalu, jeśli treść ma własną stronę."""
        adres = getattr(self, "get_absolute_url", None)
        return adres() if callable(adres) else ""


def skroc(tekst: str, dlugosc: int = 160) -> str:
    """Skraca tekst do wyciągu w kolejce, bez ucinania w połowie znaku ucieczki."""
    zwiniety = " ".join(tekst.split())
    if len(zwiniety) <= dlugosc:
        return zwiniety
    return zwiniety[: dlugosc - 1].rstrip() + "…"


@dataclass(frozen=True, slots=True)
class RodzajTresci:
    """Jeden rodzaj treści podlegający zatwierdzaniu.

    Model podajemy **etykietą**, nie klasą: `apps.core` jest importowany przez
    wszystkie pozostałe aplikacje, więc import ich modeli wprost zamknąłby się w pętlę.
    """

    klucz: str
    etykieta: str
    etykieta_mnoga: str
    model_label: str
    pola_szukania: tuple[str, ...]
    pole_przelacznika: str

    def model(self) -> type[models.Model]:
        aplikacja, nazwa = self.model_label.split(".")
        return apps.get_model(aplikacja, nazwa)


#: Wszystko, co klient może dodać do portalu. Nowy formularz dla klienta = nowa pozycja
#: tutaj, inaczej treść nie trafi do kolejki i nikt jej nie zatwierdzi.
RODZAJE: tuple[RodzajTresci, ...] = (
    RodzajTresci(
        klucz="ogloszenie",
        etykieta="Ogłoszenie",
        etykieta_mnoga="Ogłoszenia",
        model_label="listings.Listing",
        pola_szukania=("title", "description", "seller_label", "location"),
        pole_przelacznika="listings_require_review",
    ),
    RodzajTresci(
        klucz="wydarzenie",
        etykieta="Zgłoszone wydarzenie",
        etykieta_mnoga="Zgłoszone wydarzenia",
        model_label="events.Event",
        pola_szukania=("title", "description", "organizer", "location"),
        pole_przelacznika="events_require_review",
    ),
    RodzajTresci(
        klucz="watek",
        etykieta="Wątek na forum",
        etykieta_mnoga="Wątki na forum",
        model_label="forum.Thread",
        pola_szukania=("title", "content", "author_label"),
        pole_przelacznika="forum_threads_require_review",
    ),
    RodzajTresci(
        klucz="odpowiedz",
        etykieta="Odpowiedź na forum",
        etykieta_mnoga="Odpowiedzi na forum",
        model_label="forum.Reply",
        pola_szukania=("content", "author_label", "thread__title"),
        pole_przelacznika="forum_replies_require_review",
    ),
    RodzajTresci(
        klucz="ocena",
        etykieta="Ocena firmy",
        etykieta_mnoga="Oceny firm",
        model_label="directory.BusinessReview",
        pola_szukania=("comment", "business__name", "author__username"),
        pole_przelacznika="reviews_require_review",
    ),
    RodzajTresci(
        klucz="komentarz",
        etykieta="Komentarz pod artykułem",
        etykieta_mnoga="Komentarze pod artykułami",
        model_label="news.ArticleComment",
        pola_szukania=("content", "author_label", "article__title"),
        pole_przelacznika="comments_require_review",
    ),
)

#: Szybki dostęp po kluczu z adresu. Klucz z żądania zawsze sprawdzamy tym słownikiem —
#: dowolny łańcuch z adresu nigdy nie dobiera się do modelu.
RODZAJE_PO_KLUCZU: dict[str, RodzajTresci] = {rodzaj.klucz: rodzaj for rodzaj in RODZAJE}


def rodzaj_lub_none(klucz: str) -> RodzajTresci | None:
    """Rodzaj treści dla klucza z adresu albo `None`, gdy klucz jest nieznany."""
    return RODZAJE_PO_KLUCZU.get(klucz)


def wymaga_zatwierdzenia(rodzaj: RodzajTresci) -> bool:
    """Czy ten rodzaj treści ma dziś przechodzić przez zatwierdzanie.

    Przełącznik siedzi w panelu, bo portal ma być zarządzalny bez wchodzenia w kod:
    na forum, gdzie rozmowa traci sens przy każdorazowym czekaniu na redakcję, można
    zatwierdzanie wyłączyć, a na ogłoszeniach zostawić.
    """
    from .models import ModerationSettings

    return bool(getattr(ModerationSettings.load(), rodzaj.pole_przelacznika))


def status_dla_nowej_tresci(rodzaj: RodzajTresci) -> str:
    """Stan, z jakim zapisujemy świeżo dodaną treść klienta."""
    if wymaga_zatwierdzenia(rodzaj):
        return StatusModeracji.NOWE
    return StatusModeracji.ZAAKCEPTOWANE


def oznacz_nowa_tresc(obiekt: ModerowanaTresc, klucz_rodzaju: str) -> None:
    """Ustawia stan zatwierdzenia na obiekcie **przed** zapisaniem go w bazie.

    Wołane ze ścieżek publicznych. Nie zapisuje samo — zapis zostaje tam, gdzie był,
    żeby nie mnożyć podróży do bazy przy dodawaniu treści.
    """
    rodzaj = RODZAJE_PO_KLUCZU[klucz_rodzaju]
    obiekt.moderation_status = status_dla_nowej_tresci(rodzaj)


@dataclass(frozen=True, slots=True)
class PozycjaKolejki:
    """Jedna pozycja w kolejce zatwierdzania — gotowa do pokazania w panelu."""

    rodzaj: str
    rodzaj_etykieta: str
    identyfikator: int
    tytul: str
    wyciag: str
    autor: str
    dodano: datetime
    status: str
    status_etykieta: str
    powod: str
    adres_publiczny: str
    adres_panelu: str


def _adres_panelu(obiekt: models.Model) -> str:
    """Adres edycji obiektu w panelu administratora."""
    from django.urls import NoReverseMatch, reverse

    meta = obiekt._meta
    try:
        return reverse(f"admin:{meta.app_label}_{meta.model_name}_change", args=[obiekt.pk])
    except NoReverseMatch:
        # Model bez zarejestrowanego ekranu w panelu — kolejka i tak ma działać.
        return ""


def _na_pozycje(rodzaj: RodzajTresci, obiekt: ModerowanaTresc) -> PozycjaKolejki:
    return PozycjaKolejki(
        rodzaj=rodzaj.klucz,
        rodzaj_etykieta=rodzaj.etykieta,
        identyfikator=obiekt.pk,
        tytul=obiekt.moderacja_tytul(),
        wyciag=obiekt.moderacja_wyciag(),
        autor=obiekt.moderacja_autor(),
        dodano=obiekt.created_at,
        status=obiekt.moderation_status,
        status_etykieta=StatusModeracji(obiekt.moderation_status).label,
        powod=obiekt.moderation_reason,
        adres_publiczny=obiekt.moderacja_adres_publiczny(),
        adres_panelu=_adres_panelu(obiekt),
    )


def _zapytanie(rodzaj: RodzajTresci, status: str, szukaj: str) -> models.QuerySet:
    zapytanie = rodzaj.model()._default_manager.all()
    if status:
        zapytanie = zapytanie.filter(moderation_status=status)
    if szukaj:
        warunek = Q()
        for pole in rodzaj.pola_szukania:
            warunek |= Q(**{f"{pole}__icontains": szukaj})
        zapytanie = zapytanie.filter(warunek)
    return zapytanie.order_by("-created_at")


#: Ile pozycji najwyżej pokazujemy na jednej stronie kolejki. Kolejka „nowe" bywa
#: krótka, ale „wszystkie" po roku pracy portalu to tysiące rekordów — bez ograniczenia
#: strona panelu ładowałaby je wszystkie.
LIMIT_KOLEJKI = 60

#: Ile pozycji trafia do rozwijanego dzwonka w nagłówku.
LIMIT_DZWONKA = 6


def zbierz(
    *,
    status: str = "",
    rodzaj: str = "",
    szukaj: str = "",
    limit: int = LIMIT_KOLEJKI,
) -> tuple[list[PozycjaKolejki], int]:
    """Kolejka zatwierdzania — wszystkie rodzaje treści w jednym zestawieniu.

    Zwraca listę pozycji oraz **pełną** liczbę pasujących rekordów. Druga wartość jest
    po to, żeby panel mógł napisać „pokazuję 60 z 812" — ucięcie bez powiedzenia
    o tym czytałoby się jak „to wszystko".
    """
    wybrane = RODZAJE if not rodzaj else tuple(r for r in RODZAJE if r.klucz == rodzaj)
    pozycje: list[PozycjaKolejki] = []
    razem = 0
    for rodzaj_tresci in wybrane:
        zapytanie = _zapytanie(rodzaj_tresci, status, szukaj)
        razem += zapytanie.count()
        pozycje.extend(
            _na_pozycje(rodzaj_tresci, obiekt) for obiekt in zapytanie[:limit]
        )
    pozycje.sort(key=lambda pozycja: pozycja.dodano, reverse=True)
    return pozycje[:limit], razem


def liczba_czekajacych() -> int:
    """Ile treści czeka na decyzję — licznik przy dzwonku w panelu."""
    return sum(
        rodzaj.model()._default_manager.filter(moderation_status=StatusModeracji.NOWE).count()
        for rodzaj in RODZAJE
    )


def znajdz(klucz_rodzaju: str, identyfikator: str) -> ModerowanaTresc | None:
    """Obiekt wskazany przez żądanie decyzji albo `None`.

    Rodzaj sprawdzamy w rejestrze, a identyfikator musi być liczbą — dowolny łańcuch
    z formularza nie ma jak trafić do zapytania.
    """
    rodzaj = rodzaj_lub_none(klucz_rodzaju)
    if rodzaj is None or not identyfikator.isdecimal():
        return None
    return rodzaj.model()._default_manager.filter(pk=int(identyfikator)).first()
