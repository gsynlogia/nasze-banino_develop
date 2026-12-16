"""Dokładanie kreacji reklamowych do widoków.

Każdy widok deklaruje, jakie miejsca reklamowe ma na sobie, i tyle. Wcześniej
ten sam blok „weź baner, jeśli flaga włączona” stał przepisany w ośmiu widokach,
i przy okazji wszystkie brały tę samą kreację, choć szablon pokazuje na każdej
podstronie inną.
"""

from __future__ import annotations

from typing import Any, ClassVar

from django.views.generic.base import ContextMixin

from apps.core.features import Feature

from . import services


class BannerSlotsMixin(ContextMixin):
    """Wystawia szablonowi kreacje zadeklarowane przez widok.

    Wyłączona funkcjonalność banerów zeruje wszystkie miejsca — reklama znika
    z portalu jednym przełącznikiem w panelu.
    """

    rectangle_variant: ClassVar[int | None] = None
    show_half_page: ClassVar[bool] = False
    leaderboard_count: ClassVar[int] = 0

    def get_context_data(self, **kwargs: object) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        enabled = self.request.features[Feature.BANNERS]
        context["banner_rectangle"] = (
            services.rectangle(self.rectangle_variant)
            if enabled and self.rectangle_variant is not None
            else None
        )
        context["banner_half_page"] = (
            services.half_page() if enabled and self.show_half_page else None
        )
        belts = services.leaderboards(self.leaderboard_count) if enabled else []
        context["banner_leaderboard"] = belts[0] if belts else None
        context["banner_leaderboard_secondary"] = belts[1] if len(belts) > 1 else None
        return context
