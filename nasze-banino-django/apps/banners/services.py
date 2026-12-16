"""Wybór kreacji reklamowej dla danego miejsca na stronie.

Szablon React używa na każdej podstronie innej kreacji prostokąta
(`AdRectangle variant={0|1|2}`). Numer wariantu jest tu przeliczany na pozycję
na liście kreacji z bazy, więc administrator może kreacje dodawać i usuwać,
a układ strony się nie rozsypie.
"""

from __future__ import annotations

from .models import Banner, BannerSlot


def rectangle(variant: int) -> Banner | None:
    """Kreacja prostokąta o zadanym numerze wariantu."""
    banners = list(Banner.objects.for_slot(BannerSlot.RECTANGLE))
    if not banners:
        return None
    return banners[variant % len(banners)]


def half_page() -> Banner | None:
    """Kreacja formatu pół strony."""
    return Banner.objects.for_slot(BannerSlot.HALF_PAGE).first()


def leaderboards(count: int) -> list[Banner]:
    """Kolejne kreacje belki poziomej — w szablonie strona główna ma dwie."""
    return list(Banner.objects.for_slot(BannerSlot.LEADERBOARD)[:count])
