"""Adresy kalendarza imprez."""

from __future__ import annotations

from django.urls import path

from . import views

app_name = "events"

urlpatterns = [
    path("", views.EventListView.as_view(), name="list"),
    # Trasy szczegółowe muszą stać PRZED wzorcem ze slugiem — inaczej `<slug:slug>`
    # dopasowałby „dane" i „zglos", a wejścia byłyby nieosiągalne.
    path("dane/", views.EventCalendarDataView.as_view(), name="dane"),
    path("zglos/", views.EventSubmitView.as_view(), name="submit"),
    path("<slug:slug>/", views.EventDetailView.as_view(), name="detail"),
    path("<slug:slug>/kalendarz.ics", views.EventCalendarFileView.as_view(), name="ical"),
]
