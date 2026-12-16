"""Widoki świata klienta: logowanie, rejestracja i panel klienta.

Panel administratora żyje pod `/panel/` i jest obsługiwany przez Django. Tutaj nie ma
ani jednej ścieżki, która wpuszczałaby konto administracyjne — i odwrotnie.
"""

from __future__ import annotations

from typing import Any

from django.contrib import messages
from django.contrib.auth import login, update_session_auth_hash
from django.contrib.auth.views import LoginView, LogoutView
from django.db.models import QuerySet
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.views.generic import DetailView, ListView, TemplateView, View

from apps.core.features import Feature
from apps.core.mixins import ClientRequiredMixin, OwnerRequiredMixin
from apps.core.services import site_settings
from apps.listings.models import Listing
from apps.listings.services import release_after_email_confirmation
from apps.payments.models import Payment

from .forms import (
    ClientLoginForm,
    ClientProfileForm,
    ClientRegistrationForm,
    GuestPasswordForm,
)
from .models import ClientProfile, EmailConfirmation
from .services import send_email_confirmation


#: Kroki kreatora rejestracji — 1:1 z tablicą `steps` w szablonie React.
REGISTRATION_STEPS: tuple[str, ...] = ("Dane osobowe", "Dane logowania", "Podsumowanie")


def brand_panel_context() -> dict[str, object]:
    """Liczby na panelu marki przy logowaniu i rejestracji.

    Liczby są prawdziwe — brane z bazy, nie wpisane w szablon. Szablon React
    pokazywał tam wartości wymyślone, a portal ma mówić prawdę o swojej treści.
    """
    from apps.directory.models import Business
    from apps.events.models import Event

    return {
        "business_count": Business.objects.filter(is_published=True).count(),
        "event_count": Event.objects.published().count(),
    }


class ClientLoginView(LoginView):
    """Logowanie klienta.

    `django.contrib.auth.views.LoginView` wstawia do kontekstu własną zmienną `site`
    (obiekt z frameworka „sites"), która przesłaniała naszą konfigurację portalu.
    Skutek był widoczny gołym okiem: tytuł strony „Zaloguj się — ", puste dane
    kontaktowe w stopce i „© 2026  ". Przywracamy tu naszą wartość.
    """

    template_name = "accounts/login.html"
    authentication_form = ClientLoginForm
    redirect_authenticated_user = False

    def get_success_url(self) -> str:
        return str(reverse_lazy("accounts:dashboard"))

    def get_context_data(self, **kwargs: object) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["site"] = site_settings()
        context.update(brand_panel_context())
        return context


class ClientLogoutView(LogoutView):
    """Wylogowanie klienta."""

    next_page = reverse_lazy("core:home")


class ClientRegisterView(View):
    """Rejestracja konta klienta — dostępna tylko przy włączonej funkcjonalności."""

    template_name = "accounts/register.html"

    def dispatch(self, request: HttpRequest, *args: object, **kwargs: object) -> HttpResponse:
        if not request.features[Feature.REGISTRATION]:
            raise Http404("Rejestracja jest wyłączona.")
        return super().dispatch(request, *args, **kwargs)

    @staticmethod
    def _step_for(form: ClientRegistrationForm) -> int:
        """Krok, na którym kreator ma się otworzyć po odrzuceniu formularza.

        Klient ma wrócić tam, gdzie jest błąd, a nie na początek — inaczej po
        zajętym loginie przechodziłby całą drogę od nowa.
        """
        if {"display_name", "email"} & set(form.errors):
            return 0
        if {"username", "password1", "password2"} & set(form.errors):
            return 1
        return 2

    def get(self, request: HttpRequest) -> HttpResponse:
        context = {
            "form": ClientRegistrationForm(remote_ip=request.META.get("REMOTE_ADDR", "")),
            "step_labels": REGISTRATION_STEPS,
            "initial_step": 0,
            **brand_panel_context(),
        }
        return render(request, self.template_name, context)

    def post(self, request: HttpRequest) -> HttpResponse:
        form = ClientRegistrationForm(
            request.POST, remote_ip=request.META.get("REMOTE_ADDR", "")
        )
        if not form.is_valid():
            context = {
                "form": form,
                "step_labels": REGISTRATION_STEPS,
                "initial_step": self._step_for(form),
                **brand_panel_context(),
            }
            return render(request, self.template_name, context, status=400)
        user = form.save()
        send_email_confirmation(request, user)
        messages.success(
            request,
            "Konto zostało utworzone. Wysłaliśmy link potwierdzający na podany adres "
            "e-mail — kliknij go, żeby móc publikować w portalu.",
        )
        return redirect("accounts:login")


class EmailConfirmView(View):
    """Potwierdzenie adresu e-mail z linku w wiadomości.

    Link jest jednorazowy i wygasa. Po potwierdzeniu ogłoszenia wstrzymane do tej
    chwili publikują się same — po to właśnie ten link był wysłany.
    """

    template_name = "accounts/email_confirmed.html"

    def get(self, request: HttpRequest, token: str) -> HttpResponse:
        confirmation = EmailConfirmation.find_valid(token)
        if confirmation is None:
            # Nie rozróżniamy „nie ma takiego" od „wygasł" — obie odpowiedzi
            # pozwalałyby sprawdzać, czy dany token kiedykolwiek istniał.
            return render(
                request,
                self.template_name,
                {"confirmed": False, **brand_panel_context()},
                status=400,
            )

        user = confirmation.confirm()
        released = release_after_email_confirmation(user.pk)
        # Gość dostaje sesję od razu z linku — inaczej nie miałby jak wejść na
        # swoje ogłoszenie, bo konta gościa nie da się otworzyć hasłem.
        if user.is_guest and not request.user.is_authenticated:
            login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        return render(
            request,
            self.template_name,
            {
                "confirmed": True,
                "confirmed_user": user,
                "released_listings": released,
                "needs_password": user.is_guest,
                **brand_panel_context(),
            },
        )


