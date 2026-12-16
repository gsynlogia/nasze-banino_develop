"""Panel administratora: konta użytkowników z zachowaniem rozdziału światów."""

from __future__ import annotations

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.http import HttpRequest
from unfold.admin import ModelAdmin

from .models import AccountType, ClientProfile, EmailConfirmation, RolaPanelu, User
from .uprawnienia import czy_ma_poziom


@admin.register(User)
class UserAdmin(BaseUserAdmin, ModelAdmin):
    """Konta. Rodzaj konta jest jawny, a niezmiennik pilnuje model i baza."""

    list_display = (
        "username",
        "public_name",
        "email",
        "account_type",
        "poziom_w_panelu",
        "email_confirmed",
        "is_guest",
        "is_active",
        "is_staff",
    )
    list_filter = (
        "account_type",
        "rola_panelu",
        "email_confirmed",
        "is_guest",
        "is_active",
        "is_staff",
        "is_superuser",
    )
    search_fields = ("username", "email", "display_name", "first_name", "last_name")
    ordering = ("username",)
    fieldsets = (
        (None, {"fields": ("username", "password")}),
        ("Dane", {"fields": ("first_name", "last_name", "display_name", "email", "phone")}),
        (
            "Rodzaj konta",
            {
                "fields": ("account_type", "is_guest", "email_confirmed"),
                "description": (
                    "Potwierdzenie adresu bramkuje publikowanie treści. Ustawienie go "
                    "ręcznie odblokowuje treści tego konta, które na nie czekały — "
                    "użyj tego, gdy wiadomość nie dotarła, a tożsamość jest pewna."
                ),
            },
        ),
        (
            "Poziom w panelu",
            {
                "fields": ("rola_panelu",),
                "description": (
                    "Poziom wyżej zakłada i usuwa konta poziomu niżej. Nikt nie usuwa "
                    "siebie ani konta na swoim poziomie — także super administrator. "
                    "Poziom dotyczy tylko kont administracyjnych."
                ),
            },
        ),
        (
            "Uprawnienia",
            {
                "fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions"),
                "description": (
                    "Uprawnienia panelu ma wyłącznie konto administracyjne. "
                    "Na koncie klienta są zerowane przy każdym zapisie."
                ),
            },
        ),
        ("Daty", {"fields": ("last_login", "date_joined")}),
    )

    def save_model(
        self, request: HttpRequest, obj: User, form: object, change: bool
    ) -> None:
        """Po ręcznym potwierdzeniu adresu wypuszcza wstrzymane ogłoszenia.

        Bez tego kroku ogłoszenie zostawało w stanie „oczekuje na potwierdzenie"
        **na zawsze**: odblokowaniem zajmował się wyłącznie widok obsługujący
        odnośnik z wiadomości, więc potwierdzenie z panelu niczego nie zmieniało
        i nie było stąd żadnego wyjścia.
        """
        bylo_potwierdzone = False
        if change and obj.pk is not None:
            bylo_potwierdzone = (
                User.objects.filter(pk=obj.pk, email_confirmed=True).exists()
            )
        super().save_model(request, obj, form, change)
        if obj.email_confirmed and not bylo_potwierdzone:
            from apps.listings.services import release_after_email_confirmation

            wypuszczone = release_after_email_confirmation(obj.pk)
            if wypuszczone:
                self.message_user(
                    request,
                    f"Potwierdzenie adresu wypuściło {len(wypuszczone)} wstrzymanych ogłoszeń.",
                )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": (
                    "username",
                    "email",
                    "first_name",
                    "last_name",
                    "account_type",
                    "rola_panelu",
                    "password1",
                    "password2",
                ),
            },
        ),
    )

    @admin.display(description="nazwa publiczna")
    def public_name(self, obj: User) -> str:
        return obj.public_name

    @admin.display(description="poziom w panelu", ordering="rola_panelu")
    def poziom_w_panelu(self, obj: User) -> str:
        """Poziom pokazujemy tylko przy kontach panelu — u klienta nic nie znaczy."""
        return obj.get_rola_panelu_display() if obj.is_portal_staff else "—"

    # ── Uprawnienia do samych kont ────────────────────────────────────────────────
    # Te trzy metody i dekoratory z `uprawnienia.py` pytają o to samo, każda ze swojej
    # strony: panel przez `ModelAdmin`, własne ekrany przez dekorator. Logika siedzi
    # w modelu (`moze_usunac`, `moze_zalozyc_role`), więc odpowiedź jest jedna.

    def has_delete_permission(self, request: HttpRequest, obj: object = None) -> bool:
        """Usuwać wolno tylko konta **poziomu niżej** — i nigdy siebie.

        Rozkaz Szymona z 2026-08-04: „super administrator sam siebie nie może skasować,
        admin też nie może skasować innych adminów, może to zrobić tylko super
        administrator". Konta klientów zostają na zwykłych zasadach Django.
        """
        if obj is None:
            return super().has_delete_permission(request, obj)
        if not isinstance(obj, User):
            return super().has_delete_permission(request, obj)
        if not obj.is_portal_staff:
            return super().has_delete_permission(request, obj)
        return super().has_delete_permission(request, obj) and request.user.moze_usunac(obj)

    def get_readonly_fields(self, request: HttpRequest, obj: object = None) -> tuple[str, ...]:
        """Poziomu konta nie zmienia ktoś, kto sam jest na tym poziomie albo niżej.

        Bez tego administrator mógłby awansować siebie na super administratora
        i cała skala uprawnień przestałaby cokolwiek znaczyć.
        """
        tylko_do_czytania = tuple(super().get_readonly_fields(request, obj))
        if czy_ma_poziom(request.user, RolaPanelu.SUPER_ADMIN):
            return tylko_do_czytania
        return (*tylko_do_czytania, "rola_panelu", "is_superuser")

    def formfield_for_choice_field(self, db_field, request, **kwargs):  # type: ignore[no-untyped-def]
        """Na liście poziomów zostają tylko te, które wolno nadać — czyli niżej."""
        if db_field.name == "rola_panelu":
            kwargs["choices"] = [
                (kod, etykieta)
                for kod, etykieta in RolaPanelu.choices
                if request.user.moze_zalozyc_role(kod)
            ] or list(RolaPanelu.choices)
        return super().formfield_for_choice_field(db_field, request, **kwargs)


