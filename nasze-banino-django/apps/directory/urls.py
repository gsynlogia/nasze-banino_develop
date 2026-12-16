"""Adresy katalogu firm."""

from __future__ import annotations

from django.urls import path

from . import views

app_name = "directory"

urlpatterns = [
    path("", views.BusinessListView.as_view(), name="list"),
    path("<slug:slug>/", views.BusinessDetailView.as_view(), name="detail"),
    path("<slug:slug>/ocena/", views.BusinessRateView.as_view(), name="rate"),
]
