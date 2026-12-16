"""Adresy płatności: wybór pakietu, powrót z bramki i powiadomienie serwerowe."""

from __future__ import annotations

from django.urls import path

from . import views

app_name = "payments"

urlpatterns = [
    path("zamowienie/<str:reference>/", views.PaymentDetailView.as_view(), name="detail"),
    path("zamowienie/<str:reference>/tpay/", views.TpayStartView.as_view(), name="tpay_start"),
    path("powrot/<str:reference>/", views.PaymentReturnView.as_view(), name="return"),
    path("powiadomienie/tpay/", views.TpayNotificationView.as_view(), name="tpay_notification"),
]
