"""Aktualności portalu: kategorie i artykuły (dział informacyjny oraz sportowy)."""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone

from apps.core.edytor import TrescHtmlMixin
from apps.core.images import AutoOpisMixin, PochodzenieObrazuMixin, WebPImageField
from apps.core.moderacja import ModerowanaQuerySet, ModerowanaTresc, skroc
from apps.core.palety import TLA
from apps.core.models import (
    PublishableModel,
    PublishedQuerySet,
    SluggedModel,
    TimeStampedModel,
)


class ArticleSection(models.TextChoices):
    """Dział, w którym artykuł się pokazuje. Sport ma własną stronę i własny szablon."""

    NEWS = "news", "Aktualności"
    SPORT = "sport", "Sport"


class Category(SluggedModel, TimeStampedModel):
    """Kategoria artykułu wraz z kolorem plakietki przeniesionym z szablonu."""

    name = models.CharField("nazwa", max_length=80, unique=True)
    badge_class = models.CharField(
        "kolor plakietki",
        max_length=40,
        default="bg-[#14526B]",
        choices=TLA,
        help_text=(
            "Barwa tła plakietki kategorii. Lista pochodzi z palety portalu — "
            "tylko te barwy są w arkuszu stylów, więc tylko one naprawdę zadziałają."
        ),
    )
    order = models.PositiveSmallIntegerField("kolejność", default=0)

    slug_source_field = "name"

    class Meta:
        verbose_name = "kategoria artykułów"
        verbose_name_plural = "kategorie artykułów"
        ordering = ("order", "name")

    def __str__(self) -> str:
        return self.name


class AccessLevel(models.TextChoices):
    """Kto może przeczytać cały artykuł.

    Rozkaz Szymona z 2026-08-05: „mogę poziom dostępności do danego artykułu określić, czy
    ma być dostępny przed zalogowaniem, czy po zalogowaniu (…) chociaż miniatura ma być
    widoczna zawsze i tytuł artykułu i pierwszych par linijek (…) albo całkowicie może być
    artykuł prywatny i wtedy go również nie pokazuję na stronie Google".

    Trzy poziomy, bo trzy różne sytuacje:

    · `PUBLIC` — zwykły artykuł portalu, wszystko widać.
    · `AFTER_LOGIN` — zapowiedź widzi każdy (zdjęcie, tytuł, zajawka, pierwsze akapity),
      dalsza część po zalogowaniu. Wyszukiwarka indeksuje zapowiedź i to jest w porządku:
      widzi dokładnie to samo, co niezalogowany człowiek.
    · `PRIVATE` — artykuł dla konkretnego odbiorcy. Nie ma go na listach, w wyszukiwarce
      portalu, w mapie strony ani w kanale RSS, a strona ma `noindex`. Czyta go tylko
      zalogowany.

    Wartości po polsku, bo pokazujemy je w panelu.
    """

    PUBLIC = "publiczny", "Publiczny"
    AFTER_LOGIN = "po_zalogowaniu", "Zapowiedź publiczna, całość po zalogowaniu"
    PRIVATE = "prywatny", "Prywatny — tylko dla zalogowanych, poza wyszukiwarkami"


#: Ile akapitów widzi niezalogowany przy artykule „całość po zalogowaniu".
#:
#: Dwa, nie zero: sama zajawka nie daje powodu, żeby się zalogować, a cały tekst
#: przekreśla sens ograniczenia. Dwa akapity to tyle, ile w prasie widać nad zgięciem.
AKAPITY_ZAPOWIEDZI = 2


class ArticleQuerySet(PublishedQuerySet):
    """Zapytania o artykuły — z jedną definicją „co wolno pokazać na listach".

    🔴 Prywatny artykuł nie może trafić na listę, do wyszukiwarki portalu, do mapy strony
    ani do kanału RSS. Gdyby każdy widok filtrował po swojemu, pierwszy zapomniany filtr
    wystawiłby na portal treść przygotowaną dla jednego odbiorcy.
    """

    def na_listach(self) -> "ArticleQuerySet":
        return self.published().exclude(access_level=AccessLevel.PRIVATE)


class ReviewState(models.TextChoices):
    """Decyzja redakcji o artykule.

    🔴 Osobny stan od `is_published` i to jest sedno. Rozkaz Szymona z 2026-08-05:
    „co się powinno zrobić z odrzuconym artykułem? (…) nie powinien być tylko
    nieopublikowany, dlatego że nikt nie mówi, że nie jest do poprawy". Bez tego pola
    artykuł odrzucony i artykuł, którego nikt jeszcze nie przeczytał, wyglądają w panelu
    identycznie — oba są po prostu nieopublikowane. Odrzucony wypada z kolejki „czeka na
    publikację", ale **nie** ginie: zostaje z powodem odrzucenia, do poprawienia.

    Wartości po polsku, bo trafiają do panelu i do dziennika.
    """

    PENDING = "oczekuje", "Czeka na decyzję"
    ACCEPTED = "zaakceptowany", "Zaakceptowany"
    REJECTED = "odrzucony", "Odrzucony do poprawy"


