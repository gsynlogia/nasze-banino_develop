"""Decyzja redakcji o artykule: zaakceptuj albo odrzuć do poprawy.

Rozkaz Szymona z 2026-08-05: „tam, gdzie masz przycisk edytuj w panelu (…) powinno być
jeszcze »akceptuj« albo »odrzuć«", a odrzucony artykuł „nie powinien być tylko
nieopublikowany, dlatego że nikt nie mówi, że nie jest do poprawy".

Jeden widok obsługuje **oba** miejsca, z których decyzja może wyjść: belkę podglądu na
portalu i kolejkę na ekranie asystenta. Dwie kopie tej samej logiki rozjechałyby się przy
pierwszej zmianie zasad.

Uprawnienia: wystarczy poziom moderatora, bo zatwierdzanie treści **jest** jego pracą.
Widok przyjmuje wyłącznie `POST` — decyzja zmienia stan portalu, więc nie może dać się
wywołać samym wejściem na adres (ani podejrzeniem go przez wyszukiwarkę).
"""

from __future__ import annotations

from django.contrib import messages
from django.contrib.admin import AdminSite
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.views.generic import View

from apps.accounts.models import RolaPanelu
from apps.accounts.uprawnienia import wymaga_poziomu

from .models import Article

#: Dokąd wracamy po decyzji, gdy formularz nie poda własnego adresu.
DEFAULT_RETURN = "admin:asystent"

#: Ile znaków powodu odrzucenia zapisujemy. Dłuższy tekst to już notatka redakcyjna,
#: a nie powód — i ma trafić do treści artykułu, nie do pola decyzji.
NOTE_LIMIT = 500


@method_decorator(wymaga_poziomu(RolaPanelu.MODERATOR), name="dispatch")
class ArticleReviewView(View):
    """Przyjmuje decyzję o jednym artykule i wraca tam, skąd przyszła."""

    #: Unfold podaje ten argument każdemu widokowi z `SITE_VIEWS`. `as_view` przyjmuje
    #: tylko nazwy, które są już atrybutami klasy — bez tej deklaracji podłączenie adresu
    #: kończy się `TypeError` przy starcie (zmierzone 2026-08-05).
    admin_site: AdminSite | None = None

    http_method_names = ("post",)

    def post(self, request: HttpRequest, pk: int, *args: object, **kwargs: object) -> HttpResponse:
        article = get_object_or_404(Article, pk=pk)
        decision = request.POST.get("decyzja", "")
        target = self._return_url(request)

        if decision == "zaakceptuj":
            article.accept(reviewer=request.user)
            messages.success(
                request,
                f"Artykuł „{article.title}” jest opublikowany i widoczny na portalu.",
            )
        elif decision == "odrzuc":
            article.reject(reviewer=request.user, note=request.POST.get("powod", "")[:NOTE_LIMIT])
            messages.warning(
                request,
                f"Artykuł „{article.title}” odrzucony do poprawy. Zostaje w panelu, "
                "nie wchodzi na portal.",
            )
        else:
            messages.error(request, "Nieznana decyzja — nic nie zmieniono.")

        return HttpResponseRedirect(target)

    def _return_url(self, request: HttpRequest) -> str:
        """Adres powrotu podany w formularzu, jeśli jest **wewnętrzny**.

        🔴 Sprawdzenie, że adres jest względny, jest tu obowiązkowe. Bez niego pole
        `powrot` w formularzu stałoby się otwartym przekierowaniem: wystarczyłoby podstawić
        `https://obcy.test/`, żeby po decyzji wyrzucić redaktora na cudzą stronę
        podszywającą się pod panel.
        """
        candidate = request.POST.get("powrot", "")
        if candidate.startswith("/") and not candidate.startswith("//"):
            return candidate
        return reverse(DEFAULT_RETURN)
