"""Adresy forum mieszkańców."""

from __future__ import annotations

from django.urls import path

from . import views

app_name = "forum"

urlpatterns = [
    path("", views.ThreadListView.as_view(), name="list"),
    path("nowy-watek/", views.ThreadCreateView.as_view(), name="thread_create"),
    path("<slug:slug>/", views.ThreadDetailView.as_view(), name="thread"),
    path("<slug:slug>/odpowiedz/", views.ReplyCreateView.as_view(), name="reply_create"),
    path("odpowiedz/<int:pk>/polub/", views.ReplyLikeToggleView.as_view(), name="reply_like"),
]
