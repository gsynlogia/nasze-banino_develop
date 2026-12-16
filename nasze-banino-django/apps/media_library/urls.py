"""Adresy biblioteki mediów. Do folderu i do pliku — nic więcej.

Publicznego spisu treści nie ma świadomie: lista wszystkich folderów byłaby spisem
materiałów prywatnych i chronionych hasłem.
"""

from __future__ import annotations

from django.urls import path

from .views import MediaFileView, MediaFolderView

app_name = "media_library"

urlpatterns = [
    path("plik/<int:pk>/", MediaFileView.as_view(), name="plik"),
    path("<slug:slug>/", MediaFolderView.as_view(), name="folder"),
]
