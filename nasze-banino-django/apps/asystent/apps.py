"""Rejestracja aplikacji asystenta AI."""

from __future__ import annotations

from django.apps import AppConfig


class AsystentConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.asystent"
    label = "asystent"
    verbose_name = "Asystent AI"
