"""Mapa adresów portalu Nasze Banino.

Adresy są po polsku i trwałe — każda treść ma własny URL, co było głównym brakiem
szablonu React (cała aplikacja żyła pod jednym adresem i nie istniała dla wyszukiwarek).

Rozdział światów widać już w adresach:
  /konto/  — panel klienta,
  /panel/  — panel administratora.
"""

from __future__ import annotations

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.sitemaps import views as sitemap_views
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from django.urls import include, path

from apps.core.sitemaps import MAPY, robots_txt

admin.site.site_title = "Nasze Banino — panel"
admin.site.site_header = "Nasze Banino"
admin.site.index_title = "Zarządzanie portalem"


def logowanie_do_panelu(request: HttpRequest) -> HttpResponse:
    """Logowanie do panelu zawsze prowadzi do panelu, nigdy do panelu klienta.

    Formularz logowania panelu nie renderuje ukrytego pola `next`, więc Django po
    udanym logowaniu sięgało po `LOGIN_REDIRECT_URL` — czyli po adres panelu
    **klienta**. Administrator dostawał w twarz stronę 403, bo konto pracownicze
    nie ma tam wstępu (i słusznie: rozdział światów jest wymuszony w kodzie).

    Dokładamy więc brakujący cel: wejście na `/panel/login/` bez `next` przekierowuje
    na ten sam adres z `next=/panel/`, a dalej pracuje zwykły widok logowania panelu.
    """
    if "next" not in request.GET:
        return HttpResponseRedirect(f"{request.path}?next=/panel/")
    return admin.site.login(request)


urlpatterns = [
    # Musi stać **przed** `admin.site.urls`, inaczej wygra widok logowania panelu.
    path("panel/login/", logowanie_do_panelu, name="panel-logowanie"),
    path("panel/", admin.site.urls),
    # Mapa strony i robots.txt muszą leżeć w korzeniu adresu — wyszukiwarki szukają
    # ich dokładnie tam i nigdzie indziej.
    path("robots.txt", robots_txt, name="robots"),
    path(
        "sitemap.xml",
        sitemap_views.index,
        {"sitemaps": MAPY, "sitemap_url_name": "sitemap-dzial"},
        name="sitemap",
    ),
    path(
        "sitemap-<section>.xml",
        sitemap_views.sitemap,
        {"sitemaps": MAPY},
        name="sitemap-dzial",
    ),
    path("", include(("apps.core.urls", "core"), namespace="core")),
    path("aktualnosci/", include(("apps.news.urls", "news"), namespace="news")),
    path("sport/", include(("apps.sport.urls", "sport"), namespace="sport")),
    path("wydarzenia/", include(("apps.events.urls", "events"), namespace="events")),
    path("ogloszenia/", include(("apps.listings.urls", "listings"), namespace="listings")),
    path("firmy/", include(("apps.directory.urls", "directory"), namespace="directory")),
    path("forum/", include(("apps.forum.urls", "forum"), namespace="forum")),
    path("galeria/", include(("apps.gallery.urls", "gallery"), namespace="gallery")),
    path("szukaj/", include(("apps.search.urls", "search"), namespace="search")),
    path("platnosci/", include(("apps.payments.urls", "payments"), namespace="payments")),
    path("konto/", include(("apps.accounts.urls", "accounts"), namespace="accounts")),
    path(
        "biblioteka/",
        include(("apps.media_library.urls", "media_library"), namespace="media_library"),
    ),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
