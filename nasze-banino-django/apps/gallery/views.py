"""Widoki galerii."""

from __future__ import annotations

from typing import Any

from django.db.models import QuerySet
from django.urls import reverse
from django.views.generic import DetailView, ListView

from apps.banners.mixins import BannerSlotsMixin
from apps.core.features import Feature
from apps.core.mixins import FeatureRequiredMixin, SeoMixin

from .models import Album


class AlbumListView(SeoMixin, FeatureRequiredMixin, BannerSlotsMixin, ListView):
    """Lista albumów z filtrem znaczników — 1:1 z komponentem `GalleryPage`."""

    seo_key = "gallery-list"

    def seo_data(self) -> dict[str, object]:
        return {"liczba": self.get_queryset().count()}

    required_feature = Feature.GALLERY
    leaderboard_count = 1
    template_name = "gallery/album_list.html"
    context_object_name = "albums"
    all_tags_label = "Wszystkie"

    def get_queryset(self) -> QuerySet[Album]:
        queryset = Album.objects.published().prefetch_related("photos")
        tag = self.request.GET.get("znacznik", "")
        if tag and tag != self.all_tags_label:
            queryset = queryset.filter(tag=tag)
        return queryset

    def get_context_data(self, **kwargs: object) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        # Lista znaczników pochodzi z albumów, a nie z zaszytej tablicy — dodanie
        # albumu z nowym znacznikiem od razu dokłada przycisk filtra.
        tags = list(
            Album.objects.published()
            .order_by("tag")
            .values_list("tag", flat=True)
            .distinct()
        )
        active = self.request.GET.get("znacznik", "") or self.all_tags_label
        context["tags"] = [self.all_tags_label, *tags]
        context["active_tag"] = active
        context["album_total"] = Album.objects.published().count()
        return context


class AlbumDetailView(SeoMixin, FeatureRequiredMixin, DetailView):
    """Album ze zdjęciami i podglądem pełnoekranowym."""

    seo_key = "gallery-detail"

    def seo_data(self) -> dict[str, object]:
        album = self.object
        liczba = album.photos.count()
        return {
            "tytul": album.title,
            # Album nie ma osobnego opisu, więc składamy zdanie z tego, co ma:
            # znacznika tematycznego i liczby zdjęć. Puste `{opis}` we wzorcu
            # zostawiłoby w wynikach wyszukiwania samą nazwę portalu.
            "opis": (
                f"{album.title} — {album.tag}: {liczba} zdjęć z Banina i gminy Żukowo."
                if album.tag
                else f"{album.title}: {liczba} zdjęć z Banina i gminy Żukowo."
            ),
            "liczba": liczba,
            "data": album.published_at.strftime("%d.%m.%Y"),
        }

    required_feature = Feature.GALLERY
    template_name = "gallery/album_detail.html"
    context_object_name = "album"

    def get_queryset(self) -> QuerySet[Album]:
        return Album.objects.published().prefetch_related("photos")

    def get_context_data(self, **kwargs: object) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["photos"] = list(self.object.photos.all())
        context["crumbs"] = [
            {"label": "Strona główna", "url": reverse("core:home")},
            {"label": "Galeria", "url": reverse("gallery:list")},
            {"label": self.object.title, "url": None},
        ]
        return context
