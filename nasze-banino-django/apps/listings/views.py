"""Widoki ogłoszeń: lista publiczna, szczegóły i dodawanie przez klienta."""

from __future__ import annotations

from typing import Any

from django.contrib.auth import login
from django.db import transaction
from django.db.models import QuerySet
from django.utils import timezone
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.views.generic import DetailView, ListView, View

from django.urls import reverse

from apps.accounts.forms import ListingAccountForm
from apps.accounts.models import User
from apps.accounts.services import send_email_confirmation
from apps.banners.mixins import BannerSlotsMixin
from apps.core.api_contracts import (
    ListingCategoryPayload,
    ListingPackagePayload,
    ListingWizardInitialPayload,
)
from apps.core.features import Feature
from apps.core.moderacja import oznacz_nowa_tresc
from apps.core.mixins import ClientRequiredMixin, FeatureRequiredMixin, OwnerRequiredMixin, SeoMixin
from apps.core.services import site_settings

from .forms import ListingForm
from .models import Listing, ListingCategory, ListingPackage, ListingPhoto, ListingStatus
from apps.core.seo import zbuduj

from .services import finalize_listing, is_payment_required


class ListingListView(SeoMixin, FeatureRequiredMixin, ListView):
    """Lista ogłoszeń — wyróżnione na górze, potem najnowsze."""

    seo_key = "listings-list"

    def seo_data(self) -> dict[str, object]:
        kategoria = ListingCategory.objects.filter(
            slug=self.request.GET.get("kategoria", "")
        ).first()
        return {
            "liczba": Listing.objects.visible().count(),
            "kategoria": kategoria.name if kategoria else "",
        }

    required_feature = Feature.LISTINGS
    template_name = "listings/listing_list.html"
    context_object_name = "listings"
    paginate_by = 24

    def get_queryset(self) -> QuerySet[Listing]:
        queryset = Listing.objects.visible().prefetch_related("photos", "categories")
        category_slug = self.request.GET.get("kategoria", "")
        if category_slug:
            queryset = queryset.filter(categories__slug=category_slug)
        query = self.request.GET.get("q", "").strip()
        if query:
            queryset = queryset.filter(title__icontains=query)
        return queryset.promoted_first().distinct()

    def get_context_data(self, **kwargs: object) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["categories"] = list(ListingCategory.objects.filter(is_active=True))
        context["active_category"] = self.request.GET.get("kategoria", "")
        context["query"] = self.request.GET.get("q", "").strip()
        context["total_active"] = Listing.objects.visible().count()
        # Wyróżnione pokazujemy tylko na pierwszej stronie — inaczej powtarzałyby się
        # na każdej stronie wyników.
        page = context.get("page_obj")
        first_page = page is None or page.number == 1
        context["promoted_listings"] = (
            list(
                Listing.objects.visible()
                .filter(highlight_until__gt=timezone.now())
                .prefetch_related("photos", "categories")[:3]
            )
            if first_page
            else []
        )
        return context


class ListingDetailView(SeoMixin, FeatureRequiredMixin, BannerSlotsMixin, DetailView):
    """Szczegóły ogłoszenia."""

    seo_key = "listings-detail"
    seo_og_type = "product"

    def seo_data(self) -> dict[str, object]:
        listing = self.object
        kategoria = listing.categories.first()
        return {
            "tytul": listing.title,
            "cena": listing.price_label or "Do uzgodnienia",
            "miejscowosc": listing.location,
            "kategoria": kategoria.name if kategoria else "",
            "opis": listing.description,
            "data": listing.published_at.strftime("%d.%m.%Y") if listing.published_at else "",
        }

    def seo_image_url(self) -> str:
        zdjecie = self.object.photos.first()
        if zdjecie is None or not zdjecie.display_image:
            return ""
        return self.request.build_absolute_uri(zdjecie.display_image)

    def seo_structured_data(self) -> str:
        from apps.core.dane_strukturalne import ogloszenie_jsonld

        return ogloszenie_jsonld(self.request, self.object)

    required_feature = Feature.LISTINGS
    rectangle_variant = 0
    template_name = "listings/listing_detail.html"
    context_object_name = "listing"

    def get_queryset(self) -> QuerySet[Listing]:
        return Listing.objects.visible().prefetch_related("photos", "categories")

    def get_context_data(self, **kwargs: object) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        listing: Listing = self.object
        Listing.objects.filter(pk=listing.pk).update(view_count=listing.view_count + 1)
        context["similar_listings"] = list(
            Listing.objects.visible()
            .filter(categories__in=listing.categories.all())
            .exclude(pk=listing.pk)
            .prefetch_related("photos")
            .distinct()[:4]
        )
        first_category = listing.categories.first()
        context["crumbs"] = [
            {"label": "Strona główna", "url": reverse("core:home")},
            {"label": "Ogłoszenia", "url": reverse("listings:list")},
            {"label": first_category.name if first_category else listing.title, "url": None},
        ]
        return context