class Article(AutoOpisMixin, PochodzenieObrazuMixin, SluggedModel, PublishableModel):
    """Artykuł redakcyjny. Treść trzymana akapitami, tak jak w szablonie."""

    section = models.CharField(
        "dział", max_length=10, choices=ArticleSection.choices, default=ArticleSection.NEWS
    )
    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name="articles",
        verbose_name="kategoria",
    )
    title = models.CharField("tytuł", max_length=220)
    excerpt = models.TextField("zajawka", max_length=600)
    image = WebPImageField("zdjęcie", upload_to="artykuly/%Y/%m/", blank=True)
    image_url = models.URLField(
        "adres zdjęcia",
        max_length=500,
        blank=True,
        help_text="Używane, gdy nie wgrano pliku — pozwala odtworzyć zdjęcia z szablonu.",
    )
    author = models.CharField("autor", max_length=120)
    view_count = models.PositiveIntegerField("liczba odsłon", default=0)
    is_hot = models.BooleanField("wyróżniony", default=False)
    access_level = models.CharField(
        "dostępność",
        max_length=16,
        choices=AccessLevel.choices,
        default=AccessLevel.PUBLIC,
        db_index=True,
        help_text=(
            "Publiczny widzi każdy. „Całość po zalogowaniu” pokazuje zdjęcie, tytuł "
            "i pierwsze akapity, resztę po zalogowaniu. Prywatny nie trafia na listy, "
            "do wyszukiwarki portalu, do mapy strony ani do Google."
        ),
    )
    review_state = models.CharField(
        "decyzja redakcji",
        max_length=16,
        choices=ReviewState.choices,
        default=ReviewState.PENDING,
        db_index=True,
    )
    review_note = models.TextField(
        "powód odrzucenia",
        blank=True,
        help_text="Co trzeba poprawić. Widoczne tylko w panelu, nigdy na portalu.",
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_articles",
        verbose_name="decyzję podjął",
    )
    reviewed_at = models.DateTimeField("kiedy zdecydowano", null=True, blank=True)

    objects = ArticleQuerySet.as_manager()

    class Meta:
        verbose_name = "artykuł"
        verbose_name_plural = "artykuły"
        ordering = ("-published_at", "-id")
        indexes = [
            models.Index(fields=["section", "-published_at"]),
            models.Index(fields=["is_hot"]),
        ]

    def __str__(self) -> str:
        return self.title

    def opis_zrodlowy(self) -> str:
        """Opis zdjęcia artykułu — nagłówek i dział, w którym artykuł się ukazał."""
        kategoria = getattr(self.category, "name", "")
        return f"{self.title} — {kategoria}" if kategoria else self.title

    def get_absolute_url(self) -> str:
        namespace = "sport" if self.section == ArticleSection.SPORT else "news"
        return reverse(f"{namespace}:detail", kwargs={"slug": self.slug})

    @property
    def is_private(self) -> bool:
        """Czy artykuł ma być poza listami i poza wyszukiwarkami."""
        return self.access_level == AccessLevel.PRIVATE

    @property
    def requires_login(self) -> bool:
        """Czy pełna treść wymaga zalogowania."""
        return self.access_level in {AccessLevel.AFTER_LOGIN, AccessLevel.PRIVATE}

    def widoczna_tresc(self, *, zalogowany: bool) -> list[str]:
        """Akapity, które wolno pokazać temu czytelnikowi.

        Jedno miejsce decyduje, ile treści wychodzi na stronę — szablon tylko wyświetla to,
        co dostanie. Gdyby liczył sam, ograniczenie dałoby się obejść w kanale RSS, w opisie
        dla wyszukiwarki albo w dowolnym nowym szablonie, który o nim nie wie.
        """
        akapity = self.paragraph_list
        if zalogowany or self.access_level == AccessLevel.PUBLIC:
            return akapity
        return akapity[:AKAPITY_ZAPOWIEDZI]

    def accept(self, reviewer: object = None) -> None:
        """Zatwierdza artykuł i publikuje go. Jedna droga, nie dwie.

        Publikacja i decyzja muszą zmieniać się razem — inaczej dałoby się mieć artykuł
        „zaakceptowany", którego nikt nie widzi, albo opublikowany bez decyzji.
        """
        self.review_state = ReviewState.ACCEPTED
        self.review_note = ""
        self.is_published = True
        self._stamp_review(reviewer)

    def reject(self, reviewer: object = None, note: str = "") -> None:
        """Odrzuca artykuł do poprawy. Nie usuwa go i nie publikuje."""
        self.review_state = ReviewState.REJECTED
        self.review_note = note
        self.is_published = False
        # Wyróżnienie znika razem z odrzuceniem: tekst do poprawy nie ma czego robić
        # na czole strony głównej, gdyby ktoś go potem opublikował w pośpiechu.
        self.is_hot = False
        self._stamp_review(reviewer)

    def _stamp_review(self, reviewer: object) -> None:
        """Zapisuje decyzję razem z tym, kto i kiedy ją podjął."""
        self.reviewed_at = timezone.now()
        self.reviewed_by = reviewer if reviewer is not None else None
        self.save(
            update_fields=[
                "review_state",
                "review_note",
                "is_published",
                "is_hot",
                "reviewed_at",
                "reviewed_by",
            ]
        )

    @property
    def display_image(self) -> str:
        """Adres zdjęcia — plik ma pierwszeństwo nad adresem z szablonu."""
        if self.image:
            return self.image.url
        return self.image_url

    @property
    def paragraph_list(self) -> list[str]:
        """Akapity treści w kolejności redakcyjnej."""
        return [item.text for item in self.paragraphs.all()]


