"""Adresy działu aktualności."""

from __future__ import annotations

from django.urls import path

from . import views

app_name = "news"

urlpatterns = [
    path("", views.ArticleListView.as_view(), name="list"),
    path("<slug:slug>/", views.ArticleDetailView.as_view(), name="detail"),
    path(
        "<slug:slug>/komentarz/",
        views.ArticleCommentCreateView.as_view(),
        name="comment",
    ),
]