@admin.register(ClientProfile)
class ClientProfileAdmin(ModelAdmin):
    """Profile klientów."""

    list_display = ("user", "city", "contact_phone", "accepts_marketing")
    list_filter = ("accepts_marketing", "city")
    search_fields = ("user__username", "user__email", "contact_phone")
    autocomplete_fields = ("user",)

    def get_queryset(self, request: object) -> object:
        return super().get_queryset(request).filter(user__account_type=AccountType.CLIENT)


@admin.register(EmailConfirmation)
class EmailConfirmationAdmin(ModelAdmin):
    """Wystawione linki potwierdzające adres e-mail.

    Widok wyłącznie do odczytu. Tokenu nie ma czego pokazywać — w bazie leży sam
    skrót — a wystawianie linków to zadanie portalu, nie administratora.
    """

    list_display = ("user", "created_at", "expires_at", "confirmed_at", "is_usable")
    list_filter = ("confirmed_at",)
    search_fields = ("user__username", "user__email")
    readonly_fields = ("user", "token_hash", "expires_at", "confirmed_at", "created_at", "updated_at")

    def has_add_permission(self, request: HttpRequest) -> bool:
        """Link wystawia portal przy rejestracji, nie administrator ręcznie."""
        return False

    def has_change_permission(
        self, request: HttpRequest, obj: EmailConfirmation | None = None
    ) -> bool:
        """Potwierdzenia się nie edytuje — to zapis zdarzenia, nie ustawienie."""
        return False
