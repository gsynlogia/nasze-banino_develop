"""Widoki działu sportowego: artykuły, tabela ligowa i terminarz."""

from __future__ import annotations

from typing import Any

from django.db.models import F, QuerySet
from django.urls import reverse
from django.utils import timezone
from django.views.generic import DetailView, TemplateView

from apps.banners.mixins import BannerSlotsMixin
from apps.core.features import Feature
from apps.core.mixins import (
    DostepDoTresciMixin,
    FeatureRequiredMixin,
    PodgladSzkicuMixin,
    SeoMixin,
)
from apps.news.models import Article, ArticleSection
from apps.news.views import punkty_na_mapie

from .models import LeagueTableRow, Match


class SportHomeView(SeoMixin, FeatureRequiredMixin, BannerSlotsMixin, TemplateView):
    """Strona główna sportu — artykuły, tabela i najbliższe mecze."""

    seo_key = "sport-list"

    def seo_data(self) -> dict[str, object]:
        return {
            "liczba": Article.objects.na_listach()
            .filter(section=ArticleSection.SPORT)
            .count()
        }

    required_feature = Feature.SPORT
    rectangle_variant = 0
    show_half_page = True
    template_name = "sport/sport_home.html"

    def get_context_data(self, **kwargs: object) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        articles = list(
            Article.objects.na_listach()
            .filter(section=ArticleSection.SPORT)
            .select_related("category")[:8]
        )
        context["articles"] = articles
        context["hero_image"] = articles[0].display_image if articles else ""
        context["table_rows"] = list(LeagueTableRow.objects.all())
        context["matches"] = list(Match.objects.filter(kickoff__gte=timezone.now())[:5])
        context["home_team"] = LeagueTableRow.objects.filter(is_highlighted=True).first()
        return context


class SportArticleDetailView(
    SeoMixin,
    FeatureRequiredMixin,
    PodgladSzkicuMixin,
    DostepDoTresciMixin,
    BannerSlotsMixin,
    DetailView,
):
    """Artykuł sportowy."""

    seo_key = "sport-detail"
    seo_og_type = "article"

    def seo_data(self) -> dict[str, object]:
        artykul = self.object
        return {
            "tytul": artykul.title,
            "kategoria": getattr(artykul.category, "name", ""),
            "zajawka": artykul.excerpt,
            "data": artykul.published_at.strftime("%d.%m.%Y"),
        }

    required_feature = Feature.SPORT
    rectangle_variant = 1
    template_name = "sport/sport_article_detail.html"
    context_object_name = "article"

    def get_queryset(self) -> QuerySet[Article]:
        # Konto panelu widzi także szkice — to jest podgląd przed publikacją.
        # Wszyscy inni dostają wyłącznie treść opublikowaną (patrz PodgladSzkicuMixin).
        widoczne = Article.objects.all() if self.podglad_dozwolony() else Article.objects.published()
        return (
            widoczne.filter(section=ArticleSection.SPORT)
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
        context["table_rows"] = list(LeagueTableRow.objects.all())
        context["home_team"] = LeagueTableRow.objects.filter(is_highlighted=True).first()
        context["crumbs"] = [
            {"label": "Strona główna", "url": reverse("core:home")},
            {"label": "Sport", "url": reverse("sport:list")},
            {"label": article.title, "url": None},
        ]
        # Mapa punktów działa w obu działach — jeden pomocnik, nie dwie kopie.
        context.update(punkty_na_mapie(article))
        return context
