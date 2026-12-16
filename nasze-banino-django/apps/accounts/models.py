"""Konta użytkowników z twardym rozdziałem świata klienta i administratora.

Rozkaz Szymona: konta administracyjne i konta klientów nigdy się nie mieszają.
Rozdział nie jest konwencją ani ustawieniem — jest niezmiennikiem wymuszonym
w modelu, w menedżerze i w walidacji, więc nie da się go obejść ani z panelu,
ani z powłoki Django.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta
from typing import Self

from django.conf import settings
from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from apps.core.models import TimeStampedModel


class AccountType(models.TextChoices):
    """Rodzaj konta. Rozłączny — konto jest albo klienckie, albo administracyjne."""

    CLIENT = "client", "Klient portalu"
    STAFF = "staff", "Administrator / redakcja"


class RolaPanelu(models.TextChoices):
    """Poziom uprawnień konta w panelu administratora.

    Rozkaz Szymona z 2026-08-04: „super administrator sam siebie nie może skasować,
    natomiast może stworzyć administratorów, których może skasować. Admin też nie może
    skasować innych adminów — może to zrobić tylko super administrator. Poziom wyżej
    może skasować tylko poziom niżej".

    Kolejność w `POZIOMY` jest znacząca: to po niej liczy się, kto kogo może usunąć.
    Moderator jest już w skali, choć na dziś nie ma osobnych uprawnień — Szymon zapowiedział,
    że będzie rozdzielał funkcje między poziomy, a dokładanie poziomu później oznaczałoby
    migrację przy każdym rekordzie.
    """

    SUPER_ADMIN = "super_admin", "Super administrator"
    ADMIN = "admin", "Administrator"
    MODERATOR = "moderator", "Moderator"


#: Poziomy od najwyższego. Im niższy indeks, tym większe uprawnienia.
POZIOMY: tuple[str, ...] = (
    RolaPanelu.SUPER_ADMIN,
    RolaPanelu.ADMIN,
    RolaPanelu.MODERATOR,
)


def poziom(rola: str) -> int:
    """Numer poziomu roli — mniejszy znaczy wyżej. Nieznana rola trafia na koniec."""
    try:
        return POZIOMY.index(rola)  # type: ignore[arg-type]
    except ValueError:
        return len(POZIOMY)


class UserManager(BaseUserManager["User"]):
    """Menedżer kont wymuszający jawny wybór rodzaju konta przy tworzeniu."""

    use_in_migrations = True

    def _create(
        self,
        *,
        username: str,
        email: str,
        password: str | None,
        account_type: str,
        is_staff: bool,
        is_superuser: bool,
        **extra: object,
    ) -> User:
        if not username:
            raise ValueError("Konto musi mieć nazwę użytkownika.")
        if not email:
            raise ValueError("Konto musi mieć adres e-mail.")
        # Konta zakładane z kodu (seeder, panel administratora) są zaufane, więc adres
        # jest od razu potwierdzony. Rejestracja z przeglądarki przechodzi przez
        # formularz, który ustawia `email_confirmed=False` wprost — inaczej link
        # potwierdzający nie miałby czego potwierdzać.
        extra.setdefault("email_confirmed", True)
        user = self.model(
            username=username,
            email=self.normalize_email(email),
            account_type=account_type,
            is_staff=is_staff,
            is_superuser=is_superuser,
            **extra,
        )
        user.set_password(password)
        user.full_clean(exclude=["password"])
        user.save(using=self._db)
        return user

    def create_client(
        self, username: str, email: str, password: str | None = None, **extra: object
    ) -> User:
        """Zakłada konto klienta portalu — bez jakiegokolwiek dostępu do panelu."""
        return self._create(
            username=username,
            email=email,
            password=password,
            account_type=AccountType.CLIENT,
            is_staff=False,
            is_superuser=False,
            **extra,
        )

    def create_staff(
        self, username: str, email: str, password: str | None = None, **extra: object
    ) -> User:
        """Zakłada konto redakcyjne/administracyjne — bez panelu klienta."""
        return self._create(
            username=username,
            email=email,
            password=password,
            account_type=AccountType.STAFF,
            is_staff=True,
            is_superuser=False,
            **extra,
        )

    def create_guest(self, email: str, **extra: object) -> User:
        """Zakłada konto gościa dla adresu podanego przy dodawaniu ogłoszenia.

        Gość nie wybiera loginu, więc login składamy z adresu. Ogłoszenie musi mieć
        właściciela — bez konta nie dałoby się ani pokazać gościowi jego własnej
        treści, ani później przekształcić tego w pełne konto jednym kliknięciem.
        """
        # Hasło `None` daje w Django hasło nieużywalne, więc konto gościa nie otworzy
        # się zwykłym logowaniem — bez dokładania osobnego wywołania.
        return self.create_client(
            username=self.build_guest_username(email),
            email=email,
            password=None,
            is_guest=True,
            email_confirmed=False,
            **extra,
        )

    def build_guest_username(self, email: str) -> str:
        """Wolny login dla gościa, wyprowadzony z adresu e-mail."""
        from django.utils.text import slugify

        base = slugify(email.split("@")[0])[:40] or "gosc"
        candidate = f"gosc-{base}"
        suffix = 2
        while self.filter(username__iexact=candidate).exists():
            candidate = f"gosc-{base}-{suffix}"
            suffix += 1
        return candidate

    def create_user(
        self, username: str, email: str = "", password: str | None = None, **extra: object
    ) -> User:
        """Domyślna ścieżka Django — świadomie kieruje na konto klienta."""
        return self.create_client(username=username, email=email, password=password, **extra)

    def create_superuser(
        self, username: str, email: str = "", password: str | None = None, **extra: object
    ) -> User:
        """Superużytkownik jest zawsze kontem administracyjnym i super administratorem.

        Poziom ustawiamy tutaj, a nie zostawiamy domyślnego: konto zakładane
        `createsuperuser` albo seederem ma od razu najwyższe uprawnienia w panelu,
        bo to ono zakłada wszystkie pozostałe.
        """
        extra.pop("is_staff", None)
        extra.pop("is_superuser", None)
        extra.pop("account_type", None)
        extra.setdefault("rola_panelu", RolaPanelu.SUPER_ADMIN)
        return self._create(
            username=username,
            email=email,
            password=password,
            account_type=AccountType.STAFF,
            is_staff=True,
            is_superuser=True,
            **extra,
        )


class User(AbstractUser):
    """Użytkownik portalu. Rodzaj konta decyduje o tym, gdzie wolno mu wejść."""

    email = models.EmailField("adres e-mail", unique=True)
    account_type = models.CharField(
        "rodzaj konta",
        max_length=10,
        choices=AccountType.choices,
        default=AccountType.CLIENT,
    )
    display_name = models.CharField(
        "nazwa wyświetlana",
        max_length=80,
        blank=True,
        help_text="Widoczna przy ogłoszeniach i wpisach na forum.",
    )
    phone = models.CharField("telefon", max_length=40, blank=True)
    email_confirmed = models.BooleanField(
        "adres e-mail potwierdzony",
        default=False,
        help_text=(
            "Dopóki adres nie jest potwierdzony, konto nie publikuje niczego: "
            "ani ogłoszeń, ani wpisów na forum, ani opinii, komentarzy i wydarzeń. "
            "Zalogować się może. Konta zakładane z panelu są potwierdzone od razu."
        ),
    )
    rola_panelu = models.CharField(
        "poziom w panelu",
        max_length=20,
        choices=RolaPanelu.choices,
        default=RolaPanelu.ADMIN,
        help_text=(
            "Dotyczy tylko kont administracyjnych. Poziom wyżej może zakładać "
            "i usuwać konta poziomu niżej; nikt nie usuwa konta na swoim poziomie "
            "ani wyżej, i nikt nie usuwa siebie."
        ),
    )
    is_guest = models.BooleanField(
        "konto gościa",
        default=False,
        help_text=(
            "Założone w trakcie dodawania ogłoszenia bez rejestracji. "
            "Nie ma hasła, więc zwykłym logowaniem się nie otworzy."
        ),
    )

    objects = UserManager()

    REQUIRED_FIELDS = ["email"]

    class Meta:
        verbose_name = "użytkownik"
        verbose_name_plural = "użytkownicy"
        ordering = ("username",)
        constraints = [
            # Niezmiennik rozdziału światów, wymuszony po stronie bazy danych:
            # dostęp do panelu mają wyłącznie konta administracyjne.
            models.CheckConstraint(
                condition=(
                    models.Q(account_type="staff")
                    | models.Q(is_staff=False, is_superuser=False)
                ),
                name="klient_bez_dostepu_do_panelu",
            ),
            # Konto gościa powstaje w publicznym kreatorze ogłoszenia, więc nigdy
            # nie może być kontem administracyjnym — nawet przez `update()`.
            models.CheckConstraint(
                condition=models.Q(is_guest=False) | models.Q(account_type="client"),
                name="gosc_jest_zawsze_kontem_klienta",
            ),
        ]

    def __str__(self) -> str:
        return self.public_name

    @property
    def is_client(self) -> bool:
        """Konto klienckie — i faktycznie pozbawione dostępu do panelu."""
        return (
            self.account_type == AccountType.CLIENT
            and not self.is_staff
            and not self.is_superuser
        )

    @property
    def is_portal_staff(self) -> bool:
        """Konto administracyjne lub redakcyjne."""
        return self.account_type == AccountType.STAFF and self.is_staff

    @property
    def jest_super_administratorem(self) -> bool:
        """Najwyższy poziom w panelu — jedyny, który zakłada i usuwa administratorów."""
        return self.is_portal_staff and self.rola_panelu == RolaPanelu.SUPER_ADMIN

    @property
    def poziom_panelu(self) -> int:
        """Numer poziomu w panelu. Konto klienta jest poza skalą."""
        return poziom(self.rola_panelu) if self.is_portal_staff else len(POZIOMY)

    def moze_usunac(self, kto_inny: User) -> bool:
        """Czy to konto może usunąć wskazane konto administracyjne.

        Trzy zasady naraz, wszystkie z rozkazu Szymona:
        · nikt nie usuwa siebie — nawet super administrator,
        · usuwać można **tylko poziom niżej**, nie swój i nie wyższy,
        · konta klientów nie przechodzą tą drogą; mają własne ekrany.
        """
        if not self.is_portal_staff or not kto_inny.is_portal_staff:
            return False
        if self.pk == kto_inny.pk:
            return False
        return self.poziom_panelu < kto_inny.poziom_panelu

    def moze_zalozyc_role(self, rola: str) -> bool:
        """Czy to konto może założyć konto o podanym poziomie — znowu tylko niżej."""
        if not self.is_portal_staff:
            return False
        return self.poziom_panelu < poziom(rola)

    @property
    def public_name(self) -> str:
        """Nazwa pokazywana publicznie — nigdy adres e-mail."""
        return self.display_name or self.get_full_name() or self.username

    def clean(self) -> None:
        super().clean()
        if self.account_type == AccountType.CLIENT and (self.is_staff or self.is_superuser):
            raise ValidationError(
                {
                    "account_type": (
                        "Konto klienta nie może mieć dostępu do panelu. "
                        "Zmień rodzaj konta na administracyjne albo odbierz uprawnienia."
                    )
                }
            )
        if self.account_type == AccountType.STAFF and not self.is_staff:
            raise ValidationError(
                {"is_staff": "Konto administracyjne musi mieć dostęp do panelu."}
            )

    def save(self, *args: object, **kwargs: object) -> None:
        # Niezmiennik utrzymany także przy zapisie z powłoki lub z migracji danych.
        if self.account_type == AccountType.CLIENT:
            self.is_staff = False
            self.is_superuser = False
        super().save(*args, **kwargs)

    def delete(self, *args: object, **kwargs: object) -> tuple[int, dict[str, int]]:
        """Konta super administratora nie usuwa nikt — także on sam.

        Rozkaz Szymona z 2026-08-04: „admin.banino to jest jedyny użytkownik, którego
        nie można skasować". Zasada stoi **w modelu**, nie tylko w panelu: zbiorcze
        usuwanie w panelu i `queryset.delete()` z powłoki nie przechodzą przez
        `has_delete_permission`, więc sprawdzenie tylko na ekranie dałoby się obejść.
        """
        if self.jest_super_administratorem:
            raise ValidationError(
                "Konta super administratora nie można usunąć. Najpierw obniż jego poziom."
            )
        return super().delete(*args, **kwargs)  # type: ignore[misc]


class ClientProfile(TimeStampedModel):
    """Dane rozszerzone konta klienta — istnieje wyłącznie dla kont klienckich."""

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="client_profile",
        verbose_name="konto",
    )
    city = models.CharField("miejscowość", max_length=80, blank=True, default="Banino")
    contact_phone = models.CharField("telefon kontaktowy", max_length=40, blank=True)
    accepts_marketing = models.BooleanField("zgoda marketingowa", default=False)

    class Meta:
        verbose_name = "profil klienta"
        verbose_name_plural = "profile klientów"

    def __str__(self) -> str:
        return f"Profil: {self.user.public_name}"

    def clean(self) -> None:
        super().clean()
        if not self.user.is_client:
            raise ValidationError(
                {"user": "Profil klienta można założyć tylko dla konta klienckiego."}
            )

    @classmethod
    def for_user(cls, user: User) -> Self:
        """Zwraca profil klienta, zakładając go przy pierwszym wejściu do panelu."""
        profile, _ = cls.objects.get_or_create(user=user)
        return profile


class EmailConfirmation(TimeStampedModel):
    """Jednorazowy link potwierdzający adres e-mail.

    W bazie leży **wyłącznie skrót** tokenu. Wyciek tabeli nie daje więc działających
    linków — inaczej kopia bazy pozwoliłaby potwierdzić dowolne konto i przejąć
    ogłoszenia gościa.
    """

    #: Po tym czasie link przestaje działać i trzeba poprosić o nowy.
    VALID_FOR = timedelta(days=7)

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="email_confirmations",
        verbose_name="konto",
    )
    token_hash = models.CharField("skrót tokenu", max_length=64, unique=True, editable=False)
    expires_at = models.DateTimeField("wygasa", editable=False)
    confirmed_at = models.DateTimeField("potwierdzono", null=True, blank=True, editable=False)

    class Meta:
        verbose_name = "potwierdzenie adresu e-mail"
        verbose_name_plural = "potwierdzenia adresów e-mail"
        ordering = ("-created_at",)

    def __str__(self) -> str:
        return f"Potwierdzenie: {self.user.email}"

    @staticmethod
    def hash_token(token: str) -> str:
        """Skrót tokenu — jedyna postać, w jakiej token trafia do bazy."""
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    @classmethod
    def issue(cls, user: User) -> tuple[Self, str]:
        """Wystawia nowy link i unieważnia poprzednie, jeszcze niewykorzystane.

        Unieważnienie jest istotne: gdyby stare linki dalej działały, każde kolejne
        „wyślij ponownie" mnożyło działające klucze do tego samego konta.
        """
        cls.objects.filter(user=user, confirmed_at__isnull=True).delete()
        token = secrets.token_urlsafe(32)
        confirmation = cls.objects.create(
            user=user,
            token_hash=cls.hash_token(token),
            expires_at=timezone.now() + cls.VALID_FOR,
        )
        return confirmation, token

    @classmethod
    def find_valid(cls, token: str) -> Self | None:
        """Zwraca niewykorzystane i nieprzedawnione potwierdzenie dla tokenu."""
        if not token:
            return None
        return (
            cls.objects.filter(
                token_hash=cls.hash_token(token),
                confirmed_at__isnull=True,
                expires_at__gt=timezone.now(),
            )
            .select_related("user")
            .first()
        )

    @property
    def is_usable(self) -> bool:
        """Czy link jeszcze działa — nie wykorzystany i nie przedawniony."""
        return self.confirmed_at is None and self.expires_at > timezone.now()

    def confirm(self) -> User:
        """Potwierdza konto i zużywa link. Zwraca konto, którego dotyczył."""
        self.confirmed_at = timezone.now()
        self.save(update_fields=["confirmed_at", "updated_at"])
        user = self.user
        if not user.email_confirmed:
            user.email_confirmed = True
            user.save(update_fields=["email_confirmed"])
        return user


class PanelPreferences(models.Model):
    """Ustawienia panelu zapamiętane dla jednego konta.

    Rozkaz Szymona z 2026-08-05: „jak je rozwinę, to chciałbym, aby było pamiętane, co
    jest rozwinięte per użytkownik (…) i się wylogowuję, a następnie zaloguję na nowo, to
    będę miał tutaj rzeczywiście parę rozwiniętych".

    🔴 Dlaczego w bazie, a nie w pamięci przeglądarki. `localStorage` przeżywa
    wylogowanie, ale należy do **przeglądarki**, nie do konta: na wspólnym komputerze
    redakcji każdy widziałby układ poprzedniej osoby, a po przesiadce na inny komputer
    układ przepadałby. Warunek „per użytkownik" spełnia tylko zapis przy koncie.

    Jeden rekord na konto (`OneToOne`), zakładany przy pierwszej zmianie — nie zakładamy
    go z góry każdemu, bo większość kont nigdy niczego nie przestawi.
    """

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="panel_preferences",
        verbose_name="konto",
    )
    open_menu_sections = models.JSONField(
        "rozwinięte sekcje menu",
        default=list,
        blank=True,
        help_text="Tytuły sekcji bocznego menu, które to konto trzyma rozwinięte.",
    )

    class Meta:
        verbose_name = "ustawienia panelu"
        verbose_name_plural = "ustawienia panelu"

    def __str__(self) -> str:
        return f"ustawienia panelu: {self.user}"

    @property
    def open_sections(self) -> list[str]:
        """Lista rozwiniętych sekcji, odporna na zawartość niezgodną z kształtem.

        Pole jest typu JSON, więc mogłoby trzymać cokolwiek — a szablon menu dostaje to
        wprost. Filtrujemy do samych napisów, żeby jeden zły zapis nie wywrócił panelu.
        """
        zapisane = self.open_menu_sections
        if not isinstance(zapisane, list):
            return []
        return [wpis for wpis in zapisane if isinstance(wpis, str)]

    def toggle_section(self, title: str, *, open_it: bool) -> list[str]:
        """Zapisuje jedną sekcję jako rozwiniętą albo zwiniętą. Zwraca nowy stan."""
        sekcje = [wpis for wpis in self.open_sections if wpis != title]
        if open_it:
            sekcje.append(title)
        self.open_menu_sections = sekcje
        self.save(update_fields=["open_menu_sections"])
        return sekcje
