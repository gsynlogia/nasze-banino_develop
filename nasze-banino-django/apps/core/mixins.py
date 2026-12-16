"""Kontrola dostępu: rozdział świata klienta i świata administratora oraz flagi.

Rozdział jest wymuszony w kodzie, nie tylko konwencją. Konto administracyjne nie
wchodzi do panelu klienta, konto klienta nie wchodzi do panelu administratora —
w obie strony, i to niezależnie od tego, co ktoś ustawi w bazie.
"""

from __future__ import annotations

from typing import ClassVar

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.views.generic.base import View

from .features import FEATURES_BY_KEY


class FeatureRequiredMixin(View):
    """Widok dostępny tylko przy włączonej funkcjonalności.

    Wyłączona funkcjonalność daje 404, a nie 403 — z zewnątrz portal ma wyglądać tak,
    jakby tej sekcji po prostu nie było.
    """

    required_feature: ClassVar[str] = ""

    def dispatch(self, request: HttpRequest, *args: object, **kwargs: object) -> HttpResponse:
        if not self.required_feature:
            raise ValueError(
                f"{type(self).__name__} musi ustawić `required_feature`."
            )
        if self.required_feature not in FEATURES_BY_KEY:
            raise ValueError(f"Nieznana funkcjonalność: {self.required_feature}")
        if not request.features.get(self.required_feature, False):
            raise Http404("Ta sekcja portalu jest wyłączona.")
        return super().dispatch(request, *args, **kwargs)


class PodgladSzkicuMixin(View):
    """Widok artykułu, który konto panelu widzi także **przed publikacją**.

    Powstało z uwagi Szymona z 2026-08-04: „jak mam jakiś artykuł, który czeka na
    publikację, to chciałbym mieć jego podgląd oraz edycję". Bez tego jedyną drogą do
    zobaczenia tekstu asystenta był formularz w panelu — a redaktor decyduje o publikacji
    patrząc na to, co zobaczy czytelnik, nie na pola formularza.

    🔴 Rozszerzenie dotyczy **wyłącznie kont panelu** (`is_staff`). Dla wszystkich innych
    — w tym dla zalogowanego mieszkańca i dla wyszukiwarek — nieopublikowany artykuł
    dalej nie istnieje i daje 404. Pilnują tego testy penetracyjne: podgląd szkicu jest
    dokładnie tym miejscem, w którym łatwo po cichu wystawić niegotową treść światu.

    Widok, który to miksuje, buduje zapytanie w `zapytanie_publiczne`; ten mixin decyduje
    tylko, czy dołożyć do niego szkice.
    """

    def podglad_dozwolony(self) -> bool:
        uzytkownik = getattr(self.request, "user", None)
        return bool(
            uzytkownik is not None
            and uzytkownik.is_authenticated
            and uzytkownik.is_staff
            and uzytkownik.is_active
        )

    def get_context_data(self, **kwargs: object) -> dict[str, object]:
        context = super().get_context_data(**kwargs)  # type: ignore[misc]
        # Szkic musi być na stronie widocznie oznaczony. Redaktor patrzy na podgląd
        # i na opublikowany artykuł tym samym szablonem — bez belki nie da się ich
        # rozróżnić i łatwo uwierzyć, że tekst już wisi na portalu.
        obiekt = context.get("object")
        context["podglad_szkicu"] = bool(obiekt is not None and not obiekt.is_published)
        return context


class DostepDoTresciMixin(View):
    """Pilnuje poziomu dostępu do artykułu i decyduje, ile treści wychodzi na stronę.

    Rozkaz Szymona z 2026-08-05: artykuł ma dać się ustawić jako publiczny, dostępny
    w całości po zalogowaniu albo całkowicie prywatny — a przy tym drugim „miniatura ma być
    widoczna zawsze i tytuł artykułu i pierwszych par linijek".

    🔴 O tym, ile akapitów wychodzi, decyduje **model** (`widoczna_tresc`), a nie szablon.
    Gdyby liczył szablon, ograniczenie dałoby się obejść w kanale RSS, w opisie dla
    wyszukiwarki albo w pierwszym nowym szablonie, który o nim nie wie.

    Artykuł prywatny dla niezalogowanego to **404**, nie 403. Kod 403 potwierdza, że taki
    tekst istnieje — a przy treści przygotowanej dla jednego odbiorcy sama informacja
    o istnieniu bywa tym, czego nie chcemy ujawniać.
    """

    def dispatch(self, request: HttpRequest, *args: object, **kwargs: object) -> HttpResponse:
        odpowiedz = super().dispatch(request, *args, **kwargs)  # type: ignore[misc]
        artykul = getattr(self, "object", None)
        if artykul is not None and artykul.is_private and not self._zalogowany(request):
            raise Http404("Ten materiał jest dostępny po zalogowaniu.")
        return odpowiedz

    def get_context_data(self, **kwargs: object) -> dict[str, object]:
        context = super().get_context_data(**kwargs)  # type: ignore[misc]
        artykul = context.get("object")
        if artykul is None:
            return context
        zalogowany = self._zalogowany(self.request)
        context["pelna_tresc"] = artykul.widoczna_tresc(zalogowany=zalogowany)
        # Ściana pojawia się tylko wtedy, gdy naprawdę coś schowaliśmy — przy artykule
        # bez dalszych akapitów zachęta „zaloguj się, żeby czytać dalej" byłaby kłamstwem.
        context["sciana_logowania"] = (
            artykul.requires_login
            and not zalogowany
            and len(artykul.paragraph_list) > len(context["pelna_tresc"])
        )
        # Prywatny materiał nie ma czego robić w wynikach wyszukiwania.
        context["bez_indeksowania"] = artykul.is_private
        return context

    def _zalogowany(self, request: HttpRequest) -> bool:
        uzytkownik = getattr(request, "user", None)
        return bool(uzytkownik is not None and uzytkownik.is_authenticated and uzytkownik.is_active)


