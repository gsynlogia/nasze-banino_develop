"""Galeria: albumy zdjęć z podglądem pełnoekranowym."""

from __future__ import annotations

from django.db import models
from django.urls import reverse

from apps.core.images import AutoOpisMixin, PochodzenieObrazuMixin, WebPImageField
from apps.core.models import PublishableModel, SluggedModel


class Album(AutoOpisMixin, SluggedModel, PublishableModel):
    """Album zdjęć."""

    title = models.CharField("tytuł albumu", max_length=200)
    tag = models.CharField(
        "znacznik",
        max_length=60,
        help_text="Plakietka albumu, np. Reportaż, Sport, Inwestycje.",
    )
    cover_url = models.URLField("adres okładki", max_length=500, blank=True)
    cover = WebPImageField("okładka", upload_to="galeria/okladki/", blank=True)

    class Meta:
        verbose_name = "album"
        verbose_name_plural = "albumy"
        ordering = ("-published_at", "-id")

    def __str__(self) -> str:
        return self.title

    def opis_zrodlowy(self) -> str:
        """Opis okładki albumu — tytuł, znacznik tematyczny i liczba zdjęć."""
        czlony = [self.title]
        if self.tag:
            czlony.append(self.tag)
        return f"{' — '.join(czlony)} (galeria zdjęć)"

    def get_absolute_url(self) -> str:
        return reverse("gallery:album", kwargs={"slug": self.slug})

    @property
    def display_cover(self) -> str:
        if self.cover:
            return self.cover.url
        return self.cover_url

    @property
    def photo_count(self) -> int:
        """Liczba zdjęć widoczna na kafelku albumu."""
        return self.photos.count()


class Photo(AutoOpisMixin, PochodzenieObrazuMixin, models.Model):
    """Zdjęcie w albumie."""

    album = models.ForeignKey(
        Album, on_delete=models.CASCADE, related_name="photos", verbose_name="album"
    )
    order = models.PositiveSmallIntegerField("kolejność", default=0)
    caption = models.CharField("podpis", max_length=240)
    image = WebPImageField("plik", upload_to="galeria/%Y/%m/", blank=True)
    image_url = models.URLField("adres zdjęcia", max_length=500, blank=True)

    class Meta:
        verbose_name = "zdjęcie"
        verbose_name_plural = "zdjęcia"
        ordering = ("order", "id")

    def __str__(self) -> str:
        return self.caption

    def opis_zrodlowy(self) -> str:
        """Opis z podpisu zdjęcia i tytułu albumu — podpis jest tu wymagany."""
        return f"{self.caption} — {self.album.title}"

    @property
    def display_image(self) -> str:
        if self.image:
            return self.image.url
        return self.image_url
