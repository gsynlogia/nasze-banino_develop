"""Widoki działu aktualności."""

from __future__ import annotations

import json

from typing import Any

from django.contrib import messages
from django.db.models import F, QuerySet
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.generic import DetailView, ListView, View

from apps.banners.mixins import BannerSlotsMixin
from apps.core.features import Feature
from apps.core.moderacja import oznacz_nowa_tresc
from apps.core.mixins import (
    ClientRequiredMixin,
    ConfirmedEmailRequiredMixin,
    DostepDoTresciMixin,
    FeatureRequiredMixin,
    PodgladSzkicuMixin,
    SeoMixin,
)

from .models import Article, ArticleComment, ArticleSection, Category


class ArticleListView(SeoMixin, FeatureRequiredMixin, BannerSlotsMixin, ListView):
    """Lista wiadomości z filtrowaniem po kategorii."""

    seo_key = "news-list"

    def seo_data(self) -> dict[str, object]:
        return {"liczba": self.get_queryset().count()}

    required_feature = Feature.NEWS
    rectangle_variant = 0
    template_name = "news/article_list.html"
    context_object_name = "articles"
    paginate_by = 12

    def get_queryset(self) -> QuerySet[Article]:
        queryset = (
            Article.objects.na_listach()
            .filter(section=ArticleSection.NEWS)
            .select_related("category")
        )
        category_slug = self.request.GET.get("kategoria", "")
        if category_slug:
            queryset = queryset.filter(category__slug=category_slug)
        return queryset

    def get_context_data(self, **kwargs: object) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["categories"] = list(Category.objects.all())
        context["active_category"] = self.request.GET.get("kategoria", "")
        context["crumbs"] = [
            {"label": "Strona główna", "url": reverse("core:home")},
            {"label": "Wiadomości", "url": None},
        ]
        return context


class ArticleDetailView(
    SeoMixin,
    FeatureRequiredMixin,
    PodgladSzkicuMixin,
    DostepDoTresciMixin,
    BannerSlotsMixin,
    DetailView,
):
    """Pojedynczy artykuł wraz z akapitami treści i propozycjami dalszej lektury."""

    seo_key = "news-detail"
    seo_og_type = "article"

    def seo_data(self) -> dict[str, object]:
        artykul = self.object
        return {
            "tytul": artykul.title,
            "kategoria": getattr(artykul.category, "name", ""),
            "zajawka": artykul.excerpt,
            "data": artykul.published_at.strftime("%d.%m.%Y"),
            "autor": artykul.author,
        }

    def seo_image_url(self) -> str:
        return self.request.build_absolute_uri(self.object.display_image) if self.object.display_image else ""

    def seo_structured_data(self) -> str:
        from apps.core.dane_strukturalne import artykul_jsonld

        return artykul_jsonld(self.request, self.object)

    required_feature = Feature.NEWS
    rectangle_variant = 0
    template_name = "news/article_detail.html"
    context_object_name = "article"

    def get_queryset(self) -> QuerySet[Article]:
        # Konto panelu widzi także szkice — to jest podgląd przed publikacją.
        # Wszyscy inni dostają wyłącznie treść opublikowaną (patrz PodgladSzkicuMixin).
        widoczne = Article.objects.all() if self.podglad_dozwolony() else Article.objects.published()
        return (
            widoczne.filter(section=ArticleSection.NEWS)
            .select_related("category")
            .prefetch_related("paragraphs")
        )

    def get_context_data(self, **kwargs: object) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        article: Article = self.object
        if article.is_published:
            # Podglądu szkicu nie liczymy jako odsłony: licznik ma mierzyć czytelników,
            # a nie to, ile razy redaktor zajrzał do tekstu przed publikacją.
            # `F`, nie liczenie w Pythonie: przy dwóch czytelnikach w tej samej sekundzie
            # oba zapisy brały tę samą wartość sprzed odczytu i jedna odsłona przepadała
            # (zmierzone 2026-08-05).
            Article.objects.filter(pk=article.pk).update(view_count=F("view_count") + 1)
        context["related_articles"] = list(
            Article.objects.na_listach()
            .filter(section=ArticleSection.NEWS)
            .exclude(pk=article.pk)
            .select_related("category")[:4]
        )
        # Dwa warunki: redakcja może ukryć komentarz (`is_visible`), a nowy komentarz
        # klienta czeka na zatwierdzenie. Ukrycie i odrzucenie to różne decyzje.
        comments = list(article.comments.zaakceptowane().filter(is_visible=True))
        context["comments"] = comments
        context["comments_title"] = f"Komentarze ({len(comments)})"
        context["crumbs"] = [
            {"label": "Strona główna", "url": reverse("core:home")},
            {"label": "Wiadomości", "url": reverse("news:list")},
            {"label": article.category.name, "url": None},
        ]
        context.update(punkty_na_mapie(article))
        return context


def punkty_na_mapie(article: Article) -> dict[str, Any]:
    """Punkty artykułu przygotowane dla szablonu mapy.

    Współrzędne idą do przeglądarki jako **dane w atrybucie**, nie jako wstawiony
    skrypt: portal nie ma ani jednego luźnego `<script>` z treścią z bazy, a polityka
    bezpieczeństwa treści i tak by go nie wpuściła.

    `json.dumps` z domyślnym `ensure_ascii` zapisuje polskie znaki kodami ucieczki,
    więc wartość przechodzi przez atrybut HTML bez niespodzianek niezależnie od
    kodowania strony.
    """
    punkty = list(article.pins.all())
    if not punkty:
        return {"punkty": [], "punkty_json": ""}
    dane = [
        {
            "lat": float(punkt.latitude),
            "lng": float(punkt.longitude),
            "podpis": punkt.label,
            "obraz": punkt.display_image,
        }
        for punkt in punkty
    ]
    return {"punkty": punkty, "punkty_json": json.dumps(dane)}


class ArticleCommentCreateView(
    FeatureRequiredMixin, ClientRequiredMixin, ConfirmedEmailRequiredMixin, View
):
    """Dodawanie komentarza pod artykułem przez zalogowanego klienta."""

    required_feature = Feature.NEWS

    def post(self, request: HttpRequest, slug: str) -> HttpResponse:
        article = get_object_or_404(
            Article.objects.published().filter(section=ArticleSection.NEWS), slug=slug
        )
        content = request.POST.get("content", "").strip()
        if not content:
            messages.error(request, "Komentarz nie może być pusty.")
            return redirect(article.get_absolute_url())
        komentarz = ArticleComment(
            article=article,
            author=request.user,
            author_label=request.user.public_name,
            content=content[:2000],
        )
        oznacz_nowa_tresc(komentarz, "komentarz")
        komentarz.save()
        if komentarz.czeka_na_decyzje:
            messages.success(
                request,
                "Komentarz przyjęty. Pokaże się po zatwierdzeniu przez redakcję.",
            )
        else:
            messages.success(request, "Komentarz został dodany.")
        return redirect(f"{article.get_absolute_url()}#komentarze")
