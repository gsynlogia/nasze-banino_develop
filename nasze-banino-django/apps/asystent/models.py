"""Zapis pracy asystenta AI — co zamówiono, co powstało i skąd.

Rozkaz Szymona z 2026-08-04 nie mówi o dzienniku wprost, ale asystent wystawia treść
na portal na podstawie researchu w sieci. Bez zapisu nie da się później odpowiedzieć na
pytanie „skąd to się wzięło" — a to pytanie przy artykule prasowym pada zawsze.

Dziennik trzyma **serwisy**, w których asystent szukał, i tytuły, które napisał. Nie
trzyma treści: ta jest w artykułach i tam się ją redaguje.
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.core.models import TimeStampedModel

#: Po tym czasie **bez znaku życia** zamówienie „w toku" uznajemy za porzucone.
#:
#: Wątek asystenta jest demonem: przy restarcie kontenera ginie w połowie i zostawia
#: wpis „w toku". Bez tego limitu jeden restart w złym momencie blokowałby asystenta
#: na zawsze, a w panelu nie byłoby widać dlaczego.
#:
#: 🔴 Liczymy od **ostatniego znaku życia** (`znak_zycia_at`), a nie od chwili
#: zamówienia — i to jest poprawka, nie ozdoba. Wcześniej liczyliśmy od `created_at`,
#: a długi przebieg potrafi trwać dłużej: osiem wpisów przy limicie 180 s na zapytanie
#: do modelu i 180 s na grafikę to w najgorszym razie kilkadziesiąt minut. Wtedy blokada
#: zwalniała się **pod żyjącym wątkiem**, redaktor zamawiał ponownie i szły dwa przebiegi
#: naraz — dokładnie to, czemu ta blokada ma zapobiegać.
CZAS_PORZUCENIA = timedelta(minutes=6)

#: Jak długo zakończone zamówienie ma w panelu migać jako świeżo zmienione.
#:
#: Ekran odświeża się sam co kilka sekund, więc zmiana stanu musi się dać zauważyć bez
#: patrzenia w jedno miejsce — inaczej „gotowe" pojawia się po cichu i wygląda tak samo
#: jak wpis z wczoraj.
CZAS_SWIEZOSCI = timedelta(seconds=120)


class AsystentZajety(RuntimeError):
    """Asystent już pracuje nad innym zamówieniem.

    🔴 Nie jest to niedogodność, tylko warunek poprawności. Dwa przebiegi naraz czytają
    ten sam stan portalu („co już mamy"), więc oba uznają ten sam znaleziony temat za
    nowy i portal dostaje dwa artykuły o jednym zdarzeniu. Odsiewanie powtórzeń tego nie
    wyłapie: w chwili sprawdzania żadnego z nich jeszcze nie ma w bazie.
    """


class StanZadania(models.TextChoices):
    """Jak skończyło się zamówienie.

    `W_TOKU` istnieje, bo praca asystenta idzie **w tle**: research i grafiki trwają
    dłużej niż limit odpowiedzi serwera (na DEV zabiło to proces gunicorna, zmierzone
    2026-08-04). Zamówienie jest więc zapisywane od razu, a wynik dopisuje się później.
    """

    W_TOKU = "w_toku", "W toku"
    GOTOWE = "gotowe", "Gotowe"
    PUSTE = "puste", "Nic nowego nie znaleziono"
    BLAD = "blad", "Błąd"


class ZadanieAsystenta(TimeStampedModel):
    """Jedno uruchomienie asystenta z panelu."""

    dzial = models.CharField("dział", max_length=10)
    zamowione = models.PositiveSmallIntegerField("zamówione wpisy")
    powstale = models.PositiveSmallIntegerField("powstałe wpisy", default=0)
    pominiete = models.PositiveSmallIntegerField("pominięte jako powtórzenia", default=0)
    odrzucone_zrodla = models.PositiveSmallIntegerField(
        "odrzucone z braku potwierdzenia", default=0
    )
    stan = models.CharField(
        "stan", max_length=10, choices=StanZadania.choices, default=StanZadania.GOTOWE
    )
    autor = models.CharField("podpis autora", max_length=120, blank=True)
    zlecil = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="zadania_asystenta",
        verbose_name="zlecił",
    )
    serwisy = models.TextField(
        "serwisy z researchu",
        blank=True,
        help_text="Adresy, które asystent otworzył. Po jednym w wierszu.",
    )
    tytuly = models.TextField(
        "napisane tytuły", blank=True, help_text="Po jednym w wierszu."
    )
    komunikat = models.TextField("komunikat", blank=True)
    cost_usd = models.DecimalField(
        "koszt przebiegu w dolarach",
        max_digits=8,
        decimal_places=4,
        default=Decimal("0"),
        help_text="Różnica salda u dostawcy grafik przed i po pracy.",
    )
    balance_usd = models.DecimalField(
        "saldo po przebiegu",
        max_digits=10,
        decimal_places=4,
        null=True,
        blank=True,
        help_text="Ile zostało na koncie fal.ai. Puste, gdy nie udało się sprawdzić.",
    )
    zakonczone_at = models.DateTimeField("zakończono", null=True, blank=True, editable=False)
    znak_zycia_at = models.DateTimeField(
        "ostatni znak życia",
        null=True,
        blank=True,
        editable=False,
        help_text="Kiedy pracujący wątek ostatni raz się odezwał. Po tym poznajemy, że zginął.",
    )

    class Meta:
        verbose_name = "zadanie asystenta"
        verbose_name_plural = "dziennik asystenta"
        ordering = ("-created_at",)
        constraints = [
            # 🔴 Blokada „jedno zamówienie naraz" stoi w **bazie**, nie w pamięci
            # procesu. Portal chodzi na kilku procesach roboczych gunicorna, więc
            # zamek w Pythonie (`threading.Lock`) obowiązywałby tylko jeden z nich
            # i dwie zakładki w przeglądarce nadal potrafiłyby wystartować dwa
            # przebiegi. Warunkowy indeks unikalny obowiązuje wszystkich i zadziała
            # tak samo, gdy portal przejdzie na PostgreSQL.
            models.UniqueConstraint(
                fields=["stan"],
                condition=models.Q(stan=StanZadania.W_TOKU),
                name="asystent_jedno_zadanie_w_toku",
            )
        ]

    def __str__(self) -> str:
        return f"{self.dzial} — {self.created_at:%Y-%m-%d %H:%M}"

    def save(self, *args: object, **kwargs: object) -> None:
        # Chwilę zakończenia zapisujemy tu, a nie w wywołującym: stan zmienia się
        # w kilku miejscach (koniec pracy, brak wyników, błąd w wątku) i każde z nich
        # musiałoby o tym pamiętać osobno.
        if self.stan != StanZadania.W_TOKU and self.zakonczone_at is None:
            self.zakonczone_at = timezone.now()
            # 🔴 Przy zapisie wybranych pól trzeba dołożyć `zakonczone_at` do listy,
            # inaczej ustawienie wyżej nie trafiłoby do bazy i licznik czasu w dzienniku
            # zostałby pusty. Bez tego pierwsze `save(update_fields=["stan"])` dopisane
            # w przyszłości psułoby dziennik po cichu, a testy by tego nie zobaczyły.
            pola = kwargs.get("update_fields")
            if pola is not None:
                kwargs["update_fields"] = [*pola, "zakonczone_at"]
        super().save(*args, **kwargs)  # type: ignore[arg-type]

    def daj_znak_zycia(self) -> None:
        """Odnotowuje, że pracujący wątek żyje. Wołane po każdym powstałym wpisie."""
        teraz = timezone.now()
        self.znak_zycia_at = teraz
        # `update`, nie `save`: wątek trzyma w pamięci kopię z początku pracy i pełny
        # zapis nadpisałby liczniki dopisane w międzyczasie.
        type(self).objects.filter(pk=self.pk).update(znak_zycia_at=teraz)

    @property
    def pracuje(self) -> bool:
        return self.stan == StanZadania.W_TOKU

    @property
    def sekundy_pracy(self) -> int:
        """Ile sekund trwa (albo trwało) to zamówienie."""
        koniec = self.zakonczone_at or timezone.now()
        return max(0, int((koniec - self.created_at).total_seconds()))

    @property
    def porzucone(self) -> bool:
        """Wpis „w toku", który od `CZAS_PORZUCENIA` nie dał znaku życia."""
        return (
            self.pracuje
            and timezone.now() - (self.znak_zycia_at or self.created_at) > CZAS_PORZUCENIA
        )

    @property
    def swiezo_skonczone(self) -> bool:
        """Czy stan zmienił się na tyle niedawno, żeby zwrócić na to uwagę w panelu."""
        if self.pracuje or self.zakonczone_at is None:
            return False
        return timezone.now() - self.zakonczone_at <= CZAS_SWIEZOSCI

    @property
    def lista_serwisow(self) -> list[str]:
        return [wiersz.strip() for wiersz in self.serwisy.splitlines() if wiersz.strip()]

    @property
    def lista_tytulow(self) -> list[str]:
        return [wiersz.strip() for wiersz in self.tytuly.splitlines() if wiersz.strip()]


class ImageVerdict(models.TextChoices):
    """Ocena wygenerowanej grafiki wystawiona przez model.

    🔴 Powstało z konkretnej wpadki, którą wskazał Szymon 2026-08-05: ilustracja do
    artykułu o przebudowie ulicy miała znak drogowy z napisem „STO" zamiast „STOP".
    Generator obrazów nie umie pisać, a redaktor patrzy na kadr, nie na literki. Model
    tekstowy potrafi to wyłapać — więc pyta się go, zanim artykuł wejdzie do kolejki.

    Wartości po polsku, bo pokazujemy je w panelu.
    """

    NOT_CHECKED = "nieocenione", "Nieocenione"
    SUITABLE = "nadaje_sie", "Nadaje się"
    UNSUITABLE = "nie_nadaje_sie", "Do wymiany"


class GeneratedArticle(TimeStampedModel):
    """Ślad maszynowego pochodzenia artykułu: model, koszt i ocena grafiki.

    🔴 Osobny model, a nie kolejne pola w `Article`, i to jest decyzja projektowa.
    Artykuł ma już dwadzieścia pól i dotyczy **każdej** treści redakcyjnej, także pisanej
    ręcznie. Maszynowe pochodzenie dotyczy mniejszości wpisów, ma własny cykl życia
    (ocena grafiki dochodzi po zapisie) i własne pytania („ile to kosztowało"). Wpis
    istnieje tylko dla artykułów, które naprawdę powstały maszynowo — więc samo jego
    istnienie jest odpowiedzią na pytanie „czy to napisała sztuczna inteligencja".

    Rozkaz Szymona z 2026-08-05: „chciałbym, aby gdzieś po stronie bazy danych (…) były
    też artykuły oznaczone te, które są rzeczywiście stworzone przez model sztucznej
    inteligencji" oraz „powinienem widzieć koszt tego artykułu, dlatego że fal jest płatny".
    """

    article = models.OneToOneField(
        "news.Article",
        on_delete=models.CASCADE,
        related_name="generation",
        verbose_name="artykuł",
    )
    task = models.ForeignKey(
        ZadanieAsystenta,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="articles",
        verbose_name="zamówienie",
    )
    text_model = models.CharField("model tekstu", max_length=120)
    image_model = models.CharField("model grafiki", max_length=120, blank=True)
    cost_usd = models.DecimalField(
        "koszt w dolarach",
        max_digits=8,
        decimal_places=4,
        default=Decimal("0"),
        help_text="Suma za tekst i grafikę. Liczona ze stawek w pliku .env.",
    )
    image_verdict = models.CharField(
        "ocena grafiki",
        max_length=16,
        choices=ImageVerdict.choices,
        default=ImageVerdict.NOT_CHECKED,
    )
    image_note = models.TextField("uwagi do grafiki", blank=True)

    class Meta:
        verbose_name = "artykuł od asystenta"
        verbose_name_plural = "artykuły od asystenta"
        ordering = ("-created_at",)

    def __str__(self) -> str:
        return f"{self.article_id} — {self.text_model}"

    @property
    def image_needs_replacing(self) -> bool:
        """Czy grafika nie przeszła oceny i trzeba ją wymienić przed publikacją."""
        return self.image_verdict == ImageVerdict.UNSUITABLE