class ListingCreateView(FeatureRequiredMixin, View):
    """Dodawanie ogłoszenia — **bez wymogu wcześniejszego logowania**.

    Kolejność jest celowo odwrotna niż w typowym portalu: najpierw treść ogłoszenia,
    konto na końcu. Osoba, która chce coś sprzedać, nie odbija się od formularza
    rejestracji, zanim zobaczy, co portal jej daje.

    Zalogowany klient nie widzi kroku konta w ogóle — nie ma go o co pytać.
    """

    required_feature = Feature.LISTINGS
    template_name = "listings/listing_form.html"

    def needs_account_step(self) -> bool:
        """Czy trzeba pytać o konto.

        Konto administracyjne nie dodaje ogłoszeń przez publiczny kreator, więc dla
        niego krok konta też się pojawia — i tak nie przejdzie dalej z tą sesją.
        """
        user = self.request.user
        return not (user.is_authenticated and user.is_client)

    def _account_form(self, data: object = None) -> ListingAccountForm | None:
        """Formularz kroku konta albo `None`, gdy klient jest już zalogowany."""
        if not self.needs_account_step():
            return None
        remote_ip = self.request.META.get("REMOTE_ADDR", "")
        # Wyłączona rejestracja zamyka drogi zakładające konto także tutaj — flaga
        # z panelu musi obowiązywać w każdym miejscu, gdzie konta powstają.
        registration_enabled = self.request.features[Feature.REGISTRATION]
        if data is None:
            return ListingAccountForm(
                remote_ip=remote_ip, registration_enabled=registration_enabled
            )
        return ListingAccountForm(
            data, remote_ip=remote_ip, registration_enabled=registration_enabled
        )

    def get(self, request: HttpRequest) -> HttpResponse:
        return render(
            request, self.template_name, self._context(ListingForm(), self._account_form())
        )

    @staticmethod
    def _selected_ids(form: ListingForm, field: str) -> list[int]:
        """Identyfikatory zaznaczone przez klienta — do odtworzenia stanu po błędzie."""
        raw_values = form.data.getlist(field) if hasattr(form.data, "getlist") else []
        values: list[int] = []
        for raw in raw_values:
            try:
                values.append(int(raw))
            except (TypeError, ValueError):
                continue
        return values

    @staticmethod
    def _first_location() -> str:
        """Domyślna miejscowość — pierwsza z listy ustawionej w panelu."""
        towns = site_settings().listing_location_choices
        return towns[0] if towns else "Banino"

    def _context(
        self, form: ListingForm, account_form: ListingAccountForm | None
    ) -> dict[str, object]:
        """Wspólny kontekst dla wyświetlenia i dla powrotu z błędami walidacji."""
        packages = list(ListingForm.available_packages())
        categories = list(form.fields["categories"].queryset)
        default_package = packages[0].pk if packages else 0
        chosen_package = self._selected_ids(form, "package")
        initial = ListingWizardInitialPayload(
            packageId=chosen_package[0] if chosen_package else default_package,
            location=str(form.data.get("location") or "") or self._first_location(),
            title=str(form.data.get("title") or ""),
            description=str(form.data.get("description") or ""),
            categoryIds=self._selected_ids(form, "categories"),
        )
        return {
            "wizard_initial_payload": initial.to_dict(),
            "location_choices": site_settings().listing_location_choices,
            "form": form,
            # `None` znaczy „klient już zalogowany" — szablon pomija wtedy cały krok.
            "account_form": account_form,
            # Podpis sprzedającego podpowiadamy z konta, ale kreator jest teraz
            # otwarty także dla gościa — a `AnonymousUser` nie ma `public_name`,
            # więc szablon nie może po niego sięgać samodzielnie.
            "default_seller_label": (
                self.request.user.public_name if not self.needs_account_step() else ""
            ),
            "selected_account_mode": (
                account_form.selected_mode if account_form is not None else ""
            ),
            "packages": packages,
            "categories": categories,
            # Kreator w przeglądarce dostaje dane wyłącznie w kształcie kontraktu,
            # więc nie da się wysłać na front pola, którego front nie zna.
            "packages_payload": [
                ListingPackagePayload(
                    id=package.pk,
                    name=package.name,
                    priceLabel=package.price_label,
                    isPremium=package.is_premium,
                    badgeLabel=package.badge_label,
                    maxCategories=package.max_categories,
                    maxPhotos=package.max_photos,
                    maxDescriptionChars=package.max_description_chars,
                    durationDays=package.duration_days,
                    highlightDays=package.highlight_days,
                    features=package.feature_lines,
                ).to_dict()
                for package in packages
            ],
            "categories_payload": [
                ListingCategoryPayload(
                    id=category.pk,
                    name=category.name,
                    availableInFreePackage=category.is_available_in_free_package,
                ).to_dict()
                for category in categories
            ],
            "crumbs": [
                {"label": "Strona główna", "url": reverse("core:home")},
                {"label": "Ogłoszenia", "url": reverse("listings:list")},
                {"label": "Dodaj ogłoszenie", "url": None},
            ],
            # Kreator jest widokiem `View`, bez `get_context_data`, więc `SeoMixin`
            # nie ma się gdzie zaczepić — dane SEO składamy tu wprost.
            "seo": zbuduj(self.request, "listings-create"),
        }

    @transaction.atomic
    def post(self, request: HttpRequest) -> HttpResponse:
        """Cała droga zapisu w jednej transakcji.

        Konto, ogłoszenie, zdjęcia i zamówienie muszą powstać razem albo wcale.
        Bez tego awaria na którymkolwiek późniejszym kroku (odrzucone zdjęcie,
        błąd zamówienia) zostawiała konto z nadaną sesją i bez ogłoszenia — czyli
        dokładnie tę sierotę, której miało nie być.
        """
        form = ListingForm(request.POST, request.FILES)
        account_form = self._account_form(request.POST)

        # Oba formularze sprawdzamy zawsze, także gdy pierwszy już upadł — inaczej
        # osoba z błędem w treści i błędem w danych konta poprawiałaby je po kolei,
        # w dwóch podejściach.
        listing_ok = form.is_valid()
        account_ok = account_form is None or account_form.is_valid()
        if not (listing_ok and account_ok):
            return render(
                request, self.template_name, self._context(form, account_form), status=400
            )

        owner = self._owner_for(request, account_form)
        listing = form.save(commit=False)
        oznacz_nowa_tresc(listing, "ogloszenie")
        listing.owner = owner
        package: ListingPackage = form.cleaned_data["package"]
        listing.package = package
        listing.status = ListingStatus.DRAFT
        listing.save()
        listing.categories.set(form.cleaned_data["categories"])

        if "photos" in form.fields:
            for index, upload in enumerate(request.FILES.getlist("photos")):
                ListingPhoto.objects.create(listing=listing, order=index, image=upload)

        if not owner.email_confirmed:
            # Świadomie BEZ pomijania limitu. Świeże konto nie ma jeszcze blokady,
            # więc pierwszy mail i tak wychodzi od razu. Pomijanie limitu zamieniało
            # ten publiczny formularz w narzędzie do zasypywania cudzej skrzynki:
            # każde kolejne wysłanie kreatora wypychało następną wiadomość.
            send_email_confirmation(request, owner)

        finalize_listing(listing)

        # O przejściu do płatności decyduje sam pakiet, a nie stan ogłoszenia.
        # Ogłoszenie gościa jest wstrzymane do potwierdzenia adresu — ale nie wolno
        # z tego powodu przerywać zakupu. Potwierdzenie bramkuje publikację,
        # nie sprzedaż; po zapłacie i po kliknięciu w link ruszy samo.
        if is_payment_required(listing):
            from apps.payments.services import create_payment_order

            payment = create_payment_order(listing=listing, package=package)
            return redirect("payments:detail", reference=payment.reference)

        return redirect("listings:created", slug=listing.slug)

    @staticmethod
    def _owner_for(request: HttpRequest, account_form: ListingAccountForm | None) -> User:
        """Zwraca właściciela ogłoszenia i — jeśli trzeba — zakłada mu sesję.

        Sesję nadajemy także gościowi. Bez niej nie zobaczyłby ani potwierdzenia
        dodania, ani własnego ogłoszenia — a to jest cały sens tej drogi.
        """
        if account_form is None:
            return request.user
        user = account_form.resolve_user()
        # Jawne wskazanie backendu: konto gościa ma hasło nieużywalne, więc
        # `login()` nie ma skąd wziąć backendu po samym `authenticate`.
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        return user


class ListingCreatedView(FeatureRequiredMixin, ClientRequiredMixin, OwnerRequiredMixin, DetailView):
    """Potwierdzenie dodania ogłoszenia — odpowiednik ekranu `step === 'submitted'`.

    Ekran ma własny adres, więc odświeżenie strony nie powtarza wysyłki formularza,
    a klient widzi potwierdzenie zamiast wrócić prosto na listę.
    """

    required_feature = Feature.LISTINGS
    template_name = "listings/listing_created.html"
    context_object_name = "listing"

    def get_queryset(self) -> QuerySet[Listing]:
        return Listing.objects.filter(owner=self.request.user)
