"""Adresy świata klienta.

Świadomie osobne od `/panel/` — konto administracyjne nie ma tu czego szukać,
a konto klienta nie ma dostępu do panelu administratora.
"""

from __future__ import annotations

from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("zaloguj/", views.ClientLoginView.as_view(), name="login"),
    path("wyloguj/", views.ClientLogoutView.as_view(), name="logout"),
    path("rejestracja/", views.ClientRegisterView.as_view(), name="register"),
    # Trasa szczegółowa musi stać PRZED wzorcem z tokenem — inaczej `<str:token>`
    # dopasowałby tekst „wyslij-ponownie" i ponowna wysyłka byłaby nieosiągalna.
    path(
        "potwierdz/wyslij-ponownie/",
        views.ResendConfirmationView.as_view(),
        name="resend_confirmation",
    ),
    path("potwierdz/<str:token>/", views.EmailConfirmView.as_view(), name="confirm_email"),
    path("ustaw-haslo/", views.GuestPasswordView.as_view(), name="guest_password"),
    path("", views.ClientDashboardView.as_view(), name="dashboard"),
    path("ogloszenia/", views.ClientListingsView.as_view(), name="listings"),
    path("ogloszenia/<slug:slug>/", views.ClientListingDetailView.as_view(), name="listing_detail"),
    path("dane/", views.ClientProfileView.as_view(), name="profile"),
]
