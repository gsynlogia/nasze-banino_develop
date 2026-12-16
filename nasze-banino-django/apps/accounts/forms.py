"""Formularze świata klienta: rejestracja, logowanie i dane profilu."""

from __future__ import annotations

from django import forms
from django.contrib.auth import authenticate
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.password_validation import validate_password
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import models

from apps.core.forms import StyledFormMixin
from apps.core.turnstile import TurnstileFormMixin

from .models import AccountType, ClientProfile, User

#: Limit nieudanych prób logowania na parę (adres IP, nazwa użytkownika).
LOGIN_ATTEMPT_LIMIT = 10
LOGIN_ATTEMPT_WINDOW_SECONDS = 15 * 60


#: Komunikat po przekroczeniu limitu. Jeden dla wszystkich miejsc, w których
#: uwierzytelniamy — inaczej po komunikacie dałoby się rozpoznać, którą drogą
#: napastnik trafił na blokadę.
ZBYT_WIELE_PROB = "Zbyt wiele nieudanych prób logowania. Spróbuj ponownie za kwadrans."


def login_attempt_key(ip_address: str, username: str) -> str:
    """Klucz licznika prób. Osobny dla każdej pary adres–login."""
    return f"accounts:login-attempts:{ip_address}:{username.lower()}"


def sprawdz_limit_prob(ip_address: str, username: str) -> None:
    """Podnosi błąd, gdy z tego adresu za wiele razy nie trafiono w hasło.

    Wydzielone z formularza logowania, bo hasło sprawdza się w portalu w **dwóch**
    miejscach: pod `/konto/zaloguj/` i w kroku konta kreatora ogłoszenia. Dopóki
    licznik siedział tylko w jednym z nich, drugie było wygodniejszą furtką do
    zgadywania hasła — z tym samym skutkiem i bez żadnego hamulca.
    """
    attempts = cache.get(login_attempt_key(ip_address, username), 0)
    if isinstance(attempts, int) and attempts >= LOGIN_ATTEMPT_LIMIT:
        raise ValidationError(ZBYT_WIELE_PROB, code="too_many_attempts")


def odnotuj_nieudana_probe(ip_address: str, username: str) -> None:
    """Zwiększa licznik nieudanych prób dla pary adres–login."""
    key = login_attempt_key(ip_address, username)
    attempts = cache.get(key, 0)
    cache.set(
        key,
        (attempts if isinstance(attempts, int) else 0) + 1,
        LOGIN_ATTEMPT_WINDOW_SECONDS,
    )


def wyczysc_licznik_prob(ip_address: str, username: str) -> None:
    """Zeruje licznik po udanym uwierzytelnieniu."""
    cache.delete(login_attempt_key(ip_address, username))


class ClientLoginForm(StyledFormMixin, AuthenticationForm):
    """Logowanie do panelu klienta.

    Konta administracyjne są tu odrzucane na etapie walidacji, a komunikat nie
    zdradza, czy konto istnieje — żeby formularz nie służył do wykrywania kont.
    """

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        self.style_fields()

    error_messages = {
        **AuthenticationForm.error_messages,
        "invalid_login": "Niepoprawna nazwa użytkownika lub hasło.",
        "inactive": "To konto jest nieaktywne.",
    }

    def clean(self) -> dict[str, object]:
        """Blokuje logowanie po zbyt wielu nieudanych próbach.

        Bez tego publiczny formularz klienta pozwalał bez ograniczeń zgadywać
        hasło dowolnego konta, w tym administracyjnego.
        """
        ip_address = "brak"
        if self.request is not None:
            ip_address = self.request.META.get("REMOTE_ADDR", "brak")
        username = str(self.data.get("username", ""))
        sprawdz_limit_prob(ip_address, username)
        try:
            cleaned = super().clean()
        except ValidationError:
            odnotuj_nieudana_probe(ip_address, username)
            raise
        wyczysc_licznik_prob(ip_address, username)
        return cleaned

    def confirm_login_allowed(self, user: User) -> None:
        """Odrzuca konta nieklienckie tym samym komunikatem co złe hasło.

        Wcześniej poprawne hasło administratora dawało inny komunikat niż złe —
        formularz klienta działał więc jak wyrocznia potwierdzająca trafienie
        w hasło konta administracyjnego. Teraz oba przypadki wyglądają identycznie.
        """
        super().confirm_login_allowed(user)
        if not user.is_client:
            raise ValidationError(
                self.error_messages["invalid_login"],
                code="invalid_login",
                params={"username": self.username_field.verbose_name},
            )


