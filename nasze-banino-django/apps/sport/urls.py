"""Adresy działu sportowego."""

from __future__ import annotations

from django.urls import path

from . import views

app_name = "sport"

urlpatterns = [
    path("", views.SportHomeView.as_view(), name="list"),
    path("<slug:slug>/", views.SportArticleDetailView.as_view(), name="detail"),
]
