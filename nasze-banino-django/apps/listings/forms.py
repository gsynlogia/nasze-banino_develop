"""Formularz dodawania ogłoszenia z limitami wynikającymi z pakietu.

Limity są sprawdzane **po stronie serwera** na podstawie wybranego pakietu.
W szablonie React limity były wyłącznie podpowiedzią w przeglądarce, więc dało się
je obejść. Tutaj obejście kończy się błędem walidacji.
"""

from __future__ import annotations

from django import forms
from django.core.exceptions import ValidationError

from apps.core.features import Feature
from apps.core.forms import StyledFormMixin
from apps.core.services import is_enabled, site_settings

from .models import Listing, ListingCategory, ListingPackage

MAX_UPLOAD_BYTES = 5 * 1024 * 1024


class MultipleImageInput(forms.ClearableFileInput):
    """Pole wgrywania wielu zdjęć.

    Django świadomie blokuje `multiple` na zwykłym `ClearableFileInput`, bo domyślne
    czyszczenie pojedynczego pliku nie ma sensu przy wielu plikach. Zgodnie z zaleceniem
    dokumentacji dokładamy własny widget i pole, które zwraca listę plików.
    """

    allow_multiple_selected = True


class MultipleImageField(forms.ImageField):
    """Pole zwracające listę zweryfikowanych obrazów."""

    widget = MultipleImageInput

    def clean(self, data: object, initial: object = None) -> list[object]:
        single_clean = super().clean
        if isinstance(data, (list, tuple)):
            return [single_clean(item, initial) for item in data]
        if data in self.empty_values:
            return []
        return [single_clean(data, initial)]


class ListingForm(StyledFormMixin, forms.ModelForm):
    """Ogłoszenie klienta. Właściciel i status ustawiane w widoku, nie z formularza."""

    package = forms.ModelChoiceField(
        queryset=ListingPackage.objects.none(),
        label="Pakiet",
        empty_label=None,
    )
    categories = forms.ModelMultipleChoiceField(
        queryset=ListingCategory.objects.filter(is_active=True),
        label="Kategorie",
        widget=forms.CheckboxSelectMultiple,
    )
    photos = MultipleImageField(
        label="Zdjęcia",
        required=False,
        widget=MultipleImageInput(attrs={"multiple": True}),
    )
    negotiable = forms.BooleanField(
        label="Cena do negocjacji",
        required=False,
    )

    class Meta:
        model = Listing
        fields = (
            "title",
            "description",
            "price_label",
            "location",
            "contact_phone",
            "seller_label",
        )
        labels = {
            "title": "Tytuł ogłoszenia",
            "description": "Opis",
            "price_label": "Cena",
            "location": "Lokalizacja",
            "contact_phone": "Telefon kontaktowy",
            "seller_label": "Podpis sprzedającego",
        }

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        self.fields["package"].queryset = self.available_packages()
        # Miejscowości pochodzą z konfiguracji portalu, a nie z zaszytej listy —
        # gmina może się rozrosnąć bez zmiany kodu.
        towns = site_settings().listing_location_choices
        if towns:
            self.fields["location"].widget = forms.Select(
                choices=[(town, town) for town in towns]
            )
        if not is_enabled(Feature.PREMIUM_PACKAGES):
            free_package = ListingPackage.default_free()
            self.fields["package"].initial = free_package.pk
            self.fields["package"].widget = forms.HiddenInput()
            # Bez pakietów płatnych kategorie zastrzeżone dla nich nie mają jak
            # zostać wybrane. Znikają z listy, żeby portal nie pokazywał wyboru,
            # którego i tak nie przyjmie.
            self.fields["categories"].queryset = ListingCategory.objects.filter(
                is_active=True, is_available_in_free_package=True
            )
        if not is_enabled(Feature.LISTING_PHOTOS):
            del self.fields["photos"]
        self.style_fields()

    @staticmethod
    def available_packages() -> object:
        """Pakiety do wyboru — przy wyłączonym module płatnym tylko bezpłatny."""
        if is_enabled(Feature.PREMIUM_PACKAGES):
            return ListingPackage.objects.filter(is_active=True)
        return ListingPackage.objects.filter(is_active=True, is_default_free=True)

    @property
    def selected_package(self) -> ListingPackage | None:
        """Pakiet wybrany w formularzu, jeśli przeszedł walidację pola."""
        package = self.cleaned_data.get("package")
        if isinstance(package, ListingPackage):
            return package
        return None

    def clean_categories(self) -> object:
        categories = self.cleaned_data["categories"]
        package = self.selected_package
        if package is None:
            return categories
        if len(categories) > package.max_categories:
            raise ValidationError(
                f"Pakiet {package.name} pozwala wybrać maksymalnie "
                f"{package.max_categories} kategorii."
            )
        if not package.is_premium:
            blocked = [
                category.name
                for category in categories
                if not category.is_available_in_free_package
            ]
            if blocked:
                raise ValidationError(
                    "Te kategorie są dostępne wyłącznie w pakietach płatnych: "
                    + ", ".join(blocked)
                )
        return categories

    def clean_description(self) -> str:
        return self.cleaned_data["description"].strip()

    def clean_price_label(self) -> str:
        """Dokleja adnotację o negocjacji, tak jak przełącznik w szablonie.

        Sam znacznik „do negocjacji” nie jest osobnym polem ogłoszenia, bo cena
        jest w portalu napisem — inaczej wpis „Do uzgodnienia” byłby niemożliwy.
        """
        price = self.cleaned_data["price_label"].strip()
        if not self.data.get("negotiable"):
            # Puste pole ceny jest dopuszczalne — szablon pozwala nie podać kwoty.
            return price or "Do uzgodnienia"
        if not price:
            return "Do negocjacji"
        if "negocjac" in price.lower():
            return price
        return f"{price} do negocjacji"

    def clean(self) -> dict[str, object]:
        """Sprawdza limity zależne od pakietu.

        Limity trafiają tutaj, a nie do `clean_<pole>`, bo Django czyści pola modelu
        przed polami deklarowanymi w klasie. W `clean_description` wybrany pakiet nie
        jest jeszcze znany, więc limit znaków dałby się obejść.
        """
        cleaned = super().clean()
        package = self.selected_package
        if package is None:
            return cleaned

        description = str(cleaned.get("description", ""))
        if len(description) > package.max_description_chars:
            self.add_error(
                "description",
                f"Pakiet {package.name} pozwala na maksymalnie "
                f"{package.max_description_chars} znaków opisu "
                f"(wpisano {len(description)}).",
            )

        if "photos" in self.fields:
            uploads = self.files.getlist("photos")
            if len(uploads) > package.max_photos:
                self.add_error(
                    "photos",
                    f"Pakiet {package.name} pozwala dodać maksymalnie "
                    f"{package.max_photos} zdjęć.",
                )
            for upload in uploads:
                if upload.size > MAX_UPLOAD_BYTES:
                    self.add_error("photos", f"Plik {upload.name} przekracza 5 MB.")
        return cleaned