class ClientRegistrationForm(TurnstileFormMixin, StyledFormMixin, forms.ModelForm):
    """Rejestracja konta klienta. Nie da się tą drogą uzyskać uprawnień panelu."""

    def __init__(self, *args: object, remote_ip: str = "", **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        # W modelu nazwa wyświetlana jest opcjonalna (konta zakładane z panelu jej
        # nie potrzebują), ale przy rejestracji pytamy o nią wprost i wymagamy.
        self.fields["display_name"].required = True
        self.style_fields()
        self.attach_turnstile(remote_ip)

    password1 = forms.CharField(label="Hasło", widget=forms.PasswordInput, strip=False)
    password2 = forms.CharField(
        label="Powtórz hasło", widget=forms.PasswordInput, strip=False
    )
    accepts_terms = forms.BooleanField(label="Akceptuję regulamin portalu")

    class Meta:
        model = User
        # Rejestracja pyta o trzy rzeczy, tak jak szablon: nazwę widoczną dla
        # innych, adres e-mail i login. Imię, nazwisko i telefon klient uzupełnia
        # w profilu — pytanie o nie przy zakładaniu konta tylko wydłuża drogę.
        fields = ("display_name", "email", "username")
        labels = {
            "username": "Nazwa użytkownika",
            "email": "Adres e-mail",
            "display_name": "Imię i nazwisko",
        }

    #: Komunikat celowo nie zdradza, czy dane są już zajęte — inaczej formularz
    #: rejestracji służyłby do sprawdzania, kto ma konto w portalu.
    NIEDOSTEPNE = (
        "Tych danych nie można użyć do rejestracji. "
        "Jeśli masz już konto, skorzystaj z logowania."
    )

    def clean_email(self) -> str:
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError(self.NIEDOSTEPNE)
        return email

    def clean_username(self) -> str:
        username = self.cleaned_data["username"].strip()
        if User.objects.filter(username__iexact=username).exists():
            raise ValidationError(self.NIEDOSTEPNE)
        return username

    def clean_password2(self) -> str:
        password1 = self.cleaned_data.get("password1", "")
        password2 = self.cleaned_data.get("password2", "")
        if password1 != password2:
            raise ValidationError("Hasła nie są identyczne.")
        validate_password(password2)
        return password2

    def save(self, commit: bool = True) -> User:
        user: User = super().save(commit=False)
        # Rodzaj konta ustawiany w kodzie, nigdy z danych przesłanych z przeglądarki.
        user.account_type = AccountType.CLIENT
        user.is_staff = False
        user.is_superuser = False
        # Adres podany w przeglądarce nie jest jeszcze niczym potwierdzony. Dopóki
        # nikt nie kliknie w link z maila, konto nie może niczego opublikować.
        user.email_confirmed = False
        user.set_password(self.cleaned_data["password2"])
        if commit:
            user.save()
            ClientProfile.objects.create(user=user)
        return user


class AccountMode(models.TextChoices):
    """Trzy drogi zdobycia konta w trakcie dodawania ogłoszenia."""

    LOGIN = "login", "Mam już konto"
    REGISTER = "rejestracja", "Zakładam konto"
    GUEST = "gosc", "Bez konta, tylko adres e-mail"


class ListingAccountForm(TurnstileFormMixin, StyledFormMixin, forms.Form):
    """Krok „Twoje konto" w kreatorze ogłoszenia.

    Kolejność jest odwrotna niż w typowym portalu: najpierw ogłoszenie, konto na
    końcu. Dlatego ten formularz musi obsłużyć trzy drogi w jednym wysłaniu i sam
    zwrócić gotowe konto — widok nie powtarza tej logiki dla każdej z nich osobno.

    Adresu e-mail wymagamy zawsze, także od gościa: bez niego nie ma jak potwierdzić
    ogłoszenia ani odezwać się do osoby, która je dodała.
    """

    mode = forms.ChoiceField(
        label="Sposób dodania",
        choices=AccountMode.choices,
        initial=AccountMode.REGISTER,
        widget=forms.RadioSelect,
    )
    login_username = forms.CharField(label="Nazwa użytkownika", required=False)
    login_password = forms.CharField(
        label="Hasło", required=False, widget=forms.PasswordInput, strip=False
    )
    guest_email = forms.EmailField(label="Adres e-mail", required=False)
    display_name = forms.CharField(label="Imię i nazwisko", max_length=80, required=False)
    username = forms.CharField(label="Nazwa użytkownika", max_length=150, required=False)
    email = forms.EmailField(label="Adres e-mail", required=False)
    password1 = forms.CharField(
        label="Hasło", required=False, widget=forms.PasswordInput, strip=False
    )
    password2 = forms.CharField(
        label="Powtórz hasło", required=False, widget=forms.PasswordInput, strip=False
    )
    accepts_terms = forms.BooleanField(label="Akceptuję regulamin portalu", required=False)

    #: Pola wymagane dla każdej z dróg. Trzymane w jednym miejscu, żeby formularz
    #: i szablon nie rozjechały się w tym, o co właściwie pytamy.
    REQUIRED_BY_MODE: dict[str, tuple[str, ...]] = {
        AccountMode.LOGIN: ("login_username", "login_password"),
        AccountMode.REGISTER: (
            "display_name",
            "email",
            "username",
            "password1",
            "password2",
            "accepts_terms",
        ),
        AccountMode.GUEST: ("guest_email", "accepts_terms"),
    }

    NIEDOSTEPNE = ClientRegistrationForm.NIEDOSTEPNE

    #: Jeden komunikat dla **każdego** zajętego adresu — konta pełnego i konta
    #: gościa. Rozróżnienie zdradzałoby, w jakim stanie jest cudze konto.
    ADRES_MA_KONTO = (
        "Na ten adres już zakładano konto albo dodawano ogłoszenie. "
        "Zaloguj się, wybierając „Mam już konto”, albo poproś o odnośnik "
        "na tę skrzynkę na stronie logowania."
    )

    def __init__(
        self,
        *args: object,
        remote_ip: str = "",
        registration_enabled: bool = True,
        **kwargs: object,
    ) -> None:
        self.request_ip = remote_ip
        super().__init__(*args, **kwargs)
        # Wyłączona rejestracja musi zamknąć **obie** drogi zakładające konto, także
        # tę „bez konta" — inaczej publiczny kreator ogłoszeń byłby furtką, przez którą
        # konta powstają wbrew przełącznikowi z panelu.
        self.registration_enabled = registration_enabled
        if not registration_enabled:
            self.fields["mode"].choices = [
                (AccountMode.LOGIN.value, AccountMode.LOGIN.label)
            ]
        self.style_fields()
        self.attach_turnstile(remote_ip)
        #: Konto ustalone podczas walidacji — widok bierze je stąd, zamiast
        #: powtarzać rozstrzyganie trybu po swojej stronie.
        self.resolved_user: User | None = None

    @property
    def allowed_modes(self) -> list[tuple[str, str]]:
        """Drogi, które wolno w tej chwili pokazać — do narysowania zakładek.

        Bierzemy je z pola formularza, a nie z osobnej listy w widoku, żeby szablon
        nie mógł pokazać zakładki, której walidacja i tak by nie przyjęła.
        """
        return [(str(value), str(label)) for value, label in self.fields["mode"].choices]

    @property
    def selected_mode(self) -> str:
        """Wybrana droga — także wtedy, gdy walidacja odrzuciła formularz.

        Szablon musi wiedzieć, którą zakładkę otworzyć po powrocie z błędem.
        """
        dozwolone = {value for value, _ in self.allowed_modes}
        candidate = str(self.data.get("mode") or "")
        if candidate in dozwolone:
            return candidate
        # Przy wyłączonej rejestracji domyślną — i jedyną — drogą jest logowanie.
        if str(AccountMode.REGISTER) in dozwolone:
            return str(AccountMode.REGISTER)
        return str(AccountMode.LOGIN)

    def clean(self) -> dict[str, object]:
        cleaned = super().clean()
        mode = cleaned.get("mode")
        if mode not in AccountMode.values:
            # Bez znanego trybu nie ma czego sprawdzać — inne komunikaty tylko
            # zaciemniłyby prawdziwy powód odrzucenia.
            return cleaned

        for field_name in self.REQUIRED_BY_MODE[str(mode)]:
            if not cleaned.get(field_name):
                self.add_error(field_name, "To pole jest wymagane.")

        if self.errors:
            return cleaned

        if mode == AccountMode.LOGIN:
            self._check_login(cleaned)
        elif mode == AccountMode.REGISTER:
            self._check_registration(cleaned)
        else:
            self._check_guest(cleaned)
        return cleaned

    def resolve_user(self) -> User:
        """Zwraca konto dla ogłoszenia, zakładając je dopiero teraz.

        Zakładanie konta jest **poza** walidacją świadomie: gdyby konto powstawało
        w `clean()`, odrzucenie formularza ogłoszenia (np. za duży plik) zostawiałoby
        w bazie konto bez ogłoszenia, na zajętym adresie e-mail.

        Wolno wywołać wyłącznie po `is_valid()` — inaczej nie ma sprawdzonych danych.
        """
        # `cleaned_data` na formularzu niezwiązanym nie istnieje w ogóle, więc samo
        # odwołanie do niego dawało `AttributeError` zamiast czytelnego błędu.
        cleaned = getattr(self, "cleaned_data", None)
        if self.errors or not cleaned:
            raise ValueError("Konto można ustalić dopiero po udanej walidacji.")
        if self.resolved_user is not None:
            return self.resolved_user
        mode = str(self.cleaned_data["mode"])
        if mode == AccountMode.REGISTER:
            self.resolved_user = self._create_client()
        else:
            self.resolved_user = self._create_guest()
        return self.resolved_user

    def _check_login(self, cleaned: dict[str, object]) -> None:
        """Uwierzytelnia istniejące konto klienta w trakcie dodawania ogłoszenia.

        Uwierzytelnienie nie zmienia niczego w bazie, więc może zostać w walidacji —
        a widok musi wiedzieć od razu, czy hasło jest dobre.

        Licznik nieudanych prób jest ten sam co pod `/konto/zaloguj/`. Bez niego ten
        krok był wygodniejszą furtką do zgadywania hasła niż formularz logowania,
        bo tam po dziesięciu próbach zapada blokada, a tutaj nie zapadała nigdy.
        """
        username = str(cleaned["login_username"])
        sprawdz_limit_prob(self.request_ip, username)
        user = authenticate(
            username=username,
            password=str(cleaned["login_password"]),
        )
        # Konto administracyjne dostaje ten sam komunikat co złe hasło — kreator
        # ogłoszeń nie może służyć do sprawdzania, czy trafiono w hasło redakcji.
        if user is None or not isinstance(user, User) or not user.is_client:
            odnotuj_nieudana_probe(self.request_ip, username)
            raise ValidationError(
                {"login_password": "Niepoprawna nazwa użytkownika lub hasło."}
            )
        if not user.is_active:
            odnotuj_nieudana_probe(self.request_ip, username)
            raise ValidationError({"login_password": "To konto jest nieaktywne."})
        wyczysc_licznik_prob(self.request_ip, username)
        self.resolved_user = user

    def _check_registration(self, cleaned: dict[str, object]) -> None:
        """Sprawdza dane nowego konta, nie zakładając go jeszcze."""
        email = str(cleaned["email"]).strip().lower()
        username = str(cleaned["username"]).strip()
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError({"email": self.NIEDOSTEPNE})
        if User.objects.filter(username__iexact=username).exists():
            raise ValidationError({"username": self.NIEDOSTEPNE})
        if cleaned["password1"] != cleaned["password2"]:
            raise ValidationError({"password2": "Hasła nie są identyczne."})
        try:
            validate_password(str(cleaned["password2"]))
        except ValidationError as error:
            raise ValidationError({"password2": error.messages}) from error

    def _check_guest(self, cleaned: dict[str, object]) -> None:
        """Sprawdza adres gościa — odrzuca **każdy** adres, który ma już konto.

        🔴 To jest granica bezpieczeństwa całej drogi „bez konta". Adres podany
        w publicznym formularzu **nie jest niczym potwierdzony**: nikt nie dowiódł,
        że ma dostęp do tej skrzynki. Wcześniejsza wersja odrzucała tylko adresy
        kont pełnych, a adres istniejącego konta **gościa** przyjmowała i oddawała
        jego sesję. Skutek: kto znał czyjś adres e-mail, wchodził na jego konto,
        widział jego dane i ogłoszenia, a nawet ustawiał sobie hasło — cicho,
        bo właściciel nie dostawał żadnego powiadomienia.

        Dlatego zajęty adres jest odrzucany bez wyjątku, a wracający gość wraca
        na portal tak, jak powinien: odnośnikiem wysłanym na tę skrzynkę.
        """
        email = str(cleaned["guest_email"]).strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError({"guest_email": self.ADRES_MA_KONTO})

    def _create_client(self) -> User:
        """Zakłada pełne konto klienta z danych podanych w kreatorze."""
        user = User.objects.create_client(
            username=str(self.cleaned_data["username"]).strip(),
            email=str(self.cleaned_data["email"]).strip().lower(),
            password=str(self.cleaned_data["password2"]),
            display_name=str(self.cleaned_data["display_name"]).strip(),
            email_confirmed=False,
        )
        ClientProfile.objects.create(user=user)
        return user

    def _create_guest(self) -> User:
        """Zakłada **nowe** konto gościa dla podanego adresu.

        Nigdy nie zwraca konta istniejącego — patrz `_check_guest`. Gdyby adres
        został zajęty między walidacją a tą chwilą (dwa równoległe zgłoszenia),
        zamieniamy wyjątek bazy na zwykły błąd formularza, żeby zamiast strony
        błędu serwera człowiek zobaczył, co się stało.
        """
        email = str(self.cleaned_data["guest_email"]).strip().lower()
        try:
            user = User.objects.create_guest(email=email)
        except ValidationError as error:
            raise ValidationError({"guest_email": self.ADRES_MA_KONTO}) from error
        ClientProfile.objects.create(user=user)
        return user


class GuestPasswordForm(StyledFormMixin, forms.Form):
    """Ustawienie pierwszego hasła przez konto gościa.

    Nie pytamy o dotychczasowe hasło, bo konto gościa go nie ma — potwierdzeniem
    tożsamości był link z maila i sesja, którą ten link nadał.
    """

    password1 = forms.CharField(label="Hasło", widget=forms.PasswordInput, strip=False)
    password2 = forms.CharField(
        label="Powtórz hasło", widget=forms.PasswordInput, strip=False
    )

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        self.style_fields()

    def clean_password2(self) -> str:
        password1 = self.cleaned_data.get("password1", "")
        password2 = self.cleaned_data.get("password2", "")
        if password1 != password2:
            raise ValidationError("Hasła nie są identyczne.")
        validate_password(password2)
        return password2

    def apply_to(self, user: User) -> User:
        """Nadaje hasło i awansuje konto gościa na pełne konto klienta."""
        user.set_password(self.cleaned_data["password2"])
        user.is_guest = False
        user.save(update_fields=["password", "is_guest"])
        return user


class ClientProfileForm(StyledFormMixin, forms.ModelForm):
    """Dane kontaktowe klienta."""

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        self.style_fields()

    class Meta:
        model = ClientProfile
        fields = ("city", "contact_phone", "accepts_marketing")
        labels = {
            "city": "Miejscowość",
            "contact_phone": "Telefon kontaktowy",
            "accepts_marketing": "Chcę otrzymywać informacje o portalu",
        }
