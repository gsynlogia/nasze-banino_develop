"""Adresy warstwy wspólnej: strona główna, strony informacyjne, newsletter, pogoda."""

from __future__ import annotations

from django.urls import path

from . import views
from .favicon import favicon

app_name = "core"

urlpatterns = [
    path("", views.HomeView.as_view(), name="home"),
    path("api/pogoda/", views.weather_endpoint, name="weather"),
    path("newsletter/", views.NewsletterSubscribeView.as_view(), name="newsletter"),
    path("ciasteczka/zapisz/", views.CookieConsentView.as_view(), name="cookie_consent"),
    path("dostepnosc/zapisz/", views.DostepnoscView.as_view(), name="dostepnosc"),
    # Nazwa ogólna („map"), nie nazwa dostawcy — dostawcę zmienia się
    # w konfiguracji map, a nie w adresach portalu.
    path("api/map/search/", views.MapSearchView.as_view(), name="map_search"),
    path("favicon.svg", favicon, name="favicon"),
    path("informacje/<slug:slug>/", views.InfoPageView.as_view(), name="info_page"),
]
