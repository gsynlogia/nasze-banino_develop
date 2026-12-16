"""Strona folderu biblioteki i wydawanie plików — z kontrolą dostępu przy każdym wejściu.

🔴 Plik biblioteki nie ma adresu w katalogu mediów portalu. Jedyną drogą do niego jest
`MediaFileView`, która **za każdym razem** pyta o dostęp. Gdyby pliki leżały w `MEDIA_ROOT`,
hasło pilnowałoby tylko strony z listą, a plik dałby się pobrać wprost.

Odmowa dostępu to **404**, nie 403. Kod 403 potwierdza, że taki folder istnieje — a przy
materiale przygotowanym dla jednej osoby sama informacja o istnieniu bywa tym, czego nie
ujawniamy. Wyjątkiem jest folder na hasło: tam trzeba pokazać formularz, więc istnienie
folderu i tak wychodzi.

Odblokowanie hasłem trzymamy w sesji, nie w ciasteczku i nie w adresie. Adres z hasłem
wyciekłby przez historię przeglądarki, nagłówek `Referer` i dziennik serwera.
"""

from __future__ import annotations

from typing import Any

from django.http import FileResponse, Http404, HttpRequest, HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404, render
from django.views.generic import DetailView, View

from .models import MediaAccess, MediaFile, MediaFolder

#: Klucz w sesji z numerami folderów odblokowanych hasłem.
KLUCZ_SESJI = "biblioteka_odblokowane"


def _zalogowany(request: HttpRequest) -> bool:
    uzytkownik = getattr(request, "user", None)
    return bool(uzytkownik is not None and uzytkownik.is_authenticated and uzytkownik.is_active)


def _konto_panelu(request: HttpRequest) -> bool:
    return _zalogowany(request) and bool(request.user.is_staff)


def odblokowane_foldery(request: HttpRequest) -> list[int]:
    """Numery folderów, które ten odwiedzający odblokował hasłem w tej sesji."""
    zapisane = request.session.get(KLUCZ_SESJI, [])
    if not isinstance(zapisane, list):
        return []
    return [numer for numer in zapisane if isinstance(numer, int)]


def czy_wolno(request: HttpRequest, folder: MediaFolder) -> bool:
    """Czy ten odwiedzający może zobaczyć zawartość tego folderu.

    Konto panelu widzi wszystko — to jego narzędzie pracy. Dla pozostałych decyduje
    **wypadkowy** poziom dostępu, czyli najostrzejszy na całej ścieżce od korzenia.
    """
    if _konto_panelu(request):
        return True
    poziom = folder.dostep_wypadkowy
    if poziom == MediaAccess.PUBLIC:
        return True
    if poziom == MediaAccess.AFTER_LOGIN:
        return _zalogowany(request)
    if poziom == MediaAccess.PASSWORD:
        brama = folder.folder_hasla
        return brama is not None and brama.pk in odblokowane_foldery(request)
    return False


class MediaFolderView(DetailView):
    """Zawartość jednego folderu: podfoldery i pliki."""

    model = MediaFolder
    template_name = "media_library/folder.html"
    context_object_name = "folder"

    def get_queryset(self) -> Any:
        return MediaFolder.objects.select_related("parent").prefetch_related("files", "children")

    def get(self, request: HttpRequest, *args: object, **kwargs: object) -> HttpResponse:
        self.object = self.get_object()
        if czy_wolno(request, self.object):
            return self.render_to_response(self.get_context_data(object=self.object))
        if self.object.haslo_wymagane:
            # Formularz hasła musi się pokazać, więc tu istnienie folderu i tak wychodzi.
            return render(
                request,
                "media_library/haslo.html",
                {"folder": self.object, "blad": ""},
                status=401,
            )
        raise Http404("Ten folder nie jest dostępny.")

    def post(self, request: HttpRequest, *args: object, **kwargs: object) -> HttpResponse:
        """Sprawdza hasło udostępnienia i zapisuje odblokowanie w sesji."""
        self.object = self.get_object()
        brama = self.object.folder_hasla
        if brama is None or not brama.share_password:
            raise Http404("Ten folder nie jest chroniony hasłem.")
        if request.POST.get("haslo", "") != brama.share_password:
            return render(
                request,
                "media_library/haslo.html",
                {"folder": self.object, "blad": "Hasło nie zgadza się. Spróbuj ponownie."},
                status=401,
            )
        # Zapisujemy **numer folderu z hasłem**, nie samo hasło: sesja bywa czytana
        # w dzienniku diagnostycznym, a numer nikomu nic nie daje.
        request.session[KLUCZ_SESJI] = sorted({*odblokowane_foldery(request), brama.pk})
        return HttpResponseRedirect(self.object.get_absolute_url())

    def get_context_data(self, **kwargs: object) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        folder: MediaFolder = self.object
        context["pliki"] = list(folder.files.all())
        # Podfoldery pokazujemy tylko te, do których ten odwiedzający naprawdę wejdzie —
        # inaczej lista nazw byłaby spisem treści folderu, którego nie wolno mu widzieć.
        context["podfoldery"] = [
            dziecko for dziecko in folder.children.all() if czy_wolno(self.request, dziecko)
        ]
        context["okruszki"] = folder.sciezka
        # Zawartość chroniona nie ma czego robić w wynikach wyszukiwania.
        context["bez_indeksowania"] = folder.dostep_wypadkowy != MediaAccess.PUBLIC
        return context


class MediaFileView(View):
    """Wydaje plik, jeśli wolno. Jedyna droga do zawartości biblioteki."""

    http_method_names = ("get",)

    def get(self, request: HttpRequest, pk: int, *args: object, **kwargs: object) -> HttpResponse:
        plik = get_object_or_404(MediaFile.objects.select_related("folder"), pk=pk)
        if not czy_wolno(request, plik.folder):
            # 404, nie 403: kod 403 potwierdziłby, że taki plik istnieje.
            raise Http404("Ten plik nie jest dostępny.")
        try:
            uchwyt = plik.file.open("rb")
        except (OSError, ValueError) as blad:
            raise Http404("Pliku nie ma na dysku.") from blad
        # `as_attachment=False`: obraz i film mają dać się pokazać w przeglądarce,
        # a dokument i tak zaproponuje pobranie na podstawie swojego typu.
        return FileResponse(uchwyt, as_attachment=False, filename=plik.nazwa_widoczna)
