"""Panel administratora: tabela ligowa i terminarz."""

from __future__ import annotations

from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import LeagueTableRow, Match


@admin.register(LeagueTableRow)
class LeagueTableRowAdmin(ModelAdmin):
    list_display = ("position", "team", "played", "won", "drawn", "lost", "goals", "points", "is_highlighted")
    list_editable = ("team", "played", "won", "drawn", "lost", "goals", "points", "is_highlighted")
    ordering = ("position",)


@admin.register(Match)
class MatchAdmin(ModelAdmin):
    list_display = ("home_team", "away_team", "kickoff", "location")
    list_filter = ("kickoff",)
    search_fields = ("home_team", "away_team", "location")
    date_hierarchy = "kickoff"