class ArticleParagraph(TrescHtmlMixin):
    """Jeden akapit treści artykułu.

    Osobny model, bo szablon renderuje treść jako listę akapitów, a redakcja
    ma nimi swobodnie zarządzać bez wklejania HTML-a.
    """

    article = models.ForeignKey(
        Article, on_delete=models.CASCADE, related_name="paragraphs", verbose_name="artykuł"
    )
    order = models.PositiveSmallIntegerField("kolejność", default=0)
    text = models.TextField("treść akapitu")

    #: Akapit trzyma HTML z edytora w panelu; czyszczenie robi `TrescHtmlMixin`.
    pola_html = ("text",)

    class Meta:
        verbose_name = "akapit"
        verbose_name_plural = "akapity"
        ordering = ("order", "id")

    def __str__(self) -> str:
        return f"{self.article.title} — akapit {self.order}"


class ArticlePin(models.Model):
    """Punkt na mapie w artykule — współrzędne, podpis i opcjonalne zdjęcie.

    Rozkaz Szymona z 2026-08-04: „w artykułach powinien mieć możliwość dodania mapy,
    nie tylko grafiki, a jeżeli tego modułu brakuje, to powinien mieć możliwość dodawania
    za pomocą koordynatów i ustalenie pineski — jedna bądź więcej. Do tych pinesek
    również mogę, ale nie muszę, przyczepić grafikę".

    Osobny model, a nie dwa pola na artykule, właśnie dlatego: pinezek może być kilka.
    Mapa pokazuje się w artykule dopiero, gdy jest choć jedna — pusta mapa nie mówi nic.

    Zdjęcie jest opcjonalne i pokazuje się w dymku nad pineską. Nie ma go w kadrze mapy,
    tylko po kliknięciu: mapa z pięcioma miniaturami naraz przestaje być mapą.
    """

    article = models.ForeignKey(
        Article, on_delete=models.CASCADE, related_name="pins", verbose_name="artykuł"
    )
    order = models.PositiveSmallIntegerField("kolejność", default=0)
    label = models.CharField(
        "podpis",
        max_length=180,
        help_text="Tekst w dymku nad pineską, np. „skrzyżowanie z ul. Lipową”.",
    )
    latitude = models.DecimalField(
        "szerokość geograficzna", max_digits=9, decimal_places=6
    )
    longitude = models.DecimalField(
        "długość geograficzna", max_digits=9, decimal_places=6
    )
    image = WebPImageField(
        "zdjęcie w dymku", upload_to="artykuly/pinezki/%Y/%m/", blank=True
    )

    class Meta:
        verbose_name = "punkt na mapie"
        verbose_name_plural = "punkty na mapie"
        ordering = ("order", "id")

    def __str__(self) -> str:
        return self.label

    @property
    def display_image(self) -> str:
        """Adres zdjęcia w dymku albo pusty tekst, gdy zdjęcia nie ma."""
        return self.image.url if self.image else ""


class ArticleComment(ModerowanaTresc, TimeStampedModel):
    """Komentarz pod artykułem.

    Autor jest kontem klienta; podpis zostaje osobno, żeby komentarz nie zniknął
    razem z usuniętym kontem. Widoczność ustala redakcja — komentarz może być
    ukryty bez usuwania śladu.
    """

    article = models.ForeignKey(
        Article, on_delete=models.CASCADE, related_name="comments", verbose_name="artykuł"
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="article_comments",
        verbose_name="autor",
    )
    author_label = models.CharField("podpis autora", max_length=80)
    content = models.TextField("treść", max_length=2000)
    is_visible = models.BooleanField("widoczny", default=True)

    objects = ModerowanaQuerySet.as_manager()

    class Meta:
        verbose_name = "komentarz"
        verbose_name_plural = "komentarze"
        ordering = ("created_at",)

    def __str__(self) -> str:
        return f"{self.author_label}: {self.content[:40]}"

    def moderacja_tytul(self) -> str:
        return f"Komentarz pod „{self.article.title}”"

    def moderacja_wyciag(self) -> str:
        return skroc(self.content)

    def moderacja_autor(self) -> str:
        return self.author_label

    def moderacja_adres_publiczny(self) -> str:
        """Komentarz nie ma własnej strony — prowadzimy do artykułu."""
        return self.article.get_absolute_url()
