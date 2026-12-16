"""Widoki forum: lista wątków, wątek, dodawanie wpisów i polubienia."""

from __future__ import annotations

from typing import Any

from django.contrib import messages
from django.db.models import QuerySet
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.views.generic import DetailView, ListView, View

from django.urls import reverse

from apps.banners.mixins import BannerSlotsMixin
from apps.core.api_contracts import ReplyLikePayload
from apps.core.features import Feature
from apps.core.moderacja import oznacz_nowa_tresc
from apps.core.mixins import (
    ClientRequiredMixin,
    ConfirmedEmailRequiredMixin,
    FeatureRequiredMixin,
    SeoMixin,
)

from .forms import ReplyForm, ThreadForm
from .models import ForumCategory, Reply, ReplyLike, Thread


class ThreadListView(SeoMixin, FeatureRequiredMixin, BannerSlotsMixin, ListView):
    """Lista wątków z filtrem kategorii."""

    seo_key = "forum-list"

    def seo_data(self) -> dict[str, object]:
        return {"liczba": self.get_queryset().count()}

    required_feature = Feature.FORUM
    rectangle_variant = 2
    show_half_page = True
    template_name = "forum/thread_list.html"
    context_object_name = "threads"
    paginate_by = 20

    def get_queryset(self) -> QuerySet[Thread]:
        # Tylko zatwierdzone: wątek dodany przez klienta czeka na decyzję w panelu.
        queryset = (
            Thread.objects.zaakceptowane()
            .select_related("category")
            .prefetch_related("replies")
        )
        category_slug = self.request.GET.get("kategoria", "")
        if category_slug:
            queryset = queryset.filter(category__slug=category_slug)
        return queryset

    def get_context_data(self, **kwargs: object) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["categories"] = list(ForumCategory.objects.all())
        context["active_category"] = self.request.GET.get("kategoria", "")
        return context


class ThreadDetailView(SeoMixin, FeatureRequiredMixin, DetailView):
    """Wątek wraz z odpowiedziami."""

    seo_key = "forum-detail"
    seo_og_type = "article"

    def seo_data(self) -> dict[str, object]:
        watek = self.object
        return {
            "tytul": watek.title,
            "kategoria": getattr(watek.category, "name", ""),
            "opis": watek.content,
            "odpowiedzi": watek.replies.zaakceptowane().count(),
            "autor": watek.author.public_name if watek.author_id else "",
        }

    required_feature = Feature.FORUM
    template_name = "forum/thread_detail.html"
    context_object_name = "thread"

    def get_queryset(self) -> QuerySet[Thread]:
        # Niezatwierdzony wątek nie ma się otwierać nawet z adresu podanego wprost.
        return Thread.objects.zaakceptowane().select_related("category", "author")

    def get_context_data(self, **kwargs: object) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        thread: Thread = self.object
        Thread.objects.filter(pk=thread.pk).update(view_count=thread.view_count + 1)
        user = self.request.user
        liked_ids: set[int] = set()
        if user.is_authenticated:
            liked_ids = set(
                ReplyLike.objects.filter(user=user, reply__thread=thread).values_list(
                    "reply_id", flat=True
                )
            )
        replies = list(thread.replies.zaakceptowane().prefetch_related("likes"))
        context["replies"] = replies
        context["replies_title"] = f"Odpowiedzi ({len(replies)})"
        context["liked_reply_ids"] = liked_ids
        context["reply_form"] = ReplyForm()
        context["can_reply"] = user.is_authenticated and user.is_client and not thread.is_locked
        # Ostatnia pozycja jest odnośnikiem, tak jak w szablonie React — kategoria
        # prowadzi na listę wątków zawężoną do tej kategorii.
        forum_url = reverse("forum:list")
        context["crumbs"] = [
            {"label": "Strona główna", "url": reverse("core:home")},
            {"label": "Forum", "url": forum_url},
            {
                "label": thread.category.name,
                "url": f"{forum_url}?kategoria={thread.category.slug}",
            },
        ]
        return context


class ThreadCreateView(
    FeatureRequiredMixin, ClientRequiredMixin, ConfirmedEmailRequiredMixin, View
):
    """Zakładanie nowego wątku przez zalogowanego klienta."""

    required_feature = Feature.FORUM

    def get(self, request: HttpRequest) -> HttpResponse:
        from django.shortcuts import render

        return render(request, "forum/thread_form.html", {"form": ThreadForm()})

    def post(self, request: HttpRequest) -> HttpResponse:
        from django.shortcuts import render

        form = ThreadForm(request.POST)
        if not form.is_valid():
            return render(request, "forum/thread_form.html", {"form": form}, status=400)
        thread = form.save(commit=False)
        thread.author = request.user
        thread.author_label = request.user.public_name
        oznacz_nowa_tresc(thread, "watek")
        thread.save()
        if thread.czeka_na_decyzje:
            # Bez tego zdania autor widzi przekierowanie na forum bez swojego wątku
            # i wygląda to na zgubioną treść, a nie na przegląd przez redakcję.
            messages.success(
                request,
                "Wątek przyjęty. Pojawi się na forum po zatwierdzeniu przez redakcję.",
            )
            return redirect("forum:list")
        messages.success(request, "Wątek został założony.")
        return redirect(thread.get_absolute_url())


class ReplyCreateView(
    FeatureRequiredMixin, ClientRequiredMixin, ConfirmedEmailRequiredMixin, View
):
    """Dodawanie odpowiedzi w wątku."""

    required_feature = Feature.FORUM

    def post(self, request: HttpRequest, slug: str) -> HttpResponse:
        thread = get_object_or_404(Thread.objects.zaakceptowane(), slug=slug)
        if thread.is_locked:
            messages.error(request, "Ten wątek jest zamknięty.")
            return redirect(thread.get_absolute_url())
        form = ReplyForm(request.POST)
        if not form.is_valid():
            messages.error(request, "Treść odpowiedzi nie może być pusta.")
            return redirect(thread.get_absolute_url())
        reply = form.save(commit=False)
        reply.thread = thread
        reply.author = request.user
        reply.author_label = request.user.public_name
        oznacz_nowa_tresc(reply, "odpowiedz")
        reply.save()
        if reply.czeka_na_decyzje:
            messages.success(
                request,
                "Odpowiedź przyjęta. Pokaże się po zatwierdzeniu przez redakcję.",
            )
            return redirect(thread.get_absolute_url())
        return redirect(f"{thread.get_absolute_url()}#odpowiedz-{reply.pk}")


class ReplyLikeToggleView(FeatureRequiredMixin, ClientRequiredMixin, View):
    """Przełącza polubienie odpowiedzi. Odpowiada danymi dla warstwy przeglądarki."""

    required_feature = Feature.FORUM

    def post(self, request: HttpRequest, pk: int) -> JsonResponse:
        reply = get_object_or_404(Reply, pk=pk)
        existing = ReplyLike.objects.filter(reply=reply, user=request.user).first()
        if existing is None:
            ReplyLike.objects.create(reply=reply, user=request.user)
            liked = True
        else:
            existing.delete()
            liked = False
        payload = ReplyLikePayload(
            replyId=reply.pk, liked=liked, likeCount=reply.like_count
        )
        return JsonResponse(payload.to_dict())
