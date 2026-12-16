"""Usługi domenowe warstwy core: odczyt flag i konfiguracji z buforowaniem."""

from __future__ import annotations

from django.core.cache import cache

from .features import FEATURES, FEATURES_BY_KEY
from .models import FeatureFlag, SiteSettings

FEATURE_CACHE_KEY = "core:feature-flags"
FEATURE_CACHE_SECONDS = 60


def feature_map() -> dict[str, bool]:
    """Zwraca mapę `klucz -> włączona` dla wszystkich zarejestrowanych funkcjonalności.

    Klucze nieobecne w bazie dostają wartość domyślną z rejestru, więc świeża baza
    zachowuje się przewidywalnie jeszcze przed uruchomieniem seedera.
    """
    cached = cache.get(FEATURE_CACHE_KEY)
    if isinstance(cached, dict):
        return cached

    stored = dict(FeatureFlag.objects.values_list("key", "is_enabled"))
    resolved = {
        definition.key: stored.get(definition.key, definition.default_enabled)
        for definition in FEATURES
    }
    cache.set(FEATURE_CACHE_KEY, resolved, FEATURE_CACHE_SECONDS)
    return resolved


def is_enabled(key: str) -> bool:
    """Czy dana funkcjonalność jest włączona. Nieznany klucz to błąd programisty."""
    if key not in FEATURES_BY_KEY:
        raise KeyError(f"Nieznana funkcjonalność: {key}")
    return feature_map()[key]


def invalidate_feature_cache() -> None:
    """Czyści bufor flag — wołane po każdej zmianie w panelu administratora."""
    cache.delete(FEATURE_CACHE_KEY)


def site_settings() -> SiteSettings:
    """Zwraca singleton konfiguracji portalu."""
    return SiteSettings.load()
