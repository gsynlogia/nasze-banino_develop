"""Adresy ogłoszeń: część publiczna oraz dodawanie przez klienta."""

from __future__ import annotations

from django.urls import path

from . import views

app_name = "listings"

urlpatterns = [
    path("", views.ListingListView.as_view(), name="list"),
    path("dodaj/", views.ListingCreateView.as_view(), name="create"),
    path("dodane/<slug:slug>/", views.ListingCreatedView.as_view(), name="created"),
    path("<slug:slug>/", views.ListingDetailView.as_view(), name="detail"),
]