class ResendConfirmationView(ClientRequiredMixin, View):
    """Ponowna wysyłka linku potwierdzającego dla zalogowanego konta."""

    def post(self, request: HttpRequest) -> HttpResponse:
        user = request.user
        if user.email_confirmed:
            messages.info(request, "Ten adres e-mail jest już potwierdzony.")
        elif send_email_confirmation(request, user):
            messages.success(request, f"Link potwierdzający poszedł na {user.email}.")
        else:
            messages.error(
                request,
                "Link był już wysłany chwilę temu. Zajrzyj do skrzynki, "
                "a jeśli wiadomości nie ma — spróbuj ponownie za dwie minuty.",
            )
        return redirect("accounts:dashboard")


class GuestPasswordView(ClientRequiredMixin, View):
    """Ustawienie hasła przez gościa — zamienia konto gościa na pełne konto.

    🔴 Wymaga **potwierdzonego adresu e-mail**. Sesję dostaje się w kreatorze
    ogłoszenia, podając dowolny adres — bez tego warunku każdy mógł podać cudzy
    adres, od razu ustawić na nim hasło i zająć go na stałe. Ofiara nie mogła
    już ani się zarejestrować, ani dodać ogłoszenia, bo adres był „zajęty".

    Po dołożeniu warunku hasło ustawia wyłącznie ten, kto dowiódł dostępu do
    skrzynki, klikając w odnośnik z wiadomości.
    """

    template_name = "accounts/guest_password.html"

    def dispatch(self, request: HttpRequest, *args: object, **kwargs: object) -> HttpResponse:
        user = request.user
        if user.is_authenticated:
            if not user.is_guest:
                raise Http404("Ta ścieżka dotyczy wyłącznie kont gościa.")
            if not user.email_confirmed:
                messages.error(
                    request,
                    "Najpierw potwierdź adres e-mail odnośnikiem, który na niego wysłaliśmy. "
                    "Dopiero potem można ustawić hasło.",
                )
                return redirect("accounts:dashboard")
        return super().dispatch(request, *args, **kwargs)

    def get(self, request: HttpRequest) -> HttpResponse:
        return render(request, self.template_name, {"form": GuestPasswordForm()})

    def post(self, request: HttpRequest) -> HttpResponse:
        form = GuestPasswordForm(request.POST)
        if not form.is_valid():
            return render(request, self.template_name, {"form": form}, status=400)
        form.apply_to(request.user)
        # Zmiana hasła unieważnia sesję, więc odnawiamy ją, żeby konto nie zostało
        # wyrzucone tuż po tym, jak samo ustawiło hasło.
        update_session_auth_hash(request, request.user)
        messages.success(
            request, "Hasło ustawione. Od teraz logujesz się normalnie swoim loginem."
        )
        return redirect("accounts:dashboard")


class ClientDashboardView(ClientRequiredMixin, TemplateView):
    """Pulpit klienta: skrót ogłoszeń i płatności."""

    template_name = "accounts/dashboard.html"

    def get_context_data(self, **kwargs: object) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        user = self.request.user
        listings = Listing.objects.filter(owner=user).prefetch_related("photos")
        context["profile"] = ClientProfile.for_user(user)
        context["listing_count"] = listings.count()
        context["active_listing_count"] = listings.visible().count()
        context["recent_listings"] = list(listings[:5])
        context["recent_payments"] = list(
            Payment.objects.filter(user=user).select_related("package")[:5]
        )
        return context


class ClientListingsView(ClientRequiredMixin, ListView):
    """Ogłoszenia zalogowanego klienta."""

    template_name = "accounts/listings.html"
    context_object_name = "listings"
    paginate_by = 20

    def get_queryset(self) -> QuerySet[Listing]:
        return (
            Listing.objects.filter(owner=self.request.user)
            .select_related("package")
            .prefetch_related("photos", "categories")
        )


class ClientListingDetailView(ClientRequiredMixin, OwnerRequiredMixin, DetailView):
    """Szczegóły własnego ogłoszenia — także niepublikowanego."""

    template_name = "accounts/listing_detail.html"
    context_object_name = "listing"
    owner_field = "owner"

    def get_queryset(self) -> QuerySet[Listing]:
        return Listing.objects.select_related("package").prefetch_related(
            "photos", "categories", "payments"
        )


class ClientProfileView(ClientRequiredMixin, View):
    """Edycja danych kontaktowych klienta."""

    template_name = "accounts/profile.html"

    def get(self, request: HttpRequest) -> HttpResponse:
        profile = ClientProfile.for_user(request.user)
        return render(
            request, self.template_name, {"form": ClientProfileForm(instance=profile)}
        )

    def post(self, request: HttpRequest) -> HttpResponse:
        profile = ClientProfile.for_user(request.user)
        form = ClientProfileForm(request.POST, instance=profile)
        if not form.is_valid():
            return render(request, self.template_name, {"form": form}, status=400)
        form.save()
        messages.success(request, "Dane zostały zapisane.")
        return redirect("accounts:profile")
