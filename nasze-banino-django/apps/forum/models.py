"""Forum mieszkańców: kategorie, wątki, odpowiedzi i polubienia."""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.urls import reverse

from apps.core.ikony import waliduj_nazwe_ikony
from apps.core.moderacja import ModerowanaQuerySet, ModerowanaTresc, skroc
from apps.core.palety import TLA
from apps.core.models import SluggedModel, TimeStampedModel


class ForumCategory(SluggedModel, TimeStampedModel):
    """Kategoria wątków: Infrastruktura, Gastronomia, Edukacja, Sport, Sąsiedzi.

    Ikona i kolor kafelka są polami, nie zaszytą listą w szablonie — administrator
    dodaje własną kategorię z panelu i od razu widzi ją na stronie forum.
    """

    name = models.CharField("nazwa", max_length=80, unique=True)
    icon = models.CharField(
        "ikona",
        max_length=40,
        default="message-circle",
        validators=[waliduj_nazwe_ikony],
        help_text="Nazwa ikony z zestawu Lucide (https://lucide.dev/icons/), np. „map-pin”. Portal nie używa emoji — wszystkie ikony są jedną kreską z tego zestawu.",
    )
    color_class = models.CharField(
        "kolor kafelka",
        max_length=40,
        default="bg-[#3F3A5C]",
        choices=TLA,
        help_text=(
            "Barwa tła kwadratu z ikoną działu. Lista pochodzi z palety portalu — "
            "barwa spoza niej nie istnieje w arkuszu i kwadrat byłby przezroczysty."
        ),
    )
    order = models.PositiveSmallIntegerField("kolejność", default=0)

    slug_source_field = "name"

    class Meta:
        verbose_name = "kategoria forum"
        verbose_name_plural = "kategorie forum"
        ordering = ("order", "name")

    def __str__(self) -> str:
        return self.name

    @property
    def thread_count(self) -> int:
        """Liczba wątków pokazywana na kafelku kategorii."""
        return self.threads.count()


class Thread(SluggedModel, ModerowanaTresc, TimeStampedModel):
    """Wątek na forum. Pokazuje się po zatwierdzeniu w panelu."""

    title = models.CharField("tytuł", max_length=240)
    category = models.ForeignKey(
        ForumCategory,
        on_delete=models.PROTECT,
        related_name="threads",
        verbose_name="kategoria",
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="threads",
        verbose_name="autor",
    )
    author_label = models.CharField(
        "podpis autora",
        max_length=80,
        help_text="Nazwa pokazywana przy wątku — zachowana także po usunięciu konta.",
    )
    content = models.TextField("treść")
    view_count = models.PositiveIntegerField("liczba odsłon", default=0)
    is_hot = models.BooleanField("żywa dyskusja", default=False)
    is_locked = models.BooleanField("zamknięty", default=False)

    objects = ModerowanaQuerySet.as_manager()

    class Meta:
        verbose_name = "wątek"
        verbose_name_plural = "wątki"
        ordering = ("-created_at",)
        indexes = [models.Index(fields=["-created_at"]), models.Index(fields=["is_hot"])]

    def __str__(self) -> str:
        return self.title

    def get_absolute_url(self) -> str:
        return reverse("forum:thread", kwargs={"slug": self.slug})

    @property
    def reply_count(self) -> int:
        """Liczba odpowiedzi widocznych publicznie.

        Liczymy tylko zatwierdzone, bo licznik stoi obok listy: „4 odpowiedzi" nad
        dwiema widocznymi wyglądałoby na zgubioną treść.
        """
        return self.replies.zaakceptowane().count()

    def moderacja_tytul(self) -> str:
        return self.title

    def moderacja_wyciag(self) -> str:
        return skroc(self.content)

    def moderacja_autor(self) -> str:
        return self.author_label


class Reply(ModerowanaTresc, TimeStampedModel):
    """Odpowiedź w wątku. Pokazuje się po zatwierdzeniu w panelu."""

    thread = models.ForeignKey(
        Thread, on_delete=models.CASCADE, related_name="replies", verbose_name="wątek"
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="forum_replies",
        verbose_name="autor",
    )
    author_label = models.CharField("podpis autora", max_length=80)
    content = models.TextField("treść")

    objects = ModerowanaQuerySet.as_manager()

    class Meta:
        verbose_name = "odpowiedź"
        verbose_name_plural = "odpowiedzi"
        ordering = ("created_at",)

    def __str__(self) -> str:
        return f"{self.thread.title} — odpowiedź {self.pk}"

    @property
    def like_count(self) -> int:
        return self.likes.count()

    def moderacja_tytul(self) -> str:
        return f"Odpowiedź w wątku „{self.thread.title}”"

    def moderacja_wyciag(self) -> str:
        return skroc(self.content)

    def moderacja_autor(self) -> str:
        return self.author_label

    def moderacja_adres_publiczny(self) -> str:
        """Odpowiedź nie ma własnej strony — prowadzimy do wątku, w którym stoi."""
        return self.thread.get_absolute_url()


class ReplyLike(TimeStampedModel):
    """Polubienie odpowiedzi. Jedno konto = jedno polubienie."""

    reply = models.ForeignKey(
        Reply, on_delete=models.CASCADE, related_name="likes", verbose_name="odpowiedź"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="reply_likes",
        verbose_name="konto",
    )

    class Meta:
        verbose_name = "polubienie"
        verbose_name_plural = "polubienia"
        constraints = [
            models.UniqueConstraint(
                fields=["reply", "user"], name="jedno_polubienie_odpowiedzi_na_konto"
            )
        ]

    def __str__(self) -> str:
        return f"Polubienie {self.reply_id} przez {self.user_id}"