class ClientRequiredMixin(View):
    """Panel klienta — wyłącznie dla zalogowanych kont klienckich.

    Konto administracyjne jest tu odrzucane celowo: administrator zarządza portalem
    w panelu administracyjnym, nie udając klienta.
    """

    def dispatch(self, request: HttpRequest, *args: object, **kwargs: object) -> HttpResponse:
        user = request.user
        if not user.is_authenticated:
            login_url = reverse("accounts:login")
            return redirect(f"{login_url}?next={request.get_full_path()}")
        if not user.is_client:
            messages.error(
                request,
                "To konto jest kontem administracyjnym i nie ma panelu klienta.",
            )
            raise PermissionDenied("Konto administracyjne nie ma dostępu do panelu klienta.")
        return super().dispatch(request, *args, **kwargs)


class SeoMixin:
    """Dokłada widokowi gotowe dane SEO: tytuł, opis, kanonikal, dane strukturalne.

    Widok podaje `seo_key` (klucz sekcji z `seo.SEKCJE`) i — jeśli tytuł ma być
    dynamiczny — nadpisuje `seo_data()`, zwracając pola do podstawienia we wzorcu.

    Dlaczego mixin, a nie procesor kontekstu: procesor widzi tylko żądanie, więc nie
    wiedziałby, czy patrzymy na ogłoszenie, artykuł, czy listę — a od tego zależy
    i wzorzec, i dane. Tytuł „dynamiczny na podstawie tego, co tam się znajduje"
    musi więc powstawać w widoku, który tę treść ma w ręku.
    """

    seo_key: ClassVar[str] = ""
    seo_og_type: ClassVar[str] = "website"

    def seo_data(self) -> dict[str, object]:
        """Pola do podstawienia we wzorcu tytułu i opisu. Domyślnie żadnych."""
        return {}

    def seo_image_url(self) -> str:
        """Bezwzględny adres obrazu do udostępnień. Puste = obraz domyślny z panelu."""
        return ""

    def seo_structured_data(self) -> str:
        """Dane strukturalne JSON-LD dla tej podstrony. Puste = brak."""
        return ""

    def get_context_data(self, **kwargs: object) -> dict[str, object]:
        context = super().get_context_data(**kwargs)  # type: ignore[misc]
        from .seo import zbuduj

        context["seo"] = zbuduj(
            self.request,  # type: ignore[attr-defined]
            self.seo_key,
            self.seo_data(),
            og_type=self.seo_og_type,
            image_url=self.seo_image_url(),
            structured_data=self.seo_structured_data(),
        )
        return context


class ConfirmedEmailRequiredMixin(View):
    """Publikowanie treści wymaga potwierdzonego adresu e-mail.

    Zakładamy go na **każdą** drogę, którą treść trafia na portal: ogłoszenia, wątki
    i odpowiedzi na forum, opinie o firmach, komentarze i zgłoszenia wydarzeń.

    Powód jest konkretny: od czasu, gdy kreator ogłoszenia jest otwarty dla gościa,
    konto powstaje z adresu, którego nikt jeszcze nie potwierdził. Gdyby bramka
    stała tylko przed ogłoszeniami, ten sam gość mógłby natychmiast napisać na
    forum pod cudzym adresem e-mail — a to jest publikacja treści w cudzym imieniu,
    dokładnie to, czemu potwierdzanie adresu ma zapobiegać.

    Mixin idzie **po** `ClientRequiredMixin`, więc w tym miejscu wiadomo już, że
    użytkownik jest zalogowanym klientem.
    """

    def dispatch(self, request: HttpRequest, *args: object, **kwargs: object) -> HttpResponse:
        user = request.user
        if user.is_authenticated and not user.email_confirmed:
            messages.error(
                request,
                "Potwierdź adres e-mail odnośnikiem, który na niego wysłaliśmy. "
                "Do tego czasu nie możemy publikować Twoich treści na portalu.",
            )
            return redirect("accounts:dashboard")
        return super().dispatch(request, *args, **kwargs)


class OwnerRequiredMixin(View):
    """Dostęp tylko do własnych obiektów — zabezpieczenie przed IDOR.

    Widok musi wskazać pole właściciela; porównanie idzie po kluczu głównym,
    nie po nazwie użytkownika.
    """

    owner_field: ClassVar[str] = "owner"

    def get_object(self, queryset: object = None) -> object:
        instance = super().get_object(queryset)  # type: ignore[misc]
        owner = getattr(instance, self.owner_field)
        if owner is None or owner.pk != self.request.user.pk:
            raise Http404("Nie znaleziono takiego wpisu.")
        return instance
