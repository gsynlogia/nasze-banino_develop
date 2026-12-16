"""Sport: tabela ligowa i terminarz najbliższych spotkań.

Artykuły sportowe są zwykłymi artykułami z działem `sport` w aplikacji `news` —
nie duplikujemy modelu treści.
"""

from __future__ import annotations

from django.db import models

from apps.core.models import TimeStampedModel


class LeagueTableRow(TimeStampedModel):
    """Wiersz tabeli ligowej."""

    position = models.PositiveSmallIntegerField("pozycja", unique=True)
    team = models.CharField("drużyna", max_length=120)
    played = models.PositiveSmallIntegerField("mecze", default=0)
    won = models.PositiveSmallIntegerField("wygrane", default=0)
    drawn = models.PositiveSmallIntegerField("remisy", default=0)
    lost = models.PositiveSmallIntegerField("przegrane", default=0)
    goals = models.CharField("bramki", max_length=16, default="0:0")
    points = models.PositiveSmallIntegerField("punkty", default=0)
    is_highlighted = models.BooleanField(
        "wyróżniona", default=False, help_text="Drużyna gospodarzy portalu."
    )

    class Meta:
        verbose_name = "wiersz tabeli ligowej"
        verbose_name_plural = "tabela ligowa"
        ordering = ("position",)

    def __str__(self) -> str:
        return f"{self.position}. {self.team} — {self.points} pkt"


class Match(TimeStampedModel):
    """Mecz w terminarzu."""

    home_team = models.CharField("gospodarz", max_length=120)
    away_team = models.CharField("gość", max_length=120)
    kickoff = models.DateTimeField("data i godzina")
    location = models.CharField("miejsce", max_length=160)

    class Meta:
        verbose_name = "mecz"
        verbose_name_plural = "terminarz"
        ordering = ("kickoff",)

    def __str__(self) -> str:
        return f"{self.home_team} — {self.away_team}"
